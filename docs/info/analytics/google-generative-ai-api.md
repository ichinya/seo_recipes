---
title: Google Search Console — Generative AI API
category: Google
tag: [Google, Analytics, Search Console]
---

# Search Analytics API: генеративный поиск

[Анонс 9 декабря 2026](https://developers.google.com/search/blog/2026/12/search-console-api-ai-platforms), проверен 10.12. Новый scope generativeAi поддерживает web (текстовый и мультимодальный поиск) и Discover. История с 18.05.2026. Метрики clicks, impressions, CTR; query и average position не поддерживаются. Пустой ответ без rows не означает нулевой трафик всех источников.

```json
{"startDate":"2026-11-01","endDate":"2026-11-30","type":"web","scope":"generativeAi","dimensions":["page"],"rowLimit":1000}
```

Используйте OAuth readonly Search Console и только разрешённые properties. Начните с Sites API; идентификаторы platform properties с префиксом sc-creator-profile: сохраняйте без преобразований, platformProperty — отдельные метаданные YouTube, Instagram, TikTok, X. Bulk export в BigQuery поддерживает platform properties; наличие AI scope в конкретной схеме экспорта проверять отдельно, не предполагать backfill или идентичность API. Сохранять даты и типы property, scope, search type, dimensions, filters, aggregation type, clicks, impressions и дату получения.

Историческая загрузка: окна по одному дню с 18 мая, startRow/rowLimit по контракту API, ограниченные retries 429/5xx, повторное чтение неполных дней. Ключ идемпотентности включает property, scope, search type, дату, полный набор dimensions/filters и keys. Заменять завершённую партицию атомарно, не суммировать повторные выгрузки. Пустые rows, ошибка и отсутствующий день — разные состояния; API не гарантирует выдачу всех строк. CTR пересчитывать из сумм clicks/impressions только для совместимых неперекрывающихся агрегатов. Не складывать обычный Web и AI, не считать clicks сессиями или crawler requests.

Локальные fixtures: отсутствие rows, отсутствующая position, несовпадение keys, повторный импорт, разные scopes, unsupported query. Скрипт scripts/gsc-ai/fixtures.py проверяет только локальный контракт, не API. Реальные запросы и BigQuery NOTRUN. См. [атрибуцию AI UK](./google-ai-traffic-attribution.md) и [#226](https://github.com/ichinya/seo_recipes/issues/226).
