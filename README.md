# SkyNet Signal

Анализ консультаций о подключении интернета: бизнес-метрики сотрудников,
индивидуальные To improve и What is good, журнал разговоров с доказательствами.

## Запуск среды

Python 3.12, FastAPI, SQLite, чистый внешний агент и дашборд с API.

```bash
make setup
make dev
```

Откройте http://127.0.0.1:8000/; API — http://127.0.0.1:8000/docs.
`make setup` создаёт `.env` и пустую базу, без импорта данных и запросов к модели.
Режим по умолчанию — `EXECUTION_BACKEND=agent`: ключи и запросы к API не нужны.
Локальные настройки находятся в `.env`, который исключён из Git.

Порядок передачи чистому агенту и импорта ответа:
[docs/agent-workflow.md](docs/agent-workflow.md). Действующая конфигурация —
[config/analysis_v2](config/analysis_v2/README.md).

Дашборд [dashboard/index.html](dashboard/index.html) работает через сервер и
показывает сохранённые результаты. Последний согласованный мок сохранён в
[dashboard/mock.html](dashboard/mock.html), доступен по `/mock`.

## Данные

[Демонстрационный набор](data/demo/README.md): 5 000 синтетических консультаций,
четыре сотрудника, два месяца. Входные диалоги и ожидаемые оценки разделены.

- [Октябрь](data/demo/2026-10/conversations.jsonl): 2 500 разговоров.
- [Ноябрь](data/demo/2026-11/conversations.jsonl): 2 500 разговоров.
- [Доменные справочники](data/knowledge_base/README.md).
- [Рубрика, few-shot и 60 кандидатов в golden set на проверку](data/evaluation/README.md).
- [Отдельный стенд настройки LLM-судьи v2](calibration/judge_v2/README.md).
- [Результаты двух прогонов судьи: 63 ответа и разбор расхождений](calibration/results/README.md).

Воспроизвести набор из корня репозитория:

```bash
python3 scripts/build_demo_dataset.py
```

## Документы

- Презентация на 3 минуты по шаблону SkyNet: [PPTX](docs/presentation.pptx) · [HTML](docs/presentation.html) · [PDF](docs/presentation.pdf).
- [Текст выступления с таймингом](docs/presentation-notes.md).
- [Описание идеи и MVP](docs/idea.md).
- [Исходная постановка задачи №6](docs/task.pdf).
- [Исследование конкурентов](docs/research/competitors.md).

```text
src/skynet_signal/      API, файловые задания агенту, judge, SQLite и оценка качества
config/analysis_v2/     Действующие инструкции, схема, рубрики и few-shot v2
dashboard/              Дашборд с API и сохранённый последний мок
data/demo/              Учебные диалоги и ожидаемая разметка
data/evaluation/        Рубрика, few-shot и кандидаты в golden set
data/knowledge_base/    Доменные справочники
data/raw/              Реквизиты исходного датасета; большой JSON исключён из Git
docs/                  Постановка, идея и исследование
scripts/               Генератор демонстрационного набора
tests/                 Офлайн-тесты; реальные запросы к моделям заблокированы
```
