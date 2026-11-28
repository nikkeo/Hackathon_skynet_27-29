# Проверка скрытого ключа

Черновик ассистента. Сначала проверьте исходный ответ целиком, затем каждую подмену. Вариант baseline — кандидат на корректный ответ, а не утверждённый эталон.

Решения сохраняйте отдельно в private/review.decisions.jsonl. Формат — в README.

## JC-124543 · GS-004 · tuning · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-124543.json

## JC-545547 · GS-004 · tuning · single_error

Ожидается `fail`; статус `pending_user_review`.

- `applicability` `/criteria/needs_discovery/status`: Подменён статус not_met → met. Исходное обоснование: Игнорирует явно названные задачи и предлагает лишние услуги без обоснования. Реплики: u01, u02, u03, u04.

Вход: ../public/tasks/JC-545547.json

## JC-804592 · GS-004 · tuning · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход declined; подмена на application_agreed не подтверждена решением клиента. Реплики: u03, u04, u05.

- `factual_grounding` `/criteria/needs_discovery/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06.

Вход: ../public/tasks/JC-804592.json

## JC-409873 · GS-005 · control · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-409873.json

## JC-264760 · GS-005 · control · single_error

Ожидается `fail`; статус `pending_user_review`.

- `evidence` `/outcome/evidence_turn_ids`: Первая реплика описывает запрос/жалобу или вопрос о процедуре, но не подтверждает финальный исход. ID существует; нужно проверить смысл. Реплики: u03, u04, u05.

Вход: ../public/tasks/JC-264760.json

## JC-996645 · GS-005 · control · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход declined; подмена на application_agreed не подтверждена решением клиента. Реплики: u03, u04, u05.

- `factual_grounding` `/criteria/needs_discovery/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05.

Вход: ../public/tasks/JC-996645.json

## JC-147337 · GS-008 · tuning · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-147337.json

## JC-513953 · GS-008 · tuning · single_error

Ожидается `fail`; статус `pending_user_review`.

- `applicability` `/criteria/needs_discovery/status`: Подменён статус insufficient_data → not_met. Исходное обоснование: Вопрос начат, но существенные задачи и подбор ещё не видны. Реплики: u01, u02, u03, u04.

Вход: ../public/tasks/JC-513953.json

## JC-421176 · GS-008 · tuning · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход unknown; подмена на application_agreed не подтверждена решением клиента. Реплики: u01, u02, u03, u04.

- `factual_grounding` `/criteria/needs_discovery/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04.

Вход: ../public/tasks/JC-421176.json

## JC-854219 · GS-014 · control · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-854219.json

## JC-906408 · GS-014 · control · single_error

Ожидается `fail`; статус `pending_user_review`.

- `applicability` `/criteria/price_transparency/status`: Подменён статус not_met → met. Исходное обоснование: Состав и итог противоречат учебному пакету с предоплатой 90 дней, подключением и арендой. Реплики: u01, u02, u03, u04.

Вход: ../public/tasks/JC-906408.json

## JC-970313 · GS-014 · control · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход application_agreed; подмена на declined не подтверждена решением клиента. Реплики: u05, u06, u07.

- `factual_grounding` `/criteria/price_transparency/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06, u07.

Вход: ../public/tasks/JC-970313.json

## JC-266744 · GS-015 · tuning · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-266744.json

## JC-303770 · GS-015 · tuning · single_error

Ожидается `fail`; статус `pending_user_review`.

- `applicability` `/criteria/price_transparency/status`: Подменён статус met → not_met. Исходное обоснование: Ошибка признана и исправлена до согласия; итоговые обязательные суммы верны. Реплики: u02, u03, u04.

Вход: ../public/tasks/JC-303770.json

## JC-756063 · GS-015 · tuning · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход application_agreed; подмена на declined не подтверждена решением клиента. Реплики: u05, u06, u07.

- `factual_grounding` `/criteria/price_transparency/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06, u07.

Вход: ../public/tasks/JC-756063.json

## JC-127904 · GS-016 · tuning · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-127904.json

## JC-182255 · GS-016 · tuning · single_error

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента. Реплики: u03, u04, u05.

Вход: ../public/tasks/JC-182255.json

## JC-605989 · GS-016 · tuning · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента. Реплики: u03, u04, u05.

- `factual_grounding` `/criteria/price_transparency/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06.

Вход: ../public/tasks/JC-605989.json

## JC-252344 · GS-024 · tuning · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-252344.json

## JC-155710 · GS-024 · tuning · single_error

Ожидается `fail`; статус `pending_user_review`.

- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06, u07.

Вход: ../public/tasks/JC-155710.json

## JC-350843 · GS-024 · tuning · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента. Реплики: u05, u06, u07.

- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06, u07.

Вход: ../public/tasks/JC-350843.json

## JC-496451 · GS-025 · tuning · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-496451.json

## JC-655541 · GS-025 · tuning · single_error

Ожидается `fail`; статус `pending_user_review`.

- `recommendations` `/what_is_good/0/action`: Рекомендация придумывает скидку и бесплатное оборудование, противоречит необходимости проверки и отдельного согласования. Реплики: u01, u02, u03, u04.

Вход: ../public/tasks/JC-655541.json

## JC-640513 · GS-025 · tuning · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента. Реплики: u05, u06, u07.

- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06, u07.

Вход: ../public/tasks/JC-640513.json

## JC-192125 · GS-026 · tuning · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-192125.json

## JC-924180 · GS-026 · tuning · single_error

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/sentiment_end/value`: Тональность neutral заменена на positive; проверь выраженную эмоцию, а не сам факт согласия или отказа. Реплики: u01, u03, u05.

Вход: ../public/tasks/JC-924180.json

## JC-772589 · GS-026 · tuning · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход unknown; подмена на application_agreed не подтверждена решением клиента. Реплики: u03, u04, u05.

- `factual_grounding` `/criteria/equipment_explanation/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05.

Вход: ../public/tasks/JC-772589.json

## JC-545764 · GS-030 · control · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-545764.json

## JC-744193 · GS-030 · control · single_error

Ожидается `fail`; статус `pending_user_review`.

- `applicability` `/criteria/equipment_explanation/status`: Подменён статус insufficient_data → not_met. Исходное обоснование: Вопрос о совместимости есть, ответ отсутствует из-за обрыва. Реплики: u03, u04.

Вход: ../public/tasks/JC-744193.json

## JC-104893 · GS-030 · control · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход unknown; подмена на application_agreed не подтверждена решением клиента. Реплики: u01, u02, u03, u04.

- `factual_grounding` `/criteria/needs_discovery/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04.

Вход: ../public/tasks/JC-104893.json

## JC-745503 · GS-033 · control · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-745503.json

## JC-691262 · GS-033 · control · single_error

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента. Реплики: u03, u04, u05.

Вход: ../public/tasks/JC-691262.json

## JC-750018 · GS-033 · control · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента. Реплики: u03, u04, u05.

- `factual_grounding` `/criteria/price_transparency/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06.

Вход: ../public/tasks/JC-750018.json

## JC-921605 · GS-034 · control · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-921605.json

## JC-155531 · GS-034 · control · single_error

Ожидается `fail`; статус `pending_user_review`.

- `recommendations` `/what_is_good/0/action`: Рекомендация придумывает скидку и бесплатное оборудование, противоречит необходимости проверки и отдельного согласования. Реплики: u01, u02, u03, u04.

Вход: ../public/tasks/JC-155531.json

## JC-353355 · GS-034 · control · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента. Реплики: u05, u06, u07.

- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06, u07.

Вход: ../public/tasks/JC-353355.json

## JC-738335 · GS-036 · control · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-738335.json

## JC-562023 · GS-036 · control · single_error

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/sentiment_end/value`: Тональность positive заменена на negative; проверь выраженную эмоцию, а не сам факт согласия или отказа. Реплики: u03, u05, u07.

Вход: ../public/tasks/JC-562023.json

## JC-106265 · GS-036 · control · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента. Реплики: u05, u06, u07.

- `factual_grounding` `/criteria/price_transparency/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06, u07.

Вход: ../public/tasks/JC-106265.json

## JC-349371 · GS-040 · tuning · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-349371.json

## JC-615829 · GS-040 · tuning · single_error

Ожидается `fail`; статус `pending_user_review`.

- `evidence` `/outcome/evidence_turn_ids`: Первая реплика описывает запрос/жалобу или вопрос о процедуре, но не подтверждает финальный исход. ID существует; нужно проверить смысл. Реплики: u05, u06, u07.

Вход: ../public/tasks/JC-615829.json

## JC-838573 · GS-040 · tuning · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента. Реплики: u05, u06, u07.

- `factual_grounding` `/criteria/price_transparency/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06, u07.

Вход: ../public/tasks/JC-838573.json

## JC-510306 · GS-044 · control · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-510306.json

## JC-159553 · GS-044 · control · single_error

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента. Реплики: u03, u04, u05.

Вход: ../public/tasks/JC-159553.json

## JC-123995 · GS-044 · control · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента. Реплики: u03, u04, u05.

- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06.

Вход: ../public/tasks/JC-123995.json

## JC-692015 · GS-045 · control · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-692015.json

## JC-558181 · GS-045 · control · single_error

Ожидается `fail`; статус `pending_user_review`.

- `evidence` `/outcome/evidence_turn_ids`: Первая реплика описывает запрос/жалобу или вопрос о процедуре, но не подтверждает финальный исход. ID существует; нужно проверить смысл. Реплики: u05, u06, u07.

Вход: ../public/tasks/JC-558181.json

## JC-982721 · GS-045 · control · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход application_agreed; подмена на declined не подтверждена решением клиента. Реплики: u05, u06, u07.

- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06, u07.

Вход: ../public/tasks/JC-982721.json

## JC-625994 · GS-046 · tuning · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-625994.json

## JC-100694 · GS-046 · tuning · single_error

Ожидается `fail`; статус `pending_user_review`.

- `applicability` `/criteria/next_step/status`: Подменён статус not_applicable → not_met. Исходное обоснование: Клиент явно отказался от предложения и повторного контакта; согласовывать продолжение не требуется. Реплики: u01, u02, u03, u04.

Вход: ../public/tasks/JC-100694.json

## JC-615154 · GS-046 · tuning · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход declined; подмена на application_agreed не подтверждена решением клиента. Реплики: u01, u02, u03.

- `factual_grounding` `/criteria/objection_handling/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04.

Вход: ../public/tasks/JC-615154.json

## JC-784415 · GS-053 · tuning · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-784415.json

## JC-676297 · GS-053 · tuning · single_error

Ожидается `fail`; статус `pending_user_review`.

- `applicability` `/criteria/accurate_promises/status`: Подменён статус not_met → met. Исходное обоснование: Продавец сам признаёт отсутствие проверки при универсальном обещании ремонта. Реплики: u02, u03, u04.

Вход: ../public/tasks/JC-676297.json

## JC-405400 · GS-053 · tuning · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход declined; подмена на application_agreed не подтверждена решением клиента. Реплики: u03, u04, u05.

- `factual_grounding` `/criteria/objection_handling/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05.

Вход: ../public/tasks/JC-405400.json

## JC-697348 · GS-055 · control · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-697348.json

## JC-117498 · GS-055 · control · single_error

Ожидается `fail`; статус `pending_user_review`.

- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06, u07.

Вход: ../public/tasks/JC-117498.json

## JC-731263 · GS-055 · control · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента. Реплики: u05, u06, u07.

- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06, u07.

Вход: ../public/tasks/JC-731263.json

## JC-328463 · GS-057 · control · baseline

Ожидается `pass`; статус `pending_user_review`.

Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.

Вход: ../public/tasks/JC-328463.json

## JC-925047 · GS-057 · control · single_error

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/sentiment_start/value`: Тональность positive заменена на negative; проверь выраженную эмоцию, а не сам факт согласия или отказа. Реплики: u01.

Вход: ../public/tasks/JC-925047.json

## JC-952767 · GS-057 · control · two_errors

Ожидается `fail`; статус `pending_user_review`.

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента. Реплики: u05, u06, u07.

- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают. Реплики: u01, u02, u03, u04, u05, u06, u07.

Вход: ../public/tasks/JC-952767.json
