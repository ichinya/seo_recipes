---
title: Vercel Alerts — timeline, audit log и подтверждение доставки
description: Текущие destinations отдельно от адресатов при публикации, 90-дневный audit export, webhook receipt и regression fixtures
icon: fa-solid fa-bell
category: Хостинг
tag: [Vercel, Alerts, Observability, Audit, Webhooks, Regression]
---

# Vercel Alerts: timeline, audit log и подтверждение доставки

Проверка по сводке 20 декабря 2026 года. [Анонс Vercel от 18 декабря](https://vercel.com/changelog/timelines-and-audit-logs-for-vercel-alerts) добавляет timeline и export audit log одной alert group. В timeline видны начало аномалии/нарушения порога, detection, публикация и, если применимо, завершение investigation. Развёрнутый Alert Published показывает **текущие** notification destinations. Enterprise audit log сохраняет destinations, на которые Vercel нацеливал публикацию **в момент события**. Ни один из этих источников не подтверждает доставку сообщения.

## Разделяйте четыре вида evidence

| Источник | Допустимый вывод | Чего он не подтверждает |
| --- | --- | --- |
| Monitor configuration / timeline | Destination настроен сейчас | Что именно туда отправляли вчера |
| Publication audit event | Destination выбран при конкретной публикации | HTTP receipt, Slack message или получение email |
| Журнал собственного receiver | Приём, проверка и сохранение конкретного webhook | Что обработчик завершился или человек увидел уведомление |
| Consumer result / подтверждение получателя | Завершение указанного шага обработки | Автоматическое разрешение исходного инцидента |

Для сравнения сохраняйте team, project, group, publication stage, destination identity и `observed_at`. После замены Slack-канала сегодняшняя конфигурация может отличаться от audit record старой публикации. Не перезаписывайте старый destination новым значением. Отсутствие audit access/истории записывайте как UNKNOWN, а не как пустой список адресатов.

## Read-only сбор timeline и audit

[Alerts docs](https://vercel.com/docs/alerts#inspect-the-alert-timeline) показывают timeline в локальной timezone пользователя. Храните исходную timezone/offset и нормализованное UTC-время. Detection delay вычисляется только при известных start и detected; publication delay — при известных detected и published. Пропущенная отметка не равна нулевой задержке. Resolved — состояние alert, а не квитанция о доставке уведомления.

Команды из официального анонса, после выбора своей команды и существующей группы:

```bash
vercel alerts inspect ag_abc123
vercel alerts audit-log export ag_abc123 --scope my-team --output ./audit-log.csv
```

Перед запуском зафиксируйте `vercel --version` и проверьте доступность команды в установленной версии CLI. [Общая CLI reference](https://vercel.com/docs/cli/alerts) может обновляться отдельно от changelog. Не подменяйте отсутствие команды выдуманным REST endpoint.

Export одной группы доступен Enterprise участнику с правами на alert и audit log. Период — последние 90 дней; [Audit Logs](https://vercel.com/docs/audit-log) описывает доступ и экспорт. Сохраните запрошенный и фактически покрытый интервалы, выбранную группу, дату выгрузки и признак полноты. Пустой CSV, 403, усечённый файл и событие старше retention — четыре разных результата. Файл предназначен для приватного разбора; публичные fixtures не содержат реальных адресатов.

## Webhook receipt и повторные попытки

[Configure alerts](https://vercel.com/docs/alerts/configure-alerts#configure-webhooks) использует `alerts.triggered`; delivery scope определяется связанными monitors. Critical Only может задержать доставку до оценки Vercel Agent. Наличие webhook без linked monitor не подтверждает работающую подписку.

[Webhooks API Reference](https://vercel.com/docs/webhooks/webhooks-api) документирует envelope `type`, `id`, `createdAt`, `payload`; `payload` для Alerts содержит team/project, опциональный groupId и отдельные alert IDs. HTTP 2xx должен прийти в течение 30 секунд; при неуспехе Vercel повторяет доставку с exponential backoff до 24 часов. Точные интервалы и число попыток не обещаны.

В собственном receiver проверяйте запрос установленным механизмом верификации Vercel, затем надёжно сохраняйте событие и планируйте обработку. Отдельно фиксируйте HTTP ответ, durable storage и consumer outcome. `200` до сохранения события не доказывает полезной доставки. Запись после timeout может существовать, даже если отправитель запланировал retry.

Для журналирования используйте **реальные** полученные IDs. Не назначайте один придуманный provider attempt ID всем повторам. В локальной модели `attempt_id` — ID записи receiver, не поле API Vercel. Дедупликация одинаковых capture records отделена от обработки повторного webhook. Разные delivery IDs внутри одной group могут быть отдельными публикациями или эскалацией и не удаляются только по groupId. Конфликтующий payload при совпавшем delivery ID — ошибка evidence. Если ID отсутствует, корреляция остаётся UNKNOWN.

## Локальные fixtures и ожидаемые результаты

`scripts/vercel-observability-regression/alerts.py` обрабатывает **локальную нормализованную evidence**, не скачивает CSV, не проверяет подпись и не отправляет сообщения. Поле `signature_verified` заполняет доверенный receiver после фактической проверки. Состояния `HTTP_ACK_ONLY`, `STORED`, `STORED_ACK_MISSING` и `PROCESSED` — термины этого рецепта; это не заявленные Vercel API statuses.

`destination_report()` сохраняет каждую квитанцию в `receipts`: team/project/destination/group, `delivery_id`, локальный `attempt_id`, `attempted_at`, исходные нормализованные `event_facts` и отдельный `state`. По этим записям различайте обработку первой публикации и критической эскалации внутри одной группы. Список `delivery_states` оставлен только как сводка; он не заменяет привязку к конкретной доставке. Признак `targeted_at_publication` относится к отдельно выбранному audit evidence и автоматически не связывает его с одной из квитанций. Противоречие между известными `group_id` и `event_facts.groupId` даёт `INCONSISTENT`, а при дедупликации — ошибку. Отсутствующий optional `groupId` не восстанавливается из ожидаемого scope.

| Fixture | Результат |
| --- | --- |
| Только current config или audit target | DELIVERY_UNKNOWN |
| HTTP 200, storage не подтверждён | HTTP_ACK_ONLY |
| Проверенный webhook сохранён, HTTP timeout/500 | STORED_ACK_MISSING; возможен повтор |
| Проверенный webhook сохранён и consumer завершён | PROCESSED; human receipt отдельно |
| Одинаковая capture record прочитана дважды | Одна попытка в отчёте |
| Одна group, два destinations / разные delivery IDs | Раздельные записи |
| Первая публикация обработана, критическая эскалация не подтверждена | Состояния остаются привязаны к своим delivery/capture IDs |
| Payload group противоречит нормализованному group | INCONSISTENT / ошибка дедупликации |
| Чужая team/project/destination или непроверенный запрос | REJECTED / UNVERIFIED |
| Неполный timeline/export | Неизвестные длительности / PARTIAL |

```bash
python3 -B -m unittest discover -s scripts/vercel-observability-regression -p 'test_*.py' -v
```

### План квалификации

На изолированном monitor и собственном receiver сохранить baseline конфигурации, затем провести один согласованный test event. Сопоставить dashboard group, publication audit target и запись receiver. По отдельности проверить недоступный receiver, поздний HTTP ответ, повторную доставку, смену destination и Critical Only. Не вычислять SLA доставки по времени Alert Published без receiver evidence. После теста восстановить исходную конфигурацию и сохранить проверку восстановления.

Приёмка: все стадии имеют своё время и источник, retries не создают повторный side effect, смена destination не переписывает историю, неизвестные поля не становятся PASS. Production alerts, подписки, отправка test notifications и чтение приватного audit log при подготовке **NOTRUN**. Изменения Plus, влияющие на доступность alerts, рассматриваются в [рецепте биллинга](./vercel-observability-billing.md).

Для диагностики runtime/request/invocation evidence используйте [экспорт логов через CLI 69.6.0](./vercel-log-export-diagnostics.md). Там повтор capture отделён от log events: requestId и invocationId могут повторяться и не заменяют delivery/receiver attempt identity. Summary и warnings при `--records-only` сохраняются из stderr; утрата metadata не превращается в подтверждение отсутствия ошибок или доставки.

## Agent investigation и доставка — дельта 22 декабря

[Изменение allowance](https://vercel.com/changelog/updates-to-vercel-agent-investigations-in-observability-plus) означает отдельный billable event даже для первого автоматического или ручного investigation новой команды. Alert, group, destination, delivery/attempt и investigation ID не взаимозаменяемы. Фиксировать initial severity, настройки проекта/threshold, mode AUTO/MANUAL/RERUN, отдельный investigation ID, начало/завершение и billing evidence. Отключённый автоматический запуск не означает нулевые расходы на ручные расследования. Успешный investigation не доказывает delivery, а 2xx receiver не означает завершение investigation. Unknown team creation date сохраняется неизвестной. См. [billing](./vercel-observability-billing.md); live NOTRUN.
