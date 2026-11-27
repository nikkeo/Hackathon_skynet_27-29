#!/usr/bin/env python3
"""Export an accessible rendered chat URL locally, without inheriting personal cookies."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright

from export_chat import Exporter, find_browser


ROLES = '[data-message-author-role], [data-conversation-role]'


def fingerprints(page):
    return set(page.locator(ROLES).evaluate_all('''els => els.map(e => {
      const role = e.getAttribute('data-message-author-role') || e.getAttribute('data-conversation-role');
      const container = e.hasAttribute('data-message-author-role') ? e : e.parentElement;
      return role + ':' + (e.getAttribute('data-message-id') || container.innerText);
    })'''))


def scroll_history(page, limit):
    page.locator(ROLES).first.evaluate('''e => {
      let scroll = document.scrollingElement;
      for (let p=e.parentElement;p;p=p.parentElement) {
        const style = getComputedStyle(p);
        if (p.scrollHeight > p.clientHeight + 40 && /auto|scroll/.test(style.overflowY)) {
          scroll=p; break;
        }
      }
      scroll.setAttribute('data-export-scroll', 'true'); scroll.scrollTop=0;
    }''')
    seen = fingerprints(page)
    bottom_stable = 0
    reached_bottom = False
    for _ in range(limit):
        before = page.locator('[data-export-scroll]').evaluate('e=>[e.scrollTop,e.scrollHeight,e.clientHeight]')
        page.locator('[data-export-scroll]').evaluate('e=>{e.scrollTop+=Math.max(100,e.clientHeight*.8)}')
        page.wait_for_timeout(180)
        seen |= fingerprints(page)
        after = page.locator('[data-export-scroll]').evaluate('e=>[e.scrollTop,e.scrollHeight,e.clientHeight]')
        if after[0] + after[2] >= after[1]-2 and after == before:
            bottom_stable += 1
        else:
            bottom_stable = 0
        if bottom_stable >= 3:
            reached_bottom = True
            break
    # Return to the start and allow any virtualized content to remount.
    page.locator('[data-export-scroll]').evaluate('e=>{e.scrollTop=0}')
    page.wait_for_timeout(300)
    remaining = fingerprints(page)
    return {'observed_message_fingerprints':len(seen), 'mounted_message_fingerprints':len(remaining),
            'messages_unmounted':len(seen-remaining), 'scroll_limit_reached':not reached_bottom,
            'scope':'rendered DOM; server-side history completeness is not guaranteed'}


class LiveExporter(Exporter):
    live = True

    def __init__(self,args,page,source_url,history):
        self.page = page
        self.source_url = source_url
        self.history = history
        super().__init__(args)
        self.mode = 'Live URL, локальный Playwright'
        # Fix browser-resolved links, preserving image nodes for original retrieval.
        for link in self.soup.select('a[href]'):
            if not link['href'].startswith('#'):
                link['href'] = urljoin(page.url,link['href'])
        if history['messages_unmounted']:
            self.errors.append(f'Частичный экспорт: {history["messages_unmounted"]} наблюдавшихся сообщений исчезли из DOM при прокрутке (виртуализация либо изменение ответа).')
        if history['scroll_limit_reached']:
            self.errors.append('Частичный экспорт: достигнут лимит прокрутки; конец истории не подтверждён.')
        self.warnings.append('Экспортируется доступный DOM. Доступность всех сообщений серверной истории не подтверждена независимо.')

    def save_image(self,node,message):
        try:
            locator = self.page.locator(f'[data-export-node="{node["data-export-node"]}"]')
            data_url = locator.evaluate('''async img => {
              const url=img.currentSrc || img.src;
              if (url.startsWith('data:')) return url;
              const response=await fetch(url,{credentials:'same-origin'});
              if (!response.ok) throw Error('HTTP '+response.status);
              const blob=await response.blob();
              return await new Promise((resolve,reject)=>{
                const reader=new FileReader(); reader.onload=()=>resolve(reader.result);
                reader.onerror=()=>reject(Error('Image read failed')); reader.readAsDataURL(blob);
              });
            }''',timeout=15000)
            if not data_url.startswith('data:image/'):
                raise ValueError('Ответ не содержит изображение')
            node['src'] = data_url
            super().save_image(node,message)
        except Exception as exc:
            self.warnings.append(f'Сообщение {message}: оригинал изображения недоступен ({str(exc).splitlines()[0]}); использован снимок видимого img.')
            self.token(node,self.capture(self.page,node,message))

    def report(self,checks):
        super().report(checks)
        report = self.out/'export-report.md'
        text = report.read_text()
        text = text.split('## Локальность и воспроизводимость')[0]
        text += ('## Источник и локальность\n\n'
                 f'URL: {self.source_url}\n\n'
                 'Экспорт из живого браузера. JavaScript страницы включён для рендеринга; обычные сетевые запросы сайта разрешены. '
                 'Экспортёр не отправляет содержимое во внешние сервисы конвертации. Markdown и снимки создаются локально. '
                 'Сессия браузера изолирована; cookies личного браузера не копировались.\n\n'
                 'Снимки выполнены через Playwright locator.screenshot(). '
                 'Исходный DOM сохранён в source.html; он может содержать приватный текст и ссылки. '
                 'Экспорт не воспроизводит скрытые интерактивные состояния.\n\n'
                 f'Проверка прокрутки:\n\n```json\n{json.dumps(self.history,ensure_ascii=False,indent=2)}\n```\n')
        report.write_text(text)
        path=self.out/'export-manifest.json'
        manifest=json.loads(path.read_text())
        manifest.update(source_url=self.source_url, source_kind='live', history=self.history)
        path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2))


def export(args):
    args.output=args.output.resolve()
    args.output.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        executable=find_browser(args.browser)
        launch={'headless':not args.headed}
        if executable:
            launch['executable_path']=executable
        context_options={'viewport':{'width':args.width,'height':1100},
                         'device_scale_factor':args.scale, 'service_workers':'block'}
        browser=None
        if args.profile:
            context=pw.chromium.launch_persistent_context(str(args.profile.resolve()),**launch,**context_options)
        else:
            browser=pw.chromium.launch(**launch)
            context=browser.new_context(**context_options)
        try:
            page=context.new_page()
            page.goto(args.url,wait_until='domcontentloaded',timeout=args.timeout*1000)
            if args.login_wait:
                print('Ожидаю вход пользователя в открытом окне экспорта…',flush=True)
            page.locator(ROLES).first.wait_for(state='attached',timeout=(args.login_wait or args.timeout)*1000)
            page.evaluate('document.fonts.ready')
            # A user login may redirect to a home page; navigate back to the requested chat once.
            # This is only done if role-marked messages are already visible, not to bypass access checks.
            if args.profile and urlparse(page.url).path != urlparse(args.url).path:
                page.goto(args.url,wait_until='domcontentloaded',timeout=args.timeout*1000)
                page.locator(ROLES).first.wait_for(state='attached',timeout=args.timeout*1000)
            page.wait_for_timeout(500)
            history=scroll_history(page,args.max_scrolls)
            page.evaluate('''() => document.querySelectorAll('*').forEach((e,i)=>e.setAttribute('data-export-node',String(i)))''')
            snapshot=page.content()
            args.html=args.output/'source.html'
            args.html.write_text(snapshot)
            exp=LiveExporter(args,page,args.url,history)
            # Ensure re-parsing didn't change node numbering before screenshots.
            for message in exp.messages:
                if page.locator(f'[data-export-node="{message["source_node"]}"]').count()!=1:
                    raise ValueError('DOM изменился после снимка; повторите после завершения ответа')
            before=fingerprints(page)
            bodies=[]
            for i,message in enumerate(exp.messages,1):
                print(f'Сообщение {i}/{len(exp.messages)}: {message["role"]}',flush=True)
                body=exp.convert(page,message,i)
                role='Пользователь' if message['role']=='user' else 'Ассистент' if message['role']=='assistant' else message['role']
                bodies.append(f'<!-- message:{i:04d} role:{message["role"]} id:{message["id"]} -->\n\n## {i}. {role}\n\n{body}')
            if fingerprints(page)!=before:
                exp.errors.append('DOM сообщений изменился во время экспорта; результат может быть частичным или несогласованным.')
            return exp.finish(bodies)
        finally:
            context.close()
            if browser:
                browser.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url')
    parser.add_argument('--output','-o',type=Path,required=True)
    parser.add_argument('--browser')
    parser.add_argument('--headed',action='store_true')
    parser.add_argument('--profile',type=Path,help='Dedicated export profile only; never a personal browser profile')
    parser.add_argument('--login-wait',type=int,default=0)
    parser.add_argument('--timeout',type=int,default=30)
    parser.add_argument('--max-scrolls',type=int,default=80)
    parser.add_argument('--width',type=int,default=1440)
    parser.add_argument('--scale',type=float,default=2)
    parser.add_argument('--visual-selector',action='append',default=[])
    args=parser.parse_args()
    if urlparse(args.url).scheme not in ('http','https'):
        parser.error('Ожидается HTTP(S) URL; для HTML используйте export_chat.py')
    if args.login_wait and not (args.headed and args.profile):
        parser.error('--login-wait требует --headed и отдельный --profile')
    try:
        code=export(args)
    except Exception as exc:
        args.output.mkdir(parents=True,exist_ok=True)
        reason=str(exc).splitlines()[0]
        (args.output/'export-report.md').write_text('# Экспорт не выполнен\n\n'
            f'URL: {args.url}\n\nОшибка: {reason}\n\n'
            'Возможно, ссылка требует авторизации, страница недоступна или изменилась разметка. '
            'Markdown не считается успешно созданным. Используйте доступную браузерную сессию, shared-ссылку или сохранённый HTML.\n')
        print(f'Экспорт не выполнен: {reason}',file=sys.stderr)
        code=1
    raise SystemExit(code)


if __name__=='__main__':
    main()
