---
description: Как сохранить данные и предупреждения Vercel CLI при экспорте журналов, сверить интервалы и обнаружить пропущенные страницы выгрузки.
---

# Vercel CLI: экспорт логов и проверка полноты evidence

Проверено по первоисточникам **21 декабря 2026 года**. Рецепт связывает runtime logs, CDN requests и function invocations при расследовании ошибок, ISR и изменения нагрузки. Выгрузка позволяет объяснять наблюдаемые записи; её размер не является числом всех запросов или оплачиваемых событий.

## Версия и источники контракта

| Изменение | Подтверждённая хронология |
| --- | --- |
| `--fields` и `--records-only` для `runtime`, `requests`, `function-invocations` | CLI **69.6.0**, **20 декабря 2026**, `d4e6d51` в [официальных release notes](https://vercel.com/docs/cli/release-notes) |
| `function-invocations`, включая background executions | CLI **67.0.0**, **25 ноября 2026**, `6f26777` в том же changelog |

Source note: привязка появления invocations к 69.5.0 / 18 декабря из сводки не подтверждается канонической хронологией. Декабрьская дельта здесь — управление полями и формой JSON output.

[Общая logs reference](https://vercel.com/docs/cli/logs), обновлённая 8 ноября, на дату проверки ещё не описывала новые флаги. Их точная семантика сверена с `package/help.json` опубликованного [пакета vercel@69.6.0](https://registry.npmjs.org/vercel/-/vercel-69.6.0.tgz). Это чтение help, без запуска CLI против аккаунта. Перед эксплуатацией сохраните `vercel --version` и `vercel logs <source> --help` установленной версии.

`--fields` требует `--json`, принимает comma-separated имена, допускает повторение флага. Имена — точные top-level keys, с учётом регистра. `--records-only` тоже требует `--json`: stdout содержит **необёрнутые записи**, summary и warnings переходят в **stderr**. Сохраняйте оба потока. Если stderr потерян, из оставшегося stdout нельзя восстановить cursor, пропуски и подтверждение завершения команды.

## Три источника и разные единицы наблюдения

| Источник | Наблюдение | Ограничение для анализа |
| --- | --- | --- |
| `runtime` | Сообщение runtime, включая diagnostic fields | Один request может дать много строк. Лимит runtime — 256 строк / 1 MiB на request, независимо от `hasMore` |
| `requests` | CDN request record | Background function executions исключены; ноль этих записей не означает отсутствие ISR |
| `function-invocations` | Выполнение функции, включая background ISR | Middleware исключён. Один request может иметь несколько записей; несколько requests при Fluid compute могут делить `invocationId` |

Ограничения и поля перечислены в versioned help; соответствие sources и typed JSON описано в официальных [sources.ts](https://github.com/vercel/vercel/blob/1171826449869b98c484b5932583f70cace3f924/internals/cli-core/src/commands/logs/sources.ts) и [json-output.ts](https://github.com/vercel/vercel/blob/1171826449869b98c484b5932583f70cace3f924/internals/cli-core/src/commands/logs/json-output.ts). Snapshot кода фиксирует профиль envelope, но не заявляется реализацией декабрьских флагов.

`requestId`, `invocationId`, timestamp и совпавшее содержимое не дают уникального event ID. Сохраняйте каждую строку. Background invocation без HTTP request допустим и остаётся отдельным наблюдением. `httpStatus: 200` не отменяет `errorCode: "timeout"`. Для поиска ошибок используйте `errorCode != ""` или `errorCode:timeout`: `errorCode:*` совпадает и с пустым значением. Отсутствие errorCode после проекции оставляет outcome UNKNOWN.

В invocation measures время задано в миллисекундах, память — в мегабайтах; `-1` означает, что измерение не записано. Это не ноль и не отрицательная длительность. Например, фильтр быстрых функций должен включать нижнюю границу: `functionDurationMs < 100 AND functionDurationMs >= 0`.

## Экспорт своего проекта

Выберите собственные team, project, environment и при необходимости deployment. По умолчанию CLI берёт linked project, **все environments**, последние 100 записей за 30 минут. Для повторяемого измерения задайте абсолютное окно `[since, until)` с offset, сохраните точный query и не полагайтесь на текущую папку. Help ограничивает `--limit` значением 10000; больший limit не снимает retention и runtime caps.

Примеры отдельных read-only captures, после замены демонстрационных IDs:

```bash
vercel logs runtime --scope my-team --project prj_example --environment production \
  --since '2026-12-20T12:00:00Z' --until '2026-12-20T13:00:00Z' --limit 100 --json \
  --fields timestamp,projectId,environment,deploymentId,requestId,level,truncated \
  > runtime.stdout.jsonl 2> runtime.stderr.jsonl
runtime_exit=$?

vercel logs requests --scope my-team --project prj_example --environment production \
  --since '2026-12-20T12:00:00Z' --until '2026-12-20T13:00:00Z' --limit 100 --json \
  --fields timestamp,projectId,environment,deploymentId,requestId,pathType,httpStatus,cacheResult \
  > requests.stdout.jsonl 2> requests.stderr.jsonl
requests_exit=$?

invocation_fields='timestamp,projectId,environment,deploymentId,requestId,invocationId,pathType,httpStatus,errorCode,functionDurationMs,functionCpuTimeMs,peakMemoryMb'
vercel logs function-invocations --scope my-team --project prj_example --environment production \
  --since '2026-12-20T12:00:00Z' --until '2026-12-20T13:00:00Z' --limit 100 --json \
  --fields "$invocation_fields" --records-only \
  > invocations.stdout.jsonl 2> invocations.stderr.jsonl
invocations_exit=$?
```

Зафиксируйте каждый exit code до следующей команды. Успешный shell redirect не означает успех query. При `--all` обязательно оставьте `projectId` в проекции; данный fixture-helper специально ограничивает один capture одним подтверждённым project/environment, поэтому team-wide export требует отдельного адаптера scope и не получает здесь автоматическую квалификацию.

Следующая страница использует непрозрачный `next` из summary. `--next` сохраняет исходные team/target/filter/window; новые project, deployment, environment, query, since и until вместе с ним не задаются. Повторите **оба** output modifiers, чтобы проекция и envelope не менялись:

```bash
vercel logs function-invocations --next "$next_cursor" --json \
  --fields "$invocation_fields" --records-only \
  > invocations-page-1.stdout.jsonl 2> invocations-page-1.stderr.jsonl
invocations_page_1_exit=$?
```

`next_cursor` берётся из сохранённого metadata, без декодирования или самостоятельного конструирования. Каждая страница получает отдельный capture ID; сохраняются входящий cursor и порядковый номер. Начало со второй страницы, повтор cursor, смена scope/filter и пропущенная страница делают evidence неполной.

## Manifest, normalization и пределы полноты

`scripts/vercel-log-export/fixtures/manifest.json` — **локальный контракт SEO Recipes**, не payload Vercel API. Для каждого capture он хранит версию CLI, source, режим output, выбранные fields, подтверждённый team/project/environment, окно и время экспорта, query, exit code, цепочку cursors, пути к обоим потокам и SHA-256 файлов. `retention.available_since` и его `evidence` заполняются по доступному интервалу собственной команды: plan, доступ к проекту и Plus нельзя вывести из отсутствия записей. Все такие подтверждения в fixtures синтетические.

Parser читает UTF-8 NDJSON. Для обычного JSON-профиля он ожидает `{type: log|request|invocation, data: record}`, отдельные warnings и итоговый summary с `recordsReturned`, `timeRange`, `pagination`, `excludedIntervals`; для records-only — raw records на stdout и metadata на stderr. Неизвестный envelope, не-JSON stderr, повреждённая строка, неверный UTF-8, повтор ключа JSON или конфликт digest отклоняют input целиком. Такие файлы сохраняют для ручного разбора; helper не удаляет «неудобные» строки. Live форма output 69.6.0 в аккаунте пока **NOTRUN**.

Timestamp encoding задаётся явно как `iso8601` с timezone либо integer `epoch_ms`; единица не угадывается по размеру числа. Отсутствующее поле сохраняет причину: `EXCLUDED`, `MISSING`, `NULL`; invalid value и measure `-1` также различаются. Проекция без project/environment/deployment/request ID не восстанавливает эти значения из ожиданий оператора.

Дедупликация действует только на повторно переданный **тот же capture ID с теми же файлами и metadata**. Наблюдение имеет локальную identity `(capture_id, ordinal)`. Две строки внутри файла и два разных captures остаются раздельными, даже когда совпадают все provider fields. Корреляция требует одинаковых team/project/environment/deployment и окна, известных timestamps и непротиворечивых returned fields. Она означает `SHARED_REQUEST_ID_ONLY` или `SHARED_INVOCATION_ID_ONLY`, без утверждения причинности.

`CAPTURED_QUERIES` означает, что локальный комплект и metadata выбранных queries согласованы. Это **не подтверждение полноты population**. Versioned help прямо предупреждает: paging best-effort, одинаковый timestamp на границе страниц может вызвать повтор **или пропуск**. Terminal cursor поэтому оставляет `population_completeness: NOT_ESTABLISHED`, `population_count: null`. Runtime cap, excluded intervals, stream gaps, неизвестная retention и отсутствующий stderr дополнительно ограничивают выводы. Ноль сохранённых строк означает только ноль наблюдений в этой выгрузке.

## Fixtures и квалификация

```bash
python3 -B scripts/vercel-log-export/log_export.py scripts/vercel-log-export/fixtures/manifest.json
python3 -B -m unittest discover -s scripts/vercel-log-export -p 'test_*.py' -v
python3 -B -m unittest discover -s scripts/vercel-observability-regression -p 'test_*.py' -v
```

Локальный CLI возвращает `0` для согласованного комплекта, `2` для неполной evidence с отчётом и `1` для invalid input без частичного результата. Он не ходит в сеть. Бюджет: до 32 captures, 4 MiB на файл, 16 MiB суммарно и 20000 observations. Крупную выгрузку разбирайте отдельными контролируемыми окнами; превышение лимита не становится пустым результатом.

**56 regression tests** проверяют typed/raw output, metadata на stderr, повреждённый UTF-8/NDJSON, cursor continuity, retention, projection, scope, временные границы, `-1`, HTTP 200 с timeout, несколько invocations на request, Fluid, background без HTTP и реальные subprocess-вызовы локального CLI. Синтетическая fixture намеренно содержит повтор на границе страниц. Все authenticated Vercel queries, account retention checks и сопоставление реальных deployment logs при подготовке **NOTRUN**.

При квалификации сохраните help и версию установленного CLI, выполните три bounded queries по одному собственному deployment/окну и проверьте фактический envelope и timestamp encoding. Затем сохраните все pages, warnings и exit codes; сопоставьте небольшой известный request, повторный ISR и background execution с исходными application diagnostics. Проверьте неполную выгрузку и недостаточный retention отдельно. В итоговом отчёте оставьте различие между наблюдаемыми записями, восстановленными связями и неизвестной population.

С [Vercel Alerts](./vercel-alerts-evidence.md) совпадает только принцип идентичности локального capture. Alert delivery/receiver attempt не является log event; groupId и requestId не заменяют друг друга. Function invocation count также не равен [Plus events и ISR write units](./vercel-observability-billing.md). Для [задачи №246](https://github.com/ichinya/seo_recipes/issues/246) эти captures могут стать evidence эксперимента Bot-Aware CDN Cache после отдельной квалификации cache behavior.

Дополнительные измерения используют тот же принцип capture identity: [BotID classificationCategory](./vercel-botid-classification.md) связывает отдельно записанный SDK result с существующими CDN observations; [HTTP latency](./vercel-http-latency-diagnostics.md) проверяет cumulative timings и одинаковые deployment/cache условия. Текущая схема CLI log export не объявляет новые BotID поля и не превращает shared request ID в уникальный event ID.
