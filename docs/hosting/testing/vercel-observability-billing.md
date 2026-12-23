---
title: Vercel Observability Plus — CDN Requests и ISR Writes
description: Дельта биллинга от 18 декабря 2026 года, граница 20 января 2027, отдельные события ISR и проверка стоимости без двойного счёта
icon: fa-solid fa-chart-line
category: Хостинг
tag: [Vercel, Observability, CDN, ISR, Billing, Regression]
---

# Vercel Observability Plus: CDN Requests и ISR Writes

Проверка по сводке 20 декабря 2026 года. [Изменение Vercel от 18 декабря](https://vercel.com/changelog/observability-plus-no-longer-counts-cache-writes-as-cdn-requests) разделяет события Observability Plus: cache writes ISR больше не входят в CDN Requests и показываются как ISR Writes; Image Optimization cache writes исключены из оплачиваемых Plus events. Плата за инфраструктуру этим изменением не меняется.

Для Pro с Flat Rate CDN ISR events включены по **19 января 2027 года**. С **20 января** объявлена отдельная ставка **$1.20 за миллион ISR events**; применяется оставшийся месячный Pro credit. Для команд без Flat Rate CDN стоимость ISR events не меняется. Это дата будущего изменения, а не уже начисленная сумма.

## Какие счётчики нельзя смешивать

| Наблюдение | Что считать | Что проверить |
| --- | --- | --- |
| CDN Requests events | Собственную категорию Plus | Не прибавлять старую агрегированную категорию, содержащую cache writes |
| ISR Writes events | Количество событий Plus | Отдельный переход тарификации Pro + Flat Rate CDN |
| Image Optimization cache writes | Исключены из Plus events после изменения | Исключение не делает все услуги Image Optimization бесплатными |
| Function, Middleware, External API и другие Plus events | Их собственные event counts | Один HTTP-запрос может породить несколько разных событий |
| ISR infrastructure write units | Объём записей кеша, отдельный ресурс | Не подставлять количество units в калькулятор Plus events |

[Observability overview](https://vercel.com/docs/observability#tracked-events) описывает несколько событий на один запрос и суммирование по команде. [ISR usage](https://vercel.com/docs/incremental-static-regeneration/limits-and-pricing) определяет read/write unit как 8 KB и региональную тарификацию инфраструктуры. Число ISR revalidation, bytes, write units и Plus events не взаимозаменяемы.

[Flat Rate CDN](https://vercel.com/changelog/flat-rate-cdn-is-now-ga-for-pro-teams) включает Observability events, созданные CDN Requests. Это правило не распространяется автоматически на другие Plus events. Состав плана, включение Plus и включение конкретного проекта снимайте из настроек той команды, чей usage анализируется.

## Граница тарифа и окно измерения

В анонсе названы календарные даты 19/20 января, но не указаны точный час и timezone переключения. Не записывайте `2027-01-20T00:00:00Z` как подтверждённый факт. Для почасового расчёта нужны billing timezone и точный effective timestamp из применимого тарифа/подтверждения Vercel. Пока их нет, fixture-калькулятор возвращает `UNKNOWN_BOUNDARY` для ISR на Flat Rate CDN.

Окно задаётся как `[start, end)` с явным UTC offset. Если оно пересекает подтверждённую границу, нужны раздельные event counts до и после; деление суммы пропорционально времени может скрыть всплеск revalidation. Результат такого неподелённого окна — `NEEDS_SPLIT`. Если в самом окне менялись Plus, состав проектов или CDN plan, разделите его и по этим событиям.

Сверьте начало/конец окна, проект, environment, полноту выгрузки и event taxonomy. Dashboard до изменения мог включать cache writes в CDN Requests. Старый смешанный счётчик нельзя просто сложить с новой отдельной строкой ISR Writes. Сохраните исходные названия и дату снимка, а неизвестное распределение оставьте UNKNOWN.

## Расчёт и credit

Публичная [ставка Plus](https://vercel.com/docs/observability/observability-plus#pricing) — $1.20 за 1 000 000 events. Для Enterprise сверяйте договорную ставку. Offline-калькулятор требует явный rate snapshot и не заменяет неизвестный тариф нулём.

Формула для оплачиваемой части: `event_count × rate_usd_per_million / 1_000_000`. Расчёт использует Decimal, без округления каждого события до цента или каждого неполного миллиона вверх. Окончательное округление, налоги и invoice adjustments сверяются по счёту.

Пример **условного** окна после подтверждённой границы: Pro + Flat Rate CDN, 4 млн CDN events, 2 млн ISR events, 0.5 млн прочих Plus events и 3 млн image cache writes. Для этой модели оплачиваются 2.5 млн Plus events: gross $3.00. Если на эту строку явно выделен $1.00 оставшегося credit, net estimate равен $2.00. Это не счёт SEO Recipes и не тариф на инфраструктурные ISR units.

Credit учитывайте один раз на уровне команды и billing cycle. Передайте только часть остатка, выделенную текущему расчёту после учёта других ресурсов. При неизвестном остатке возвращайте gross estimate и `net_usd: null`; нельзя подставить полный месячный credit в каждую строку/проект. Список Pro-ресурсов, на которые распространяется credit, сверяется с [Pro plan](https://vercel.com/docs/plans/pro-plan#monthly-credit).

## Воспроизводимая проверка

В `scripts/vercel-observability-regression/billing.py` реализован калькулятор **нормализованных локальных данных**, а не парсер недокументированного Vercel API. `fixtures.json` содержит synthetic counts и условные подтверждения boundary/rate для тестирования ветвей. Эти подтверждения не являются доказательством UTC-границы тарифа Vercel.

```bash
python3 -B -m unittest discover -s scripts/vercel-observability-regression -p 'test_*.py' -v
```

Regression cases: конец 19 января, начало 20-го, эквивалентные offsets, окно через границу, неизвестная timezone/rate, неверная единица, отрицательные counts, mixed taxonomy, Pro/Enterprise/Hobby, выключенный Plus, исключённый проект, неизвестный credit и остаток credit больше gross.

### План квалификации на своей команде

1. Сохранить read-only снимки Billing/Usage: план и договор, Plus, проекты, event categories, период и timezone. Проверить данные по одинаковым окнам до изменения и после него.
2. Выгрузить фактические раздельные counts. Сверить общий Plus usage с суммой категорий; не выводить нулевой ISR из отсутствующего графика или статического характера сайта без проверки deployed framework.
3. До 20 января подтвердить boundary и новую строку тарифа для своей команды. После перехода сверить отдельные окна с invoice usage и credit allocation; расхождение сохранить с исходными измерениями.
4. Если рассматривается исключение проекта из Plus, отдельно проверить утрату retention/Query и остановку зависящих от Plus alerts. [Управление Plus](https://vercel.com/docs/observability/observability-plus#managing-projects) меняет наблюдаемость проекта, поэтому это самостоятельное эксплуатационное решение.

Чтение платёжного аккаунта, изменение подписки и сверка реального счёта при подготовке **NOTRUN**. См. также [проверку Vercel Alerts](./vercel-alerts-evidence.md). Задача [№246](https://github.com/ichinya/seo_recipes/issues/246) остаётся про Bot-Aware CDN Cache; этот материал добавляет методику измерения расходов и не подменяет её cache-bypass эксперимент.

[Экспорт CLI logs](./vercel-log-export-diagnostics.md) помогает разбирать конкретные CDN requests и background ISR invocations. Сохранённые строки, уникальные request IDs, invocation IDs, Plus events и инфраструктурные write units имеют разные единицы. Из-за best-effort pagination, runtime caps и retention этот export не подставляется в калькулятор как полная usage-выгрузка; billing counts требуют своего подтверждения полноты.

## 22 декабря: отдельный биллинг Vercel Agent Investigations

[Changelog 22.12](https://vercel.com/changelog/updates-to-vercel-agent-investigations-in-observability-plus), [Agent pricing](https://vercel.com/docs/agent/pricing), [Investigation](https://vercel.com/docs/agent/investigation).

| Когорта | Включённый объём | Сверх allowance |
| --- | --- | --- |
| Команда создана с 22.12.2026 включительно | 0 | Provider inference + $0.25 / млн input, output и cached tokens с первого полного investigation |
| Существующая команда с подтверждённым grandfathered allowance | Сохраняет текущий allowance (анонс указывает прежние 10 на billing cycle) | Provider inference + $0.30 за investigation |
| Дата/условия не подтверждены | UNKNOWN | UNKNOWN, не считать бесплатным или платным автоматически |

Проверить provider-confirmed дату создания именно team, entitlement Observability Plus, Agent billing, фактическое allowance/usage за цикл. Не использовать дату проекта или подписки; час и timezone отсечки не опубликованы, timestamp рядом с границей требует подтверждения провайдера. Автоматическая и ручная работа, включая повторные расследования, может тарифицироваться. Первоначальная severity High+ — default для новых команд; проект и threshold настраиваются отдельно. Отключение automation не запрещает ручной запуск. Не смешивать charge с Plus CDN/ISR events, инфраструктурными units или delivery attempts.

Локальный estimator принимает подтверждённый календарный cohort, число уже исчерпанных включённых investigations и Decimal inference cost; не резервирует allowance при параллельных запусках и не заменяет invoice. Сверить уникальные investigation IDs, usage/credits и billing cycle в read-only export. Offline: `python3 -B -m unittest discover -s scripts/vercel-observability-regression -v`; live billing и изменение Agent settings **NOTRUN**.
