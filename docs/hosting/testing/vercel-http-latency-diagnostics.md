---
description: Как читать накопительные времена в Vercel httpstat, выделять этапы HTTP-запроса и сопоставлять измерения задержки.
---

# Vercel httpstat: накопительные времена и сравнимые измерения

Проверено **22 декабря 2026 года**. [Анонс 21 декабря](https://vercel.com/changelog/debug-request-latency-with-vercel-httpstat) описывает curl fallback в `vercel httpstat` при CLI **69.5.0+**. В [release notes](https://vercel.com/docs/cli/release-notes) 69.5.0 опубликована **18 декабря**, изменение `7594d59`. Сама команда существовала раньше: [reference](https://vercel.com/docs/cli/httpstat) указывает CLI 48.9.0+. Это декабрьское изменение fallback, а не первая реализация HTTP timing.

## Выбор инструмента и target

После выбора своего deployment команда измеряет один запрос:

```bash
vercel httpstat / --deployment https://my-app-abc123.vercel.app
```

Без `--deployment` CLI выбирает production alias либо доступный latest deployment. Для воспроизводимого сравнения сначала сохраните фактические team/project/environment, **deployment ID и URL**, route, метод, время и источник разрешения target. Один alias URL может указывать на другой deployment. `x-vercel-id` описывает обработку запроса; его нельзя подставить вместо deployment ID.

| Условие | Документированное поведение |
| --- | --- |
| `httpstat` установлен | Запускается `httpstat` |
| `httpstat` отсутствует, flags после `--` не переданы | CLI 69.5.0+ использует `curl` |
| Flags после `--` переданы | Требуется установленный `httpstat`; они не переводятся в fallback автоматически |
| `httpstat` запустился, но запрос завершился ошибкой | Повторного запроса через curl нет |
| Request path не указан | CLI показывает пример и выходит без запроса |

[Reference](https://vercel.com/docs/cli/httpstat#how-it-works) также описывает получение либо создание deployment protection bypass token. Новый token создаётся только для deployment связанного проекта; для другого доступного проекта используется существующий. Поэтому запуск CLI может затронуть credentials даже при GET. При подготовке рецепта команда против аккаунта не запускалась. Для live-проверки заранее определите разрешённый target и состояние protection credentials; значения секретов не входят в fixtures.

## Cumulative timing и фазы

Встроенный curl fallback выводит HTTP status и **накопительные секунды от начала запроса**: DNS, connection, TLS ready, first byte, completion. Standalone `httpstat` отображает свою визуальную разбивку, в том числе миллисекунды. Единицы и профиль сохраняются вместе с capture.

Для свежего HTTPS connection без redirects:

| Величина из curl | Вычисление или смысл |
| --- | --- |
| DNS | `time_namelookup` |
| Connection после DNS | `time_connect - time_namelookup` |
| Secure setup после connection | `time_appconnect - time_connect` |
| Ожидание после готового secure connection | `time_starttransfer - time_appconnect` |
| Получение тела после первого байта | `time_total - time_starttransfer` |

[curl manual](https://curl.se/docs/manpage.html) определяет эти milestones и `time_pretransfer`; helper проверяет их порядок. `time_connect` может относиться к proxy. Ожидание первого байта включает передачу запроса, сеть, очереди и работу удалённых компонентов; это не измерение чистого server CPU. Например, TLS ready 0.06 s, first byte 0.42 s и total 0.50 s дают ожидание 0.36 s и transfer 0.08 s. Складывать 0.06 + 0.42 + 0.50 как длительности фаз нельзя.

Для HTTP без TLS secure setup остаётся `null`, а ожидание считается после `time_connect`. Ненулевая TLS milestone в этом plaintext-профиле требует другого объяснения, например отдельного proxy/TLS профиля; она не игнорируется. Redirects, несколько соединений, reused connection и HTTP/3 не получают обычную TCP/TLS decomposition. `time_redirect` включает предыдущие hops; нулевой TLS milestone при reuse не доказывает мгновенный новый handshake.

## Машинный capture через curl

У рецепта есть отдельный machine-readable профиль **curl write-out JSON**. Он не объявляется форматом `vercel httpstat --json`. На собственном публичном диагностическом GET endpoint можно сохранить ограниченный запрос, без автоматического follow redirects:

```bash
deployment_url='https://my-app-abc123.vercel.app/health'
curl --disable --silent --show-error --proto '=https' \
  --connect-timeout 3 --max-time 8 --output /dev/null \
  --dump-header response.headers --write-out '%{json}\n' \
  "$deployment_url" > timings.json 2> curl.stderr
probe_exit=$?
```

Сохраните `curl --version` и exit code до следующей команды. Write-out может присутствовать и при transfer failure; HTTP 200 и готовый JSON не доказывают получение всего ответа. Прямой curl не выполняет Vercel project lookup и не создаёт protection tokens. Такой запрос и CLI с автоматически добавленной authorization могут иметь разные условия — сравнивать их как один профиль нельзя.

В локальном manifest объект `metrics` содержит значения из write-out без переименования: `time_*`, `num_connects`, `num_redirects`, `http_version`, `response_code`/`http_code`, `url_effective`, `ssl_verify_result` и `exitcode`, если он присутствует. Остальные поля manifest — нормализованная evidence SEO Recipes. В capture отдельно сохраняются process exit code, включённая TLS verification, request profile, vantage/network/address family/proxy, deployment resolution и разрешённые response headers. Helper использует публичные URL без userinfo, query и fragment. Полные исходные headers/stderr сохраняйте приватно; в публичный fixture не попадают Set-Cookie и credentials.

## Ошибки, cache state и сравнение

| Наблюдение | Допустимый вывод |
| --- | --- |
| curl exit 28, включая случай после HTTP 200 | TIMEOUT; известный elapsed total сохраняется, полного transfer и фазового результата нет |
| TLS failure, HTTP status отсутствует | Отдельная transport/TLS ошибка; это не HTTP 5xx |
| HTTP 503 при exit 0 | Transport мог завершиться; ответ приложения остаётся ошибочным |
| Verification выключена или её evidence неизвестна | TLS не получает подтверждение по одному `ssl_verify_result: 0` |
| Отсутствует milestone, unit или exit code | UNKNOWN; неизвестное значение не становится нулём |
| Порядок cumulative milestones невозможен | INCONSISTENT; отрицательные разницы не обрезаются до нуля |

Сохраняйте [response header `x-vercel-cache`](https://vercel.com/docs/headers/response-headers#x-vercel-cache). Профиль знает `HIT`, `MISS`, `STALE`, `PRERENDER`, `REVALIDATED`, `BYPASS`. Новый код сохраняется как `UNKNOWN_VALUE`, но cache context пока не квалифицирован. Отсутствующий или неоднозначный header также не становится MISS.

Сравнение требует одинаковых deployment ID и разрешённого URL, team/project/environment, метода, request profile, vantage/network/proxy/address family, HTTP/tool version, status и cache state. Время следующего capture должно быть позже предыдущего. `deployment_resolution.max_age_seconds` — явно выбранный локальный предел свежести evidence, не обещание Vercel; fixture использует 60 секунд. Alias без pinned deployment или неподтверждённая связь URL–ID останавливает сравнение.

MISS и HIT образуют разные группы условий. Даже MISS не доказывает cold start функции: origin мог обслуживать статический объект или уже работающий процесс. Helper возвращает только разницу двух наблюдений; `origin_cpu_s` остаётся `null`, `cold_start` — NOT_ESTABLISHED. Один быстрый capture не является оценкой p95, SLA, LCP или качества rendered HTML.

## Fixtures и границы квалификации

```bash
python3 -B scripts/vercel-request-diagnostics/diagnose.py latency \
  scripts/vercel-request-diagnostics/fixtures/latency.json
python3 -B -m unittest discover -s scripts/vercel-request-diagnostics -p 'test_latency.py' -v
python3 -B -m unittest discover -s scripts/vercel-request-diagnostics -p 'test_transport.py' -v
```

**35 latency tests** и **11 subprocess dispatch tests** проверяют cumulative arithmetic, HTTP/TLS/timeout, redirects/reuse, identity, cache, units и невозможные milestones. Subprocess-тесты запускают **локальный harness с fake `httpstat`/`curl` executables**, включая missing tool, forwarded flags, failure без retry и timeout. Fake curl JSON проходит настоящий normalizer. Это исполняемая проверка нашего dispatch-контракта; vendor CLI против аккаунта не запускался.

Источники проверены отдельно: packaged help CLI 69.6.0 и актуальные changelog/reference. Доступный GitHub source snapshot не содержал новой fallback-ветки, а короткий release ref не разрешился; его не используем как доказательство новой реализации. Parser читает собственный явно заданный curl JSON profile, а не угадывает human-readable vendor output.

Live-план: подтвердить свой immutable target и protection side effects; сохранить help/версии/identity evidence; получить несколько ограниченных captures одной группы условий; проверить status, TLS, cache и тело отдельной разрешённой проверкой; сопоставить request-level evidence с [CLI logs](./vercel-log-export-diagnostics.md). Synthetic fixtures, расчёт фаз и fake dispatch выполнены; реальные endpoint measurements, account lookup, protection tokens и production performance qualification — **NOT_RUN**.

Этот материал даёт measurements для [№246](https://github.com/ichinya/seo_recipes/issues/246), сохраняя отдельную квалификацию Bot-Aware CDN Cache. [BotID reason category](./vercel-botid-classification.md) не доказывает cache state или cold start.
