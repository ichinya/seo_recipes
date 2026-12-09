---
title: Basin SQL — metadata и snapshot benchmark
category: Хостинг
tag: [Cloudflare, Basin, Iceberg, Analytics]
---

# Basin SQL — квалификация metadata latency

[Changelog 7 декабря 2026](https://developers.cloudflare.com/changelog/post/2026-12-07-basin-sql-query-latency-improvements/), проверено 08.12: оптимизирована загрузка referenced snapshots для read/DESCRIBE, кеширование metadata рядом с вычислением с проверкой изменения каталога, сжатие ответов. Метрики успешных запросов поставщика не являются SLA или независимым benchmark.

## Изолированный эксперимент #226

Использовать одинаковый синтетический corpus из [K2](./cloudflare-k2-event-log.md), зафиксировать schema, Parquet hashes и ожидаемые агрегаты. K2 — транспорт, здесь сравниваются Basin SQL и DuckDB как аналитические backend. Catalog RBAC и storage permissions остаются отдельным gate, не повторять прежний тест.

| Сценарий | Приёмка |
| --- | --- |
| Короткая/длинная история snapshots | Latency по одинаковому SELECT и DESCRIBE |
| Первый и повторные запросы | Отдельные cold-proxy/warm группы; фактическое состояние кеша UNKNOWN без телеметрии |
| Branch/tag | Сверить документированную поддержку и выбранный snapshot, counts |
| Commit нового snapshot | Время до видимости контрольного event_id, не путать с ingest lag |
| DuckDB baseline | Идентичные агрегаты на эквивалентном snapshot, NULL и dedup |
| Ошибка/timeout | Учитывать все попытки отдельно от successful latency |

Предлагаемый протокол: 30 повторов на сценарий, одинаковые данные, SQL, регион и лимиты; чередовать варианты, фиксировать версии и время UTC. p50/p95/p99 с размером выборки (p99 при 30 наблюдениях нестабилен), error rate, scanned bytes, elapsed и metadata time только если доступно; отсутствие метрики UNKNOWN. Для freshness записать commit timestamp и первый успешный SELECT нового ID с ограниченным polling. Не обещать принудительный cache flush, если API его не предоставляет. DuckDB запускать с фиксированными ресурсами; локальная и удалённая задержка не эквивалентны. Сверить актуальный прайс, storage/queries/egress, лимит 100 MB синтетических данных и бюджет до запуска. Никаких рабочих логов и платных операций без согласования. Adopt/defer/reject по correctness, latency, freshness и полной стоимости. NOTRUN.

## Тарифы R2 2027

[Новая стоимость хранения](../info/cloudflare-r2-pricing-2027.md): фиксировать дату и тип подписки, отдельно storage GB-month, операции и расходы Basin. Сравнивать одинаковый retention и snapshot history; изменение цены не меняет результаты latency. Пересчитать baseline и candidate на обеих ставках.
