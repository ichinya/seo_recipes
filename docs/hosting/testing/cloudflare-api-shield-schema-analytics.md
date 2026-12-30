---
title: Cloudflare API Shield — Schema Analytics
description: Как читать отчёты Cloudflare API Shield об отклонениях от автоматически изученной схемы и учитывать ограничения выборочных данных.
category: Хостинг
tag: [Cloudflare, API Shield, WAF, OpenAPI]
---

# Schema Analytics: observe before enforce

[Релиз 7 декабря 2026](https://developers.cloudflare.com/changelog/post/2026-12-07-learned-schema-analytics/), проверено 08.12. Beta, read-only, для saved operation: Web Assets → Operations → details. Отображаются дневные доли нарушений автоматически изученной схемы, поля и ограничения, выборочные примеры. Counts и примеры — оценки по sampled data, не полный журнал и не доказательство безопасности.

## План пилота

Сохранить версию авторитетного OpenAPI-контракта, learned schema и текущую enforcement policy отдельно. Выбрать разрешённый staging endpoint, фиксировать operation, method/path, окно UTC, версии схем и sampling/coverage (UNKNOWN если не доступны). Не экспортировать реальные request examples, токены, cookies, тела с персональными данными. Сопоставлять только синтетические запросы и обезличенные агрегаты.

| Fixture | Проверка |
| --- | --- |
| Валидный JSON | Нет нарушения авторитетного контракта |
| Optional отсутствует / nullable null | Различать отсутствие и null |
| Новое допустимое поле | Не принимать learned schema за контракт |
| Неверный тип и missing required | Ожидаемое нарушение |
| Webhook / checkout | Валидные варианты не блокируются |
| Неподдерживаемый Content-Type | Штатный отказ приложения |

Для каждого fixture записать expected contract validity, application response, observed learned violation, sampling unknown и planned action. Учитывать версию OpenAPI и семантику additionalProperties. Сначала observe, затем review различий, исправление схемы, staging enforcement и только отдельное согласование production. Отсутствие наблюдения не PASS. Rollback — восстановить прежнюю проверенную policy, не отключать весь WAF. Проверить 2xx/4xx, ошибки checkout и webhook, false positives; не включать блокировки по одному графику.

[Schema Learning](https://developers.cloudflare.com/api-shield/management-and-monitoring/endpoint-management/schema-learning/) · [WAF regression](./cloudflare-waf-regression-testing.md). Реальные API и тесты NOTRUN.
