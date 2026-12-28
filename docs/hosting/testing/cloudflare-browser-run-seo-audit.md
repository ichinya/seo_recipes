---
title: "Cloudflare Browser Run: параллельный SEO-аудит после деплоя"
description: "CDP SEO-инварианты и managed crawl с ownedZoneCrawl: ограниченный пилот, checkpoint, полнота результатов и нагрузка на origin"
icon: fa-solid fa-vial
category: Хостинг
tag: [SEO, Тестирование, Cloudflare, Browser Run, Puppeteer, CDP, CI/CD]
---

# Cloudflare Browser Run: параллельный SEO-аудит после деплоя

Рецепт подготовлен **30 сентября 2026 года**, дополнен **20 декабря** REST-адаптером managed crawl и проверкой SEO-инвариантов. Он собирает технические признаки заранее согласованных страниц после релиза. Результат сравнения относится к заданному baseline, а не к универсальной «оценке SEO».

## Что изменилось 29 сентября

Cloudflare [разрешила несколько одновременных подключений к одной Browser Run session](https://developers.cloudflare.com/changelog/post/2026-09-29-concurrent-session-connections/). Каждому `puppeteer.connect()` соответствует отдельное CDP-соединение. Это полезно для независимых исполнителей, использующих один браузер. Параллельные вкладки сами по себе не являются новой возможностью этого релиза.

Для concurrent connections достаточно `@cloudflare/puppeteer >= 1.1.0`. **В нашем примере используется 1.4.0**, поскольку [hostname guardrails требуют 1.4.0 или новее](https://developers.cloudflare.com/browser-run/features/guardrails/). Это две разные границы совместимости.

Пример создаёт собственную сессию на один небольшой пакет заданий: два независимых CDP-клиента одновременно, новый browser context для каждого URL. Он демонстрирует новый способ подключения внутри одного Worker, **не реализует распределённый пул между несколькими Workers**.

## Что именно проверяется

| Наблюдение | Что сохраняет пример | Что нельзя заключить автоматически |
| --- | --- | --- |
| Документ | HTTP-статус, Content-Type, итоговый URL | HTTP 200 не доказывает, что вместо страницы не показана заглушка |
| Метаданные | Rendered title, число canonical и их цели | Найденный canonical не является выбранным Google canonical |
| Директивы | `X-Robots-Tag`, meta robots и googlebot | Не вычисляется полный effective policy с учётом всех user-agent директив |
| DOM | Количество H1 и ссылок | Не проверяется качество текста и работоспособность каждой ссылки |
| Runtime | Счётчики page errors и failed requests | Неудачный запрос аналитики не обязательно ломает контент |
| Сбор данных | Этап отказа, cleanup, закрытие браузера | `collected` означает «данные собраны», не «страница прошла SEO-аудит» |

Для проверки исходного HTML, полной redirect chain, `robots.txt`, sitemap, индексации и ссылочных ответов нужны отдельные проверки. Этот минимальный пример их не реализует. Не выдавайте запуск обычного браузера за точную эмуляцию Googlebot.

## Исходники и устройство примера

Код находится в [scripts/browser-run-seo-audit](https://github.com/ichinya/seo_recipes/tree/main/scripts/browser-run-seo-audit):

- `audit.mjs` — проверка конфигурации, ограниченная параллельность, сбор признаков и cleanup;
- `index.mjs` — Worker с `scheduled`-обработчиком и сохранением JSON в приватный R2;
- `audit.test.mjs` — offline-тесты на подставном CDP-клиенте;
- `crawl.mjs`, `crawl-cli.mjs` — отдельный REST-клиент managed crawl, ограниченный сбор результатов и приватный checkpoint;
- `crawl.config.example.json`, `crawl-2026-12-20.json`, `crawl.test.mjs` — конфигурация пилота, синтетические ответы API и регрессия;
- `wrangler.example.json` — конфигурация без расписания и с выключенным аудитом.

```text
1–10 согласованных путей одного сайта
    → владелец пакета запускает один браузер с hostname allowlist
    → два потребителя независимо подключаются по CDP
    → каждый URL получает новый context
    → ответ документа + ожидание готовности + DOM
    → context.close() → client.disconnect()
    → все потребители завершены → владелец закрывает браузер
    → JSON в приватном REPORTS bucket
```

Отдельные contexts разделяют cookies и storage. По [документации повторного использования сессий](https://developers.cloudflare.com/browser-run/features/reuse-sessions/) обычный клиент должен отключиться через `disconnect()`, а не останавливать общий браузер. В примере `close()` вызывает только владелец пакета, когда все потребители завершились. Даже ошибка `context.close()` не отменяет попытку `disconnect()`.

Contexts не являются отдельными браузерными процессами или защитой от недоверенного клиента с доступом к browser-wide CDP. Не смешивайте в одной сессии разные доверительные контуры. Для нескольких Workers нужны координатор, квоты и атомарное получение слота; счётчик contexts, прочитанный перед запуском, сам по себе не устраняет гонку.

## Запуск: сначала offline, затем отдельное тестовое окружение

Из рабочей копии репозитория:

```bash
cd scripts/browser-run-seo-audit
node --test audit.test.mjs crawl.test.mjs crawl-cli.test.mjs
```

Для этих тестов не нужны npm-зависимости, Cloudflare credentials или доступ к сайтам. Они проверяют логику кода на fixtures, не настоящий браузер.

Для интеграционной проверки скопируйте каталог в **отдельный Worker-проект**. Установочные команды меняют только этот проект, не зависимости SEO Recipes:

```bash
npm install
npm install --save-dev --save-exact wrangler@4
cp wrangler.example.json wrangler.json
```

Зафиксируйте полученные `package.json` и lockfile перед CI. В поставляемом примере lockfile не создан: установка SDK и Wrangler при подготовке материала не выполнялась. Версия Puppeteer в `package.json` закреплена как `1.4.0`; версию Wrangler выберите, проверьте и закрепите в своём окружении.

В `wrangler.json` уже указаны `nodejs_compat` и `compatibility_date: "2026-09-30"`. Настройте собственный непубличный R2 bucket для `REPORTS`; не включайте для него публичный домен или `r2.dev`. Задайте срок хранения отчётов. R2 и Browser Run должны быть доступны в выбранном аккаунте; создание ресурсов и деплой здесь не выполняются.

`AUDIT_CONFIG` — JSON-строка в переменной Worker. После разбора она имеет такую форму:

```json
{
  "origin": "https://example.com",
  "paths": ["/", "/docs/"],
  "assetHosts": [],
  "readySelector": "[data-seo-ready]",
  "contentMarker": "Public fixture content"
}
```

Замените примерный домен и пути на **собственный разрешённый сайт**. Список можно подготовить из своего sitemap, но извлечение sitemap в код не включено. Ограничение — 10 входных путей и два потребителя. Query, fragment, credentials, IP-literals и переход на другой origin в конфигурации не принимаются. IDN-домены, в том числе `.рф`, поддерживаются: origin и asset-hostnames нормализуются через WHATWG URL в ASCII/Punycode до проверки DNS-меток и удаления дублей. Проверяются длины имени и меток; локальные имена, wildcard и URL вместо asset-hostname отклоняются. Это не универсальная защита от SSRF: конфигурация должна оставаться доверенной, а DNS и содержимое разрешённых доменов — под контролем оператора.

`readySelector` должен обозначать готовность важных данных приложения. Приложение выставляет `[data-seo-ready]` после обновления контента и метаданных; само наличие селектора не доказывает правильность hydration. `contentMarker` замените ожидаемым публичным текстом страницы. Отсутствие selector даёт `failed` на этапе `ready-selector`, несовпадение текста — `content-marker`. Без настроенного текста проверка SEO-инвариантов возвращает UNKNOWN. Навигация ограничена 15 секундами, ожидание selector — 5 секундами; это не жёсткий общий deadline всех CDP-операций.

Аудит изначально выключен (`AUDIT_ENABLED: "false"`), HTTP-обработчик всегда отвечает 404, Cron Triggers отсутствуют. Включайте `AUDIT_ENABLED: "true"` только для отдельного теста после настройки доменов и хранилища. Для локального вызова scheduled handler используется [тестирование Cron Triggers](https://developers.cloudflare.com/workers/configuration/cron-triggers/#test-cron-triggers-locally):

```bash
npx wrangler dev
# В другом терминале, адрес локального dev-сервера:
curl --fail 'http://localhost:8787/cdn-cgi/local/scheduled?format=json'
```

Для проверки именно удалённой возможности нескольких соединений настройте browser binding с `"remote": true` по [руководству reuse sessions](https://developers.cloudflare.com/browser-run/features/reuse-sessions/). Такой запуск обращается к реальному Browser Run и расходует квоту; R2 при локальном запуске имеет свои отдельные настройки local/remote. Не считайте локальную эмуляцию подтверждением cloud-интеграции. В рамках статьи scheduled handler, R2 и удалённый браузер **не запускались**.

После теста выключите аудит. Production-расписание, защита от перекрывающихся пакетов и автоматическая отправка отчёта в PR остаются отдельной интеграцией. Локальный лимит два не ограничивает суммарный параллелизм нескольких одновременно запущенных пакетов.

## Сетевые ограничения и данные отчёта

Guardrails задаются при запуске сессии и ограничивают **HTTP/HTTPS по hostname**, не по пути или HTTP-методу. Пример всегда передаёт явный непустой allowlist: origin и выбранные точные asset-hostnames. Wildcards и автоматически расширяемые наборы CDN не используются. При заблокированном ресурсе проверьте необходимость домена, а не снимайте защиту целиком.

Hostname guardrails не заменяют авторизацию и контроль иных протоколов. Даже без кликов JavaScript страницы может отправлять запросы и менять состояние сервиса; выбирайте публичные безопасные страницы либо disposable staging. Не передавайте этому примеру сессии администратора, SQL/Cloud API credentials или приватные пользовательские данные.

Отчёт не содержит полные HTML, скриншоты, cookies и тела console messages. Из URL удаляются query и fragment, наличие отмечается флагами. Если canonical использует query-параметры, проверяйте их отдельно в защищённом окружении: редактирование отчёта преднамеренно не сохраняет такие значения. Canonical разбирается целиком до сокращения: даже после длинного пути сохраняются корректные `hasQuery` и `hasFragment`, но сами параметры в отчёт не попадают. Если очищенный URL длиннее 1024 символов, возвращается `truncated: true`; отсутствие этого поля означает, что URL не сокращался. Сокращённую цель нельзя считать полным адресом при сравнении canonical. Пустой `href` canonical не подменяется self-canonical. Title и пути всё равно могут содержать чувствительные данные — отчёты должны оставаться приватными.

Запуск не обходит CAPTCHA и WAF. Учитывайте [правила сайта, robots.txt и особенности методов Browser Run](https://developers.cloudflare.com/browser-run/reference/robots-txt/); custom Puppeteer-навигация не реализует собственный robots-parser. При отказе доступа выясните причину и согласуйте проверку, не отключайте защиту рабочего сайта для всех посетителей.

## Как читать и сравнивать JSON

Сначала проверьте `browserClosed`, затем `state` и `cleanup` каждой страницы. `failed` и `skipped` нельзя превращать в нулевые значения метрик. При HTTP-ошибке или неожиданном origin данные DOM не объявляются собранными. Ошибка очистки также делает результат неполным.

После `goto()` код сверяет основной запрос и ответ, изменения main frame и URL документа до и после чтения DOM. JavaScript-редирект, перезагрузка по тому же URL или смена маршрута во время сбора дают `state: "failed"`, `stage: "document-changed"` без смешанных HTTP-заголовков и DOM. Даже незавершённый новый запрос делает образец неполным. HTTP-редиректы, завершённые самим `goto()`, допустимы, если его итоговый ответ соответствует читаемому документу. Навигация iframe и загрузка ресурсов не считаются сменой главного документа. Это консервативная проверка согласованности, не автоматическое следование цепочке клиентских переходов; новую страницу проверяйте отдельным согласованным запуском.

Для регрессии сравнивайте одинаковый набор URL, готовность приложения и условия запуска до/после релиза. Отдельно рассматривайте исчезновение title, изменение canonical, неожиданные директивы индексации и ошибки основного приложения. Дополнение 20 декабря отбрасывает `cf-mitigated: challenge` и `guardrails` даже при HTTP 200. Ответ без такого заголовка всё ещё требует ожидаемого контента и selector: форма входа может вернуть обычный 200. Сохраняйте commit SHA деплоя во внешнем журнале, не делайте причинный вывод по одному совпадению времени.

Для оценки экономии измерьте исходный вариант и shared-session вариант на том же наборе страниц: число launches, полное время, долю неполных результатов и оплачиваемое использование. Не обещайте пропорциональное ускорение или снижение счёта: страницы конкурируют за ресурсы браузера. [Лимиты](https://developers.cloudflare.com/browser-run/limits/) и [тарификацию](https://developers.cloudflare.com/browser-run/pricing/) проверяйте для своего плана, с учётом Workers, хранения и очередей, если они используются.

## Альтернатива для большого сайта: managed crawl и Queues

Это **отдельный вариант архитектуры**, не функция приведённого Worker. [Managed `/crawl`](https://developers.cloudflare.com/browser-run/quick-actions/crawl-endpoint/) сам обнаруживает страницы и возвращает результаты задания. С **25 сентября** для crawl jobs доступны события `crawl.started`, `crawl.updated`, `crawl.finished` в Cloudflare Queues; источник — [журнал Browser Run](https://developers.cloudflare.com/changelog/product/browser-run/) и [схемы событий](https://developers.cloudflare.com/queues/event-subscriptions/events-schemas/#browser-run).

```text
managed /crawl → crawl.finished → Queue consumer
    → проверить свой job/account и итоговый статус
    → получить результаты задания
    → сопоставить с baseline → приватный отчёт
```

Подписка имеет account-level охват: фильтруйте задания проекта, а не обрабатывайте всё как один аудит. Consumer должен выдерживать повторы, сохранять прогресс и не считать событие `finished` доказательством успешной обработки каждой страницы. REST-адаптер ниже реализует ограниченные polling и пагинацию. Queue consumer, доставка событий, DLQ и координация нескольких исполнителей в него не включены. Событие lifecycle не следует считать полным HTML-отчётом.

**Обычный `page.goto()` в нашем примере не создаёт managed crawl job и не публикует эти события автоматически.** Для custom-аудита публикацию собственных сообщений в очередь нужно реализовать явно.

## Managed crawl с ownedZoneCrawl — 20 декабря

[Релиз 18 декабря](https://developers.cloudflare.com/changelog/post/2026-12-18-crawl-owned-zones/) добавил `ownedZoneCrawl: true` для обхода собственных зон. Это параметр POST `/accounts/{account_id}/browser-run/crawl`; передавать его в `puppeteer.launch()`, `connect()` или `page.goto()` нельзя. `Allow`/`Disallow`, Content Signals и защита сайта сохраняют действие.

По [контракту `/crawl`](https://developers.cloudflare.com/browser-run/quick-actions/crawl-endpoint/#crawl-your-own-site-faster), стартовый hostname должен принадлежать активной зоне того же аккаунта; подходят также его hostnames `workers.dev`. Отказ владения даёт 400, недоступная проверка — 503 с `Retry-After`. Обход начинается с двух одновременных страниц и адаптивно растёт до десяти. Задания аккаунта к одному сайту делят этот параллелизм. `5xx`/timeout снижают темп; origin 429 вызывает паузу по `Retry-After`, максимум час. Владелец зоны не получает обход WAF или CAPTCHA.

`approvedOrigin` в локальном JSON фиксирует разрешённый оператором сайт; это не доказательство владения аккаунтом. Новый hostname, включая redirect target, Cloudflare проверяет отдельно. Owned-zone User-Agent позволяет выделить обращения в логах, но строка User-Agent не удостоверяет Googlebot или право на исключение из WAF.

### Команды и восстановление задания

Для проверки кода и плана из корня репозитория не нужны credentials:

```bash
node --test scripts/browser-run-seo-audit/audit.test.mjs scripts/browser-run-seo-audit/crawl.test.mjs scripts/browser-run-seo-audit/crawl-cli.test.mjs
node scripts/browser-run-seo-audit/crawl-cli.mjs plan scripts/browser-run-seo-audit/crawl.config.example.json
```

Для отдельного разрешённого live-пилота подготовьте `crawl.local.json` из примера и приватный путь checkpoint вне публикуемых артефактов. В окружении нужны `SEO_CRAWL_ACCOUNT_ID` и `SEO_CRAWL_API_TOKEN` с разрешением [Browser Run — Edit](https://developers.cloudflare.com/browser-run/quick-actions/crawl-endpoint/). Секреты в JSON не записываются.

| Команда после `node scripts/browser-run-seo-audit/crawl-cli.mjs` | Действие |
| --- | --- |
| `plan crawl.local.json` | Валидирует и печатает план без сети и чтения credentials |
| `start crawl.local.json crawl-state.private.json` | Один POST; предварительно создаёт checkpoint через `wx` с правами 0600, сохраняет полученный job ID до polling |
| `resume crawl.local.json crawl-state.private.json` | Читает тот же job через GET; сверяет аккаунт и исходный request, не создаёт новый job |
| `cancel crawl.local.json crawl-state.private.json` | Один явный DELETE; `cancel_requested` означает запрос отмены, итог проверяется последующим `resume` |

При `submission_started` без job ID или `submission_unknown` не удаляйте checkpoint ради повторного `start`: сначала выясните, создалось ли задание. Автоматического повторного POST, переключения `ownedZoneCrawl` в `false` или повтора по `Retry-After` нет. Сбой записи следующего checkpoint оставляет предыдущий файл; проверяйте также приватный файл `.next`, прежде чем восстанавливать состояние.

Пример начинает с `limit: 10`, `depth: 2`, `source: "links"`, `maxAge: 0`, `render: true`. Локально допустимы до 100 страниц и глубина 0–3. Запрос фиксирует HTML, `crawlPurposes: ["search"]`, `contentUse: "reference"`, выключенные external links/subdomains. Это границы нашего пилота; HTML/JS и редиректы страницы всё равно требуют доверенного сайта.

По умолчанию сбор ограничен 5 status polls, 10 страницами результатов, 100 записями, 1 MiB на ответ, 10 секундами на запрос и 30 секундами на запуск коллектора. `resume_required` сохраняет частичный результат. **Локальный timeout не отменяет удалённое задание и не прекращает расход квоты.** Нужны явная отмена и проверка terminal status.

`coverage: COMPLETE` относится к полученным записям. По [схеме GET](https://developers.cloudflare.com/api/browser-run/crawl/methods/get/) skipped-записи входят в `records`, но исключены из `total`/`finished`; проверяется `total + skipped`, стабильность счётчиков и окончание pagination. Неизвестный outcome и page errors требуют разбора. Сборщик сохраняет URL-исходы и robots diagnostics без HTML; его `seoVerdict` всегда `NOT_EVALUATED`. HTTP 200 и `completed` не заменяют DOM-проверку.

### SEO-инварианты и нагрузка на origin

`reviewSeoInvariants(page, expected)` из `audit.mjs` применяется к результату CDP-аудита с заданным `contentMarker`. Он сравнивает точный title, ровно один непустой canonical, meta robots/googlebot и `X-Robots-Tag`. Canonical с query, fragment или усечённым URL даёт UNKNOWN. Это сравнение baseline; выбранный Google canonical и полный effective robots policy оно не вычисляет.

```js
import { readFileSync } from 'node:fs';
import { reviewSeoInvariants } from './scripts/browser-run-seo-audit/audit.mjs';

const report = JSON.parse(readFileSync('report.private.json', 'utf8'));
const expected = {
  title: 'Публичная страница', canonical: 'https://site.example/',
  robots: ['index', 'follow'], googlebot: [], xRobotsTag: ''
};
// report — приватный JSON именно CDP-аудита; ожидания задаются до запуска.
const page = report.pages.find(item => item.requested?.url === expected.canonical);
const result = reviewSeoInvariants(page, expected);
```

| Квалификационный случай | Что сопоставить |
| --- | --- |
| SSR и страница после hydration | Тот же public content marker, title/canonical и readiness; baseline до/после деплоя |
| Новый `noindex`, дублированный или изменившийся canonical | FAIL сравнения; отсутствие ожидаемых данных сохраняет UNKNOWN |
| HTTP redirect, client redirect, same-URL reload | Разрешённый итоговый URL и согласованность ответа с DOM; полную HTTP-цепочку проверить отдельно |
| 200 с challenge, заглушкой либо сломанным основным контентом | Не принимать как PASS; проверить заголовки, marker и runtime errors |
| `ownedZoneCrawl: false` / `true` на одном разрешённом корпусе | Сохранить одинаковые render/cache/depth; измерить p50/p95, CPU origin, concurrency, 429/5xx и browser seconds |
| Два задания аккаунта к тому же сайту | Измерить общий параллелизм и нагрузку; не ожидать отдельного лимита десять для каждого |
| Контролируемые origin 429, 5xx и timeout на staging | Наблюдать backoff по origin-логам; локальные fixtures не проверяют планировщик Cloudflare |
| Запрещённый robots/Content Signal, чужая стартовая зона, внешний redirect | Сохранить отказ/исход и scope; не включать автоматический fallback или широкое WAF-исключение |

Все remote-пункты матрицы — **NOTRUN**. Offline fixtures выполняют настоящую логику коллектора и сравнения на подставных API/CDP-ответах. Они не подтверждают origin throughput, скорость managed crawl, рендеринг Chromium или идентичность поискового робота.

Проверка 20 декабря: **97 offline-тестов** — 41 CDP/SEO, 50 managed crawl и 6 CLI integration. CLI cases запускают настоящую команду с подставным API: checkpoint до POST/GET, повторный start, resume, неоднозначная отправка и cancel. Сетевые обращения в Cloudflare из этих тестов не выполняются.

## Проверки примера и границы готовности

Offline-тесты проверяют конфигурацию до расходования квоты, URL-redaction, лимит параллельности, отдельный context на URL, порядок cleanup, ошибки connect/context/navigation/readiness, отказ закрытия, HTTP/non-HTML/redirect и пустой canonical. Дополнение **1 октября 2026 года**: 30 offline-тестов проходят, включая IDN, длинный canonical, клиентские переходы и same-URL reload до завершения `goto()`, во время ожидания и чтения DOM. Тестовая среда исполняет настоящий callback извлечения на минимальном DOM в отдельном контексте Node.js, а не возвращает заранее подготовленные метаданные. Используется подставной CDP-клиент: это не проверка сетевой изоляции настоящего Chromium и не тест rendering.

Перед внедрением отдельно проверьте установку зависимостей и bundle, remote binding, отказ запрещённого hostname, недоступность ready selector, запись в приватное хранилище, лимиты и закрытие сессии в dashboard. Не подключайте автоматический release gate до этой интеграционной проверки.

## Связанные материалы

- [Chrome DevTools MCP](./chrome-devtools-mcp.md)
- [Canonical и дубли](../../info/search_optimization/canonicalization.md)
- [Журнал обновлений Google Search](../../info/google/search-ranking-updates-2026.md)

Документация Cloudflare использована как источник возможностей API и версий. Схема ограниченного аудита, код и checklist — пример SEO Recipes, не гарантия поддержки или SLA Cloudflare.

## Эксперимент 5 декабря — Kitesurf vs Chromium

[Changelog 4 декабря](https://developers.cloudflare.com/changelog/post/2026-12-04-kitesurf-updates/): обновлены WebMCP, upgrade Custom Elements включая Shadow DOM, CSS-рендеринг, responsive images и состояние Playwright. WPT subtests 90,53% по данным поставщика — не доля корректных сайтов и не эквивалентность Googlebot.

На одинаковых локальных fixtures и доверенных тестовых URL зафиксировать версии движков, viewport, locale, media settings, timeout, сеть и одинаковое состояние сессии без секретов. Выполнить раздельные прогоны cold/warm, сравнить итоговый DOM, title, robots, canonical, видимый текст, ссылки, selected image URL, геометрию, ошибки и p50/p95 времени. Fixtures: Custom Elements, Shadow DOM, responsive picture/sizes, CSS grid и hover navigation, dark mode, SSR/hydration, WebMCP waitForToolsUntil и toolactivated/toolcancel. Не исполнять consequential tools: только регистрация и безопасные mock events. Сохранять несовпадения как evidence; неподдерживаемая возможность = UNKNOWN, не PASS. Chromium — контрольный браузер, не точная копия Googlebot. При расхождениях направлять аудит в Chromium, не публиковать ложные SEO-ошибки. Не дублировать Vue SSR-рецепт из PR #242. Реальные Kitesurf/Chromium прогоны NOTRUN.
