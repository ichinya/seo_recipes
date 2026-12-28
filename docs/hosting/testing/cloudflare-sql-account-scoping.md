---
title: Cloudflare SQL Analytics — выбор аккаунта и границы доступа
description: Account-scoped endpoints, миграция CLI, права зон и изоляция результатов аналитики
category: Хостинг
tag: [Cloudflare, SQL, Analytics, CLI, Regression]
---

# Cloudflare SQL Analytics — выбор аккаунта и границы доступа

Проверено **22.12.2026** по [релизу 21 декабря](https://developers.cloudflare.com/changelog/post/2026-12-21-sql-account-scoped-endpoints/). `cf sql query` использует `POST /accounts/<ACCOUNT_TAG>/analytics/sql`, а `cf sql datasets` — `GET /accounts/<ACCOUNT_TAG>/analytics/sql/introspection`. Старые endpoints без account path deprecated, но продолжают работать; дата отключения в релизе не указана.

Это дополнение к [сбору аналитики #226](https://github.com/ichinya/seo_recipes/issues/226) и узкой части [CLI migration #258](https://github.com/ichinya/seo_recipes/issues/258). Общий build/deploy workflow остаётся в #258. [Basin SQL](./cloudflare-basin-sql-benchmark.md) — другой продукт: его warehouse settings, Catalog RBAC и storage permissions нельзя перенести в Analytics SQL API. [GraphQL canonical names](../../info/analytics/cloudflare-graphql-canonical-names.md) также требуют отдельного контракта ответа.

## Сначала определить effective account

[Cloudflare CLI](https://developers.cloudflare.com/cf/get-started/#select-an-account) выбирает аккаунт последовательно: `CLOUDFLARE_ACCOUNT_ID`, затем `accountId` из `cloudflare.config.ts`, затем единственный аккаунт, доступный credentials. При нескольких аккаунтах CLI запрашивает выбор; неинтерактивный запуск без явного выбора завершается ошибкой. Профиль авторизации и целевой аккаунт фиксировать отдельно: смена account ID не меняет права токена.

Для обычных API-команд environment override разрешён. Правило несовпадения environment и `accountId`, записанного в Build Output, относится к deploy-командам; оно не является правилом SQL resolver. Наш offline helper принимает уже разрешённое значение конфигурации и не исполняет TypeScript, не читает `.env` или локальные credential profiles.

| Прежний аргумент | Изменение | Проверка перед запросом |
| --- | --- | --- |
| `cf sql datasets --account-tag ...` | Флаг удалён; выбрать configured account либо `CLOUDFLARE_ACCOUNT_ID` | Разрешённый account path и соответствующий credential profile |
| `cf sql query --scope-account ...` | Deprecated assertion; не выбирает аккаунт | Значение должно совпасть с effective account |
| `--scope-zone` | Zone scope внутри выбранного аккаунта | Точный owner каждой зоны; неизвестный owner останавливает локальный guard |
| `--include-custom-attributes` | Deprecated; заменить на `--include-attributes` | Для data-backed discovery нужен конкретный dataset и его разрешения |

Пример account query с ограниченным завершённым окном:

```bash
SQL_AUDIT_ACCOUNT='<ACCOUNT_TAG>'
CLOUDFLARE_ACCOUNT_ID="$SQL_AUDIT_ACCOUNT" cf sql datasets
CLOUDFLARE_ACCOUNT_ID="$SQL_AUDIT_ACCOUNT" cf sql query \
  'SELECT edgeResponseStatus AS status, COUNT(*) AS requests FROM events.httpRequests GROUP BY edgeResponseStatus ORDER BY requests DESC LIMIT 5' \
  --time-since '2026-12-21T00:00:00Z' \
  --time-until '2026-12-21T01:00:00Z'
```

Токен задаётся через штатный секретный канал CI, без печати в stdout, error text или PR. Зафиксировать `cf --version` и рабочую директорию: project-local CLI/configuration могут отличаться от глобальных.

## Scope, время и доступ к данным

[SQL API get started](https://developers.cloudflare.com/analytics/sql-api/get-started/) требует для account query **Account Analytics Read**. Для запроса с `zoneTag` достаточно **Zone Analytics Read для каждой названной зоны** либо Account Analytics Read её владельца. Datasets и отдельные поля могут требовать дополнительных продуктовых разрешений. Zone Observability и Logs не подменяют Zone Analytics Read; новая роль Observability сама по себе не является проверенным соответствием разрешениям конкретного SQL endpoint.

[JSON API](https://developers.cloudflare.com/analytics/sql-api/query-api/) допускает `scope: {zoneTag: ...}` внутри account path и отдельный `time_range`. Не повторять tenancy predicates в SQL вместе с request-level scope и временные predicates вместе с `time_range` или соответствующими CLI flags. Обе границы времени включаются: соседние окна с общей границей требуют устранения повторного учёта. Deprecated `scope.accountTag`, если оставлен при миграции, должен совпасть с account path.

В [introspection](https://developers.cloudflare.com/analytics/sql-api/datasets/) `dataset_name` — точное имя с учётом регистра; `include_columns=true` включает схему. **`include_attributes=true` требует непустой `dataset_name` и читает ключи из данных аккаунта за предшествующие семь дней.** Отсутствие ключа в таком окне не доказывает его отсутствие в схеме или более старых данных. На новом endpoint не передавать legacy `account_tag`. Рабочий пример обновлён в [Images delivery audit](./cloudflare-images-delivery-audit.md).

## Ошибки и изоляция результатов

Сначала проверять HTTP status и envelope. 401/403 — отказ доступа; 422 — отвергнутый запрос; 429 — ограничение частоты. Эти результаты не становятся `rows: 0`. Даже HTTP 200 с ошибкой, отсутствующим `data` или несогласованным `rows` остаётся некорректным. Подтверждённая пустая выборка требует успешного ответа, корректной формы и нулевого числа строк. В sampled datasets `COUNT` может быть взвешенным агрегатом: число физических строк и значение счётчика не взаимозаменяемы.

Для хранения схемы/результата использовать partition из account, непубличного credential profile ID и revision, zone scope, endpoint/options, query revision и окна UTC. Сам token не является частью публикуемого ключа. При ротации credentials или изменении прав менять revision и повторять квалификацию; отдельно задать срок актуальности schema capture. Partition key не реализует кеш и не доказывает freshness данных. Ошибка одного профиля не разрешает повтор другим токеном, аккаунтом или legacy endpoint.

## Исполняемый offline corpus

```bash
node --test scripts/cloudflare-december-regression/sql-observability.test.mjs
node scripts/cloudflare-december-regression/sql-observability-cli.mjs \
  scripts/cloudflare-december-regression/sql-observability-2026-12-22.json
```

`sql-observability.mjs` строит настоящие request objects для injected transport: GET introspection и два фиксированных read-only шаблона HTTP Requests. Произвольный SQL не принимается. `datasetName` в локальном JSON — наш selector с allowlist, не название нового CLI-флага. Attribute discovery требует отдельного `queryAccessEvidence`; обычный SELECT также требует evidence для точных account, `zoneId` (`null` для account scope) и query revision. Неполные сведения возвращают UNKNOWN. Эти поля — наша нормализованная модель, не vendor token-policy schema.

Тесты реально вызывают collector, проверяют отсутствие вызова при account/zone mismatch, параллельно выполняют A/B запросы через fake transport и сверяют разные immutable Authorization headers и partition keys. Отдельно проверены 403 против пустого ответа, malformed/partial envelope, удалённые flags, attributes без dataset, утечка error text и настоящий запуск CLI. CLI принимает только локальный synthetic JSON до 4 MiB, создаёт dummy credentials и не читает токены среды. `providerQualification` всегда **NOT_RUN**.

## План квалификации — NOT_RUN

1. В двух собственных staging accounts экспортировать redacted account/zone ownership, версии CLI и полный inventory назначенных прав. Подготовить два отдельных минимальных токена; не использовать Administrator для обхода отказов.
2. Read-only discovery выполнить отдельно для каждого профиля; сохранить schema capture time, sampling, retention и product/field permissions. Проверить account query и разрешённую zone query на одном фиксированном окне. Отрицательный запрос к чужой тестовой зоне должен остаться отказом, а не переключением credentials.
3. Сравнить legacy и account-path результаты только при одинаковых scope, query, window, schema и sampling. Не сравнивать меняющееся окно `NOW()` или top-N как полную сумму. Сохранить ошибочные попытки отдельно от данных.
4. Проверить metadata/result partition после смены профиля и ротации; raw token, персональные rows и provider error bodies хранить только в закрытом evidence store. В публичный отчёт включить обезличенные outcomes и ограничение покрытия.
5. Права ролей проверить по [отдельной матрице Observability](./cloudflare-observability-permissions.md). Production deploy, выдача новых разрешений и любые мутации не выполняются этим helper.
