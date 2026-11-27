#!/usr/bin/env python3
"""Offline saved ChatGPT HTML → Obsidian Markdown + element screenshots.

Offline conversion. No requests to external hosts are permitted.
"""
from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import json
import mimetypes
import re
import shutil
import threading
from collections import Counter
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from bs4 import BeautifulSoup, NavigableString
from markdown_it import MarkdownIt
from markdownify import MarkdownConverter
from PIL import Image, ImageStat
from playwright.sync_api import sync_playwright


DEFAULT_VISUALS = ','.join([
    '[data-d-component="box"]', '[data-d-component="grid"]',
    '[data-d-component="row"]', '[data-export-visual]',
    '.recharts-wrapper', '.js-plotly-plot', '.mermaid',
    '[data-testid*="chart"]', '[data-testid*="dashboard"]',
    'canvas', 'iframe', 'svg', 'table:has([colspan]),table:has([rowspan])',
])
MD = MarkdownIt('commonmark', {'html': True}).enable('table')


def norm(text):
    return re.sub(r'\s+', '', text).replace('\u200b', '')


def png_check(path):
    with Image.open(path) as im:
        im.load()
        rgb = im.convert('RGB')
        stat = ImageStat.Stat(rgb)
        colors = rgb.getcolors(maxcolors=2)
        if min(im.size) < 2 or colors is not None and len(colors) < 2:
            raise ValueError('Пустое или одноцветное изображение')
        if max(stat.stddev) < 0.3:
            raise ValueError('Практически пустое изображение')
        return {'width': im.width, 'height': im.height,
                'bytes': path.stat().st_size, 'stddev': max(stat.stddev)}


def discover_messages(soup):
    """Both classic ChatGPT messages and current DIL role heading layout."""
    markers = soup.select('[data-message-author-role]')
    heading_layout = not markers
    if heading_layout:
        markers = soup.select('[data-conversation-role]')
    messages = []
    for marker in markers:
        role = marker.get('data-message-author-role', marker.get('data-conversation-role'))
        if role not in ('user', 'assistant', 'system', 'tool'):
            continue
        scope = marker.parent if heading_layout and marker.name in ('h1','h2','h3','h4','h5','h6') else marker
        # User scope includes uploaded images before the text bubble.
        content = scope
        if role == 'assistant':
            content = scope.select_one('[data-markdown-text-style], .markdown') or scope
        message_id = marker.get('data-message-id')
        identity = scope.select_one('[data-chatgpt-search-message-ids], [data-chatgpt-selection-message-id]')
        if not message_id:
            message_id = scope.get('data-chatgpt-search-message-ids')
        if not message_id and identity:
            message_id = identity.get('data-chatgpt-search-message-ids', identity.get('data-chatgpt-selection-message-id'))
        prefix = ''
        if heading_layout and role == 'assistant':
            block = scope
            while block.parent and block.parent is not soup and len(block.parent.select('[data-conversation-role]')) == 1:
                block = block.parent
            previous = block.find_previous_sibling()
            if previous and previous.select_one('[data-chatgpt-agent-turn-start]'):
                prefix = previous.get_text(' ',strip=True)
        messages.append({'role': role, 'id': (message_id or f'message-{len(messages)+1}').split()[0],
                         'node': content, 'source_node': content['data-export-node'], 'prefix':prefix})
    if not messages:
        raise ValueError('Не найдены сообщения: ожидаются data-message-author-role или data-conversation-role')
    return messages


def is_visual(node):
    if node.find_parent(attrs={'data-client-defined-widget': 'code_block'}) or node.find_parent('pre'):
        return False
    if node.has_attr('hidden'):
        return False
    if node.name == 'svg':
        if node.get('data-d-component') == 'icon' or node.get('aria-hidden') == 'true':
            return False
        try:
            if float(node.get('width', '100').replace('px', '')) <= 32 and float(node.get('height','100').replace('px','')) <= 32:
                return False
        except ValueError:
            pass
    return True


def visual_nodes(root, extra):
    nodes = [n for n in root.select(DEFAULT_VISUALS + (',' + ','.join(extra) if extra else '')) if is_visual(n)]
    ids = {n['data-export-node'] for n in nodes}
    return [n for n in nodes if not any(p.get('data-export-node') in ids for p in n.parents)]


def find_browser(explicit):
    if explicit:
        return explicit
    for path in ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
                 '/Applications/Chromium.app/Contents/MacOS/Chromium']:
        if Path(path).exists():
            return path
    return None


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Exporter:
    def __init__(self, args):
        self.args = args
        self.source = args.html.resolve()
        self.out = args.output.resolve()
        self.assets = self.out / 'assets'
        self.assets.mkdir(parents=True, exist_ok=True)
        self.soup = BeautifulSoup(self.source.read_bytes(), 'html.parser')
        for i, node in enumerate(self.soup.find_all()):
            node['data-export-node'] = str(i)
        self.messages = discover_messages(self.soup)
        self.errors = []
        self.warnings = []
        self.visuals = []
        self.images = []
        self.codes = []
        self.maths = []
        self.blocked = Counter()
        self.tokens = {}
        self.expected = []
        self.server = None
        self.mode = 'file://'

    def issue(self, message, reason):
        self.errors.append(f'Сообщение {message}: {reason}')

    def token(self, node, replacement, block=True):
        key = f'EXPORTPLACEHOLDER{len(self.tokens):06d}TOKEN'
        self.tokens[key] = replacement
        if block:
            tag = self.soup.new_tag('p')
            tag.string = key
            node.replace_with(tag)
        else:
            node.replace_with(NavigableString(key))

    def route(self, route):
        url = urlparse(route.request.url)
        local = url.scheme in ('file','data','blob') or (
            self.server is not None and url.hostname == '127.0.0.1' and url.port == self.server.server_port)
        if not local:
            self.blocked[url.netloc or url.scheme] += 1
            route.abort()
        elif route.request.url.split('#')[0] == self.page_url:
            # Instrument only an in-memory copy. Original HTML/resources stay intact.
            route.fulfill(body=str(self.soup), content_type='text/html; charset=utf-8')
        else:
            route.continue_()

    def open_page(self, page, http=False):
        if http:
            self.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(self.source.parent)))
            threading.Thread(target=self.server.serve_forever, daemon=True).start()
            from urllib.parse import quote
            self.page_url = f'http://127.0.0.1:{self.server.server_port}/{quote(self.source.name)}'
            self.mode = 'HTTP на 127.0.0.1'
        else:
            self.page_url = self.source.as_uri()
        page.goto(self.page_url, wait_until='load', timeout=30000)
        page.evaluate('document.fonts.ready')
        count = page.locator('[data-export-node]').count()
        if not count:
            raise ValueError('Не загрузилась локальная копия DOM')

    def capture(self, page, node, message):
        number = len(self.visuals) + 1
        rel = f'assets/visual-{number:03d}.png'
        record = {'number': number, 'message': message, 'source_node': node['data-export-node'],
                  'kind': node.get('data-d-component',node.name),
                  'title': node.get_text(' ',strip=True)[:160], 'status': 'error'}
        self.visuals.append(record)
        try:
            if not getattr(self, 'live', False) and (node.name == 'canvas' or node.select_one('canvas')):
                raise ValueError('Canvas: Cmd+S не сохраняет bitmap; скрипты не запускаются, восстановить содержимое нельзя')
            for frame in ([] if getattr(self, 'live', False) else [node] if node.name == 'iframe' else node.select('iframe')):
                if not frame.has_attr('srcdoc'):
                    self.local_file(frame.get('src',''))
            locator = page.locator(f'[data-export-node="{node["data-export-node"]}"]')
            if not locator.is_visible():
                raise ValueError('Компонент скрыт или имеет нулевой размер')
            # Reveal content-visibility without modifying any component data/styles.
            locator.scroll_into_view_if_needed(timeout=10000)
            locator.screenshot(path=str(self.out / rel), animations='disabled', timeout=20000,
                               style='button[class*="scroll-to-bottom"], [data-app-shell-titlebar], '
                                     '[data-thread-scroll-footer], [data-quick-chat-drag-handle] '
                                     '{ visibility: hidden !important; }')
            record.update(png_check(self.out / rel))
            record.update(status='ok', path=rel)
            self.images.append({'path':rel, 'type':'screenshot'})
            if node.select_one('button, input, select, [role="button"]'):
                self.warnings.append(f'Сообщение {message}, visual-{number:03d}: сохранено видимое состояние интерактивного блока; скрытые ответы и другие состояния Cmd+S могут отсутствовать.')
            return f'![Визуальный блок {number}]({rel})'
        except Exception as exc:
            (self.out / rel).unlink(missing_ok=True)
            record['error'] = str(exc).splitlines()[0]
            self.issue(message, f'визуальный блок {number}: {record["error"]}')
            # Keep text on a screenshot failure rather than silently discarding it.
            fallback = MarkdownConverter(heading_style='ATX').convert(str(node))
            return f'> [!warning] Визуальный блок {number} не восстановлен. См. export-report.md.\n\n{fallback}'

    def local_file(self, src):
        parsed = urlparse(src)
        if parsed.scheme == 'file':
            path = Path(unquote(parsed.path))
        elif not parsed.scheme and not parsed.netloc:
            path = self.source.parent / unquote(parsed.path)
        else:
            raise ValueError('blob: не содержит сохранённого файла' if parsed.scheme == 'blob' else 'внешний ресурс; загрузка из сети отключена')
        if not path.is_file():
            raise ValueError(f'файл отсутствует: {path.name}')
        return path

    def save_image(self, node, message):
        src = node.get('src','')
        try:
            if src.startswith('data:'):
                header, payload = src.split(',',1)
                data = base64.b64decode(payload) if ';base64' in header else unquote(payload).encode()
                suffix = mimetypes.guess_extension(header[5:].split(';')[0]) or '.bin'
            else:
                path = self.local_file(src)
                data, suffix = path.read_bytes(), path.suffix.lower()
            digest = hashlib.sha256(data).hexdigest()[:12]
            rel = f'assets/image-{digest}{suffix}'
            dest = self.out / rel
            dest.write_bytes(data)
            if suffix != '.svg':
                with Image.open(dest) as image:
                    image.verify()
            if not any(i['path'] == rel for i in self.images):
                self.images.append({'path':rel,'type':'original'})
            node['src'] = rel
        except Exception as exc:
            alt = node.get('alt') or 'Изображение'
            self.issue(message, f'{alt}: {exc}; исходный src={src}')
            self.token(node, f'> [!warning] {alt}: файл изображения отсутствует в сохранённой странице. См. export-report.md.')

    def code(self, widget, message):
        source = widget.select_one('[data-chatgpt-copy-code]')
        raw = source.get('data-chatgpt-copy-code') if source else None
        if raw is None:
            source = widget.select_one('[data-code-block-source],pre')
            if source:
                raw = source.get_text()
            else:
                lines = widget.select('.cm-line')
                raw = '\n'.join(line.get_text() for line in lines) if lines else None
        if raw is None:
            self.issue(message, 'Исходный текст блока кода отсутствует')
            raw = widget.get_text('\n')
        lang_node = widget.select_one('[data-language]')
        lang = lang_node.get('data-language','') if lang_node else ''
        if not lang:
            controls = widget.select_one('[data-markdown-copy="exclude"]')
            if controls:
                label = controls.get_text(' ',strip=True).split(' ')[0].lower()
                lang = {'python':'python','json':'json','bash':'bash','javascript':'javascript','text':'text'}.get(label,'')
        fence = '`' * max(3, max((len(x) + 1 for x in re.findall(r'`+',raw)),default=3))
        replacement = f'{fence}{lang}\n{raw}' + ('' if raw.endswith('\n') else '\n') + fence
        self.codes.append({'message':message, 'text':raw})
        self.token(widget, replacement)

    def clean(self, root):
        for node in list(root.select('[data-conversation-role], script,style, [hidden], [data-markdown-copy="exclude"], .turn-action-controls')):
            if node.parent:
                node.decompose()
        for node in list(root.select('button')):
            if node.has_attr('data-composer-attachment-pill'):
                node.name = 'p'
            elif node.parent:
                node.decompose()
        for node in root.select('[data-d-default-strong], [data-d-font-style="italic"]'):
            node.name = 'em' if node.get('data-d-font-style') == 'italic' else 'strong'
        for node in root.select('[data-d-component="divider"]'):
            node.name = 'hr'
        for node in root.select('[data-d-component="caption"]'):
            node.name = 'p'
        for node in list(root.select('svg')):
            if node.parent:
                node.decompose()  # Only decorative UI icons remain after visual capture.

    def convert(self, page, message, number):
        root = copy.deepcopy(message['node'])
        if message.get('prefix'):
            wrapper = self.soup.new_tag('div')
            prefix = self.soup.new_tag('p')
            prefix.string = message['prefix']
            wrapper.append(prefix)
            wrapper.append(root)
            root = wrapper
        visuals = visual_nodes(root, self.args.visual_selector)
        # Audit even unavailable images inside a visual block.
        visual_ids = {n['data-export-node'] for n in visuals}
        for image in ([] if getattr(self, 'live', False) else root.select('img')):
            if any(p.get('data-export-node') in visual_ids for p in image.parents):
                try:
                    self.local_file(image.get('src',''))
                except Exception as exc:
                    self.issue(number, f'Изображение внутри визуального блока недоступно: {exc}')
        for node in visuals:
            self.token(node, self.capture(page,node,number))
        for image in list(root.select('img')):
            self.save_image(image, number)
        for widget in list(root.select('[data-client-defined-widget="code_block"]')):
            self.code(widget, number)
        for pre in list(root.select('pre')):
            # Standard HTML code blocks, separate from virtualized code widgets.
            raw = pre.get_text()
            child = pre.find('code')
            cls = ' '.join(child.get('class',[])) if child else ''
            lang = re.search(r'language-([\w+-]+)',cls)
            fence = '`' * max(3, max((len(x)+1 for x in re.findall(r'`+',raw)),default=3))
            self.codes.append({'message':number,'text':raw})
            self.token(pre, f'{fence}{lang.group(1) if lang else ""}\n{raw}' + ('' if raw.endswith('\n') else '\n') + fence)
        math_nodes = root.select('[data-d-component="math"], .katex')
        math_ids = {m['data-export-node'] for m in math_nodes}
        math_nodes = [m for m in math_nodes if not any(p.get('data-export-node') in math_ids for p in m.parents)]
        for math in math_nodes:
            if math.parent is None:
                continue
            annotation = math.select_one('annotation[encoding="application/x-tex"]')
            if annotation:
                tex = annotation.get_text()
                block = math.has_attr('data-d-block') or bool(math.select_one('.katex-display')) or 'katex-display' in math.parent.get('class',[])
                self.maths.append({'message':number,'text':tex})
                self.token(math, f'$$\n{tex}\n$$' if block else f'${tex}$',block=block)
        self.clean(root)
        # Non-code/user line breaks must survive the conversion.
        for node in root.select('.whitespace-pre-wrap'):
            for text in list(node.find_all(string=True)):
                if '\n' in text:
                    parts = str(text).split('\n')
                    for i, part in enumerate(parts):
                        if i:
                            text.insert_before(self.soup.new_tag('br'))
                        text.insert_before(NavigableString(part))
                    text.extract()
        # Preserve links to saved local documents without depending on source folder.
        for link in root.select('a[href]'):
            href = link['href']
            if href.startswith('#') or urlparse(href).scheme in ('https','http','mailto','tel'):
                continue
            try:
                path = self.local_file(href)
                rel = f'assets/file-{hashlib.sha256(path.read_bytes()).hexdigest()[:12]}{path.suffix}'
                shutil.copyfile(path,self.out/rel)
                link['href'] = rel
            except Exception as exc:
                self.issue(number, f'Локальная ссылка {href}: {exc}')
                # Preserve its visible label; don't leave a broken file reference.
                link.unwrap()
        expected = root.get_text()
        result = MarkdownConverter(heading_style='ATX', bullets='-', newline_style='BACKSLASH',
                                   escape_underscores=True, escape_asterisks=True).convert(str(root)).strip()
        # Verify ordinary text before inserting verbatim code, TeX and screenshots.
        rendered = BeautifulSoup(MD.render(result),'html.parser').get_text()
        text_ok = norm(expected) == norm(rendered)
        if not text_ok:
            self.issue(number,'Текст после Markdown-конвертации отличается; см. text-audit.json')
        self.expected.append({'message':number,'ok':text_ok,'expected':expected if not text_ok else None,
                              'actual':rendered if not text_ok else None})
        for key, replacement in self.tokens.items():
            result = result.replace(key,replacement)
        return result

    def run(self):
        bodies = []
        try:
            with sync_playwright() as pw:
                executable = find_browser(self.args.browser)
                browser = pw.chromium.launch(headless=True, **({'executable_path':executable} if executable else {}))
                context = browser.new_context(viewport={'width':self.args.width,'height':1100},
                                              device_scale_factor=self.args.scale,
                                              java_script_enabled=False, service_workers='block')
                context.route('**/*',self.route)
                page = context.new_page()
                try:
                    self.open_page(page,http=self.args.http)
                except Exception:
                    if self.args.http:
                        raise
                    self.warnings.append('file:// не загрузился; использован локальный HTTP-сервер.')
                    self.open_page(page,http=True)
                for number, message in enumerate(self.messages,1):
                    print(f'Сообщение {number}/{len(self.messages)}: {message["role"]}',flush=True)
                    body = self.convert(page,message,number)
                    bodies.append(f'<!-- message:{number:04d} role:{message["role"]} id:{message["id"]} -->\n\n'
                                  f'## {number}. {"Пользователь" if message["role"] == "user" else "Ассистент" if message["role"] == "assistant" else message["role"]}\n\n{body}')
                browser.close()
        finally:
            if self.server:
                self.server.shutdown()
                self.server.server_close()
        return self.finish(bodies)

    def finish(self, bodies):
        title = self.soup.title.get_text() if self.soup.title else self.source.stem
        markdown = f'# {title}\n\n' + '\n\n---\n\n'.join(bodies) + '\n'
        (self.out/'conversation.md').write_text(markdown,encoding='utf-8')
        checks = self.validate(markdown)
        self.report(checks)
        print(json.dumps({'messages':len(self.messages),'visuals':len(self.visuals),
                          'images':len(self.images),'errors':len(self.errors),'checks':checks},ensure_ascii=False,indent=2))
        return 2 if self.errors else 0

    def validate(self, markdown):
        expected = [(str(i),m['role'],m['id']) for i,m in enumerate(self.messages,1)]
        actual = [(str(int(i)),r,mid) for i,r,mid in re.findall(r'<!-- message:(\d+) role:(\w+) id:(.*?) -->',markdown)]
        order_ok = actual == expected
        if not order_ok:
            self.errors.append('Проверка порядка сообщений не пройдена')
        html = BeautifulSoup(MD.render(markdown),'html.parser')
        refs = [n.get('src',n.get('href')) for n in html.select('img[src],a[href]')]
        missing = []
        for ref in refs:
            url = urlparse(ref)
            if not url.scheme and not url.netloc and url.path and not (self.out/unquote(url.path)).is_file():
                missing.append(ref)
        if missing:
            self.errors.append('Отсутствуют файлы по ссылкам: '+', '.join(missing))
        for visual in self.visuals:
            if visual['status']=='ok':
                png_check(self.out/visual['path'])
        # Code source is compared byte-for-byte after parsing Markdown fences.
        actual_codes = [t.content for t in MD.parse(markdown) if t.type == 'fence']
        expected_codes = [c['text'] + ('' if c['text'].endswith('\n') else '\n') for c in self.codes]
        code_ok = actual_codes == expected_codes
        if not code_ok:
            self.errors.append('Проверка точного содержимого/порядка блоков кода не пройдена')
        # Visual references must occur in exactly their source DOM order.
        actual_visuals = re.findall(r'!\[[^\]]*\]\((assets/visual-\d+\.png)\)',markdown)
        expected_visuals = [v['path'] for v in self.visuals if v['status']=='ok']
        visual_order_ok = actual_visuals == expected_visuals
        if not visual_order_ok:
            self.errors.append('Проверка порядка визуальных блоков не пройдена')
        return {'message_order':order_ok,'visual_order':visual_order_ok,'missing_files':missing,
                'screenshots_nonempty':True,'code_exact':code_ok,
                'ordinary_text_exact':all(x['ok'] for x in self.expected),
                'math_count':len(self.maths),'code_count':len(self.codes)}

    def report(self,checks):
        roles = Counter(m['role'] for m in self.messages)
        success = sum(v['status']=='ok' for v in self.visuals)
        lines = ['# Отчёт об экспорте','', f'Источник: `{self.source.name}`.',
                 f'Режим: {self.mode}. Ширина окна: {self.args.width}px, масштаб PNG: {self.args.scale}.','',
                 f'- Обработано сообщений: **{len(self.messages)}** ({dict(roles)}).',
                 f'- Найдено визуальных блоков: **{len(self.visuals)}** (вложенные части одной карточки объединены).',
                 f'- Успешно сохранено скриншотов DOM-элементов: **{success}**.',
                 f'- Сохранено изображений всего: **{len(self.images)}**.',
                 f'- Блоков кода: **{len(self.codes)}**; формул LaTeX: **{len(self.maths)}**.',
                 f'- Ошибок / невосстановимых ресурсов: **{len(self.errors)}**.','',
                 '## Проверки','']
        for key,value in checks.items():
            lines.append(f'- `{key}`: `{json.dumps(value,ensure_ascii=False)}`.')
        lines += ['', 'Проверены последовательности идентификаторов и ролей сообщений, позиции изображений, все локальные ссылки, PNG и точный исходный код. Обычный текст сравнивается после обратного рендеринга Markdown без учёта пробельного оформления; содержимое карточек присутствует только на скриншотах.', '',
                  '## Визуальные блоки','', '| № | Сообщение | Файл | Размер | Начало содержимого |',
                  '| --- | --- | --- | --- | --- |']
        for v in self.visuals:
            path = f'[{Path(v["path"]).name}]({v["path"]})' if v['status']=='ok' else 'Ошибка'
            title = v['title'].replace('|','\\|').replace('\n',' ')
            lines.append(f'| {v["number"]} | {v["message"]} | {path} | {v.get("width","—")} × {v.get("height","—")} | {title} |')
        lines += ['', '## Ошибки и ограничения','']
        lines += [f'- {e}' for e in self.errors] or ['Ошибок не обнаружено.']
        lines += [f'- {w}' for w in self.warnings]
        for pill in self.soup.select('[data-composer-attachment-pill]'):
            label = pill.get_text(' ',strip=True)
            lines.append(f'- Ссылка-вложение «{label}»: сохранён видимый текст. Содержимое всплывающего вложения в DOM отсутствует; восстанавливать его по ответам ассистента нельзя.')
        lines += ['', '## Локальность и воспроизводимость','',
                  'HTML и ресурсы не отправлялись во внешние сервисы. Внешние запросы браузера блокируются; JavaScript исходной страницы и service workers отключены. Использованы сохранённые DOM и CSS. UI оболочки, панели копирования кода и служебный скрытый sandbox в переписку не включены.',
                  '', 'Скриншоты выполнены через Playwright `locator.screenshot()`. Внешние шрифты/служебные SVG-спрайты, отсутствующие в сохранённых ресурсах, не скачиваются; возможна подстановка системного шрифта. Работоспособность интерактивных элементов в Markdown не переносится.',
                  '', f'Заблокированные внешние запросы: `{json.dumps(dict(self.blocked),ensure_ascii=False)}`.',
                  '', 'Для других страниц: `python export_chat.py "другой чат.html" --output export`. Запуск: export_chat.py для HTML или export_url.py для ссылки; инструкции находятся в SKILL.md.','']
        (self.out/'export-report.md').write_text('\n'.join(lines),encoding='utf-8')
        manifest = {'source':self.source.name,'source_sha256':hashlib.sha256(self.source.read_bytes()).hexdigest(),
                    'messages':[{k:v for k,v in m.items() if k!='node'} for m in self.messages],
                    'visuals':self.visuals,'images':self.images,'checks':checks,
                    'errors':self.errors,'warnings':self.warnings}
        (self.out/'export-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
        (self.out/'text-audit.json').write_text(json.dumps(self.expected,ensure_ascii=False,indent=2),encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('html',type=Path)
    parser.add_argument('--output','-o',type=Path,default=Path('.'))
    parser.add_argument('--browser',help='Путь к Chromium/Google Chrome (при отсутствии используется браузер Playwright)')
    parser.add_argument('--http',action='store_true',help='Сразу использовать сервер только на 127.0.0.1')
    parser.add_argument('--width',type=int,default=1440)
    parser.add_argument('--scale',type=float,default=2)
    parser.add_argument('--visual-selector',action='append',default=[],help='Дополнительный CSS-селектор визуального компонента; можно повторять')
    args = parser.parse_args()
    raise SystemExit(Exporter(args).run())


if __name__ == '__main__':
    main()
