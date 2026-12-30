---
title: "Cloudflare Precursor: исходы interstitial и проверка знаменателей"
description: "Passed, Failed, Bypassed и Suppressed: request-level метрики за семь дней, локальные fixtures и квалификация SEO/API"
icon: fa-solid fa-chart-line
category: Аналитика
tag: [Cloudflare, Precursor, Аналитика, SEO, Тестирование]
---

# Cloudflare Precursor: исходы interstitial

Проверено **20 декабря 2026 года**. [Релиз от 18 декабря](https://developers.cloudflare.com/changelog/post/2026-12-18-precursor-interstitial-analytics/) добавил в Security → Analytics → Sessions три представления: показанные interstitial, непоказанные interstitial и исходы по top paths. Они доступны на всех планах за последние **7 дней**. Единица outcome-графиков — **запрос**, несмотря на название вкладки Sessions; из этих счётчиков нельзя получить число уникальных посетителей или conversion rate.

## Четыре исхода и знаменатели

| Outcome | Значение в графике | Чего он не устанавливает |
| --- | --- | --- |
| `Passed` | Показанный interstitial пройден | Пользователь выполнил целевое действие приложения |
| `Failed` | Challenge не пройден либо остался нерешённым | Запрос обязательно принадлежал вредоносному боту |
| `Bypassed` | Показ не потребовался: уже есть действующий Precursor clearance | Разрешение на все WAF rules или прикладные операции |
| `Suppressed` | Нет действующего clearance, а Show Interstitial выключен | Успешная верификация или точный будущий объём challenge после смены policy |

Для одного окна, зоны и набора фильтров обозначим эти счётчики `P`, `F`, `B`, `S`. Локальный анализ рассчитывает:

| Метрика | Числитель | Знаменатель |
| --- | --- | --- |
| Доля прохождения среди показанных | `P` | `P + F` |
| Доля непройденных среди показанных | `F` | `P + F` |
| Доля показов среди четырёх исходов | `P + F` | `P + F + B + S` |

Последний знаменатель описывает популяцию outcome-графика, не автоматически все HTTP-запросы зоны. Например, синтетические `12/3/25/0` дают 80% прохождения среди 15 показов и 37,5% показов среди 40 исходов. Деление `12/40` отвечает на другой вопрос. Пустое окно даёт `null` с `zero_denominator`; отсутствующий счётчик, неполная выборка или неизвестный scope также не превращаются в 0% либо 100%.

Top paths могут показывать только часть запросов. Не суммируйте видимые строки как zone total и не сравнивайте эту сумму с нефильтрованным графиком. Для сравнения до/после сохраните UTC-интервал, timezone исходного UI, zone, фильтры, revision interstitial rules, режим и Show Interstitial. Если окно уже вышло за доступные семь дней, отсутствие данных не означает отсутствие interstitial.

## Локальные fixtures и запуск

Реализация находится в [scripts/cloudflare-december-regression](https://github.com/ichinya/seo_recipes/tree/main/scripts/cloudflare-december-regression): `bot-analytics.mjs`, `bot-analytics-cli.mjs`, `bot-analytics.test.mjs`, `bot-analytics-2026-12-20.json`.

```bash
node --test scripts/cloudflare-december-regression/bot-analytics.test.mjs
node scripts/cloudflare-december-regression/bot-analytics-cli.mjs scripts/cloudflare-december-regression/bot-analytics-2026-12-20.json
```

CLI читает один локальный JSON до 4 MiB и возвращает `{precursor, botScoreDrift}`. Он не обращается в Cloudflare, не включает Precursor и не отправляет трафик. Входной envelope `{precursor, before, after, threshold}` — **схема SEO Recipes для нормализованного evidence**. Статьи описывают dashboard; новый API endpoint, GraphQL dataset или Logpush field для outcomes здесь не предполагаются. Данные собственной зоны нужно перенести из доступного представления с сохранением контекста и способа получения.

У `precursor` сохраняются `zoneRef`, `population: "requests"`, `completePopulation`, `view`, `filterRevision`, `timezone: "UTC"`, `window.start/end`, `capturedAt`, `policy` и четыре `counts`. `analyzePrecursor()` валидирует неотрицательные целые счётчики, timezone-aware даты и окно внутри семи дней относительно `capturedAt`. Флаг полной популяции должен подтверждаться источником; его нельзя выставлять только ради зелёного отчёта. `view: "filtered_paths"` сохраняет counts, но не проходит проверку zone-level знаменателей. Результат — `COMPLETE_REQUEST_SNAPSHOT` либо `UNKNOWN`, действие всегда `REPORT_ONLY`.

Часть `botScoreDrift` использует отдельный фиксированный корпус: [методика после retirement legacy AD](../../hosting/testing/cloudflare-waf-regression-testing.md). Его scores и labels нельзя подставлять вместо outcome counts. Fixture полностью синтетический; реальные графики, доступность данных конкретной зоны и эффекты policy — **NOTRUN**. Совместный offline-корпус Precursor/model drift содержит **56 прошедших тестов**.

## Квалификация перед изменением interstitial rules

По [документации Precursor](https://developers.cloudflare.com/cloudflare-challenges/precursor/) Monitor собирает сигналы без их влияния на bot score и clearance; Armed может влиять на оба. **Show Interstitial — отдельная настройка и работает в обоих режимах.** Поэтому Monitor с включённым показом не означает отсутствия пользовательского challenge. API без браузера или cookies также нуждается в отдельной проверке. Не смешивайте изменение режима, interstitial rules и bot-score thresholds в одном эксперименте.

| Сценарий | Evidence и критерий |
| --- | --- |
| Публичные HTML, SSR/hydration, CSS/JS | Ожидаемые body/selector, title/canonical/robots, отсутствие challenge вместо контента; [Browser Run baseline](../../hosting/testing/cloudflare-browser-run-seo-audit.md) |
| robots.txt, sitemap, поиск и JSON API | Код и формат тела по контракту; HTML interstitial при HTTP 200 не считается успешным JSON |
| Браузер с валидной сессией и новая сессия | Раздельные observations; не выводить unique users из количества запросов |
| Server-to-server и browser fetch без cookies | Проверить реальные клиентские условия и согласованный маршрут; отсутствие interstitial не отменяет авторизацию API |
| Одинаковые UTC-окна до/после policy | Все четыре counts, filters, revision; изменение состава трафика ограничивает причинный вывод |
| Пустые counts, missing field, неполные top paths, окно вне retention | `UNKNOWN` или `null` rate; не генерировать baseline |

Для approved staging-пилота сначала сохраните текущую policy и ожидаемый результат приложения, затем изменяйте одну настройку и повторяйте корпус. Оценивайте friction на нужных путях вместе с фактическими Security Events и origin-логами. `Failed` не является самостоятельным основанием блокировать посетителя, `Suppressed` — автоматически включать показ, а `Passed` — доказательством подлинности Googlebot. Никакого автоматического повышения порога или изменения WAF из результата CLI нет.

## Связанные работы и источники

- [Аналитическая задача #226](https://github.com/ichinya/seo_recipes/issues/226) сохраняется; рецепты и fixtures развиваются в [PR #259](https://github.com/ichinya/seo_recipes/pull/259) без дублирующего issue.
- [Precursor outcome charts, 18.12.2026](https://developers.cloudflare.com/changelog/post/2026-12-18-precursor-interstitial-analytics/).
- [Precursor: режимы, interstitial и API](https://developers.cloudflare.com/cloudflare-challenges/precursor/).
- [Cloudflare WAF: regression и model drift](../../hosting/testing/cloudflare-waf-regression-testing.md).
