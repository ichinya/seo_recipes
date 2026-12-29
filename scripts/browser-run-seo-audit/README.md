# Browser Run: CDP audit and managed crawl pilot

Проверено **20 декабря 2026 года**, Node.js **v24.24.0**. Код продолжает PR #259 и #226. Managed crawl и CDP audit — два отдельных способа получения evidence; один не запускает другой автоматически.

## Offline regression

Из корня репозитория:

```bash
node --test scripts/browser-run-seo-audit/*.test.mjs
node scripts/browser-run-seo-audit/crawl-cli.mjs plan scripts/browser-run-seo-audit/crawl.config.example.json
```

**97/97 PASS**: 41 CDP checks, 50 managed-crawl checks и 6 проверок настоящего CLI в дочернем процессе. В CDP mock исполняется настоящий callback чтения DOM. REST tests внедряют fake `fetch`; CLI tests подменяют сеть до импорта команды и проверяют checkpoint до POST/GET, duplicate start, resume и cancel. Все остальные сетевые вызовы запрещены. План ничего не отправляет в Cloudflare, не читает credentials и не подтверждает ownership. Реальные Browser Run, origin, R2 и WAF проверки **NOTRUN**.

## Managed crawl: явный запуск и checkpoint

Файл состояния содержит идентификаторы задания и параметры обхода. Выберите каталог, доступный только оператору. На POSIX файл создаётся с правами `0600`. В Windows доступ зависит от ACL родительского каталога. Перед запуском проверьте, кому разрешено чтение. Локальный тест проверяет отсутствие широких разрешений для стандартных групп Windows в тестовом каталоге.

Скопируйте `crawl.config.example.json` в приватный каталог и замените `site.example` на свой согласованный HTTPS origin. `approvedOrigin` означает решение оператора о разрешённом сайте; право на `ownedZoneCrawl` проверяет Cloudflare по активной zone и аккаунту. REST payload содержит `ownedZoneCrawl`, `render`, фиксированные `formats: ["html"]`, `crawlPurposes: ["search"]`, `contentUse: "reference"`; ссылки на другие origins и subdomains выключены. Произвольные cookies, credentials и concurrency overrides не принимаются.

После проверки плана передайте через менеджер секретов переменные `SEO_CRAWL_ACCOUNT_ID` и `SEO_CRAWL_API_TOKEN` с правом Browser Run — Edit для выбранного аккаунта. Не вставляйте секреты в JSON, аргументы процесса и Git. Следующие команды являются операторской интеграцией и **создают/читают/отменяют реальное тарифицируемое задание**; при подготовке они не выполнялись:

```bash
node scripts/browser-run-seo-audit/crawl-cli.mjs start /private/pilot.json /private/pilot-state.json
node scripts/browser-run-seo-audit/crawl-cli.mjs resume /private/pilot.json /private/pilot-state.json
node scripts/browser-run-seo-audit/crawl-cli.mjs cancel /private/pilot.json /private/pilot-state.json
# Подтвердить terminal status после запроса отмены:
node scripts/browser-run-seo-audit/crawl-cli.mjs resume /private/pilot.json /private/pilot-state.json
```

`start` создаёт checkpoint с `wx` и mode `0600` **до POST**, затем сохраняет job ID до мониторинга. Существующий checkpoint не перезаписывается новым запуском. `resume` использует тот же job ID, аккаунт и payload; новый POST не выполняется. Каждый сохранённый результат заменяется через временный файл рядом с checkpoint и rename. Используйте один процесс на checkpoint, приватный каталог и отдельные state-файлы для разных pilot jobs.

При transport error, неоднозначном POST-response либо неудачной записи результата не повторяйте `start` с новым файлом: сначала сверяйте уже созданные jobs в аккаунте. `submission_unknown` не означает, что Cloudflare ничего не запустила. Остаточный `.next` после прерванной записи проверяется оператором вместе с основным checkpoint; скрипт не удаляет его автоматически.

Код выхода: `0` — plan или законченный сбор без обнаруженных ошибок записей; `2` — полученное состояние требует продолжения/разбора, включая `cancel_requested`; `1` — локальная ошибка команды, конфигурации или checkpoint. Ни один код не означает SEO PASS. После cancel нужен terminal status, а не только успешный ответ DELETE.

## Ограничения сбора и семантика результата

Локальный pilot ограничен 100 URL и depth 0–3. Ограничиваются число polls/pages/records, размер одного response и время сетевого запроса. `maxElapsedMs` ограничивает **локальное ожидание**: remote crawl после остановки процесса может продолжать работу и расходовать бюджет. `maxRecords` также не ограничивает число remote skipped URLs. Если record/page budget недостаточен, отчёт остаётся `PARTIAL`; увеличивать лимиты в production без оценки scope не следует.

Все requests идут на фиксированный origin `api.cloudflare.com`, redirects запрещены; POST/GET/DELETE не повторяются автоматически. Для API 429/503 возвращается `retryAfterMs`, включая различие нуля и неизвестного значения. Это не реализация внутренней адаптации Cloudflare к origin 429/5xx: её отдельно квалифицируют provider fixtures.

Collector не фильтрует records по `completed`. По [GET API](https://developers.cloudflare.com/api/browser-run/crawl/methods/get/) `skipped` включены в records и исключены из `total`/`finished`, поэтому полнота требует `records.length = total + skipped` и совпадения числа skipped-строк. Счётчики должны сохраняться между страницами; missing/invalid `skipped` не заменяется нулём. Дубли, пропавший cursor, неизвестные counters или status дают неполный результат. `record.status` — состояние строки, `metadata.status` — HTTP-код.

В отчёт не копируются HTML, токен или provider error text. URL query/fragment удаляются с флагами наличия. `browserSecondsUsed: null` означает отсутствие данных, не бесплатную работу. Paths/title в любых внешних артефактах всё ещё могут быть чувствительными.

`coverage: COMPLETE` подтверждает только согласованность выданных records и counters. Sitemap discovery может не перечислить все отфильтрованные URL, а robots summary ограничен первыми 50 origins. `seoVerdict: NOT_EVALUATED` сохраняется даже у HTTP 200: crawl metadata не гарантирует content headers и нужный HTML.

## CDP: challenge, content marker и SEO invariants

В `AUDIT_CONFIG` можно добавить публичный короткий `contentMarker`. Он проверяется в настоящем callback чтения DOM после `readySelector`. `cf-mitigated: challenge` и guardrails не становятся `collected` даже при HTTP 200. Неизвестная страница входа без такого header выявляется marker или дальнейшей проверкой.

`reviewSeoInvariants(page, expected)` — экспорт для своего read-only release report:

```js
import { reviewSeoInvariants } from './audit.mjs';

const comparison = reviewSeoInvariants(pageReport, {
  title: 'Документация',
  canonical: 'https://site.example/docs/',
  robots: ['index,follow'],
  googlebot: [],
  xRobotsTag: ''
});
```

Он требует HTTP 200, собранный документ, подтверждённый content marker и один точный canonical. Сокращённый/query-redacted canonical остаётся UNKNOWN; missing values не становятся PASS. Robots tokens нормализуются для сравнения с baseline, но полный effective policy и Google-selected canonical не вычисляются. Marker не доказывает правильность всего текста или индексирование страницы.

Полный scope, origin-load/cost matrix и live-квалификация: [рецепт Browser Run](../../docs/hosting/testing/cloudflare-browser-run-seo-audit.md). Исторические результаты 1 октября сохранены в статье отдельно от текущего корпуса.
