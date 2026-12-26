---
title: Cloudflare WAF — регрессионная проверка после обновления правил
description: Проверка страниц, API, авторизации, поисковых роботов и multipart-загрузок после изменения WAF
icon: fa-solid fa-shield-halved
category: Хостинг
tag: [Cloudflare, WAF, SEO, Тестирование]
---

# Регрессионная проверка Cloudflare WAF

**Документация проверена 30 ноября 2026 года.** [Обновление от 24 ноября](https://developers.cloudflare.com/changelog/post/2026-11-24-emergency-waf-release/) добавило два блокирующих правила Free Ruleset: Anomaly — Embedded Application Request (суффикс ID 63c3ebd4) и Generic Rules — Authentication Bypass (8a1681fb). Это не сообщение о подтверждённых ложных блокировках. Полные ID и доступность управления правилами проверяйте в своей зоне. [Дополнение от 27 ноября](https://developers.cloudflare.com/changelog/post/2026-11-27-multipart-inspection-fields/) касается пяти полей инспекции multipart; это отдельная возможность Enterprise, а не новые правила Free Ruleset.

## Матрица проверок

Зафиксируйте исходные настройки, версии приложения и ожидаемые результаты. Если baseline до автоматического обновления отсутствует, используйте предыдущие разрешённые синтетические проверки и явно обозначьте отсутствие сравнения. Тестируйте только свои ресурсы или разрешённую среду.

| Сценарий | Ожидаемое поведение |
| --- | --- |
| Публичный HTML, robots.txt, sitemap.xml | Ожидаемый HTTP-код, содержимое без challenge |
| Публичный REST GET | Ожидаемый код и JSON |
| Вход | Вход тестовой учётной записью через браузер с обычными CSRF/cookie |
| Webhook / WordPress AJAX | Валидный тестовый payload в staging, проверка результата приложения |
| Защищённый API без credentials | Штатный 401/403; не должен стать доступным |
| Подтверждённые поисковые роботы | Нет новой ложной блокировки нужных публичных URL |

## Безопасные HTTP-пробы

Bash и curl. Укажите свой домен и реально существующие маршруты, ожидаемые коды и уникальные маркеры содержимого. Скрипт выполняет только GET без авторизации и редиректов, сохраняет заголовки и тело локально. Для закрытых URL и операций записи используйте отдельно согласованные сценарии staging.

```bash
set -u
BASE='https://example.com'
OUT=$(mktemp -d)
failed=0
while IFS='|' read -r name path expected marker; do
  p="$OUT/$name"
  if ! curl -sS --connect-timeout 10 --max-time 30 \
      -D "$p.headers" -o "$p.body" \
      -w '%{http_code} %{content_type} %{time_starttransfer}\n' \
      "$BASE$path" > "$p.metrics"; then
    echo "$name: transport error"; failed=1; continue
  fi
  read -r code rest < "$p.metrics"
  if [ "$code" != "$expected" ] || ! grep -Fq -- "$marker" "$p.body" ||
      grep -Eiq '^cf-mitigated:[[:space:]]*challenge' "$p.headers"; then
    echo "$name: investigate"; failed=1
  else
    echo "$name: expected response"
  fi
  cat "$p.metrics"
  grep -Ei '^(cf-ray|cf-mitigated|content-type|cf-cache-status):' "$p.headers" || true
done <<'CASES'
home|/|200|Example Domain
robots|/robots.txt|200|User-agent:
sitemap|/sitemap.xml|200|<urlset
CASES
echo "Artifacts: $OUT"
exit "$failed"
```

Примерные маркеры и коды нужно адаптировать: sitemap может быть индексом или сжатым файлом, а редирект может быть штатным. Запускайте отдельно до и после изменения, из нескольких разрешённых сетей. HTTP 200 без ожидаемого тела не считается успехом. Не публикуйте сохранённые тела и заголовки без удаления секретов и персональных данных.

## Multipart: загрузки файлов и формы

На выделенном staging-маршруте сравните результат WAF и **реального multipart-парсера приложения**. Используйте небольшие текстовые файлы, тестовую учётную запись и обычную CSRF-защиту там, где они нужны. Маршрут должен проверять формат и возвращать диагностический результат без сохранения загрузки и других побочных действий. Не используйте рабочие документы или реальные секреты в частях запроса.

### Доступность и смысл полей

Новые поля требуют **Cloudflare Enterprise**. Проверяйте, что выражения доступны и валидируются в вашей зоне; больший лимит анализа тела на другом тарифе сам по себе не открывает эти поля. По [справочнику multipart headers](https://developers.cloudflare.com/ruleset-engine/rules-language/fields/reference/http.request.body.multipart.headers/) внешний индекс соответствует одной и той же разобранной части в массивах заголовков и `http.request.body.multipart.values`.

| Поле `http.request.body.multipart.*` | Что проверять |
| --- | --- |
| `headers` | Массив карт заголовков по частям. Ключи приведены к нижнему регистру, повторные значения одного имени остаются массивом в порядке появления. Проверяйте все допустимые значения, а не только `[0]` |
| `headers.names` | Исходный регистр и порядок имён, включая повторы; `X-Upload-Tag` и `x-upload-tag` не должны обойти проверку дублей |
| `headers.values` | Значения выровнены с `headers.names` внутри той же части; переносы folded headers разворачиваются. Нельзя сопоставлять имя из одной части со значением из другой |
| `preamble` | Байты до первого boundary, включая перевод строки непосредственно перед ним. Пусто, если тело начинается с boundary; не делайте `trim()` перед сравнением тестовых ожиданий |
| `empty_parts_count` | Только части одновременно без заголовков и с пустым телом, встреченные до остановки парсера. Они исключены из массивов и не учитываются в лимите частей, доступных через поля |

Часть с заголовками и пустым телом **не** увеличивает `empty_parts_count`; тело из пробелов также не считается пустым. Часть с телом, но без заголовков, остаётся в массивах и имеет пустую карту/массив заголовков. Поэтому индекс `[0]` означает первую **разобранную** часть, а не обязательно первую секцию исходного тела. См. [семантику счётчика](https://developers.cloudflare.com/ruleset-engine/rules-language/fields/reference/http.request.body.multipart.empty_parts_count/).

### Матрица регрессии

Для каждого варианта заранее задайте контракт приложения: допустимая форма или ожидаемый отказ без записи данных. Preamble, дубли заголовков и пустые части не являются самостоятельным доказательством атаки. Вводить блокировку по одному такому признаку без проверки легитимных клиентов нельзя.

| Вариант | Наблюдение и критерий |
| --- | --- |
| Обычная форма: поле + небольшой файл | Штатный ответ и ожидаемое число частей; нет новой блокировки или challenge |
| Повтор `X-Upload-Tag`, включая разный регистр и перестановку значений | В карте один lower-case ключ с двумя значениями; в `names` два исходных имени. Политика дублей одинакова для WAF и origin и не зависит от выбора «первого»/«последнего» |
| Перестановка частей, одинаковый заголовок в разных частях | Значение остаётся связано со своей частью; фиксированный `[0]` не выдаётся за проверку всей формы |
| Folded header на синтетическом запросе | Сравнить развёрнутое значение WAF с поведением парсера origin; контракт приложения может отклонять такой формат |
| Preamble с `\r\n`, без preamble и с другим переводом строки | Сохранены исходные байты ожидаемого варианта; отказ по preamble вводится только если он запрещён контрактом клиента |
| Headerless + empty, headers + empty, headerless + пробел | Первый вариант увеличивает счётчик и пропускается в массивах; остальные не увеличивают его. Отдельно проверить сохранение индексов последующих частей |
| Несовпадающий/отсутствующий boundary, оборванный closing delimiter | Приложение отклоняет форму согласно своему контракту; отсутствие WAF match или пустые массивы не означают корректный multipart |
| Полное тело чуть ниже/выше лимита инспекции зоны | Сверить `http.request.body.size` и `http.request.body.truncated`; маркер в хвосте после лимита нельзя считать проверенным |
| Много частей, длинные заголовки, повреждённая часть перед контрольной последней частью | Сравнить известный состав fixture с наблюдаемыми полями и origin. Если парсер остановился, последующие части и пустые секции могут отсутствовать в полях; счётчик не описывает всё исходное тело |

Для размера считайте **всё** тело с boundary и заголовками. На дату проверки документация указывает для Enterprise предел инспекции 128 KB; уточните применённый предел зоны. Ограничение полей не обрезает запрос, переданный origin. `http.request.body.truncated = true` означает неполный анализ; `false` не удостоверяет правильность структуры multipart или отсутствие других ограничений парсера. Численный предел числа частей здесь не фиксируется: официальные страницы новых полей его не указывают. Не путайте body inspection с отдельным антивирусным content scanning и его лимитами.

Для маршрутов, требующих полной проверки, отдельно определите обработку неполного анализа: отказ либо проверка полного тела в приложении до сохранения. Пустое поле, отсутствие совпадения правила или отсутствие события в выборочных логах не дают оснований пропускать проверку origin. См. [`body.truncated`](https://developers.cloudflare.com/ruleset-engine/rules-language/fields/reference/http.request.body.truncated/).

### Воспроизводимые безвредные тела

Python 3 создаёт локальные fixtures с CRLF. Заголовок запроса при отправке должен содержать именно `boundary=seo-regression-boundary`; файл `malformed-boundary.bin` намеренно использует другой delimiter. Значения заголовков служат маркерами теста и не являются credentials.

```python
from pathlib import Path
import tempfile

out = Path(tempfile.mkdtemp(prefix="seo-waf-multipart-"))
boundary = b"seo-regression-boundary"

def part(headers, body):
    return (b"--" + boundary + b"\r\n"
            + b"".join(h + b"\r\n" for h in headers)
            + b"\r\n" + body + b"\r\n")

def form(parts, preamble=b""):
    return preamble + b"".join(parts) + b"--" + boundary + b"--\r\n"

tag = [b'Content-Disposition: form-data; name="tag"',
       b'X-Upload-Tag: baseline']
field = part(tag, b"regression")
file_part = part([
    b'Content-Disposition: form-data; name="file"; filename="fixture.txt"',
    b'Content-Type: text/plain',
], b"harmless fixture")
fixtures = {
    "benign": form([field, file_part]),
    "duplicate-case": form([
        part(tag + [b'x-upload-tag: second'], b"regression"), file_part]),
    "duplicate-reversed": form([
        part([tag[0], b'x-upload-tag: second', tag[1]], b"regression"), file_part]),
    "reordered": form([file_part, field]),
    "preamble": form([field, file_part], b"test metadata\r\n"),
    "headerless-empty": form([part([], b""), field]),
    "headers-empty": form([part(tag, b""), field]),
    "headerless-space": form([part([], b" "), field]),
    "folded": form([part(tag + [b'X-Note: one\r\n two'], b"regression")]),
    "malformed-boundary": form([field]).replace(boundary, b"other-boundary"),
    "missing-close": field,
}
for name, body in fixtures.items():
    (out / f"{name}.bin").write_bytes(body)
print(out)
```

Отправьте выбранный fixture на свой диагностический маршрут. `curl -F` подходит для обычной загрузки, но не сохраняет эти намеренно заданные дубли, регистр и preamble; здесь используется `--data-binary`. Переменная `FIXTURES` — путь, напечатанный Python. Не добавляйте `-L`: сначала проверьте ответ и `Location`, чтобы POST с данными не ушёл на другой адрес.

```bash
FIXTURES='/tmp/seo-waf-multipart-REPLACE'
CASE='duplicate-case'
TARGET='https://staging.example.com/waf-multipart-fixture'
RUN_ID="multipart-$(date -u +%Y%m%dT%H%M%SZ)-$$"
curl --silent --show-error --connect-timeout 10 --max-time 30 \
  --request POST \
  --header 'Content-Type: multipart/form-data; boundary=seo-regression-boundary' \
  --header "X-Regression-ID: $RUN_ID" \
  --data-binary "@$FIXTURES/$CASE.bin" \
  --dump-header "$FIXTURES/$CASE.headers" \
  --output "$FIXTURES/$CASE.response" \
  --write-out '%{http_code}\n' "$TARGET"
```

Сопоставьте `X-Regression-ID`, UTC и CF-Ray с origin-логом и результатом парсинга. Для проверки полей используйте диагностические custom rules с поддерживаемым действием [Log](https://developers.cloudflare.com/ruleset-engine/rules-language/actions/), ограниченные staging-host, методом и маршрутом. Например, предикат `http.request.body.multipart.headers[0]["x-upload-tag"][1] eq "second"` проверяет второе значение в первом разобранном элементе fixture `duplicate-case`; это тест поля, а не готовое защитное правило для произвольной формы. Проверяйте также отрицательный fixture и не предполагайте, что Security Events автоматически выводит все multipart-поля. Затем повторите матрицу с фактическими правилами приложения; отсутствие диагностического match разбирайте отдельно от HTTP-результата.

## Определение причины и безопасное исправление

1. Сопоставьте UTC, URL, метод, CF-Ray, HTTP-код и origin-логи с [Security Events](https://developers.cloudflare.com/waf/analytics/security-events/). Учитывайте ограничения тарифа и sampling.
2. Найдите конкретный rule ID, ruleset и действие. 403 сам по себе не доказывает блокировку WAF; приложение, rate limiting и другие механизмы также могут отказать. Отсутствие записи в выборочных логах не доказывает отсутствие блокировки.
3. Повторите нормальный запрос в staging. Для webhook используйте валидную подпись и тестовый объект, для входа — обычный браузер. Не отправляйте секреты в URL и публичные отчёты.
4. Если false positive установлен, рассмотрите исправление приложения либо минимальное исключение конкретного правила, пути и метода только при наличии такой возможности в тарифе. Не выключайте WAF целиком и не разрешайте запросы по одному User-Agent. Если точечное исключение недоступно, обращайтесь к Cloudflare; не расширяйте доступ к защищённым маршрутам.
5. Повторите положительные и отрицательные проверки, включая авторизацию, и откатите исключение, если защита ослаблена или причина не подтверждена.

## Проверка SEO

Проверяйте доступность robots.txt, sitemap и целевых страниц, нормальный HTML и ресурсы рендеринга. Используйте Search Console URL Inspection и логи реальных обходов; User-Agent в curl не подтверждает подлинность Googlebot. Сверяйте IP по [официальной инструкции Google](https://developers.google.com/search/docs/crawling-indexing/verifying-googlebot). Для других роботов используйте их официальные методы верификации. Не делайте вывод о падении индексации по одиночному 403; отслеживайте длительность и повторяемость ошибок.

## Источники

- [WAF Emergency Release 24.11.2026](https://developers.cloudflare.com/changelog/post/2026-11-24-emergency-waf-release/)
- [Managed rules](https://developers.cloudflare.com/waf/managed-rules/)
- [Security Events](https://developers.cloudflare.com/waf/analytics/security-events/)
- [Multipart inspection fields: обновление 27.11.2026](https://developers.cloudflare.com/changelog/post/2026-11-27-multipart-inspection-fields/)
- [Multipart headers: карта по частям](https://developers.cloudflare.com/ruleset-engine/rules-language/fields/reference/http.request.body.multipart.headers/)
- [Multipart header names](https://developers.cloudflare.com/ruleset-engine/rules-language/fields/reference/http.request.body.multipart.headers.names/) и [values](https://developers.cloudflare.com/ruleset-engine/rules-language/fields/reference/http.request.body.multipart.headers.values/)
- [Multipart preamble](https://developers.cloudflare.com/ruleset-engine/rules-language/fields/reference/http.request.body.multipart.preamble/) и [empty parts count](https://developers.cloudflare.com/ruleset-engine/rules-language/fields/reference/http.request.body.multipart.empty_parts_count/)
- [Request body truncated](https://developers.cloudflare.com/ruleset-engine/rules-language/fields/reference/http.request.body.truncated/)

Живые WAF-тесты и изменения правил при подготовке рецепта не выполнялись.

## Смежная проверка response-side Rules

Для новых полей Set-Cookie и списков IP/ASN от 27 ноября см. [отдельный рецепт](./cloudflare-response-rules-testing.md). Совпадение response filter не доказывает блокировку WAF, а IP/ASN не подтверждает подлинность робота.

## Schema Analytics (8 декабря)

[Observe-before-enforce для API Shield](./cloudflare-api-shield-schema-analytics.md): sampled learned violations не заменяют OpenAPI и полноценную регрессию. Не включать production enforcement автоматически.

## Model Drift Regression — 9 декабря

[Changelog 8 декабря](https://developers.cloudflare.com/changelog/post/2026-12-08-ai-security-for-apps-prompt-injection-detection/): изменена модель детектирования, возможен сдвиг cf.llm.prompt.injection_score. Зафиксировать прежние thresholds, policy version и corpus: обычные вопросы, технический код, мультиязычные запросы, цитаты инструкций и синтетические неавторизованные инструкции без реальных секретов. Сравнить score distributions, FP/FN и фактические actions при одинаковых labels и настройках. Если исторические scores отсутствуют, отметить baseline UNKNOWN, не изобретать их. В observe/staging измерять missing scores отдельно; не менять порог автоматически, проверять легитимные запросы и rollback прежней политики. WAF не заменяет внутреннюю авторизацию. Живые тесты NOTRUN.

## WAF 9 декабря — emergency и regular

[Emergency](https://developers.cloudflare.com/changelog/post/2026-12-09-emergency-waf-release/) и [regular](https://developers.cloudflare.com/changelog/post/2026-12-09-waf-release/) проверены 10.12. Суффиксы ID (не полные ID): Free: 667b7886 (ASP.NET CVE-2026-142748), 0b5dd1c7 / 1cff6050 (HTTP.sys CVE-2026-145705); Managed: 2fb9f299, 19b07483 / 45fe2401 соответственно — новые Block. 9b19a3c6 и e82384ae переименованы без изменения detection/action. Regular: c85ea8a1 (CVE-2026-131914) Log→Block, beta 6f1885f2 объединено с e919cd31 (CVE-2026-21589). Сверить полные ID, версию ruleset, overrides, effective action и исключения; не переносить beta override автоматически. На staging проверять легитимные URL, REST, uploads, encoded paths и поисковые страницы без эксплуатации CVE. Сравнить Security Events, response codes и origin logs; при FP точечное согласованное исключение, не отключать весь WAF. Патчи Windows/IIS/.NET обязательны независимо от WAF; live NOTRUN.

## TLS metadata и HTTP block — 17 декабря

Для `cf.tls_client_key_exchange_group` и `request.cf.tlsClientKeyExchangeGroup` использовать [общую таблицу классов и fixtures](./cloudflare-post-quantum-tls.md) из #253. WAF читает признаки уже установленного клиентского TLS; HTTP 403 после handshake не превращать в handshake failure. При UNKNOWN, NONE, missing и unrecognized не применять неявную классификацию «классический клиент». Проверить легитимные SEO URL и фактическое matched rule/action. Offline-классификация не подтверждает работу live Rules; включение PQ-only block не предлагается.

## Emergency WAF 17–18 декабря: PHP и Node.js

Проверено **19.12.2026**. В [статье 17 декабря](https://developers.cloudflare.com/changelog/post/2026-12-17-emergency-waf-release/) есть отдельная отметка обновления **18 декабря, 07:25 UTC**: уточнены метаданные Managed-правила и добавлена Free-версия. Поэтому запись из ранней сводки с Generic Information Disclosure нельзя считать окончательным описанием или датой выпуска Free-правила.

| Публикация / изменение | Ruleset | Суффикс ID | CVE | Действие |
| --- | --- | --- | --- | --- |
| 17 декабря; метаданные уточнены 18 декабря 07:25 UTC | Managed | `79d4c0a8` | CVE-2026-150728, PHP | Block |
| Добавлено 18 декабря 07:25 UTC в обновление статьи от 17-го | Free | `e13e782e` | CVE-2026-150728, PHP | Block |
| [Emergency 18 декабря](https://developers.cloudflare.com/changelog/post/2026-12-18-emergency-waf-release/) | Managed | `ee639fae` | CVE-2026-143945, Node.js | Block |
| Тот же релиз 18 декабря | Managed | `dfed6ed0` | CVE-2026-143945, Node.js | Block |

Это **суффиксы**, а не полные идентификаторы для API или исключения. Для конкретной зоны снять полный rule ID, ruleset/version, entitlement, overrides и эффективное действие. Наличие Free-правила для PHP не означает, что оба Node.js-правила также доступны в Free Ruleset. Метаданные CVE, detection и фактическое действие проверять отдельно.

Исправление Node.js включено в **26.15.1 от 17 декабря**, а WAF-релиз датирован 18 декабря. Проверка выполняющегося runtime, старых контейнеров и безопасных JSON API описана в [отдельном рецепте](./nodejs-runtime-security-2026-12.md). WAF не устраняет уязвимость runtime.

### Regression и квалификация

Сначала выполнить локальный корпус:

```bash
node --test scripts/cloudflare-december-regression/security.test.mjs
```

В `security-2026-12-19.json` есть безвредные JSON, robots.txt, sitemap и SSR HTML, четыре раздельных release suffix, а также отрицательные наблюдения: HTTP 200 с challenge, неверный body, 403 без события, чужой CF-Ray, Log вместо Block, другой ruleset и попытка сопоставить только суффикс. Тесты не содержат эксплуатации PHP/Node.js и не проверяют detection Cloudflare.

Для live-квалификации сохранить baseline перечисленных маршрутов и закрытого API; повторить их в staging с текущими правилами. Сопоставлять тот же CF-Ray с полным ID и действием из Security Events, затем с origin response. Успешный GET не подтверждает защиту всех JSON endpoints; отсутствие sampled event оставляет причину UNKNOWN. Отдельно проверить обычные webhooks, Unicode JSON и корректные небольшие POST с согласованным контрактом без записи рабочих данных. Зафиксировать правило, время, код, content marker и результат приложения до/после; latency собирать, а не генерировать. При подтверждённом FP применять только минимальное доступное исключение, повторив отрицательную авторизацию и контроль origin.

Статус реальных правил, origin exposure и live-проб: **NOTRUN**. Изменения zone settings из корпуса не выполняются.

## Legacy Anomaly Detection и bot-score drift — 20 декабря

[Объявление 18 декабря](https://developers.cloudflare.com/changelog/post/2026-12-18-anomaly-detection-retired/) завершило работу legacy Anomaly Detection для Enterprise Bot Management. Существующие правила, dashboards и Logpush продолжают работать. Источник score `Behavioral Analysis` остаётся у новых поведенческих детекторов; его наличие после этой даты не доказывает работу старого AD. Heuristics по-прежнему может выставлять 1, а запросы, ранее получавшие AD score 1, могут перейти к ML scores 2–99. Название score source и само число недостаточны для атрибуции движка.

Cloudflare выделяет зоны, где legacy AD использовался при выключенном Auto-update machine learning. Проверьте прежнюю конфигурацию зоны, исторические `BotScoreSrc`/`BotScore` и текущее Auto-update в Security → Settings → Bot Management. Для таких зон поставщик рекомендует Auto-update; по [описанию моделей](https://developers.cloudflare.com/bots/reference/machine-learning-models/) переход с фиксированной модели может сразу изменить распределение score. Скрипты этого рецепта настройки не меняют. Сначала сохраните baseline, затем квалифицируйте отдельное изменение модели и отдельно — возможное изменение WAF policy.

### Сопоставимый корпус

Зафиксируйте zone, UTC, corpus/filter revision, WAF policy revision, состояние Auto-update и доступные сведения о модели. Если точная revision не раскрыта, сохраните `modelRevision: null` и отдельную `observationRevision`: время наблюдения не заменяет версию модели. Это неполное сравнение, а не доказанный model-only эффект.

| Когорта / контроль | Проверка |
| --- | --- |
| Легитимные публичные HTML, robots.txt, sitemap, JSON и нужные POST staging | Ожидаемые code/body и action, отсутствие новой блокировки либо interstitial |
| Независимо размеченные legitimate/abusive образцы | Тот же corpus key и label до/после; labels не выводятся из BotScore |
| Score 1 от Heuristics и `Behavioral Analysis` | Сохранять source; не объявлять любую единицу следом legacy AD |
| ML score 2–99 и score 0 | Ноль — [Not computed](https://developers.cloudflare.com/bots/concepts/bot-score/), исключается из score-threshold расчёта; missing сохраняется UNKNOWN |
| Verified bot и неподтверждённая строка User-Agent | Отдельный признак проверки и фактический доступ к контенту; score/UA не доказывают Google identity |
| Непарные записи, другая policy/filter, неизвестная модель | `INCOMPLETE_COMPARISON`, без причинного вывода и автоматического нового порога |

`scripts/cloudflare-december-regression/bot-analytics.mjs` экспортирует `describeBotObservation` и `compareBotSnapshots`. Локальный JSON содержит `before`/`after` с одинаковыми corpus keys, labels, score/source и отдельно наблюдаемым `observedAction`. Это нормализованный контракт SEO Recipes, не поля нового Cloudflare API или схема Logpush.

```bash
node --test scripts/cloudflare-december-regression/bot-analytics.test.mjs
node scripts/cloudflare-december-regression/bot-analytics-cli.mjs scripts/cloudflare-december-regression/bot-analytics-2026-12-20.json
```

Число `threshold: 30` в синтетическом корпусе — пример локального предиката `score < threshold`, не рекомендация production. Выход показывает пересечения порога и confusion counts для размеченных scored-записей. Они оценивают выбранный предикат, а не весь WAF ruleset. `observedActionChanged` опирается на сохранённое действие; совпадение порога само по себе не означает Block. Отдельно сопоставьте distributions, missing/zero, долю подтверждённых false positives и результат приложения при одинаковых cohorts. Рост score не является основанием автоматически поднимать порог: это может расширить блокировку легитимных запросов.

Для живой проверки нужны сохранённые настройки и доступная история, фиксированный безопасный corpus, реальные score/source/action и обычные HTTP/SEO-контроли. Если одновременно изменились Precursor, WAF rules, контент или состав трафика, разделите эти периоды. Возврат прежней policy не восстанавливает retired AD; он не доказывает откат модели Adaptive Intelligence. Live model drift и применение настройки — **NOTRUN**.

Связанные [Precursor outcome charts](../../info/analytics/cloudflare-precursor-outcome-analytics.md) используют другие знаменатели и отдельно показывают interstitial friction. Аналитическая основа остаётся в [#226](https://github.com/ichinya/seo_recipes/issues/226); это дополнение с fixtures входит в [#259](https://github.com/ichinya/seo_recipes/pull/259), новая дублирующая задача не требуется.

## Autonomous WAF — рекомендации, 22 декабря 2026

[Анонс Cloudflare](https://blog.cloudflare.com/autonomous-waf): закрытая beta через account team, зональный анализ последовательностей запросов, alert и рекомендуемое custom rule; блокировка по умолчанию отсутствует. Провайдер описывает replay предшествующих семи дней; benchmark провайдера не является SLA или результатом собственного сайта. Managed Rules остаются отдельным механизмом.

Сохранить alert ID, account/zone, ruleset revision, expression/action, период replay и знаменатели attack/benign. Переиграть на размеченных запросах (включая легитимные кампании, verified crawlers, HTML, robots.txt, sitemap, canonical, redirects, assets, checkout), оценить FP/FN и origin 429/5xx/timeouts. Неполный replay и любое нарушение SEO-инварианта блокируют переход; локальный пример требует нулевого benign match, не заявляя это порогом Cloudflare. Хеш рекомендации и replay связывается с явным согласованием, владельцем и сроком; изменение target, ruleset revision или expression требует нового approval. Даже PASS разрешает только отдельный staging/canary по согласованному change plan с rollback и повторной проверкой. Не включать beta и не применять правила автоматически.

Offline: `node --test scripts/cloudflare-december-regression/december23.test.mjs`. Enterprise/closed beta entitlement, реальный replay, staging mutation и production — **NOTRUN**.
