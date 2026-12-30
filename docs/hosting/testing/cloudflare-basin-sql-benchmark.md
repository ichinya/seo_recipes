---
title: Basin SQL — metadata и snapshot benchmark
description: Как измерить задержку загрузки метаданных в Basin SQL и сравнить чтение снимков таблиц при повторных запросах.
category: Хостинг
tag: [Cloudflare, Basin, Iceberg, Analytics]
---

# Basin SQL — квалификация metadata latency

[Changelog 7 декабря 2026](https://developers.cloudflare.com/changelog/post/2026-12-07-basin-sql-query-latency-improvements/), проверено 08.12: оптимизирована загрузка referenced snapshots для read/DESCRIBE, кеширование metadata рядом с вычислением с проверкой изменения каталога, сжатие ответов. Метрики успешных запросов поставщика не являются SLA или независимым benchmark.

[SQL Analytics account-scoped endpoints, 21 декабря](./cloudflare-sql-account-scoping.md) относятся к отдельному Analytics API. Его Account/Zone Analytics permissions и CLI flags не определяют доступ к Basin warehouse, Catalog или R2; этот benchmark сохраняет собственную модель ресурсов и авторизации.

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

## Контрольные результаты DuckDB

30.12.2026 выполнили `python -B scripts/recipe-checks/traffic.py` из [рецепта серверных журналов](./ai-bot-server-analytics.md) с DuckDB 2.0.1. После удаления дублей скрипт создаёт три отдельных файла Parquet. В отчёте benchmark есть SQL, SHA-256 каждого снимка, ожидаемые по данным примера группы и время. Один поток, по 30 последовательных запросов на файл. Время подготовки файлов в задержку запросов не входит.

| Снимок | Запросы product / blog | Байты product / blog | p50 / p95, мс |
| --- | --- | --- | --- |
| Семь событий | 5 / 2 | 1200 / 600 | 8,346 / 15,229 |
| Добавили ещё один запрос product | 6 / 2 | 1500 / 600 | 9,101 / 29,088 |
| Изменили размер ответа и удалили событие blog | 6 / 1 | 1450 / 300 | 7,436 / 17,840 |

Все 90 сверок прошли. LEFT JOIN сохранил пустой маршрут, у которого ноль запросов и NULL вместо суммы байтов. В первой группе product известно четыре задержки для пяти событий. Время относится только к небольшой локальной выборке. Измерений Basin OFF и ON, сетевых обращений к R2 и реальной стоимости нет.

## Тарифы R2 2027

[Новая стоимость хранения](../info/cloudflare-r2-pricing-2027.md): фиксировать дату и тип подписки, отдельно storage GB-month, операции и расходы Basin. Сравнивать одинаковый retention и snapshot history; изменение цены не меняет результаты latency. Пересчитать baseline и candidate на обеих ставках.

## Automatic statistics — 15 декабря

Проверено **17.12.2026** по [анонсу](https://developers.cloudflare.com/changelog/post/2026-12-15-automatic-statistics/) и [warehouse settings](https://developers.cloudflare.com/basin-sql/sql-reference/#warehouse-settings). Это реализация ранее описанной дельты [#226 от 16 декабря](https://github.com/ichinya/seo_recipes/issues/226#issuecomment-7766131909), без второй задачи на benchmark.

`stats.enabled` сохраняется на уровне warehouse и влияет на всех его пользователей. По умолчанию false; `SHOW stats.enabled;` читает значение, `SET` изменяет, `RESET stats.enabled;` возвращает false. RESET не документирован как удаление собранных statistics или очистка кеша. OFF/ON в этом протоколе означает состояние настройки, а не доказанное отсутствие/наличие статистики у планировщика.

Предпосылка — включённая compaction в Basin Catalog. Текущий предел генерации — **100 GB на snapshot одной таблицы**. Для append-only первая генерация сканирует таблицу целиком, дальнейшие — изменённые файлы; update/delete требуют полного сканирования при каждой генерации. Дополнительной платы Basin SQL за включение нет, но чтения R2 оплачиваются. Опубликованные поставщиком 1.34× на TPC-DS 1 TB — заявленное среднее ускорение в его внутреннем benchmark, не результат нашего корпуса.

### План контролируемого сравнения — NOTRUN

Сначала записать `SHOW stats.enabled;`, выбранный warehouse, compaction, snapshot/hash данных, SQL revision, ресурсы и регион. Использовать отдельный warehouse и прежний лимит синтетического корпуса **100 MB**. Размер каждой таблицы/snapshot учитывать отдельно; лимит поставщика не является бюджетом эксперимента.

| Вариант | Что сравнивать |
| --- | --- |
| DuckDB baseline и Basin с настройкой OFF/ON | Агрегаты, NULL, dedup при одинаковых данных и SQL; одинаковая конфигурация ресурсов внутри пары Basin |
| Первая генерация | Отдельно затраты полного чтения и доступная телеметрия готовности statistics |
| Новый append-only snapshot | Цена и задержка обновления; не смешивать с предыдущим snapshot |
| Update/delete snapshot | Стоимость повторного полного сканирования и корректность агрегатов |
| Повторные запросы | Все attempts/errors, latency и bytes; actual cache/statistics state UNKNOWN без наблюдения |

Чередовать OFF/ON серии с сохранением истории warehouse. Если нельзя установить наличие уже собранных statistics или состояние кеша, не приписывать разницу исключительно настройке. EXPLAIN/plan, readiness и объём stats scan записывать только при наличии документированного способа измерения; иначе UNKNOWN. Не обещать принудительную пересборку/удаление stats.

В конце восстановить **исходное** значение явным SET и проверить SHOW. Если оно было true, RESET с default false не является корректным восстановлением. Не менять настройку общего warehouse ради замера. Применить стоимость R2 из раздела выше к отдельным фазам сбора и запросов.

[Offline gate](https://github.com/ichinya/seo_recipes/tree/main/scripts/cloudflare-december-regression) отклоняет shared warehouse, неподтверждённую compaction, превышение бюджета, разные snapshots/SQL/resources, замену NULL нулём и заявление «RESET доказал cold». Он не запускает SQL и не измеряет ускорение. Live Basin/DuckDB comparison и фактическая стоимость **NOTRUN**.
