---
title: Cloudflare Workers Fetch Redirect Security
description: Запрет редиректов в запросах с credentials, проверка compatibility flag и отдельный SEO-аудит цепочек
icon: fa-solid fa-shield-halved
category: Хостинг
tag: [Cloudflare, Workers, Fetch, Безопасность, Редиректы, SEO, Тестирование]
---

# Cloudflare Workers: безопасность fetch и аудит редиректов

**Документация проверена 30 ноября 2026 года.** [Анонс Cloudflare от 28 ноября](https://developers.cloudflare.com/changelog/post/2026-11-28-fetch-redirect-error/) добавляет поддержку `redirect: "error"`. Для запросов с секретами этот режим останавливает выполнение при редиректе. Для исследования цепочек нужен отдельный режим `manual`, в котором каждый следующий URL проверяется до запроса.

| Задача | Режим | Действие при редиректе |
| --- | --- | --- |
| Вызов API с credentials, обмен токена, подписанный webhook | `error` | Отказ без обращения к адресу из `Location` |
| Аудит публичных SEO-редиректов | `manual` | Записать шаг, проверить адрес и только затем продолжить |
| Автоматическое следование | `follow` | Runtime сам выполняет переходы; этот режим не используется в примерах ниже |

## 1. Включить поддержку без смены всей модели совместимости

Согласно [таблице compatibility flags](https://developers.cloudflare.com/workers/configuration/compatibility-flags/#reject-redirects-in-fetch), при `compatibility_date` с **22 декабря 2026 года** поддержка включена по умолчанию. На более ранних датах её включает `fetch_redirect_error`. Обратный флаг — `no_fetch_redirect_error`.

В существующем `wrangler.jsonc` сохраните проверенную `compatibility_date` и остальные флаги; добавьте `fetch_redirect_error` в имеющийся массив. Не заменяйте конфигурацию целиком. Для изолированного тестового Worker пример выглядит так:

```json
{
  "compatibility_date": "2026-07-01",
  "compatibility_flags": ["fetch_redirect_error"]
}
```

Это фрагмент настроек, не полный deploy-конфиг. Не устанавливайте будущую дату ради одной функции. На среде, которая не знает флаг, сначала нужен поддерживающий runtime/toolchain.

**Флаг включает поддержку режима, но не делает `error` значением по умолчанию.** `fetch(url)` и `new Request(url)` используют `follow`; при передаче существующего `Request` его режим наследуется, если его явно не переопределить. Входящий запрос Worker имеет режим `manual`. Поэтому на защищённом исходящем вызове указывайте `redirect: "error"` явно.

Без поддержки `new Request(url, { redirect: "error" })` сразу бросает `TypeError`, а `fetch(url, { redirect: "error" })` отклоняется **до первого сетевого запроса**. Одного пойманного исключения недостаточно для успешного теста защиты: нужен положительный HTTP 200-контроль и счётчик обращений к первому origin.

## 2. Ограничить передачу credentials

[Документация Request](https://developers.cloudflare.com/workers/runtime-apis/request/#properties) предупреждает: при `follow` заголовки `Cookie`, `X-API-Key` и прикладные секреты могут перейти на другой origin. Отдельный `strip_authorization_on_cross_origin_redirect`, включённый по умолчанию с даты совместимости 1 сентября 2025 года, удаляет `Authorization` при смене origin; это не защищает остальные заголовки или переход в пределах того же origin.

Пример ниже — фрагмент серверного кода уже авторизованной операции, не публичный proxy endpoint. Адрес фиксирован конфигурацией приложения; заголовки создаются заново, секрет берётся из binding. Входящие `request.headers`, cookies и URL сюда не копируются.

```js
async function readPrivateStatus(env) {
  return fetch("https://api.example.com/v1/status", {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${env.UPSTREAM_TOKEN}`,
    },
    redirect: "error",
    signal: AbortSignal.timeout(10_000),
  });
}
```

Замените пример своим доверенным endpoint. Для адресов из пользовательских данных нужна проверка **первого** URL и сетевого назначения: `error` блокирует последующие переходы, но первый запрос с секретом всё равно отправляется. Настройка `credentials: "omit"` не заменяет отказ от вручную заданных секретных заголовков.

Первоначальный POST или webhook уже мог выполнить операцию на origin. `redirect: "error"` не откатывает её; повторять запрос после ошибки можно только с предусмотренной защитой от дублей, например с ключом идемпотентности по контракту API.

Вызывающий код отдельно проверяет HTTP-статус и формат ответа. HTTP 401/403/500 сами по себе не становятся исключением `fetch`. В `catch` не запускайте повторный запрос с `follow` или запрос по `Location`. Не записывайте токены, подписанные URL, тела ответов и текст сетевой ошибки в публичный лог. `TypeError` возможен при ошибке сети или конфигурации, поэтому не подписывайте любое такое исключение как «редирект заблокирован».

## 3. Проверить HTTP-коды и отсутствие второго запроса

Подготовьте два управляемых тестовых origin: A отдаёт нужный код, B принимает возможный переход. Для same-origin сценария цель — отдельный маршрут A. Оба ведут счётчики по уникальному ID теста; используйте только синтетические `Authorization`, `Cookie` и `X-API-Key`.

Для каждого кода редиректа выполните GET и POST, абсолютный same-origin и cross-origin `Location`, затем вариант без `Location`. POST содержит безвредное тестовое тело. Для контроля `304` также добавьте `Location`: он не должен превратить ответ в переход.

| Ответ первого origin | `redirect: "error"` при включённом флаге | Первый origin / цель |
| --- | --- | --- |
| 200 | Обычный ответ; обязательный положительный контроль | 1 / 0 |
| 301 Moved Permanently | `TypeError`, даже без `Location` | 1 / 0 |
| 302 Found | `TypeError`, даже без `Location` | 1 / 0 |
| 303 See Other | `TypeError`, даже без `Location` | 1 / 0 |
| 307 Temporary Redirect | `TypeError`, даже без `Location` | 1 / 0 |
| 308 Permanent Redirect | `TypeError`, даже без `Location` | 1 / 0 |
| 304 Not Modified | Ответ со статусом 304, без перехода | 1 / 0 |
| 200 при отключённой поддержке `error` | `TypeError` до сети; это отрицательный контроль конфигурации | 0 / 0 |

`304` — ответ условного запроса, а не перенаправление. Его `response.ok` равен `false`, потому что это не 2xx; это не ошибка поддержки режима. Проверяйте полученный статус. Тесты без `Location` защищают от реализации, которая запрещает только переход, уже извлечённый из заголовка.

Для `error` до смены метода дело не доходит. Если сравниваете с `follow` на отдельном стенде без реальных секретов, учитывайте [Fetch Standard](https://fetch.spec.whatwg.org/#http-redirect-fetch): POST после 301/302 становится GET, 303 преобразует метод кроме GET/HEAD в GET, 307/308 сохраняют метод и тело. Проверка только итогового HTTP 200 не обнаружит нежелательную отправку запроса или изменение его семантики.

## 4. Запустить воспроизводимые проверки

Код находится в [scripts/workers-fetch-redirect-security](https://github.com/ichinya/seo_recipes/tree/main/scripts/workers-fetch-redirect-security). Наборы разделены:

- `audit.test.mjs` проверяет алгоритм аудита с подставленным транспортом. Cloudflare runtime в этих тестах не участвует.
- `runtime.test.mjs` использует настоящий Miniflare/workerd и два локальных HTTP-сервера со счётчиками. Проверяет флаг, коды, методы, `Location`, передачу `Request` и отсутствие обращения к цели. HTTP/loopback здесь разрешены только для изолированных фикстур.

Из корня репозитория, без установки зависимостей:

```bash
node --test scripts/workers-fetch-redirect-security/audit.test.mjs
```

Отдельная проверка Workers runtime:

```bash
cd scripts/workers-fetch-redirect-security
npm ci
npm run test:runtime
```

**Локальная проверка 31 декабря 2026 года.** На Node.js `v24.13.0` прошли 26 тестов аудитора. С Miniflare `5.20261217.1` и workerd `1.20261217.1` прошли обе группы проверок. При дате совместимости `2026-07-01` выполнены 14 сценариев без флага и 52 с флагом `fetch_redirect_error`. Для редиректов с флагом счётчики подтверждают одно обращение к исходному серверу и ноль обращений к цели.

Miniflare `5.20261217.1` требует `ws@8.23.1`. Для этой версии Miniflare в тестовом проекте через `overrides` закрепили `ws@8.23.4` с исправлениями [CVE-2026-162251](https://github.com/advisories/GHSA-25qv-j4h4-x525) и [CVE-2026-162252](https://github.com/advisories/GHSA-w7p6-25gg-jppr). После обновления Miniflare проверьте фактическую версию командой `npm ls ws` и повторите `npm audit` и тесты.

**Дополнение 1 января 2027 года.** Этот же lock-файл уже содержит исправление [CVE-2026-162250](https://github.com/websockets/ws/security/advisories/GHSA-8862-65x6-997w), опубликованной разработчиком 18 декабря. Проблема касается продолжения декомпрессии после превышения `maxPayload` при включённом `permessage-deflate`. Версия 8.23.4 закрывает диапазон ветки 8.x; для других установок ws нужны собственные границы 5.2.10, 6.2.9 и 7.5.16. [Аудитор зависимостей](./dependency-workspace-security.md) проверяет все найденные копии. Повторное обновление здесь не требуется. Тесты `fetch` не доказывают ограничение CPU или завершение декомпрессии WebSocket: отдельная runtime-проверка ws ещё не выполнена.

В конфигурации Miniflare 5 первый Worker выполняет тестируемый `fetch`. Второй пересылает каждый запрос через сетевую привязку workerd с разрешённым адресом `127.0.0.1/32` и режимом `manual`. Поэтому решение о переходе по `Location` остаётся за первым Worker. Оба HTTP-сервера слушают только локальный интерфейс. Если установленная версия workerd не знает флаг, набор завершается ошибкой `UNSUPPORTED_WORKERS_RUNTIME`.

## 5. Отдельный режим SEO-аудита цепочек

Для аудита используйте [audit.mjs](https://github.com/ichinya/seo_recipes/blob/main/scripts/workers-fetch-redirect-security/audit.mjs). Это библиотечная функция для оператора с заранее заданным списком своих доменов. Публичного HTTP endpoint, принимающего произвольный URL, пример не создаёт.

```js
import { auditRedirects } from "./scripts/workers-fetch-redirect-security/audit.mjs";

const report = await auditRedirects("http://example.com/old-page", {
  allowedOrigins: [
    "http://example.com",
    "https://example.com",
    "https://www.example.com",
  ],
  maxRedirects: 5,
  timeoutMs: 10_000,
});
console.log(JSON.stringify(report, null, 2));
```

Пример адресов замените своими. Для реального запроса требуется сетевой доступ. Каждый шаг выполняется методом GET с `redirect: "manual"`, новым набором несекретных заголовков и без переноса cookies, авторизации, тела или `Set-Cookie` предыдущего ответа. `HEAD` не используется как замена поведения GET.

Алгоритм проверяет первый URL и каждый новый адрес **до сети**. Относительный `Location` разрешается относительно текущего URL. Разрешены только явно перечисленные origins со стандартными портами; userinfo, IP literals, localhost и другие схемы отклоняются. Переход HTTP → HTTPS допускается при наличии обоих origins в списке; HTTPS → HTTP запрещён даже для разрешённого hostname.

Один deadline действует на всю цепочку. Для небольшого аудита `maxRedirects` ограничен диапазоном 0–20, `timeoutMs` — 1–60000 мс. После `maxRedirects` переходов новые запросы не выполняются: максимум `maxRedirects + 1` запросов. Фрагменты исключаются из сравнения URL для поиска циклов. Ответ без `Location`, запрещённая цель, цикл, 304, HTTP-ошибка и тайм-аут имеют отдельные причины остановки. Тела ответов не читаются, поток отменяется после получения заголовков.

Отчёт содержит `stop` и упорядоченный массив `chain` со статусами. В URL отчёта путь заменён на `/[redacted]`, query/fragment/userinfo удалены, чтобы ссылка с секретом не попала в общий лог. Для сопоставления конкретных страниц держите исходный список локально под собственными идентификаторами. Полные цепочки с путями можно собирать отдельно после проверки отсутствия секретов.

| Причина остановки | Как читать результат |
| --- | --- |
| `complete` | Получен конечный успешный HTTP-ответ; это ещё не проверка HTML, canonical или индексации |
| `not-modified` | Получен 304; автоматического перехода нет |
| `http-error` | Конечный ответ не является успешным; нужно проверить код |
| `missing-location` | Ответ имеет код редиректа, но адрес перехода отсутствует |
| `blocked` | Конфигурация или URL не соответствует политике; запрещённая цель не запрошена |
| `loop` / `hop-limit` | Обнаружен цикл или исчерпан лимит переходов |
| `timeout` / `network-error` | Цепочка не завершена; результат не выдаётся за успешный аудит |

Allowlist должен содержать только доверенные управляемые домены. Он не заменяет проверку DNS и ограничение исходящей сети против DNS rebinding. Для аудита произвольного интернета нужен отдельный сервис с контролем сетевого назначения каждого соединения; этот пример на такую задачу не рассчитан. Browser `fetch` в режиме `manual` может скрыть ответ как `opaqueredirect`, поэтому браузерный запуск не заменяет проверку в Workers.

Сопоставляйте конечный публичный URL с [canonical](../../info/search_optimization/canonicalization.md), [браузерным SEO-аудитом](./cloudflare-browser-run-seo-audit.md), robots и sitemap отдельно. Защищённый режим `error` остаётся самостоятельным: не переключайте его на аудит в обработчике ошибки API-вызова.

## Источники и границы проверки

- [Cloudflare: Reject redirects in Workers fetch requests, 28.11.2026](https://developers.cloudflare.com/changelog/post/2026-11-28-fetch-redirect-error/).
- [Compatibility flags: Reject redirects in fetch](https://developers.cloudflare.com/workers/configuration/compatibility-flags/#reject-redirects-in-fetch).
- [Request: headers и redirect handling](https://developers.cloudflare.com/workers/runtime-apis/request/#redirect-handling).
- [WHATWG Fetch: HTTP-redirect fetch](https://fetch.spec.whatwg.org/#http-redirect-fetch).

Проверка ограничена локальным workerd и тестовыми HTTP-серверами. Изменения Cloudflare zones, развёртывание Workers, вызовы клиентских API и живой SEO-аудит не выполнялись. См. также [регрессионные проверки WAF и multipart](./cloudflare-waf-regression-testing.md).
