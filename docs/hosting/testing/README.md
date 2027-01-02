---
title: Тестирование
description: Практические проверки VPS и хостинга перед переносом проекта
index: true
icon: fa-solid fa-vial
category: Хостинг
tag: [Хостинг, VPS, Тестирование, iperf3]
---

# Тестирование

## Практические проверки января 2027 года

- [Как проверить preview и балансировку в Coolify](./coolify-preview-load-balancing.md) — проверяем переменные сборки и запуска, измеряем переключение реплик в Traefik и разбираем ответы 404, 502 и 503.
- [Как статическая сборка теряет страницы](./hono-ssg-output-collisions.md) — ищем совпадающие пути, останавливаем повторную запись и сверяем результат с картой сайта.
- [Почему WebSocket не открывается после HTTP 101](./hono-websocket-negotiation.md) — проверяем подпротокол, открытие соединения и ответ на тестовое сообщение.
- [HTTP Client Security — доменные границы cookies в PHP](./php-http-cookie-security.md) — CVE-2026-163755, сверка версий через Composer и проверка `Cookie::matchDomain()` на PHP.
- [Selectel Token Factory — поиск по статьям](./selectel-token-factory-rag-search.md) — 100 публичных документов, 50 черновых запросов, локальный BM25 и план сравнения моделей по качеству, задержкам и расходам.
- [RLS в PostgreSQL и доступ к каналам Supabase](./supabase-rls-realtime.md)
- [Как проверить сохранение настроек и отмену сборки в Dokploy](./dokploy-configuration-lifecycle.md)
- [LiteSpeed: CVE-2026-163990 и изоляция vhost](./litespeed-vhost-security.md) — сверка работающих процессов с установленной сборкой и проверка изоляции двух сайтов на стенде.

## Практические проверки декабря 2026 года

- [Сборка Worker и миграция с Wrangler на cf](./cloudflare-cli-migration.md)
- [Экспорт SQLite из Durable Objects](./cloudflare-durable-objects-export.md)
- [Восстановление кластера workerd](./workerd-cluster-recovery.md)
- [Просмотр Git-артефактов на фиксированном коммите](./cloudflare-artifacts-browser.md)
- [Доверие к настройкам рабочего каталога агента](./agent-workspace-trust.md)
- [Vite+, glob и node-tar — проверка зависимостей и рабочей папки](./dependency-workspace-security.md)
- [Приостановка обновлений при инциденте у поставщика](./supply-chain-update-pause.md)
- [Анонимное зеркало пакетов Dependabot](./github-dependabot-anonymous-registries.md)
- [Границы доступа PHP-клиента GitHub](./php-github-api-client.md)
- [PHP XML-RPC и метаданные клиента](./php-xmlrpc-metadata.md)
- [Инвентаризация и Cloudflare Radar CVE](./cloudflare-radar-cve-monitoring.md)
- [Готовность цепочки сертификатов TLS](./tls-certificate-chain-readiness.md)
- [Проверка двух узлов Nebula](./nebula-compatibility.md)
- [Собственный домен Cloudflare AI Gateway](./cloudflare-ai-gateway-custom-domains.md)
- [Cloudflare R2 — доступность объекта на своём домене](./cloudflare-r2-custom-domain-availability.md) — пауза зоны, HTTP 502/522 и подтверждение восстановления
- [Пакетная классификация через Vercel AI Gateway](./vercel-ai-gateway-batch.md)
- [Кеш Vercel и метаданные для ботов](./vercel-bot-aware-cache.md)
- [Обращения AI-ботов по журналу сервера](./ai-bot-server-analytics.md)
- [Сопоставление изображений и текста страницы](./cloudflare-multimodal-seo-audit.md)


## Перед переносом и публикацией

- [Переезд сайта без смены URL](./hosting-move-isolation.md) — проверьте владельца данных, старые права доступа и SEO, подготовьте откат.
- [GitHub Actions и Vercel Preview](./github-actions-preview-trust.md) — определите, чей код получит доступ к сборке, артефактам и публикации.

## Регрессии журналов и квалификация AI Studio

- [Журналы статусов: fixtures 17 декабря, дедупликация, отменённый R2 и региональные наблюдения](./status-journal-regressions.md). Исполняемые офлайн-проверки дополняют существующий инструмент снимков.
- [NetAngels AI Studio: local-only, pinned/rolling, расход и лимиты](./netangels-ai-studio-qualification.md). Условия объявлены на 21.12.2026; реальные API-тесты пока `NOTRUN`.

Перед переносом сайта или сервиса на новый VPS полезно сделать короткий практический тест. Рекламная скорость порта и чужие отзывы не показывают, как сервер будет работать именно для нужной задачи, региона и времени суток.

Минимальный набор проверок:

- сеть: IPv4/IPv6, `iperf3`, `ping`, `mtr` или `tracepath`;
- диск: последовательное и случайное чтение/запись через `fio`;
- CPU и память: короткий `sysbench` или другой понятный бенчмарк;
- панель: reinstall, reboot, rescue-режим, снапшоты и бэкапы;
- поддержка: простой вопрос до переноса рабочего проекта.

Для Debian 13 есть готовый скрипт: [Тест VPS на Debian 13](../scripts/vps-test-debian13.md). Он спрашивает про установку пакетов, собирает информацию о сервере, проверяет IPv4/IPv6 и пропускает тесты, если нужной утилиты нет.

## Миграция и проверка объектного хранилища

[Перенос S3 через Rclone](./s3-migration-verification.md): план без записи, копирование без автоматического удаления, проверка содержимого и метаданных, заморозка источника и ручное согласование переключения. Рецепт отделяет перегрузку сервиса миграции от доступности самого S3; реальная миграция на клиентских данных при подготовке не выполнялась.

## Проверка очистки CDN-кеша

[Cloudflare purge-by-URL: задержки 20 и 22 ноября 2026 года](./cloudflare-cache-purge-2026-11-20.md) — исходный `HIT` в каждой точке, одинаковый cache key, проверка содержимого без редиректов и отличие принятого purge-запроса от фактической свежести объекта.

## Аналитика доставки изображений

[ImageDeliveryAudit для Cloudflare Images](./cloudflare-images-delivery-audit.md) — ошибки HTTP, популярные изображения и варианты, проверка схемы аналитики, границы биллинга и небольшой пилот WordPress. Hosted Images, remote transformations и обычная медиабиблиотека проверяются отдельно.

## Проверка оптимизации изображений и WAF

[Cloudflare Polish: AVIF и WebP](./cloudflare-polish-avif.md) — матрица Accept, проверка MIME, кеша, размера и LCP.

[Регрессионная проверка WAF](./cloudflare-waf-regression-testing.md) — HTTP-пробы, Security Events, авторизация, поисковые роботы и multipart: заголовки частей, preamble, пустые части и границы парсинга.

## Безопасность редиректов Workers и SEO-аудит

[Cloudflare Workers Fetch Redirect Security](./cloudflare-workers-fetch-redirect-security.md) — `redirect: "error"`, compatibility flag, защита credentials и тесты HTTP 301/302/303/307/308/304. Отдельный режим `manual` проверяет цепочки публичных URL с разрешёнными origins, лимитом переходов и общим deadline; runtime-проверка и offline-тесты алгоритма разделены.

## Управление подписками и ротация ключей

[Vercel Observability Plus: CDN Requests и ISR Writes](./vercel-observability-billing.md) — раздельные events, граница тарифа 20 января 2027 года, credit и regression fixtures без смешения с инфраструктурными units.

[Vercel Alerts: timeline, audit log и доставка](./vercel-alerts-evidence.md) — текущие и исторические destinations, receipt собственного receiver, retries и неполная evidence.

[Vercel CLI: экспорт логов и полнота evidence](./vercel-log-export-diagnostics.md) — `--fields`, `--records-only`, metadata в stderr, request/invocation correlation и исполняемые fixtures без ложной дедупликации.

[Vercel BotID: classificationCategory](./vercel-botid-classification.md) — verdict отдельно от diagnostic category, Priority eligibility, unknown values и корреляция с CDN observations.

[Vercel httpstat: HTTP latency](./vercel-http-latency-diagnostics.md) — curl fallback, cumulative timings, deployment identity, cache/TLS/timeout и subprocess-fixtures.

[Cloudflare CLI/MCP: контроль подписок](./cloudflare-agent-billing-controls.md) — согласование расходов и сверка неоднозначных операций.

[Cloudflare Pipelines: ротация credentials Sink](./cloudflare-pipelines-credential-rotation.md) — обновление зависимостей и проверка целостности событий.

## Диагностика R2 и CDN

[Cloudflare R2 / Tiered Cache: кейсы 14 ноября](./cloudflare-r2-tiered-cache-incident-2026-11-14.md) — прямой доступ и CDN, время ошибок отдельно от времени закрытия status-записи, безопасное чтение небольшого контрольного объекта. Границы географии и подтверждения причин — в [сетевом журнале](../../info/internet-providers-network-2026.md).

## Браузерная проверка сайта после деплоя

[Безопасная минификация HTML в VuePress и Nuxt](./html-minification-security.md) — CVE-2026-162103, экранирование, canonical, Open Graph, JSON-LD и данные гидратации.

[Границы доменов при браузерном SEO-аудите](./browser-domain-boundary.md) — browser-use, DNS и контроль редиректов.

[Параллельный SEO-аудит через Cloudflare Browser Run](./cloudflare-browser-run-seo-audit.md): ограниченный список страниц, независимые CDP-подключения, отдельные contexts и приватный отчёт. Пример с offline-тестами; интеграционная проверка выполняется отдельно.

## Безопасность PHP

[Security-релизы PHP от 17 декабря 2026 года](./php-december-2026-security.md) — 8.2.37 / 8.3.38 / 8.4.29 / 8.5.14 / 8.6.1, CVE-2026-150728, loaded version каждой FPM/CLI replica и offline inventory fixtures.

[Security-релизы PHP от 19 ноября 2026 года](./november-2026-release-checklist.md) — матрица 8.2.36 / 8.3.37 / 8.4.28 / 8.5.13, проверка backport-пакетов и работающих CLI/FPM-процессов. Обновление текущей ветки рассматривается отдельно от перехода на PHP 8.6.

[PHP2Shell: CVE-2026-109618 и CVE-2026-109619](./php2shell-cve-2026-109618-109619.md): исправленные версии и backport-пакеты, обновление веб-процессов, отдельные примеры php.ini и FPM pool, неполнота временных мер и проверка результата без эксплуатации уязвимости. Дата проверки и первоисточники указаны в статье.

[Безопасный импорт таблиц в PHP](./php-spreadsheet-import-security.md) — OpenSpout, CVE-2026-160405, лимиты воркера и откат при прерванном импорте каталога.

## Готовый набор команд

Команды ниже можно выполнить на VPS и сохранить вывод. Для сравнения провайдеров лучше запускать их в одинаковых условиях: новый сервер, та же ОС, похожее время суток и без параллельной нагрузки.

Подготовка пакетов:

```bash
sudo apt update
sudo apt install -y iperf3 mtr-tiny iputils-ping iputils-tracepath fio sysbench wget jq
mkdir -p ~/vps-test
```

Информация о сервере:

```bash
date -Is
uname -a
lscpu
free -h
df -h
ip -br addr
ip route
ip -6 route
curl -4fsS --max-time 8 https://ifconfig.me || wget -4qO- -T 8 https://ifconfig.me
curl -6fsS --max-time 8 https://ifconfig.me || wget -6qO- -T 8 https://ifconfig.me
```

Сеть через публичные `iperf3`-серверы:

```bash
iperf3 -c st.nn.ertelecom.ru -p 5202 -t 30
iperf3 -c st.nn.ertelecom.ru -p 5202 -P 5 -t 30
iperf3 -c st.nn.ertelecom.ru -p 5202 -P 5 -t 30 -R

iperf3 -c tumst.st.mtsws.net -p 3333 -t 30
iperf3 -c tumst.st.mtsws.net -p 3333 -P 5 -t 30 -R

iperf3 -c mskst.st.mtsws.net -p 3333 -P 5 -t 30
iperf3 -c mskst.st.mtsws.net -p 3333 -P 5 -t 30 -R
```

Международные проверки по публичному списку [iperf.fr](https://iperf.fr/iperf-servers.php):

```bash
# Europe, France / Paris
iperf3 -c ping.online.net -p 5200 -P 5 -t 30
iperf3 -c ping.online.net -p 5200 -P 5 -t 30 -R

# Europe, Netherlands / Serverius
iperf3 -c speedtest.serverius.net -p 5002 -P 5 -t 30
iperf3 -c speedtest.serverius.net -p 5002 -P 5 -t 30 -R

# Americas, USA / California
iperf3 -c iperf.he.net -p 5201 -P 5 -t 30
iperf3 -c iperf.he.net -p 5201 -P 5 -t 30 -R
```

Публичные `iperf3`-серверы могут быть заняты. Если один сервер отвечает `server is busy`, это не обязательно проблема VPS: стоит повторить позже или взять другой хост из списка `iperf.fr`.

Быстрый прогон по публичному списку [itdoginfo/russian-iperf3-servers](https://github.com/itdoginfo/russian-iperf3-servers):

```bash
wget -O ~/vps-test/russian-iperf3-speedtest.sh https://github.com/itdoginfo/russian-iperf3-servers/raw/main/speedtest.sh
bash ~/vps-test/russian-iperf3-speedtest.sh -f
```

Задержка, потери и маршрут:

```bash
ping -c 20 st.nn.ertelecom.ru
mtr -rwzc 100 st.nn.ertelecom.ru
tracepath st.nn.ertelecom.ru

ping -c 20 mskst.st.mtsws.net
mtr -rwzc 100 mskst.st.mtsws.net
tracepath mskst.st.mtsws.net
```

IPv6 без полного скрипта:

```bash
ip -br -6 addr
ip -6 route
curl -6fsS --max-time 8 https://ifconfig.me || wget -6qO- -T 8 https://ifconfig.me

ping -6 -c 10 -W 2 2606:4700:4700::1111
ping -6 -c 10 -W 2 ya.ru

mtr -6 -r -w -z -c 50 2606:4700:4700::1111
mtr -6 -r -w -z -c 50 ya.ru

tracepath -6 2606:4700:4700::1111
tracepath -6 ya.ru
```

Диск:

```bash
mkdir -p ~/vps-test/fio
df -h /

FIO_ENGINE=io_uring
FIO_FILE="$HOME/vps-test/fio/nvme-test.file"

fio --name=seq-write --ioengine="$FIO_ENGINE" --filename="$FIO_FILE" --size=4G --rw=write --bs=1M --iodepth=16 --direct=1 --runtime=60 --time_based --group_reporting
fio --name=seq-read --ioengine="$FIO_ENGINE" --filename="$FIO_FILE" --size=4G --rw=read --bs=1M --iodepth=16 --direct=1 --runtime=60 --time_based --group_reporting
fio --name=rand-rw --ioengine="$FIO_ENGINE" --filename="$FIO_FILE" --size=4G --rw=randrw --rwmixread=70 --bs=4k --iodepth=32 --direct=1 --runtime=60 --time_based --group_reporting
rm -f "$FIO_FILE"
```

Если `io_uring` не поддерживается на конкретном ядре или образе, повторите блок с `FIO_ENGINE=libaio`. Важно указывать `--ioengine`: с неявным `psync` `iodepth` фактически ограничивается 1, и тест хуже показывает поведение NVMe под очередью.

CPU и память:

```bash
sysbench cpu --cpu-max-prime=20000 --threads=1 run
sysbench cpu --cpu-max-prime=20000 --threads=$(nproc) run
sysbench memory --threads=$(nproc) run
```

## Что смотреть в результатах

`date`, `uname`, `lscpu`, `free` и `df` нужны не для оценки скорости, а для контекста: чтобы потом было понятно, какой сервер, ОС, CPU, память и диск тестировались.

`iperf3` проверяет пропускную способность между VPS и внешним тестовым сервером. Обычный запуск показывает направление от VPS к публичному серверу, `-R` проверяет обратное направление, а `-P 5` запускает несколько TCP-потоков. В выводе стоит смотреть не только на итоговый `Bitrate`, но и на `Retr`: большое число ретрансмитов может указывать на потери, перегруженный маршрут, проблемы конкретного тестового сервера или особенности TCP-настройки.

`ping`, `mtr` и `tracepath` помогают понять задержку, потери и маршрут до тестовой точки. Если `iperf3` показывает плохую скорость, эти команды помогают отличить слабый канал от проблемного маршрута.

IPv6 нужно проверять отдельно от IPv4. Если тариф обещает `/64 IPv6`, но `ip -br -6 addr` не показывает глобальный адрес, это вопрос к настройке сервера или панели. Если адрес есть, но `curl -6`, `ping -6` и `tracepath -6` не проходят, проблема может быть в маршруте, firewall или DNS. В `mtr` скрытые промежуточные узлы с `???` не всегда означают потерю: важнее смотреть потери на конечной точке.

`fio` показывает поведение диска. Последовательные тесты полезны для крупных файлов и бэкапов, а `rand-rw` ближе к нагрузке сайтов, баз данных и CMS с большим числом мелких операций. Для NVMe лучше использовать `io_uring` или `libaio` и файл хотя бы 4 ГБ, чтобы проверить работу с очередью, а не получить красивое число из синхронного `psync`.

`sysbench` дает грубую оценку CPU и памяти. Это не полноценный серверный бенчмарк, но его достаточно, чтобы сравнить несколько VPS между собой при одинаковых настройках.

## Публичные серверы iperf3

Для российских направлений удобно использовать список [itdoginfo/russian-iperf3-servers](https://github.com/itdoginfo/russian-iperf3-servers). В репозитории собраны публичные `iperf3`-серверы в России, список хранится в `list.yml`, а доступность проверяется автоматически.

На странице проекта есть готовый скрипт:

```bash
bash <(wget -qO- https://github.com/itdoginfo/russian-iperf3-servers/raw/main/speedtest.sh)
```

И быстрый режим:

```bash
bash <(wget -qO- https://github.com/itdoginfo/russian-iperf3-servers/raw/main/speedtest.sh) -f
```

Перед запуском удаленного shell-скрипта лучше открыть его и быстро просмотреть. Более осторожный вариант:

```bash
wget -O speedtest.sh https://github.com/itdoginfo/russian-iperf3-servers/raw/main/speedtest.sh
less speedtest.sh
bash speedtest.sh -f
```

Список полезен не как абсолютный рейтинг провайдеров, а как набор внешних точек для проверки маршрутов. Если один город или оператор показывает плохой результат, стоит перепроверить другие города, обратное направление `-R`, задержку через `ping` и трассировку маршрута.

## Как фиксировать результат

Для заметки по провайдеру достаточно записать:

- тариф, город и заявленную скорость порта;
- дату и примерное время теста;
- публичный IPv4 и наличие рабочего IPv6, если провайдер обещает IPv6;
- команду `iperf3`, сервер, порт, число потоков и длительность;
- итоговый `Bitrate` и число ретрансмитов;
- отдельно результат прямого направления и `-R`;
- вывод: это похоже на лимит тарифа, перегруженный маршрут или разовую проблему.

Такой формат проще сравнивать между провайдерами и повторять через несколько недель.

## Подпись origin и response-side Rules

[Private S3/GCS: SigV4](./cloudflare-private-s3-origin-signing.md) — проверка подписи, доступа и кеша.

[Response cookies и IP/ASN](./cloudflare-response-rules-testing.md) — проверка фаз, массивов cookies и изоляции сессий.

## BYOIP и аналитика AI Gateway

[Cloudflare BYOIP: собственный ASN](./cloudflare-byoip-asn-validation.md) — IRR, ROA, ASPA, независимые BGP/HTTP-пробы и план возврата.

[AI Gateway: метаданные](./cloudflare-ai-gateway-metadata.md) — 10 полей, UTF-8 размер, fail-closed проверка, бюджеты и маршрутизация.

## Дополнение 3 декабря — Cloudflare и S3

- [Cloudflare AI Gateway — multi-provider routing](./cloudflare-ai-gateway-multi-provider-routing.md)
- [Cloudflare WAN — проверка BGP redistribution](./cloudflare-bgp-route-redistribution.md)
- [RPKI: отказ валидатора, VRP и видимость BGP](./rpki-validator-failure-diagnostics.md)
- [Cloudflare Turnstile — региональные проверки](./cloudflare-turnstile-regional-testing.md)
- [Cloudflare R2 — лимиты пропускной способности](./cloudflare-r2-bandwidth-limits.md)

## Дополнение 5 декабря

- [Cloudflare AI Gateway — Policies и бюджеты](./cloudflare-ai-gateway-policies.md)
- [Cloudflare — аварийное восстановление аккаунта](./cloudflare-account-recovery.md)
- [Cloudflare Tunnel — ротация токена и отзыв реплик](./cloudflare-tunnel-token-rotation.md)

## Дополнение 6 декабря

- [Cloudflare — Post-Quantum TLS Readiness](./cloudflare-post-quantum-tls.md)
- [Cloudflare K2 — транспорт событий](./cloudflare-k2-event-log.md)

## Дополнение 8 декабря

- [API Shield Schema Analytics](./cloudflare-api-shield-schema-analytics.md)
- [Basin SQL metadata benchmark](./cloudflare-basin-sql-benchmark.md)

## Дополнение 9 декабря

- [R2 custom domain API migration](./cloudflare-r2-custom-domain-api-migration.md)
- [R2 Pricing 2027](../info/cloudflare-r2-pricing-2027.md)

## Дополнение 10 декабря

- [Access Public Path Overrides](./cloudflare-access-public-path-overrides.md)
- [Zaraz RUM и consent](../../info/analytics/cloudflare-zaraz-rum.md)

## Дополнение 17 декабря

- [GraphQL Analytics canonical names](../../info/analytics/cloudflare-graphql-canonical-names.md) — совместимость имён и обработка warnings в #226.
- [Gateway WebSocket Upgrade diagnostics](./cloudflare-websocket-upgrade-diagnostics.md) — попытка Upgrade, policy и HTTP-результат в #253.
- [gRPC в Workers, HTTP/2 и региональные 522](./cloudflare-grpc-workers.md) — streaming, trailers и контрольные запросы из двух colo.
- [Federated Credentials beta](./cloudflare-federated-credentials-beta.md) — fetch binding, issuer/subject и квалификация provider trust.
- [Автоматическая статистика Basin SQL](./cloudflare-basin-sql-benchmark.md) — настройка всего warehouse, обязательная compaction, предел 100 GB на снимок таблицы. RESET не подтверждает очистку статистики.
- [TLS metadata Workers/Rules/Logpush](./cloudflare-post-quantum-tls.md) — невнесённая дельта #253 с offline-классификацией.

## Дополнение 18–19 декабря

- [WAF emergency для PHP и Node.js](./cloudflare-waf-regression-testing.md) — новые правила, обновление metadata и отдельная дата выпуска Free detection.
- [Node.js runtime security](./nodejs-runtime-security-2026-12.md) — CVE-2026-143945, версии работающих процессов и безвредные JSON/SSR fixtures.
- [Tunnel ML-DSA-44 beta](./cloudflare-tunnel-token-rotation.md) — строгий PQ по каждой реплике, rotation/reconnect и evidence для #247.
- [CDN latency, 499 и WARP GeoIP](./cloudflare-network-path-diagnostics.md) — причинность, корректный знаменатель и отдельная квалификация dedicated egress в #253.

## Дополнение 20 декабря — Browser Run и bot analytics

- [Browser Run: managed crawl и SEO-инварианты](./cloudflare-browser-run-seo-audit.md) — `ownedZoneCrawl`, checkpoint/resume/cancel, полнота результатов и матрица нагрузки origin.
- [Precursor: исходы interstitial](../../info/analytics/cloudflare-precursor-outcome-analytics.md) — четыре request outcomes, семь дней, явные знаменатели и локальные fixtures.
- [Legacy Anomaly Detection: bot-score drift](./cloudflare-waf-regression-testing.md) — неизменный корпус, score/source/action и квалификация model update без автоматического изменения WAF.

## Дополнение 21 декабря — Network и Access

- [Hostname routes и authorization](./cloudflare-hostname-route-authorization.md) — exact/suffix precedence, hostname targets beta и отдельная проверка альтернативных IP-путей.
- [Access Device Authorization Grant](./cloudflare-access-device-authorization.md) — browser authorization context, polling, slow-down и expiration; локальный executable corpus.
- [Regional Gateway TLS](./cloudflare-regional-gateway-tls.md) — региональные сертификаты, client trust, наблюдаемое использование и квалификация ручного failover.

## Дополнение 22 декабря — SQL Analytics и Observability

- [SQL Analytics: account scoping](./cloudflare-sql-account-scoping.md) — effective account, account-path endpoints, CLI flags и изоляция collector credentials.
- [Observability permissions](./cloudflare-observability-permissions.md) — минимальные роли, scope всех/отдельных зон и исполняемые отрицательные проверки.
- [WARP и Conditional Access](./cloudflare-network-path-diagnostics.md#warp-transport-и-conditional-access-—-22-декабря) — независимые transport, IdP decision и проверка содержимого приложения.

[Cloudflare Observability: freshness и полнота](./cloudflare-observability-freshness.md) — ingestion lag, watermark и late arrivals.

[Agent skills: проверка происхождения](./agent-skill-provenance.md) — статический intake без исполнения.

## 31 декабря — Cloudflare Access

- [Проверка JWT приложения при переходе на ML-DSA-44](./cloudflare-access-post-quantum-jwt.md) — совместимость валидаторов, ротация ключей и доступ при неполном наборе claims.
