"""Fill the supplied SkyNet template. Run: uv run --with python-pptx python scripts/build_presentation.py"""
from copy import deepcopy
from html import escape
import hashlib
import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "skynet-signal-presentation-template.pptx"
OUT = ROOT / "docs"
REPO = "https://github.com/nikkeo/Hackathon_skynet_27-29"

NOTES = [
    (15, "Мы сделали SkyNet Signal — помощника руководителя продаж. Он превращает разговоры в метрики и выводы с доказательствами. Вся система состоит из трёх блоков: данные, обработка и дашборд. Покажем, что уже работает и как мы проверяли качество."),
    (35, "Реальных звонков SkyNet у нас нет. Мы взяли открытые данные с Hugging Face — площадки с датасетами — и адаптировали мотивы разговоров под домашний интернет. Подготовили пять тысяч синтетических диалогов, из них в демо загружено 502 разбора. Для оценки задали рубрику: шесть критериев, например первый платёж, оборудование и обещания. Шесть разобранных примеров передаём модели как few-shot. Также подготовили шестьдесят кандидатов в golden set — набор с ожидаемыми ответами; двадцать оставили для проверки. Разметка пока сделана ассистентом, экспертное подтверждение ещё нужно."),
    (30, "Основной анализ выполняет gpt-6-luna через Codex CLI. Каждый разговор запускается в новом контексте вместе с тарифом, рубрикой и примерами. На выходе получаем JSON: исход заявки, тональность, оценки критериев, рекомендации и номера реплик. Python проверяет структуру и ссылки, SQLite хранит результат, FastAPI передаёт метрики дашборду. Отдельный LLM-судья проверяет смысл выводов. Формат ответа и его обоснованность проверяются разными этапами."),
    (30, "В дашборде можно выбрать всю команду или отдельного сотрудника и месяц. Сверху показаны заявки, отказы, конверсия и тональность. Ниже — To improve и What is good: частые проблемы, сильные действия и рекомендации. Из журнала открывается полный разговор с доказательствами. Сейчас здесь 502 разбора. Чтобы показать два месяца, даты распределили между октябрём и ноябрём искусственно; такую динамику мы не представляем как результат улучшения продаж."),
    (40, "Судья нужен, потому что корректный JSON может содержать неверный вывод. Для настройки мы намеренно портили ответы: например, клиент говорит, что подумает, а в анализе появляется согласие на заявку. Затем сравнивали находки судьи с внесёнными ошибками и уточняли инструкцию. После первой версии улучшили границы применимости критериев и потребовали полный проход по всем полям даже после первой ошибки. В последнем малом тесте судья нашёл все шесть внесённых ошибок, отклонил четыре испорченных ответа и принял два контроля. Мы настраивали инструкции и рубрику, а не веса модели. Полной проверки 502 демоответов судьёй пока нет."),
    (25, "Для SkyNet ценность — быстрее видеть повторяющиеся причины потерь и выбирать, что менять в продажах и предложении. Ожидаем сократить время ручного разбора и частоту повторных ошибок; влияние на конверсию нужно проверить в пилоте. Для него нужны обезличенные реальные разговоры и экспертная разметка. Сравним автоматические выводы с ручными, затем показатели до и после внедрения. Процент роста продаж заранее не обещаем."),
    (5, "Код, тестовые данные и инструкции находятся в репозитории. Ссылка доступна на слайде. Спасибо."),
]

TEXTS = {
    1: {4: "SkyNet Signal", 5: "Задача №6 · Анализ диалогов продаж",
        6: "Руководителю: видеть причины потерь\nи улучшать продажи по данным.",
        7: "Данные → Обработка → Дашборд"},
    2: {3: "01 · Данные: откуда и что есть", 4: "Hugging Face",
        5: "Открытые диалоги: evaluation-of-customer-service.\nKapibala и Talkmap — для проверочного набора.",
        6: "Что подготовили", 7: "5 000 синтетических разговоров; 502 разбора в демо.\n4 сотрудника, 2 месяца, роли и ID каждой реплики.",
        8: "Правила и эталоны", 9: "Рубрика: 6 критериев. Few-shot: 6 примеров.\nGolden set: 60 кандидатов, 20 отложенных диалогов."},
    3: {3: "02 · Обработка: один разговор — один разбор", 4: "Модель",
        5: "Codex CLI · gpt-6-luna. Новый контекст на разговор.\nИсход, тональность, 6 критериев, цитаты и рекомендации.",
        6: "Проверка и хранение", 7: "Python проверяет JSON и ссылки; судья — смысл.\nSQLite хранит результаты; FastAPI отдаёт метрики.",
        8: "Общий пайплайн", 9: "Диалог + тариф + рубрика + few-shot → LLM → JSON.\nПроверка → SQLite → расчёт метрик → дашборд."},
    4: {4: "03 · Дашборд руководителя"},
    5: {3: "Как настраивали судью", 4: "Зачем судья",
        5: "Клиент: «Пока не оформляю, подумаю».\nВ тестовом ответе: «Заявка согласована» → ошибка.",
        6: "Как настраивали", 7: "Вносили ошибки → сверяли находки → уточняли рубрику.\nv2: полный проход по 6 критериям, исходу и тональности.",
        8: "Что проверили", 9: "Найдены 6 из 6 внесённых ошибок.\nОтклонены 4 испорченных ответа, приняты 2 контроля."},
    6: {3: "Что изменится для SkyNet", 4: "Ожидаемый эффект",
        5: "Руководитель видит повторяющиеся причины потерь\nи выбирает, что менять в продажах и предложении.",
        6: "Метрики пилота", 7: "Время ручного разбора ↓, повторные ошибки ↓.\nВлияние на конверсию проверяем в пилоте.",
        8: "Как проверим", 9: "Обезличенные звонки SkyNet + экспертная разметка.\nСравнение с ручным разбором и периодом до внедрения."},
    7: {4: "Материалы проекта", 5: "SkyNet Signal", 6: "Код, данные и инструкции — в репозитории",
        7: "GitHub", 8: "nikkeo/Hackathon_skynet_27-29", 9: "Запуск", 10: "README · инструкция и данные"},
}


def replace(shape, text, size=None):
    frame = shape.text_frame
    original = frame.paragraphs[0]
    style = deepcopy(original.runs[0]._r.rPr) if original.runs else None
    paragraph_style = deepcopy(original._p.pPr)
    frame.clear()
    for i, line in enumerate(text.split("\n")):
        p = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        if paragraph_style is not None:
            if p._p.pPr is not None:
                p._p.remove(p._p.pPr)
            p._p.insert(0, deepcopy(paragraph_style))
        p.space_before, p.space_after = Pt(0), Pt(4)
        p.line_spacing = 1.15
        run = p.add_run()
        if style is not None:
            run._r.insert(0, deepcopy(style))
        run.text = line
        if size:
            run.font.size = Pt(size)
    frame.word_wrap = True


def textbox(slide, text, top, *, size=14, color="515B5E"):
    shape = slide.shapes.add_textbox(Inches(.67), Inches(top), Inches(12), Inches(.4))
    frame = shape.text_frame
    frame.margin_left = frame.margin_top = frame.margin_right = frame.margin_bottom = 0
    run = frame.paragraphs[0].add_run()
    run.text = text
    run.font.name, run.font.size = "Arial", Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    return shape


def render_html(presentation):
    assets = OUT / "assets"
    sections = []
    for index, slide in enumerate(presentation.slides):
        color = str(slide.background.fill.fore_color.rgb)
        pieces = []
        for shape in slide.shapes:
            position = f"left:{shape.left/9525:.3f}px;top:{shape.top/9525:.3f}px;width:{shape.width/9525:.3f}px;height:{shape.height/9525:.3f}px;"
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                image = shape.image
                name = "template-" + hashlib.sha256(image.blob).hexdigest()[:12] + "." + image.ext
                (assets / name).write_bytes(image.blob)
                horizontal = 1 - shape.crop_left - shape.crop_right
                vertical = 1 - shape.crop_top - shape.crop_bottom
                crop = f"width:{100/horizontal:.5f}%;height:{100/vertical:.5f}%;left:{-100*shape.crop_left/horizontal:.5f}%;top:{-100*shape.crop_top/vertical:.5f}%;"
                pieces.append(f'<div class="picture" style="{position}"><img alt="Изображение шаблона или экран прототипа" src="assets/{name}" style="{crop}"></div>')
            elif shape.has_text_frame:
                frame = shape.text_frame
                alignment = "center" if frame.vertical_anchor == MSO_ANCHOR.MIDDLE else "flex-end" if frame.vertical_anchor == MSO_ANCHOR.BOTTOM else "flex-start"
                content = []
                for paragraph in frame.paragraphs:
                    runs = []
                    for run in paragraph.runs:
                        font = run.font
                        ink = str(font.color.rgb) if font.color.type and font.color.type == 1 else "2A2F34"
                        size = font.size.pt*4/3 if font.size else 26
                        style = f"font-size:{size:g}px;color:#{ink};font-weight:{700 if font.bold else 400};"
                        text = escape(run.text)
                        if run.hyperlink.address:
                            text = f'<a href="{escape(run.hyperlink.address,quote=True)}" target="_blank" rel="noopener">{text}</a>'
                        runs.append(f'<span style="{style}">{text}</span>')
                    content.append('<p>' + ''.join(runs) + '</p>')
                pieces.append(f'<div class="text" data-shape="{shape.shape_id}" style="{position}justify-content:{alignment};">' + ''.join(content) + '</div>')
        sections.append(f'<section class="slide{" active" if index == 0 else ""}" style="background:#{color}">' + ''.join(pieces) + '</section>')
    css = """*{box-sizing:border-box}body{margin:0;background:#141719;font-family:Arial,sans-serif;color:#fff}.shell{height:100vh;display:grid;place-items:center;padding:20px 20px 90px}.deck{position:relative;width:calc(1280px * var(--scale,1));height:calc(720px * var(--scale,1))}.slide{position:absolute;top:0;left:0;width:1280px;height:720px;transform:scale(var(--scale,1));transform-origin:top left;display:none;overflow:hidden}.slide.active{display:block}.text,.picture{position:absolute}.picture{overflow:hidden}.picture img{position:absolute;max-width:none}.text{display:flex;flex-direction:column;overflow:visible}.text p{margin:0 0 5.33px;line-height:1.15;white-space:pre-wrap}.text a{color:inherit;text-decoration:underline;text-underline-offset:4px}.nav{position:fixed;bottom:16px;left:50%;transform:translateX(-50%);display:flex;gap:10px;align-items:center;background:#242c2e;border:1px solid #586164;border-radius:10px;padding:9px 12px}.nav button{background:#35433a;color:white;border:1px solid #67766a;border-radius:5px;padding:9px 13px;cursor:pointer;font:16px Arial}.nav span{min-width:55px;text-align:center;font-size:15px}.notes{position:fixed;bottom:80px;left:50%;transform:translateX(-50%);background:#26352a;color:#fff;padding:20px;width:min(950px,94vw);font-size:18px;line-height:1.5;max-height:32vh;overflow:auto;border:1px solid #84bd68;border-radius:10px}.notes[hidden]{display:none}@media print{@page{size:1280px 720px;margin:0}body{width:1280px;background:white;print-color-adjust:exact;-webkit-print-color-adjust:exact}.shell{display:block;height:auto;padding:0}.deck{width:1280px;height:auto}.slide{position:relative;display:block!important;transform:none!important;break-after:page;page-break-after:always}.slide:last-child{break-after:auto;page-break-after:auto}.nav,.notes{display:none!important}}"""
    js = """const slides=[...document.querySelectorAll('.slide')];let i=Math.max(0,Math.min(slides.length-1,(Number(location.hash.slice(1))||1)-1));function fit(){document.documentElement.style.setProperty('--scale',Math.max(.15,Math.min((innerWidth-32)/1280,(innerHeight-110)/720)));}function show(n){i=Math.max(0,Math.min(slides.length-1,n));slides.forEach((s,j)=>s.classList.toggle('active',i===j));document.getElementById('counter').textContent=`${i+1} / ${slides.length}`;document.getElementById('notes').textContent=`${notes[i][0]} секунд. ${notes[i][1]}`;history.replaceState(null,'',`#${i+1}`);}document.getElementById('prev').onclick=()=>show(i-1);document.getElementById('next').onclick=()=>show(i+1);document.getElementById('speak').onclick=()=>{const n=document.getElementById('notes');n.hidden=!n.hidden;};document.getElementById('full').onclick=async()=>{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();};addEventListener('resize',fit);addEventListener('keydown',e=>{if(e.key==='ArrowRight'||e.key===' '){e.preventDefault();show(i+1);}if(e.key==='ArrowLeft'){e.preventDefault();show(i-1);}if(e.key==='Home')show(0);if(e.key==='End')show(slides.length-1);});fit();show(i);"""
    html = '<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SkyNet Signal · шаблон SkyNet · 3 минуты</title><style>' + css + '</style></head><body><main class="shell"><div class="deck">' + ''.join(sections) + '</div></main><aside class="notes" id="notes" hidden></aside><nav class="nav" aria-label="Управление презентацией"><button id="prev">←</button><span id="counter"></span><button id="next">→</button><span>3 минуты</span><button id="speak">Текст выступления</button><button id="full">На весь экран</button></nav><script>const notes=' + json.dumps(NOTES,ensure_ascii=False) + ';' + js + '</script></body></html>'
    (OUT / "presentation.html").write_text(html)


def main():
    source_hash = hashlib.sha256(TEMPLATE.read_bytes()).hexdigest()
    presentation = Presentation(TEMPLATE)
    assert len(presentation.slides) == 7
    for number, replacements in TEXTS.items():
        slide = presentation.slides[number - 1]
        for shape in slide.shapes:
            if shape.shape_id in replacements:
                size = 20.5 if number in {2,3,5,6} and shape.shape_id in {5,7,9} else None
                if number == 3 and shape.shape_id == 3: size = 37
                if number == 7 and shape.shape_id in {6,8,10}: size = 20
                replace(shape, replacements[shape.shape_id], size)
                if number in {2,3,5,6} and shape.shape_id in {5,7,9}:
                    shape.height = Inches(1.05)
                if number == 7 and shape.shape_id in {8,10}:
                    for run in shape.text_frame.paragraphs[0].runs:
                        run.hyperlink.address = REPO + ("/blob/main/README.md" if shape.shape_id == 10 else "")
        slide.notes_slide.notes_text_frame.text = f"{NOTES[number-1][0]} секунд.\n\n" + NOTES[number-1][1]
    textbox(presentation.slides[1], "Учебные данные. Разметка ассистента; экспертное подтверждение ещё требуется.", 6.95)
    textbox(presentation.slides[2], "Судья проверяется отдельно. Полного покрытия 502 деморазборов судьёй пока нет.", 6.95)
    textbox(presentation.slides[4], "Настраивали инструкции, не веса модели. Малый тест, не точность на реальных звонках.", 6.95)
    demo = presentation.slides[3]
    placeholder = next(s for s in demo.shapes if s.shape_id == 3)
    demo.shapes._spTree.remove(placeholder._element)
    picture = demo.shapes.add_picture(str(OUT / "assets/presentation-dashboard.png"),
        Inches(.667), Inches(.75), Inches(12), Inches(5.45))
    picture.crop_left = picture.crop_right = 0
    picture.crop_top = .12
    # Screenshot is 1440 x 1800. Preserve its aspect ratio in the wide demo slot.
    visible_fraction = (5.45 / 12) * (1440 / 1800)
    picture.crop_bottom = 1 - .12 - visible_fraction
    picture.click_action.hyperlink.address = "http://127.0.0.1:8000/"
    textbox(demo, "Метрики → To improve / What is good → журнал с доказательствами", 6.5, size=19, color="FFFFFF")
    textbox(demo, "502 разбора; октябрь и ноябрь — искусственное распределение дат для демонстрации.", 7.02, size=12, color="D8E0D5")
    output = OUT / "presentation.pptx"
    presentation.save(output)
    assert hashlib.sha256(TEMPLATE.read_bytes()).hexdigest() == source_hash
    check = Presentation(output)
    assert len(check.slides) == 7
    assert not any("[" in shape.text for slide in check.slides for shape in slide.shapes if shape.has_text_frame)
    render_html(check)
    lines = ["# SkyNet Signal — 7 слайдов по шаблону, 3 минуты", "", "Заметки также встроены в PPTX. В HTML — кнопка «Текст выступления».", ""]
    for number, (seconds, text) in enumerate(NOTES, 1):
        lines += [f"## Слайд {number} · {seconds} секунд", "", text, ""]
    (OUT / "presentation-notes.md").write_text("\n".join(lines))
    assert sum(seconds for seconds, _ in NOTES) == 180
    print(json.dumps({"pptx": str(output), "slides": 7, "seconds": 180,
                      "speaker_words": sum(len(text.split()) for _,text in NOTES), "template_unchanged": True},ensure_ascii=False))


if __name__ == "__main__":
    main()
