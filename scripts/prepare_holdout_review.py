"""Export an unlabelled human review workbook and separate analyzer tasks."""
import argparse
import json
from pathlib import Path
import shutil

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from skynet_signal.agent_handoff import ATTRIBUTION, prepare
from skynet_signal.config import ROOT, Settings
from skynet_signal.contracts import CRITERIA, OUTCOMES, STATUSES, TONES, Conversation, digest
from skynet_signal.pipeline import Pipeline


GUIDE = [
    "Разметка человеком: сначала читайте разговор, затем правила и учебный тариф.",
    "Не смотрите ответы анализатора, judge, старые annotations и review.xlsx. ИИ не должен заполнять эту таблицу вместо человека.",
    "На листе «Разметка» заполните значение, ID реплик через запятую и краткое объяснение каждого решения.",
    "На разговор приходится 9 строк: исход, две тональности и шесть критериев.",
    "met — выполнено; not_met — нарушено; not_applicable — ситуации не было; insufficient_data — данных не хватает.",
    "Для met/not_met ссылки обязательны; для not_applicable можно оставить ссылки пустыми, но объясните неприменимость.",
    "application_agreed — согласие на заявку, а не продажа/оплата; declined — отказ; deferred — решение отложено; unknown — решение не видно.",
    "Тональность: positive / neutral / negative / unclear. Оценивайте клиента, не продавца.",
    "В начале — первая содержательная реакция клиента; в конце — до трёх последних реплик клиента, а не только последняя.",
    "Если сомневаетесь, запишите вопрос в колонке «Вопрос на согласование». Не выбирайте insufficient_data лишь из-за сложности правила.",
    "После проверки всех 9 строк укажите себя, дату с часовым поясом и «да» на листе «Готовность».",
    "Спорные случаи сначала обсудите со вторым человеком без просмотра ответов модели; незакрытые вопросы исключаются из окончательного эталона.",
    "Проверьте текст рекомендаций отдельно после фиксации этой разметки: здесь проверяются классификации и их обоснования, а не полный JSON анализа.",
    "Набор исторически лежал в репозитории открыто. Это кандидат в holdout, а не гарантированно секретный тест.",
    "После начала оценки правила не меняйте. Если исправляете их по этим случаям, используйте новый набор для следующей итоговой проверки.",
]


def make_workbook(path, conversations, rubric, offer):
    workbook = Workbook()
    guide = workbook.active
    guide.title = "Инструкция"
    guide.append(["Порядок ручной проверки"])
    for line in GUIDE:
        guide.append([line])
    turns = workbook.create_sheet("Разговоры")
    turns.append(["Разговор", "Реплика", "Роль", "Текст"])
    labels = workbook.create_sheet("Разметка")
    labels.append(["Разговор", "Поле", "Оценка человека", "ID реплик через запятую",
                   "Почему", "Вопрос на согласование"])
    ready = workbook.create_sheet("Готовность")
    ready.append(["Разговор", "Проверяющий", "Дата и время с часовым поясом", "Проверено: да/нет", "Комментарий"])
    validations = {}
    for name, values in [("criterion", STATUSES), ("outcome", OUTCOMES), ("tone", TONES)]:
        validation = DataValidation(type="list", formula1='"' + ','.join(values) + '"', allow_blank=True)
        validation.errorTitle, validation.error = "Недопустимая оценка", "Выберите значение из списка."
        validation.showErrorMessage, validation.errorStyle = True, "stop"
        labels.add_data_validation(validation)
        validations[name] = validation
    completion = DataValidation(type="list", formula1='"да,нет"', allow_blank=True)
    ready.add_data_validation(completion)
    for conversation in conversations:
        for turn in conversation.utterances:
            turns.append([conversation.conversation_id, turn.id,
                          {"customer": "Клиент", "seller": "Сотрудник", "system": "Система"}[turn.role], turn.text])
        fields = [("outcome", "outcome"), ("sentiment_start", "tone"), ("sentiment_end", "tone")]
        fields += [("criteria/" + criterion, "criterion") for criterion in CRITERIA]
        for field, kind in fields:
            labels.append([conversation.conversation_id, field, None, None, None, None])
            validations[kind].add(labels.cell(labels.max_row, 3))
        ready.append([conversation.conversation_id, None, None, None, None])
        completion.add(ready.cell(ready.max_row, 4))
    rules = workbook.create_sheet("Правила v2")
    rules.append(["Раздел", "Поле", "Правило"])
    for group, values in rubric.items():
        if group == "criteria":
            for criterion, details in values.items():
                for key, value in details.items():
                    rules.append([criterion, key, str(value)])
        elif isinstance(values, dict):
            for key, value in values.items():
                rules.append([group, key, str(value)])
        elif isinstance(values, list):
            for number, value in enumerate(values, 1):
                rules.append([group, str(number), str(value)])
        else:
            rules.append([group, "", str(values)])
    tariff = workbook.create_sheet("Учебный тариф")
    tariff.append(["Поле", "Значение"])
    for key, value in offer.items():
        tariff.append([key, str(value)])
    for sheet in workbook:
        sheet.freeze_panes = "C2" if sheet == labels else "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.fill = PatternFill("solid", fgColor="17365D")
            cell.font = Font(color="FFFFFF", bold=True)
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if isinstance(cell.value, str) and cell.value.startswith(("=", "+", "-", "@")):
                    cell.value = "'" + cell.value
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = 26
    guide.column_dimensions["A"].width = 115
    for row in range(2, guide.max_row + 1):
        guide.row_dimensions[row].height = 44
    turns.column_dimensions["D"].width = 105
    labels.column_dimensions["B"].width = 37
    for column in ["E", "F"]:
        labels.column_dimensions[column].width = 55
    rules.column_dimensions["C"].width = 110
    tariff.column_dimensions["B"].width = 85
    for sheet, height in [(turns, 64), (labels, 60), (ready, 42), (rules, 90), (tariff, 45)]:
        for row in range(2, sheet.max_row + 1):
            sheet.row_dimensions[row].height = height
    for sheet, first_col in [(labels, 3), (ready, 2)]:
        for row in sheet.iter_rows(min_row=2, min_col=first_col):
            for cell in row:
                cell.fill = PatternFill("solid", fgColor="FFF2CC")
    workbook.save(path)
    check = load_workbook(path)
    assert check["Разметка"].max_row == 1 + 9 * len(conversations)
    assert all(check["Разметка"].cell(row, 3).value is None
               for row in range(2, check["Разметка"].max_row + 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--human-folder", type=Path, required=True)
    parser.add_argument("--agent-folder", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, default=Path("runtime/holdout_v2"))
    args = parser.parse_args()
    for path in [args.human_folder, args.agent_folder, args.workspace]:
        if path.exists():
            raise ValueError("Existing review runs are never overwritten")
    original = Pipeline(Settings())
    before = original.store.counts()
    service = Pipeline(original.settings.model_copy(update={"execution_backend": "agent",
                       "database_path": args.workspace.resolve() / "holdout.sqlite3"}))
    from skynet_signal.agent_handoff import _check_destination
    human, agent = [_check_destination(path, service) for path in [args.human_folder, args.agent_folder]]
    if human.is_relative_to(agent) or agent.is_relative_to(human):
        raise ValueError("Human and agent folders must be separate")
    split = json.loads((ROOT / "data/evaluation/splits.json").read_text())
    ids = split["splits"]["holdout"]
    assert len(ids) == len(set(ids)) == 20
    assert not set(ids) & set(split["splits"]["development"] + split["splits"]["judge_calibration"])
    conversations = {}
    with (ROOT / "data/evaluation/conversations.jsonl").open() as source:
        for line in source:
            raw = json.loads(line)
            if raw["conversation_id"] in ids:
                conversations[raw["conversation_id"]] = Conversation.model_validate(raw)
    assert len(conversations) == 20
    human.mkdir(parents=True)
    offer = json.loads(service.settings.offer_path.read_text())
    make_workbook(human / "human_review.xlsx", [conversations[ident] for ident in ids], service.assets.rubric, offer)
    (human / "README.md").write_text("# Независимая ручная проверка\n\n" + "\n\n".join(GUIDE) + "\n")
    (human / "ATTRIBUTION.md").write_text(ATTRIBUTION + (ROOT / "data/evaluation/sources/LICENSE.talkmap-MIT.txt").read_text())
    service.store.initialize()
    frozen = args.workspace / "frozen_config"
    shutil.copytree(service.settings.artifacts_directory, frozen)
    shutil.copy2(service.settings.offer_path, args.workspace / "frozen_offer.json")
    tasks = [prepare(service, kind="analyze", source=ROOT / "data/evaluation/conversations.jsonl",
                     conversation_id=ident, destination=agent / ident) for ident in ids]
    manifest = {"phase": "candidate_holdout_pending_independent_human_review", "human_approved": False,
        "historically_public": True, "rubric_version": service.assets.rubric["version"],
        "assets_signature": service.assets.signature, "conversation_ids": ids,
        "source_hashes": {ident: conversations[ident].content_hash for ident in ids},
        "human_folder": str(human), "agent_folder": str(agent),
        "human_workbook_hash": digest((human / "human_review.xlsx").read_bytes().hex()),
        "database_path": str(service.store.path), "main_database_path": str(original.store.path), "tasks": tasks}
    (args.workspace / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    assert original.store.counts() == before
    assert service.store.counts()["conversations"] == 0
    print(json.dumps({"human_workbook": str(human / "human_review.xlsx"), "cases": len(ids),
        "blank_labels": len(ids) * 9, "agent_tasks": len(tasks), "agent_folder": str(agent),
        "main_database_unchanged": True, "model_executed": False}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
