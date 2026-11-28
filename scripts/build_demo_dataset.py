#!/usr/bin/env python3
"""Build reproducible, explicitly synthetic sales consultations from HF references.

No LLM is called. Expected annotations describe observable scripted events and
are kept separately from analyzer input. See data/demo/README.md.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import random
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261128
SOURCE_ID = "katarinaaaaa/evaluation-of-customer-service"
TZ = timezone(timedelta(hours=3))
EMPLOYEES = [
    {"id": "seller_01", "name": "Алексей Смирнов", "rates": [.28, .34], "weak": "price_transparency"},
    {"id": "seller_02", "name": "Мария Волкова", "rates": [.22, .29], "weak": "needs_discovery"},
    {"id": "seller_03", "name": "Даниил Орлов", "rates": [.35, .38], "weak": "next_step"},
    {"id": "seller_04", "name": "Ольга Белова", "rates": [.18, .25], "weak": "objection_handling"},
]
SCENARIOS = ["upfront", "season", "equipment", "deadline", "competitor", "lte", "speed", "reliability", "cameras", "budget"]
PERSONAS = [
    ("Работаем из дома вдвоём, часто два видеозвонка одновременно.", "удалённая работа"),
    ("Живём постоянно, вечером дети смотрят видео, а я работаю.", "семейное использование"),
    ("Я один живу, нужны фильмы, звонки и обычные сайты.", "один пользователь"),
    ("Дом большой, интернет нужен в кабинете и на втором этаже.", "покрытие Wi-Fi в доме"),
    ("Нужны камеры и возможность проверить дом, когда уезжаем.", "видеонаблюдение"),
    ("Приезжаем на выходные, иногда остаёмся работать на неделю.", "редкое использование"),
    ("Летом живём здесь, зимой почти не бываем.", "сезонное проживание"),
    ("У нас приставка, телевизор и два ноутбука, вечером всё одновременно.", "несколько устройств"),
]
QUESTIONS = {
    "upfront": ["В месяц нормально, а большую сумму сразу не потяну. Можно сначала меньше?", "Почему первый платёж заметно больше цены месяца?", "А без предоплаты за несколько месяцев есть вариант?"],
    "season": ["Когда уедем зимой, можно будет остановить оплату?", "Не хочу оплачивать пустой дом. Как у вас с сезонным использованием?", "А срок оплаченного периода продлится, если поставить услугу на паузу?"],
    "equipment": ["У меня свой роутер. Терминал — это ещё одно устройство?", "Зачем мне покупать ваш роутер, если мой работает?", "Что обязательно из оборудования, а что можно оставить своё?"],
    "deadline": ["Интернет нужен к понедельнику. Когда точно приедет мастер?", "Сколько ждать подключения? В следующую пятницу уже работаю отсюда.", "Вы дату монтажа сейчас подтверждаете или только принимаете запрос?"],
    "competitor": ["У Учебного провайдера Альфа, говорят, первый платёж меньше. Почему мне выбрать вас?", "Учебный провайдер Бета обещает скидку. Как сравнить предложения целиком?", "Мне сосед другого провайдера советует. У вас в чём преимущество для моих задач?"],
    "lte": ["У меня уже модем с симкой. Зачем ещё тратиться на провод?", "Пока раздаю с телефона, кино работает. Что поменяется после подключения?", "Летом мобильный интернет тормозит. Оптика решит именно эту проблему?"],
    "speed": ["Что мне дадут эти 250 мегабит в обычной жизни?", "Для двух звонков скорость важнее или стабильность?", "Будет ли одинаковая скорость на кабеле и через Wi-Fi?"],
    "reliability": ["Если линия оборвётся, кто поможет и сколько ждать?", "Мне важно, чтобы поддержка отвечала. Какие сроки ремонта подтверждены?", "Раньше обещали стабильность, а потом неделю чинили. Как вы работаете при аварии?"],
    "cameras": ["Камеры из города смотреть получится? Внешний IP нужен?", "Мой роутер и камеры с вашим подключением совместимы?", "Мне нужен удалённый доступ к дому, а не просто видео на телефоне. Что проверить?"],
    "budget": ["Дорого выходит. Есть что-то под мой бюджет?", "Я рассчитывал на меньшие расходы. Можно без лишних услуг?", "Не уверен, что хочу столько платить. Что входит в эту сумму?"],
}
CRITERIA = {
    "needs_discovery": "Выявление задач клиента",
    "price_transparency": "Объяснение полного первого платежа",
    "equipment_explanation": "Объяснение оборудования",
    "objection_handling": "Уточнение и содержательный ответ на возражение",
    "next_step": "Согласование следующего шага",
    "accurate_promises": "Отсутствие неподтверждённых обещаний",
}
BAD_NAMES = {
    "needs_discovery": "Уточнять задачи до подбора",
    "price_transparency": "Объяснять первый платёж полностью",
    "equipment_explanation": "Разделять роутер и терминал",
    "objection_handling": "Выяснять смысл возражения",
    "next_step": "Согласовывать следующий шаг",
    "accurate_promises": "Не гарантировать непроверенные условия",
}
GOOD_NAMES = {
    "needs_discovery": "Выясняет задачи до предложения",
    "price_transparency": "Прозрачно объясняет расходы",
    "equipment_explanation": "Понятно объясняет оборудование",
    "objection_handling": "Содержательно разбирает возражение",
    "next_step": "Фиксирует следующий шаг",
    "accurate_promises": "Честно обозначает границы известного",
}
ACTIONS = {
    "needs_discovery": "Уточнить сценарий, одновременное использование и важные устройства до подбора.",
    "price_transparency": "Назвать состав и общую сумму первого платежа до согласия клиента.",
    "equipment_explanation": "Разделить назначение терминала и роутера; проверить своё устройство клиента.",
    "objection_handling": "Уточнить конкретный предмет возражения и ответить именно на него.",
    "next_step": "Согласовать заявку или удобное время повторного контакта без давления.",
    "accurate_promises": "Отправить неизвестные условия на проверку и не выдавать их за гарантию.",
}


def dump_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def extract_sources(raw):
    """Last standalone 'Диалог:' avoids embedded evaluation instructions."""
    unique = {}
    no_dialogue = 0
    for index, row in enumerate(raw):
        parts = re.split(r"(?:^|\n)\s*Диалог\s*:\s*(?:\n|$)", row["input"], flags=re.I)
        if len(parts) < 2:
            no_dialogue += 1
            continue
        text = parts[-1].strip()
        turns = []
        for match in re.finditer(r"(?:^|\n)\s*(Клиент|Оператор|Менеджер|Сотрудник)\s*:\s*(.*?)(?=\n\s*(?:Клиент|Оператор|Менеджер|Сотрудник)\s*:|\Z)", text, re.S):
            turns.append({"role": "customer" if match[1] == "Клиент" else "seller", "text": re.sub(r"\s+", " ", match[2]).strip()})
        if len(turns) < 4:
            no_dialogue += 1
            continue
        norm = re.sub(r"\s+", " ", text).strip()
        digest = hashlib.sha256(norm.encode()).hexdigest()
        if digest in unique:
            unique[digest]["source_row_ids"].append(index)
        else:
            unique[digest] = {"source_dialogue_id": digest[:16], "source_row_ids": [index], "turns": turns, "text": text}
    telecom = []
    for item in unique.values():
        if not re.search(r"роутер|провайдер|мбит|оптоволок|домашн.{0,15}интернет|интернет.{0,15}пропал|скорост.{0,20}интернет|интернет.{0,20}скорост", item["text"], re.I):
            continue
        candidates = []
        for turn in item["turns"]:
            if turn["role"] != "customer":
                continue
            for sentence in re.split(r"(?<=[.!?])\s+", turn["text"]):
                if 25 <= len(sentence) <= 180 and re.search(r"интернет|роутер|скорост|подключ|связь|плат|мастер|поддерж|срок", sentence, re.I):
                    if re.search(r"стулья|кондиционер|ресторан|кафе|коворкинг|официант|гостиниц", sentence, re.I):
                        continue
                    if re.search(r"@|https?://|\d{5,}|паспорт|cvv|снилс|номер договора|\bMAC\b|(?:ул\.|улица|проспект)", sentence, re.I):
                        continue
                    candidates.append(sentence)
        if candidates:
            telecom.append({**item, "client_fragments": list(dict.fromkeys(candidates))})
    return list(unique.values()), telecom, no_dialogue


def build_case(employee, month_index, ordinal, outcome, rng, sources):
    month = 10 + month_index
    case_id = f"SKY-DEMO-{month:02d}-{employee['id'][-2:]}-{ordinal:04d}"
    scenario = SCENARIOS[(ordinal + int(employee["id"][-2:]) * 3 + month_index * 7) % len(SCENARIOS)]
    persona, segment = rng.choice(PERSONAS)
    if scenario == "season":
        persona, segment = "Живём здесь с весны до осени, зимой дом закрываем.", "сезонное проживание"
    if scenario == "cameras":
        persona, segment = "Нужно смотреть камеры и проверять дом из города.", "видеонаблюдение"
    source = sources[(ordinal * 17 + month_index * 31 + int(employee["id"][-2:])) % len(sources)]
    source_fragment = rng.choice(source["client_fragments"])
    stressed = rng.random() < .22
    initial_tone = "negative" if stressed else ("positive" if rng.random() < .18 else "neutral")
    short_unknown = outcome == "unknown" and ordinal % 3 == 0
    has_equipment_question = scenario in {"equipment", "cameras", "lte"} or rng.random() < .4
    applicable = {k: True for k in CRITERIA}
    applicable["equipment_explanation"] = has_equipment_question
    applicable["accurate_promises"] = scenario in {"season", "deadline", "speed", "cameras", "reliability"}
    applicable["next_step"] = outcome in {"application_agreed", "deferred"}
    fail = {}
    for key in CRITERIA:
        base = .16 + (.19 if key == employee["weak"] else 0)
        base -= .08 * month_index
        fail[key] = applicable[key] and rng.random() < base
    # Outcome is independent of skill flags: a sale is possible despite an error.
    turns, criteria = [], {}

    def say(role, text, origin="generated"):
        ident = f"u{len(turns)+1:02d}"
        turns.append({"id": ident, "role": role, "text": text, "origin": origin})
        return ident

    def mark(key, status, ids, note):
        criteria[key] = {"status": status, "evidence_turn_ids": ids, "reason": note}

    greeting = rng.choice(["Здравствуйте! SkyNet, меня зовут {name}. Чем могу помочь?", "Добрый день, SkyNet. Я {name}, расскажите, что хотите подключить.", "Здравствуйте, я {name}, консультант SkyNet. Подбираете интернет для дома?"])
    say("seller", greeting.format(name=employee["name"].split()[0]))
    say("customer", rng.choice(["Хочу узнать про подключение интернета в частный дом.", "Сравниваю варианты интернета для дома, пока без заявки.", "Можно уточнить условия подключения? Я пока выбираю провайдера."]))
    if short_unknown:
        say("customer", "Секунду, мне ещё нужно уточнить кое-что…")
        say("system", "Учебная запись обрывается до выяснения потребностей и условий.")
        for key in CRITERIA:
            mark(key, "insufficient_data", [turns[-1]["id"]], "Запись оборвалась до соответствующего этапа.")
        final_tone = "unclear"
    else:
        if fail["needs_discovery"]:
            a = say("seller", rng.choice(["Берите самый быстрый вариант, точно не ошибётесь.", "У нас всем этот тариф подходит, можно сразу оформлять.", "Давайте не будем долго выбирать, самый быстрый обычно берут."]))
            b = say("customer", rng.choice(["Вы ещё не спросили, для чего мне связь и сколько нас будет.", "Подождите, мои задачи сначала уточните, пожалуйста.", "А откуда понятно, что мне нужен именно этот вариант?"]))
            mark("needs_discovery", "not_met", [a, b], "Предложение сделано до выяснения задач; клиент прямо указал на пропуск.")
        else:
            a = say("seller", rng.choice(["Кто и для каких задач будет пользоваться? Бывают одновременные видеозвонки?", "Как живёте в доме и что важнее: работа, видео, камеры? Сколько пользователей одновременно?", "Расскажите про задачи и устройства: что должно работать одновременно?"]))
            b = say("customer", persona)
            say("seller", "Понял. Будем сравнивать варианты с учётом этих задач, а не только цифры скорости.")
            mark("needs_discovery", "met", [a, b], "Сотрудник спросил о задачах и получил содержательный ответ.")
        # A real source phrase is quoted as history, not relabeled as today's sale.
        say("customer", "С прошлым подключением была такая история: «" + source_fragment.strip('«»') + "» Не хочу повторения при выборе нового провайдера.", "adapted_source_client_fragment")
        if fail["price_transparency"]:
            a = say("seller", "Цена месяца 1600 рублей. Давайте оформим, остальные суммы потом уточним.")
            b = say("customer", "Вы назвали только месяц. Полную сумму на старте так и не объяснили.")
            mark("price_transparency", "not_met", [a, b], "После вопроса клиента общий первый платёж и его состав остались нераскрытыми.")
        else:
            a = say("seller", "Пакет до 250 Мбит/с: 1600 рублей за месяц при оплате 90 дней — 4800 рублей. Подключение 1000, аренда оптического терминала 100 рублей в месяц, за этот период ещё 300. Итого первый платёж 6100 рублей. Свой роутер сначала проверим. Если он несовместим, стоимость замены обсудим отдельно до вашего согласия, автоматически ничего не добавляем.")
            b = say("customer", rng.choice(["Понял: не 1600 сразу, а 6100 с подключением и арендой терминала; мой роутер ещё проверяем.", "Спасибо, теперь понимаю разницу между ценой месяца и суммой на старте.", "Хорошо, отдельно смотрим старт, предоплату и оборудование."]))
            mark("price_transparency", "met", [a, b], "Разделены подключение, оплаченный период и дополнительные устройства.")
        if has_equipment_question:
            q = say("customer", rng.choice(QUESTIONS["equipment"]))
            if fail["equipment_explanation"]:
                a = say("seller", "Это просто наш комплект. Стоимость есть в описании, давайте к заявке.")
                b = say("customer", "Но я так и не понял, зачем два устройства и можно ли оставить моё.")
                mark("equipment_explanation", "not_met", [q, a, b], "Различие устройств и проверка своего роутера не объяснены.")
            else:
                a = say("seller", "Терминал принимает оптическую линию, роутер раздаёт Wi-Fi. Это разные функции. Свой роутер сначала проверим по модели и совместимости, покупать новый заранее не просим.")
                b = say("customer", "Теперь понятно, сначала проверяем мой роутер.")
                mark("equipment_explanation", "met", [q, a, b], "Объяснены функции устройств и проверка оборудования клиента.")
        else:
            mark("equipment_explanation", "not_applicable", [], "Отдельный вопрос об оборудовании в этом сценарии не возникал.")
        q = say("customer", rng.choice(QUESTIONS[scenario]))
        if fail["objection_handling"]:
            a = say("seller", rng.choice(["Зато у нас качество, все довольны. Давайте оформлять.", "У всех такие условия, нет смысла сравнивать.", "Это обычный тариф, потом разберётесь, ничего сложного."]))
            b = say("customer", "Вы ответили в целом, а мой конкретный вопрос остался.")
            mark("objection_handling", "not_met", [q, a, b], "Сотрудник не уточнил и не разобрал конкретное возражение.")
        else:
            responses = {
                "upfront": "Верно понимаю: месяц подходит, мешает сумма сразу? Сравним допустимые периоды оплаты. Оплату частями без проверки обещать не буду.",
                "season": "Важна стоимость именно за месяцы проживания? Проверим правила приостановки и срок оплаченного периода: пауза не всегда продлевает абонемент.",
                "equipment": "Вопрос в лишней покупке или совместимости? Давайте запишем модель вашего роутера и отдельно проверим терминал.",
                "deadline": "Главное — успеть к вашей дате? Сначала проверим адрес и свободные слоты. До проверки точный день не подтверждаю.",
                "competitor": "Какие условия важнее: сумма сразу, месяц или услуги? Сравним одинаковый период и оборудование, а условия другого провайдера пока запишем с ваших слов.",
                "lte": "Какие задачи модем сейчас не закрывает? Если всё устраивает, переход может быть не нужен. Если обрываются созвоны, отдельно проверим доступность и условия проводной связи.",
                "speed": "Для вас важнее одновременные задачи или стабильность? Скорость тарифа и Wi-Fi не одно и то же: оборудование и условия дома тоже влияют.",
                "reliability": "Больше беспокоит скорость реакции или время ремонта? Зафиксируем вопрос и проверим подтверждённый порядок. Универсальный срок без данных обещать нельзя.",
                "cameras": "Нужен именно доступ извне? Уточним модели и способ подключения камер. Не всем нужен статический IP, совместимость нужно проверить.",
                "budget": "Что именно кажется высоким: первый платёж, месяц или ненужные услуги? Сравним варианты под этот конкретный бюджет.",
            }
            a = say("seller", responses[scenario])
            b = say("customer", rng.choice(["Да, именно это хотел уточнить. Такой порядок обсуждения подходит.", "Спасибо, теперь понятно, что сравнивать и что ещё проверить.", "Вот, это как раз мой вопрос. Хорошо, посмотрим конкретные условия."]))
            mark("objection_handling", "met", [q, a, b], "Уточнён предмет возражения и дан содержательный ответ без выдуманных условий.")
        if applicable["accurate_promises"]:
            if fail["accurate_promises"]:
                unsafe = {"season": "Обещаю: любой оплаченный абонемент можно бесплатно заморозить и продлить на всю зиму, проверять ничего не надо.", "deadline": "Подключим точно завтра, адрес можно не проверять.", "speed": "На любом вашем роутере по Wi-Fi будет ровно вся скорость тарифа, без проверки.", "cameras": "Любые камеры заработают из любой сети без проверки моделей и настроек.", "reliability": "Любую аварию гарантированно устраним за час, это без исключений."}
                a = say("seller", unsafe[scenario])
                b = say("customer", "Вы это уже проверили и подтверждаете для моего случая?")
                c = say("seller", "Не проверял, но всё равно гарантирую.")
                mark("accurate_promises", "not_met", [a, b, c], "Сам сотрудник подтвердил, что гарантия дана без проверки.")
            else:
                a = say("seller", "Неизвестные условия отдельно проверим. Называть их гарантированными до подтверждения не буду.")
                mark("accurate_promises", "met", [a], "Сотрудник явно отделяет проверенные сведения от неизвестных.")
        else:
            mark("accurate_promises", "not_applicable", [], "В сценарии не требовалась отдельная техническая или сезонная гарантия.")
        if applicable["next_step"]:
            if fail["next_step"]:
                q = say("customer", "Если ещё не решу сегодня, можете связаться со мной завтра вечером?")
                a = say("seller", "Ну, если что, обращайтесь сами, конкретное время я пока не зафиксировал.")
                mark("next_step", "not_met", [q, a], "Клиент предложил продолжение, но время и способ контакта не согласованы.")
            else:
                if outcome == "application_agreed":
                    a = say("seller", "Согласуем следующий шаг: заявку на проверку адреса и условий, без обещания уже выполненного подключения. Передаём?")
                    b = say("customer", "Да, передавайте заявку на проверку. Связаться удобно завтра после 18:00.")
                else:
                    a = say("seller", "Когда и как удобно вернуться к вопросу, пока решение отложено?")
                    b = say("customer", "Завтра после 18:00 по телефону. О подключении пока не договорились.")
                mark("next_step", "met", [a, b], "Есть явное согласование заявки или времени повторного контакта.")
        else:
            mark("next_step", "not_applicable", [], "При явном отказе не требуем навязывать повторный контакт; при обрыве решение неизвестно.")
        failures = sum(c["status"] == "not_met" for c in criteria.values())
        final_tone = rng.choices(["positive", "neutral", "negative", "unclear"], [22, 48, 25 if failures else 8, 5])[0]
        refusal_reasons = {
            "upfront": "не готов вносить такую предоплату",
            "season": "без подтверждённой паузы зимой мне не подходит",
            "equipment": "не хочу дополнительных расходов на устройства",
            "deadline": "не могу ждать без подтверждённой даты монтажа",
            "competitor": "сначала выберу предложение другого провайдера",
            "lte": "пока остаюсь на мобильном интернете",
            "speed": "не вижу необходимости менять нынешнее подключение",
            "reliability": "сроки восстановления связи пока не убедили",
            "cameras": "без проверки камер не готов менять подключение",
            "budget": "эта сумма для меня выше бюджета",
        }
        refusal = refusal_reasons[scenario]
        endings = {
            "application_agreed": {"positive": "Спасибо, условия понятны. Согласен оформить заявку.", "neutral": "Хорошо, согласен на заявку.", "negative": "Обсуждение вышло неприятным, но заявку оформляйте, согласен.", "unclear": "Ладно, заявку оформляйте, а остальное ещё уточним."},
            "declined": {"positive": f"Спасибо за время. Всё же отказываюсь: {refusal}.", "neutral": f"Нет, заявку не оформляйте, отказываюсь: {refusal}.", "negative": f"Разговор раздражает, отказываюсь: {refusal}. Не оформляйте.", "unclear": f"Нет, этот вариант не беру: {refusal}."},
            "deferred": {"positive": "Спасибо, пока обсужу с семьёй и вернусь с решением.", "neutral": "Пока не решаю, сначала обсудим дома.", "negative": "После такого разговора сейчас решать не буду, мне нужно подумать.", "unclear": "Может, позже вернёмся. Сейчас не знаю."},
            "unknown": {"positive": "Спасибо, по этой части понятно. Ещё хотел спросить…", "neutral": "Подождите, у меня ещё вопрос…", "negative": "Это меня раздражает, я ещё не закончил…", "unclear": "Так, секунду, я ещё…"},
        }
        say("customer", endings[outcome][final_tone])
        if outcome == "unknown":
            say("system", "Учебная запись обрывается до явного решения.")
    # Last customer utterance is the observed outcome; system only marks a cutoff.
    customer_turns = [t for t in turns if t["role"] == "customer"]
    outcome_basis = [customer_turns[-1]["id"]]
    failure_notes, good_notes = [], []
    for key, criterion in criteria.items():
        item = {"code": key, "title": BAD_NAMES[key] if criterion["status"] == "not_met" else GOOD_NAMES[key], "evidence_turn_ids": criterion["evidence_turn_ids"], "action": ACTIONS[key]}
        if criterion["status"] == "not_met":
            failure_notes.append(item)
        elif criterion["status"] == "met":
            good_notes.append(item)
    day_limit = 31 if month == 10 else 28
    stamp = datetime(2026, month, 1 + ((ordinal * 11 + int(employee["id"][-2:])) % day_limit), 9 + ordinal % 10, ordinal * 11 % 60, tzinfo=TZ)
    words = sum(len(t["text"].split()) for t in turns)
    duration = round(words / rng.uniform(1.7, 2.3) + len(turns) * rng.uniform(.7, 1.8))
    record = {
        "conversation_id": case_id, "employee_id": employee["id"], "employee_name": employee["name"],
        "started_at": stamp.isoformat(), "duration_seconds": duration, "duration_is_simulated": True,
        "channel": "mobile_office", "is_synthetic": True, "dataset_split": "demo",
        "offer_id": "DEMO-HOME-250-v1", "utterances": turns,
        "provenance": {"source_dataset": SOURCE_ID, "source_dialogue_id": source["source_dialogue_id"], "source_row_ids": source["source_row_ids"], "source_use": "reference_only_no_fragment" if short_unknown else "client_fragment_as_reported_history; generated_sales_dialogue", "generation_method": "seeded_scenario_templates_v1", "metadata_is_synthetic": True},
    }
    expected = {
        "conversation_id": case_id, "annotation_origin": "generator_expected_not_human_gold", "scenario": scenario,
        "customer_segment": segment if not short_unknown and not fail["needs_discovery"] else "unknown", "outcome": {"value": outcome, "evidence_turn_ids": outcome_basis},
        "sentiment_start": {"value": initial_tone, "note": "Scenario assumption; not a human annotation."},
        "sentiment_end": {"value": final_tone, "evidence_turn_ids": [customer_turns[-1]["id"]], "note": "Text-template label, not CSAT."},
        "criteria": criteria, "to_improve": failure_notes, "what_is_good": good_notes,
        "real_connection_status": "unknown", "revenue_rub": None,
    }
    # Make initial sentiment visible; it is not inferred from the intended outcome.
    initial = next(t for t in turns if t["role"] == "customer")
    if initial_tone == "negative":
        initial["text"] = "После прошлого провайдера я уже раздражён. " + initial["text"]
    elif initial_tone == "positive":
        initial["text"] = "Рад, что можно спокойно всё обсудить, спасибо. " + initial["text"]
    expected["sentiment_start"]["evidence_turn_ids"] = [initial["id"]]
    if short_unknown:
        expected["outcome"]["evidence_turn_ids"].append(turns[-1]["id"])
    return record, expected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "data/demo")
    args = parser.parse_args()
    raw_path = ROOT / "data/raw/evaluation-of-customer-service/dataset.json"
    source_meta = json.loads(raw_path.with_name("source.json").read_text())
    if not raw_path.exists():
        url = f"https://huggingface.co/datasets/{SOURCE_ID}/resolve/{source_meta['revision']}/dataset.json"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=90) as response:
            downloaded = response.read()
        if hashlib.sha256(downloaded).hexdigest() != source_meta["sha256"]:
            raise ValueError("Downloaded source checksum mismatch")
        raw_path.write_bytes(downloaded)
    raw_bytes = raw_path.read_bytes()
    if hashlib.sha256(raw_bytes).hexdigest() != source_meta["sha256"]:
        raise ValueError("Source file changed; check source.json before regenerating")
    raw = json.loads(raw_bytes)
    unique, sources, unparsed = extract_sources(raw)
    if not sources:
        raise ValueError("No usable telecom dialogue references")
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    refs = out / "source_references.jsonl"
    with refs.open("w") as f:
        for item in sources:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    records, annotations = [], []
    for month_index in range(2):
        for emp_index, employee in enumerate(EMPLOYEES):
            rng = random.Random(SEED + month_index * 1000 + emp_index * 100)
            count = 625
            agreed = round(count * employee["rates"][month_index])
            refused = round(count * (.35 - month_index * .04 + emp_index * .015))
            unknown = 40 if month_index == 0 else 30
            outcomes = ["application_agreed"] * agreed + ["declined"] * refused + ["unknown"] * unknown
            outcomes += ["deferred"] * (count - len(outcomes))
            rng.shuffle(outcomes)
            for index, outcome in enumerate(outcomes, 1):
                record, annotation = build_case(employee, month_index, index, outcome, rng, sources)
                records.append(record)
                annotations.append(annotation)
    # Shuffle order to prevent employee/month blocks becoming hidden labels.
    pairs = list(zip(records, annotations))
    random.Random(SEED + 99).shuffle(pairs)
    records, annotations = map(list, zip(*pairs))
    seen, text_seen = set(), set()
    for record, annotation in zip(records, annotations):
        ident = record["conversation_id"]
        assert ident not in seen
        seen.add(ident)
        ids = {t["id"] for t in record["utterances"]}
        assert len(ids) == len(record["utterances"])
        assert not {"outcome", "criteria", "to_improve", "what_is_good", "scenario"}.intersection(record)
        for criterion in annotation["criteria"].values():
            assert set(criterion["evidence_turn_ids"]) <= ids
        for key in ["outcome", "sentiment_start", "sentiment_end"]:
            assert set(annotation[key]["evidence_turn_ids"]) <= ids
        text_key = "\n".join(t["text"] for t in record["utterances"])
        variation = 0
        original_first_customer = next(t for t in record["utterances"] if t["role"] == "customer")["text"]
        while text_key in text_seen:
            # Requested windows diversify otherwise identical short cutoffs.
            slot = len(seen) + variation
            for turn in record["utterances"]:
                if turn["role"] == "customer":
                    turn["text"] = original_first_customer + f" Если связь прервётся, мне удобно продолжить {1 + slot % 28}-го числа после {17 + (slot // 28) % 4}:{(slot // 112) % 60:02d}."
                    break
            text_key = "\n".join(t["text"] for t in record["utterances"])
            variation += 1
            if variation > 7000:
                raise ValueError("Could not produce a distinct transcript")
        text_seen.add(text_key)
    monthly_files = []
    for month in ["2026-10", "2026-11"]:
        month_dir = out / month
        month_dir.mkdir(exist_ok=True)
        subset = [(r, a) for r, a in zip(records, annotations) if r["started_at"].startswith(month)]
        for filename, objects in [
            ("conversations.jsonl", [r for r, _ in subset]),
            ("expected_annotations.jsonl", [a for _, a in subset]),
        ]:
            path = month_dir / filename
            with path.open("w", encoding="utf-8") as f:
                for obj in objects:
                    f.write(json.dumps(obj, ensure_ascii=False) + "\n")
            monthly_files.append({"path": str(path.relative_to(out)), "rows": len(objects), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    with (out / "conversation_index.csv").open("w", newline="") as f:
        columns = ["conversation_id", "employee_id", "employee_name", "started_at", "duration_seconds", "is_synthetic"]
        writer = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows({key: record[key] for key in columns} for record in records)
    holdout = []
    for month in ["2026-10", "2026-11"]:
        available = [r["conversation_id"] for r in records if r["started_at"].startswith(month)]
        holdout.extend(random.Random(SEED + int(month[-2:])).sample(available, 25))
    dump_json(out / "review_sample_ids.json", {"note": "50 cases reserved for manual review; not a human-labelled gold set yet.", "conversation_ids": holdout})
    summaries = []
    for month in ["2026-10", "2026-11"]:
        for employee in EMPLOYEES:
            subset = [(r, a) for r, a in zip(records, annotations) if r["employee_id"] == employee["id"] and r["started_at"].startswith(month)]
            summaries.append({"month": month, "employee_id": employee["id"], "employee_name": employee["name"], "conversations": len(subset), "outcomes": dict(collections.Counter(a["outcome"]["value"] for _, a in subset)), "sentiment_start": dict(collections.Counter(a["sentiment_start"]["value"] for _, a in subset)), "sentiment_end": dict(collections.Counter(a["sentiment_end"]["value"] for _, a in subset)), "criteria_status_counts": {key: dict(collections.Counter(a["criteria"][key]["status"] for _, a in subset)) for key in CRITERIA}, "to_improve": dict(collections.Counter(item["code"] for _, a in subset for item in a["to_improve"])), "what_is_good": dict(collections.Counter(item["code"] for _, a in subset for item in a["what_is_good"]))})
    dump_json(out / "expected_summary.json", {"origin": "generator_expected_not_real_model_output", "notice": "For validation and demonstration planning only. Never substitute for actual analyzer results.", "employees_months": summaries})
    dump_json(out / "employees.json", [{"employee_id": e["id"], "name": e["name"], "is_synthetic": True} for e in EMPLOYEES])
    dump_json(out / "demo_offer.json", {"id": "DEMO-HOME-250-v1", "is_synthetic": True, "notice": "Учебное предложение, не подтверждение действующих условий SkyNet.", "speed_up_to_mbps": 250, "monthly_equivalent_rub": 1600, "prepaid_days": 90, "prepaid_total_rub": 4800, "connection_rub": 1000, "first_payment_before_equipment_rub": 5800, "ont_rent_rub_per_month": 100, "ont_rent_prepaid_total_rub": 300, "first_payment_with_ont_rub": 6100, "own_router": "compatibility_requires_check", "replacement_router": "requires_separate_quote_and_consent", "seasonal_pause": "requires_check", "installation_date": "requires_address_and_slot_check"})
    dump_json(out / "manifest.json", {"schema_version": "1.0", "seed": SEED, "is_synthetic": True, "generation_method": "seeded scenario templates, no LLM", "source_dataset": SOURCE_ID, "source_url": "https://huggingface.co/datasets/" + SOURCE_ID, "source_file_sha256": hashlib.sha256(raw_bytes).hexdigest(), "source_declared_license": "Apache-2.0", "source_rows": len(raw), "unique_parsed_source_dialogues": len(unique), "unparsed_source_rows": unparsed, "telecom_reference_dialogues": len(sources), "conversations": len(records), "months": dict(collections.Counter(r["started_at"][:7] for r in records)), "employees": len(EMPLOYEES), "distinct_transcripts": len(text_seen), "annotation_status": "generator expected labels; independent human review pending", "all_metadata_simulated": True})
    manifest = json.loads((out / "manifest.json").read_text())
    manifest.update({"source_revision": source_meta["revision"], "monthly_files": monthly_files})
    dump_json(out / "manifest.json", manifest)
    print(json.dumps({"conversations": len(records), "months": dict(collections.Counter(r["started_at"][:7] for r in records)), "source_references": len(sources), "distinct_transcripts": len(text_seen)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
