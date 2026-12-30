---
title: Google Search Console — Generative AI API
description: Как получить клики, показы и CTR генеративного поиска в Search Console API и какие разрезы данных недоступны для generativeAi.
category: Google
tag: [Google, Analytics, Search Console]
---

# Search Analytics API: генеративный поиск

[Анонс 9 декабря 2026](https://developers.google.com/search/blog/2026/12/search-console-api-ai-platforms), повторно проверен **17 декабря**. Scope `generativeAi` возвращает clicks, impressions и CTR для Web, Web multimodal и Discover; query breakdown и average position не поддерживаются. Успешный ответ без `rows` означает отсутствие строк выбранного AI-отчёта, а не нулевой трафик всех источников.

Пример для website property с доступным покрытием:

```json
{"startDate":"2026-11-01","endDate":"2026-11-30","type":"web","scope":"generativeAi","dimensions":["page"],"rowLimit":1000}
```

## Platform properties: идентификатор и граница истории

Начните с доступных `sites.list` / `sites.get`. Передавайте возвращённый `siteUrl` с префиксом `sc-creator-profile:` без преобразований; `platformProperty.platform` и необязательный `handle` — метаданные, не ключ идентичности. Добавление и удаление platform properties через Sites API пока не поддерживаются. Для чтения используйте OAuth readonly Search Console и только разрешённые properties.

У AI-данных общая историческая граница **18 мая 2026 года**, а у platform property история начинается **не раньше даты её verification в Search Console**. Для планировщика AI-backfill это даёт нижнюю границу:

```text
platform property: max(2026-05-18, verified_on)
website/domain:    2026-05-18, с проверкой реальной доступности данных
```

Это пересечение двух ограничений из анонса, а не гарантия наличия всех строк на каждой дате. Например, для platform property, проверенной 12 декабря, ноябрьская выборка не является измеренным нулём. Если дата verification неизвестна, записать `coverage_unknown` и сначала установить её по доступным данным владельца; не придумывать поле с этой датой в ответе Sites API.

Поддержка platform properties в BigQuery bulk export не подтверждает ни исторический backfill, ни наличие каждого API scope в фактической схеме экспорта. Историю API и полноту экспортированных партиций проверяйте отдельно.

## Повторяемая загрузка

Запрашивайте завершённые дни от установленной нижней границы, соблюдайте `startRow` / `rowLimit`, ограниченные retries 429/5xx и повторное чтение неполных дней. В журнале сохраняйте property, scope, search type, дату, полный набор dimensions/filters, aggregation type, метрики, время получения и состояние покрытия.

Ключ партиции включает property, scope, search type, дату, dimensions, filters и aggregation type; ключ строки — значения `keys` в том же порядке, что dimensions. Одна завершённая повторная выгрузка заменяет прежнюю партицию атомарно, не прибавляется к ней. Ошибка чтения не должна стирать удачную предыдущую выгрузку. Отсутствующая партиция, успешная пустая партиция и ошибка — разные состояния; API не гарантирует выдачу всех строк.

CTR пересчитывайте из сумм clicks/impressions только для совместимых неперекрывающихся агрегатов. Не складывайте обычный Web и AI, не считайте clicks сессиями или crawler requests. При разборе декабрьских изменений используйте [исправленную хронологию Core и Spam](../google/search-ranking-updates-2026.md) и отдельно размечайте смешанный период.

## Regression fixtures и квалификация

```bash
python3 scripts/gsc-ai/fixtures.py -v
```

Локальный скрипт выполняет проверки, включая реальные отрицательные случаи: `query` отклоняется для `generativeAi` и не запрещается для обычного scope; verification до/после 18 мая ограничивает backfill; неизвестная verification оставляет покрытие неизвестным. Проверяются также отсутствие `rows` и `position`, ошибочные/повторяющиеся `keys`, API error, повторный импорт, разные properties/scopes/filters и сохранение прежней партиции при неудачном импорте. Это контракт локального примера, не полный API-клиент и не тест сервиса Google.

| Уровень | Что проверить перед использованием | Статус на 17.12.2026 |
| --- | --- | --- |
| Локальная регрессия | Команда выше, включая отрицательные случаи и границы покрытия | Исполняемые fixtures в PR #260 |
| Sites API | Readonly list/get, точный property ID, допустимое отсутствие handle, подтверждённая дата verification вне выдуманных API-полей | **NOTRUN**, нужны разрешённая property и доступ владельца |
| Search Analytics | Один завершённый день внутри доступного покрытия, поддерживаемые dimensions, обработка пустого ответа, пагинация и повторная загрузка | **NOTRUN**, живые данные не запрашивались |
| BigQuery | Фактическая схема, наличие нужного scope, начало экспорта и полнота конкретных партиций | **NOTRUN**, локальные fixtures этого не доказывают |

См. также [атрибуцию AI UK](./google-ai-traffic-attribution.md) и общий технический контекст [#226](https://github.com/ichinya/seo_recipes/issues/226).
