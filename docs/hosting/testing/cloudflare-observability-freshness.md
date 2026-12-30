---
title: Cloudflare Observability — freshness и полнота
description: Как измерить задержку появления событий в Cloudflare Observability и выяснить, все ли контрольные запросы попали в журналы.
category: Хостинг
tag: [Cloudflare, Observability, Analytics, Regression]
---

# Ingestion lag, watermark и полнота выборки

[Changelog 22.12.2026](https://developers.cloudflare.com/changelog/post/2026-12-22-faster-observability-queries/): опубликованные Workers Observability ingestion p50/p90/p99 изменились с 36/84/218 до 12/18/30 секунд. Это агрегаты провайдера, не SLA, не максимальное время доставки и не latency конкретной зоны или SQL query.

Записать event timestamp/ID, первое успешное обнаружение, точный account/zone/dataset, query window [start,end), параметры sampling, cursor, warnings, errors и query completion. Wall-clock query latency отдельно от event→first-visible (это верхняя граница при polling). Использовать синхронизированные часы и ограниченные повторные read-only запросы. Partial/error/timeout не превращать в пустой результат.

Watermark — локально установленная граница проверенного окна с учётом допустимой задержки и повторного чтения; не вычислять её из p99. Late arrival определяется относительно отдельно зафиксированного предыдущего watermark и времени его capture; без них lateness неизвестна. Late arrivals сохранять как новые observation revisions, дедупликация только по стабильному event identity в scope, не по timestamp или телу. Неполные окна, sampling, пропущенные expected IDs, неизвестная watermark и пагинация без terminal evidence дают NOT_ESTABLISHED. Даже полный контролируемый набор не устанавливает полноту всей популяции; настоящие SEO denominators требуют доказанной coverage.

## Квалификация

1. Синтетические события с известными ID и временем в изолированном Worker; сравнить 12/18/30 секунд как ориентир, но не deadline. Poll с backoff, фиксировать first-visible и timeout; поздние события повторно читать.
2. Отдельно baseline/candidate одинакового scope, retention, sampling и нагрузки; p50/p90/p99 измерять на достаточном контролируемом корпусе, отдельно query latency и errors.
3. Проверить partial, empty, expired retention, duplicate/late arrivals, несовпадение account/zone и неполные cursor chains. Не публиковать реальные payload/credentials.
4. Offline: `node --test scripts/cloudflare-december-regression/december23.test.mjs`. Локальная схема не vendor API. Authenticated SQL, entitlement, реальные ingestion measurements и SLA — **NOTRUN**.

См. [account scoping](./cloudflare-sql-account-scoping.md) и [permissions](./cloudflare-observability-permissions.md).
