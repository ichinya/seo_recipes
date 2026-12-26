---
title: Cloudflare GraphQL — canonical names и предупреждения
description: Миграция имён GraphQL Analytics с сохранением данных, ошибок и семантики метрик
category: Аналитика
tag: [Cloudflare, GraphQL, Analytics, Regression]
---

# Cloudflare GraphQL — canonical names

Проверено **17.12.2026** по [релизу 16 декабря](https://developers.cloudflare.com/changelog/post/2026-12-16-graphql-canonical-names/) и [migration guide](https://developers.cloudflare.com/analytics/graphql-api/migration-guides/deprecated-graphql-names/). API сообщает об устаревших именах через `extensions.warnings`; это нефатальные предупреждения. Они не заменяют `data` и `errors`. Прежние имена полей и aliases узлов пока поддерживаются для совместимости; дата их отключения в этих источниках не объявлена.

Это дополнение к существующей [задаче #226](https://github.com/ichinya/seo_recipes/issues/226), без новой задачи на сборщик. GraphQL остаётся одним из источников аналитики: его покрытие не доказывает полноту серверных логов, подлинность бота или использование контента для обучения.

Дополнение **22 декабря**: [SQL Analytics account scoping](../../hosting/testing/cloudflare-sql-account-scoping.md) и [Observability permissions](../../hosting/testing/cloudflare-observability-permissions.md) описывают отдельные REST endpoints, effective account и изоляцию токенов. GraphQL warnings/data/errors не заменяются SQL envelope; доступность одного API не доказывает доступность другого.

## Что мигрировать

| Warning code | Полезные поля | Действие |
| --- | --- | --- |
| `FIELDS_DEPRECATED` | `fields[].deprecated`, `replacement`, `path` | Проверить selection, filter и `orderBy` по указанному месту запроса |
| `NODE_DEPRECATED_ALIAS` | `node`, `replacement` | Перейти на canonical name узла, сохранить ожидаемую форму ответа |
| `DATASET_DEPRECATED` | `node`, `message` | Отдельно пересмотреть схему и смысл метрик; точной замены может не быть |
| Неизвестный code / неполный warning | Исходный объект | Сохранить для ручного разбора; не применять автоматическую замену |

Документированные пары: `clientIP` → `clientIp`, `clientIP_neq` → `clientIp_neq`. Не менять регистр всех имён автоматически. Enum для `orderBy` брать из фактической схемы и warning, а не конструировать по аналогии. Предупреждение для `httpRequests1mByColoGroups` требует отдельной проверки перехода на adaptive dataset.

Для стабильного ключа в потребителе можно сохранить GraphQL alias. Ниже фрагменты запроса, а не готовый запрос к произвольной зоне:

```graphql
# До: filter: { clientIP_neq: "192.0.2.1" }
dimensions { client: clientIP }

# После: filter: { clientIp_neq: "192.0.2.1" }
dimensions { client: clientIp }
```

## Контракт обработки ответа

Сначала сохранить HTTP status, query revision, окно UTC, schema/check date, разрешённый dataset и исходный envelope. Обрабатывать `data`, `errors` и warnings независимо. Данные с частичной ошибкой остаются partial; `null` и отсутствующее поле не становятся нулём или пустым массивом. Наличие warning само по себе не означает failed query. Если ответ вообще не содержит данных, отсутствие ошибок также не доказывает успешный результат.

В [offline-корпусе](https://github.com/ichinya/seo_recipes/tree/main/scripts/cloudflare-december-regression) `inspectGraphqlResponse` возвращает копию envelope и отдельный список migration actions. Он не редактирует GraphQL-текст и не выбирает новый dataset. Синтетические имена `fixtureLegacyNode` и `fixtureOld_DESC` проверяют сохранение формы warning; это не существующие имена Cloudflare. Адреса `192.0.2.x` — тестовые данные.

```bash
node --test scripts/cloudflare-december-regression/contracts.test.mjs
```

Regression cases: успешные данные с warning; partial data + errors; отказ доступа с `data: null`; нулевое значение; несколько путей selection/filter/orderBy; alias узла; deprecated dataset; неизвестный warning и повреждённый контейнер. Дополнительная проверка добавляет warnings к ответу и убеждается, что данные и ошибки не переписаны.

## Квалификация интеграции — NOTRUN

1. Выбрать разрешённый read-only источник и закрытое историческое окно. Зафиксировать schema, план аккаунта, доступные поля, filters, лимиты, sampling и coverage. Доступность dataset не подтверждает доступность каждого поля.
2. Сохранить baseline query и адаптер потребителя. Изменять только подтверждённые имена; dataset migration проводить отдельным вариантом. Сравнить ключи, типы, размерность, ошибки и warnings.
3. Сравнить агрегаты на одинаковом окне, учитывая sampling, truncation и возможный пересчёт данных. Расхождение sampled результатов само по себе не приписывать переименованию. Эквивалентность тестовых envelopes уже проверяется локально.
4. Проверить permission error, timeout, malformed response и будущий warning code. Ошибки транспорта не превращать в «нет посещений». Ограничить повторы и сохранить все попытки.
5. При несовместимости вернуть revision запроса/адаптера. До завершения проверки оставить rollout ограниченным; не включать автоматическую миграцию в сборщик #226.

Live API, фактическое снятие warnings и эквивалентность production-метрик **NOTRUN**. Запуск fixtures подтверждает локальный контракт обработки, а не выполнение запросов Cloudflare.
