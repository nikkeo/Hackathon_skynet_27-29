# Проверенные открытые датасеты (HuggingFace)

Проверено через HuggingFace Datasets Server API `2026-11-27`.

## Рекомендованные (открытые, скачиваются без платных лицензий)

| Датасет | Объём | Язык / формат | Роль в проекте |
|---|---|---|---|
| [`RAS1981/outreach-agent-sft-cleaned-v1`](https://huggingface.co/datasets/RAS1981/outreach-agent-sft-cleaned-v1) | **3 763** диалога (~725 КБ) | RU, текст (`messages`) | **Few-shot референс живых русских телефонных продаж** (перебивания, разговорная лексика, отработка возражений), чтобы синтетические диалоги не звучали как шаблонный ChatGPT |
| [`MTSAIR/mws-reson-asr-osd`](https://huggingface.co/datasets/MTSAIR/mws-reson-asr-osd) | **12 114** записей (4 сплита: quiet/noisy) | RU, WAV + транскрипт | **Опциональный ASR-демо-шаг**: реальный шумный телефонный звук колл-центров (вкл. кейсы провайдеров/роутеров), если решим показать ingestion с аудио |
| [`hivetrace/pii-bench`](https://huggingface.co/datasets/hivetrace/pii-bench) | 2 сплита (вкл. домен Telecom support) | RU, текст + разметка PII | Неформальный русский телеком-сленг + готовый бенчмарк для проверки маскировки персданных (ФИО, телефоны, адреса СНТ) |
| [`lab260/openstt_balalaika`](https://huggingface.co/datasets/lab260/openstt_balalaika) | **450 415** реплик (431 час, CC BY-NC 4.0) | RU, телефонная речь + пунктуация/диаризация | Резервный открытый корпус русской телефонной речи |
| [`talkmap/telecom-conversation-corpus`](https://huggingface.co/datasets/talkmap/telecom-conversation-corpus) | **3 726 699** реплик | EN, текст с `conversation_id`, `speaker`, `date_time` | Структурный референс телеком-переговоров (распределение длин, смена ролей, переспросы) |

## Исключённые (не тратить время)

* `nativemind/sales-support-108-perfect` — **брак**: в колонке `output` залиты сырые ошибки терминала `ollama pull`.
* `MaratDV/russian-call-center-speech-ru`, `AxonData/russian-speech-recognition-dataset`, `SpeechDataAI/russian-conversational-speech`, `InfoBayAI/Russian-Call-Center-Audio-Dataset-Single-Channel` — коммерческие витрины (бесплатно доступны только 2–3 демо-файла).
