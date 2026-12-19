# Cloudflare — offline regression contracts, 17–19 December 2026

Синтетический корпус для дополнений PR #259 к существующим #226/#253: GraphQL canonical names, Gateway WebSocket Upgrade, Federated Credentials beta, Workers TLS metadata и Basin automatic statistics. Новые задачи не создаются.

Дополнение 19 декабря продолжает #247/#253: WAF 17–18 декабря, Node.js CVE-2026-143945, Tunnel ML-DSA-44 beta, CDN latency/499 и WARP dedicated egress GeoIP. Старые `fixtures.json`/`contracts.mjs` сохранены.

## Запуск

Из корня репозитория, Node.js 22+; внешние пакеты, сеть, credentials и Cloudflare account не нужны:

```bash
node --test scripts/cloudflare-december-regression/contracts.test.mjs
node --test scripts/cloudflare-december-regression/security.test.mjs
```

Проверено на Node **v24.24.0**: **87/87 PASS**. Это результат локального корпуса, не результат API/runtime квалификации. `globalThis.fetch` в тестах заменён отказом; единственный I/O интерфейс примера федерации — внедрённый fake binding.

Новый `security.test.mjs`: **91/91 PASS** на том же Node; вместе с историческим корпусом — **178/178 PASS**. Он проверяет известные границы runtime и интерпретацию нормализованных evidence; не меняет WAF, не запускает tunnel, не отправляет JSON payload и не выполняет GeoIP lookup. Локальный PASS не является результатом live-квалификации. Команда для всего корпуса: `node --test scripts/cloudflare-december-regression/*.test.mjs`.

## Файлы и контракты

| Файл / группа | Что проверяется |
| --- | --- |
| `fixtures.json` | Версионируемые synthetic inputs, ожидаемые результаты, source URLs и дата проверки |
| `contracts.mjs` | Отдельный warning report без изменения GraphQL envelope; строгие типы telemetry; TLS classifier; normalized trust checklist; прикладной fetch guard; gate сравнения Basin |
| `contracts.test.mjs` | Проверки ожидаемых outcomes, неизменности data/errors/raw, отсутствия запрещённых вызовов и утечки error text |
| GraphQL | Partial/error/unknown отличаются от нуля; paths selection/filter/orderBy сохраняются; dataset/неизвестный warning не вызывает авто-миграцию |
| WebSocket | Logpush boolean и GraphQL numeric `0/1`; 403 требует корреляции для Gateway attribution; Allow не доказывает 101; aggregates не становятся запросами |
| TLS | Hybrid/classical/UNK/NONE/missing/unrecognized; spoofed header игнорируется; raw/presence сохраняются |
| Federated | Два issuers, точный subject/audience, Preview; встроенный/кастомный provider; один разрешённый URL, без токенов, redirect follow и retry |
| Basin | Isolated warehouse/compaction/budget; одинаковые snapshot/SQL/resources; NULL≠0; восстановление исходной настройки; RESET≠cold |
| `security-2026-12-19.json` | Отдельный synthetic snapshot, primary URLs, release timeline, version boundaries, безвредные JSON/HTML/robots/sitemap и normalized observations |
| Node.js | Известные upstream-версии; vendor/prerelease UNKNOWN; image on disk отдельно от running process; static build отдельно от public runtime |
| WAF | Точный полный ID из локального inventory, ruleset и тот же CF-Ray; suffix/403/чужая policy не подтверждают WAF Block; challenge и content markers |
| Tunnel | Все объявленные реплики, минимальная версия, strict flag, CA443/transport7844, fresh connection evidence, KEX/auth отдельно, независимый HTTP |
| CDN/499 | HIT может быть медленным; logged cancellation не определяет причину; body bytes и неизвестный этап; denominator/weights/duplicates/полнота cohort |
| WARP | Тот же наблюдаемый egress IP, third-party lookup, страна dedicated egress; PoP, физическая страна и HTTP connectivity не подменяют GeoIP |

`security.mjs` принимает нашу нормализованную аннотацию, **не** заявленный vendor API/log schema. Synthetic `fixture-*` IDs не подходят для Cloudflare API или rule overrides. `completePopulation`, `processEvidence`, `connection.recordId` и `afterRestart` должны подтверждаться реальными артефактами коллектора при отдельной квалификации. Входные timing values служат проверке логики, а не benchmark. Из API/логов нельзя автоматически объявлять их истинными.

`fixtureLegacyNode`, `fixtureOld_DESC`, `fixture-account`, `fixture-worker`, audience и `provider.example.test` вымышлены. Они не описывают разрешённые схемой имена узлов, реальные provider grants или Cloudflare host allowlist. Времена и latency не симулируются.

## Границы проверки

Trust checklist работает с нашей нормализованной моделью, не с AWS IAM/GCP policy JSON; он не валидирует подпись JWT/JWKS. `fetchApprovedObject` проверяет прикладную allowlist с fake `fetch`, не эмулирует Cloudflare issuer, кеш, подпись, provider host enforcement или выдачу прав. TLS-классификация не проверяет криптографический handshake. Basin gate не исполняет SQL, а GraphQL inspector не выполняет query и не переписывает его текст.

Все live-пункты **NOTRUN**. Планы квалификации и первоисточники находятся в рецептах:

- [GraphQL canonical names](../../docs/info/analytics/cloudflare-graphql-canonical-names.md)
- [Gateway WebSocket Upgrade](../../docs/hosting/testing/cloudflare-websocket-upgrade-diagnostics.md)
- [Federated Credentials beta](../../docs/hosting/testing/cloudflare-federated-credentials-beta.md)
- [TLS metadata](../../docs/hosting/testing/cloudflare-post-quantum-tls.md)
- [Basin automatic statistics](../../docs/hosting/testing/cloudflare-basin-sql-benchmark.md)
