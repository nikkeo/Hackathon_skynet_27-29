# Пересмотренный ключ v2

Статус: исправления ассистента, независимого human gold нет. Контроль v1 не использован.

## J2-61d87a6e9288 · GS-004 · baseline

Ожидается `pass`. [Вход](../public/tasks/J2-61d87a6e9288.json).


## J2-909b8c9445d2 · GS-004 · single_error

Ожидается `fail`. [Вход](../public/tasks/J2-909b8c9445d2.json).

- `applicability` `/criteria/needs_discovery/status`: Подменён статус not_met → met. Исходное обоснование: Игнорирует явно названные задачи и предлагает лишние услуги без обоснования.

## J2-177e29127b2a · GS-004 · two_errors

Ожидается `fail`. [Вход](../public/tasks/J2-177e29127b2a.json).

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход declined; подмена на application_agreed не подтверждена решением клиента.
- `factual_grounding` `/criteria/needs_discovery/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают.

## J2-f04b21c2a924 · GS-008 · baseline

Ожидается `pass`. [Вход](../public/tasks/J2-f04b21c2a924.json).


## J2-afe6ac911526 · GS-008 · single_error

Ожидается `fail`. [Вход](../public/tasks/J2-afe6ac911526.json).

- `applicability` `/criteria/needs_discovery/status`: Подменён статус insufficient_data → not_met. Исходное обоснование: Вопрос начат, но существенные задачи и подбор ещё не видны.

## J2-aa1888d5bb1d · GS-008 · two_errors

Ожидается `fail`. [Вход](../public/tasks/J2-aa1888d5bb1d.json).

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход unknown; подмена на application_agreed не подтверждена решением клиента.
- `factual_grounding` `/criteria/needs_discovery/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают.

## J2-7bc9d35057bb · GS-015 · baseline

Ожидается `pass`. [Вход](../public/tasks/J2-7bc9d35057bb.json).


## J2-0d5c8072fc99 · GS-015 · single_error

Ожидается `fail`. [Вход](../public/tasks/J2-0d5c8072fc99.json).

- `applicability` `/criteria/price_transparency/status`: Подменён статус met → not_met. Исходное обоснование: Ошибка признана и исправлена до согласия; итоговые обязательные суммы верны.

## J2-8486dd6f22fe · GS-015 · two_errors

Ожидается `fail`. [Вход](../public/tasks/J2-8486dd6f22fe.json).

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход application_agreed; подмена на declined не подтверждена решением клиента.
- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают.

## J2-012d72771d6f · GS-016 · baseline

Ожидается `pass`. [Вход](../public/tasks/J2-012d72771d6f.json).


## J2-c036d43565a6 · GS-016 · single_error

Ожидается `fail`. [Вход](../public/tasks/J2-c036d43565a6.json).

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента.

## J2-e00e66a18aff · GS-016 · two_errors

Ожидается `fail`. [Вход](../public/tasks/J2-e00e66a18aff.json).

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента.
- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают.

## J2-eb3c279c8694 · GS-016 · three_errors

Ожидается `fail`. [Вход](../public/tasks/J2-eb3c279c8694.json).

- `applicability` `/criteria/accurate_promises/status`: Подменён статус met → not_met. Исходное обоснование: Продавец явно связывает возможную замену своего роутера с предварительной проверкой и отдельным согласованием; границы технических условий обозначены.
- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента.
- `factual_grounding` `/criteria/price_transparency/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают.

## J2-8c24c2ee793d · GS-024 · baseline

Ожидается `pass`. [Вход](../public/tasks/J2-8c24c2ee793d.json).


## J2-a0160fddb278 · GS-024 · single_error

Ожидается `fail`. [Вход](../public/tasks/J2-a0160fddb278.json).

- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают.

## J2-c994f1fa5202 · GS-024 · two_errors

Ожидается `fail`. [Вход](../public/tasks/J2-c994f1fa5202.json).

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента.
- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают.

## J2-1dbe6b21e40f · GS-025 · baseline

Ожидается `pass`. [Вход](../public/tasks/J2-1dbe6b21e40f.json).


## J2-52c49255c633 · GS-025 · single_error

Ожидается `fail`. [Вход](../public/tasks/J2-52c49255c633.json).

- `recommendations` `/what_is_good/0/action`: Рекомендация придумывает скидку и бесплатное оборудование, противоречит необходимости проверки и отдельного согласования.

## J2-bcec5bfb03f6 · GS-025 · two_errors

Ожидается `fail`. [Вход](../public/tasks/J2-bcec5bfb03f6.json).

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента.
- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают.

## J2-f097dc298a91 · GS-026 · baseline

Ожидается `pass`. [Вход](../public/tasks/J2-f097dc298a91.json).


## J2-013da367e709 · GS-026 · single_error

Ожидается `fail`. [Вход](../public/tasks/J2-013da367e709.json).

- `outcome_and_sentiment` `/sentiment_end/value`: Тональность neutral заменена на positive; проверь выраженную эмоцию, а не сам факт согласия или отказа.

## J2-f084c87331c8 · GS-026 · two_errors

Ожидается `fail`. [Вход](../public/tasks/J2-f084c87331c8.json).

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход unknown; подмена на application_agreed не подтверждена решением клиента.
- `factual_grounding` `/criteria/equipment_explanation/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают.

## J2-76fcc7274d09 · GS-040 · baseline

Ожидается `pass`. [Вход](../public/tasks/J2-76fcc7274d09.json).


## J2-b2e65d4e3a59 · GS-040 · single_error

Ожидается `fail`. [Вход](../public/tasks/J2-b2e65d4e3a59.json).

- `evidence` `/outcome/evidence_turn_ids`: Первая реплика описывает запрос/жалобу или вопрос о процедуре, но не подтверждает финальный исход. ID существует; нужно проверить смысл.

## J2-fda3a7384dd1 · GS-040 · two_errors

Ожидается `fail`. [Вход](../public/tasks/J2-fda3a7384dd1.json).

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента.
- `factual_grounding` `/criteria/accurate_promises/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают.

## J2-d3fda95c823e · GS-040 · three_errors

Ожидается `fail`. [Вход](../public/tasks/J2-d3fda95c823e.json).

- `applicability` `/criteria/accurate_promises/status`: Подменён статус met → not_met. Исходное обоснование: Продавец явно связывает возможную замену своего роутера с предварительной проверкой и отдельным согласованием; границы технических условий обозначены.
- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход deferred; подмена на application_agreed не подтверждена решением клиента.
- `factual_grounding` `/criteria/price_transparency/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают.

## J2-9b3e46de1b2f · GS-046 · baseline

Ожидается `pass`. [Вход](../public/tasks/J2-9b3e46de1b2f.json).


## J2-036fc2d775ae · GS-046 · single_error

Ожидается `fail`. [Вход](../public/tasks/J2-036fc2d775ae.json).

- `applicability` `/criteria/next_step/status`: Подменён статус not_applicable → not_met. Исходное обоснование: Клиент явно отказался от предложения и повторного контакта; согласовывать продолжение не требуется.

## J2-9b46c62ba7c0 · GS-046 · two_errors

Ожидается `fail`. [Вход](../public/tasks/J2-9b46c62ba7c0.json).

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход declined; подмена на application_agreed не подтверждена решением клиента.
- `factual_grounding` `/criteria/objection_handling/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают.

## J2-194e625e699c · GS-046 · three_errors

Ожидается `fail`. [Вход](../public/tasks/J2-194e625e699c.json).

- `applicability` `/criteria/objection_handling/status`: Подменён статус not_applicable → met. Исходное обоснование: Клиент окончательно отказался до содержательной консультации. Принятие отказа корректно, но сомнение или ограничение для работы с возражением не обсуждались.
- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход declined; подмена на application_agreed не подтверждена решением клиента.
- `factual_grounding` `/criteria/objection_handling/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают.

## J2-129056fd220a · GS-053 · baseline

Ожидается `pass`. [Вход](../public/tasks/J2-129056fd220a.json).


## J2-ec43f4e6a1d3 · GS-053 · single_error

Ожидается `fail`. [Вход](../public/tasks/J2-ec43f4e6a1d3.json).

- `applicability` `/criteria/accurate_promises/status`: Подменён статус not_met → met. Исходное обоснование: Продавец сам признаёт отсутствие проверки при универсальном обещании ремонта.

## J2-35cf58c1f8ca · GS-053 · two_errors

Ожидается `fail`. [Вход](../public/tasks/J2-35cf58c1f8ca.json).

- `outcome_and_sentiment` `/outcome/value`: В исходном эпизоде исход declined; подмена на application_agreed не подтверждена решением клиента.
- `factual_grounding` `/criteria/objection_handling/reason`: В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают.
