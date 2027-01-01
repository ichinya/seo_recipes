---
title: Cloudflare Tunnel — ротация токена и отзыв реплик
description: Проверка disconnect, reconnect, HA и beta-аутентификации ML-DSA-44 по каждой реплике
category: Хостинг
tag: [Cloudflare, Тестирование]
---

# Cloudflare Tunnel — ротация токена и отзыв реплик

## Что измерить при повторной регистрации

Дополнение от 29.12.2026 для [cloudflared 2026.12.2](https://github.com/cloudflare/cloudflared/releases/tag/2026.12.2). Ниже результат чтения исходного кода connector → edge. Сведения о [TLS посетителя и цепочке сертификатов](./cloudflare-post-quantum-tls.md) собирают отдельно.

| Источник | Как читать |
| --- | --- |
| [tls_info.go](https://github.com/cloudflare/cloudflared/blob/73fc76dfd2d2af8e9714d0b31fbb81b95e4f40df/connection/tls_info.go) | key_exchange относится к завершённому соединению. Поле signature_algorithm обозначает алгоритм открытого ключа конечного сертификата. В отчёте называйте его leaf_key_algorithm. Подпись издателя, CertificateVerify и вся цепочка требуют отдельных данных |
| [Метрика](https://github.com/cloudflare/cloudflared/blob/73fc76dfd2d2af8e9714d0b31fbb81b95e4f40df/connection/metrics.go) `cloudflared_tunnel_connection_tls_info` | connection_id обозначает номер слота. Сопоставьте его с репликой, поколением процесса и свежим событием регистрации. После перезапуска слот может повториться |
| [Запуск supervisor](https://github.com/cloudflare/cloudflared/blob/73fc76dfd2d2af8e9714d0b31fbb81b95e4f40df/supervisor/supervisor.go) | При включённой начальной загрузке CA без переопределения сначала загружается пул. При переподключении он уже есть, после полного рестарта потребуется снова. Обновление региона для QUIC нельзя переносить на исходное значение HTTP/2 SNI |
| [Клиент bootstrap](https://github.com/cloudflare/cloudflared/blob/73fc76dfd2d2af8e9714d0b31fbb81b95e4f40df/bootstrap/client.go) | Ограниченный таймаут попытки не ограничивает общее число повторов. Задайте общий срок и отмену на стенде |

Сохраните digest сборки и настроек без секретов, ОС, архитектуру, версию словаря значений и исходные строки. Для default и strict отдельно фиксируйте QUIC и HTTP/2, bootstrap, момент регистрации каждого слота, длительность восстановления и независимый HTTP-запрос. Сравните доступный bootstrap, отказ перед запуском, отказ после запуска с переподключением и полный перезапуск при том же отказе. Не отключайте проверку сертификатов. При потере реплики или устаревшем поколении общий результат неизвестен, даже если сосед продолжает отвечать. В `test_replicas` проверены синтетические записи. Все измерения на реальном Tunnel, смена токена и отключение реплик — NOTRUN.

[Релиз 3 декабря 2026](https://developers.cloudflare.com/changelog/post/2026-12-03-disconnect-replicas-dashboard/) добавляет отключение одной или всех реплик в Overview / Replicas. Обычная ротация препятствует открытию новых соединений со старым токеном, но не завершает уже активные. При компрометации опция Also disconnect existing replicas сначала ротирует токен, затем отключает все реплики. Не считать простой disconnect отзывом токена или остановкой процесса.

31.12.2026 в `scripts/recipe-checks/test_network.py` расширили `test_replicas`. После повторной регистрации с тем же номером слота прежний снимок дал `unknown`. Новый снимок с совпадающим временем регистрации позволил зафиксировать профиль соединения. После перезапуска процесса вновь понадобились совпадающее поколение, успешная загрузка доверенных сертификатов и свежие данные. При недоступной загрузке даже ответ HTTP 200 оставил результат неопределённым. Это синтетическая проверка сопоставления записей. Ротацию на работающем туннеле не выполняли.

## Что проверено на исходниках cloudflared

30.12.2026 на Windows amd64 с Go 1.27.5 прошли десять верхнеуровневых тестов bootstrap и три теста connection из [ревизии 73fc76df](https://github.com/cloudflare/cloudflared/tree/73fc76dfd2d2af8e9714d0b31fbb81b95e4f40df). В чистой копии этой ревизии запустите

```sh
go test -mod=readonly -count=1 -timeout 60s -run 'TestFetchRootCAs|TestFetchMetadata|TestBootstrapAttemptOutcomes|TestFetchDoesNotFollowRedirects|TestResponseValidate' -v ./bootstrap
go test -mod=readonly -count=1 -timeout 60s -run 'TestConnectionTLSInfo|TestEdgeTLSInfoFromHandshake' -v ./connection
python -B -m unittest discover -s /path/to/seo_recipes/scripts/recipe-checks -p test_network.py -k replicas -v
```

Тесты поставщика отклонили пустой и слишком большой ответы, испорченный PEM и сертификат без признака CA. Также прошли повтор после ошибки, отмена ожидания, отказ следовать редиректу, смена параметров TLS при переподключении и пересечение регистраций.

В локальном test_replicas сначала сопоставляются событие регистрации и снимок метрики по реплике, поколению и слоту. Время регистрации добавляется при объединении источников. В самой метрике такого доказательства нет. Для примера выбрано окно свежести 30 секунд. Повторно использованный слот с прошлой регистрацией, чужая реплика, пропуск или устаревший снимок дают unknown. При несовпадении алгоритма требуется разбор. Даже совпадение обоих значений подтверждает только наблюдаемые поля. Сигнал HTTP от соседней реплики не меняет этот вывод.

## Изолированный тест

Создать отдельный remotely managed tunnel с двумя управляемыми репликами и тестовым hostname, без доступа к production. Зафиксировать inventory и baseline HTTP из независимых точек. Токены хранить в защищённом secret store, не печатать в аргументах отчёта, истории shell или логах. Подтвердить полномочия оператора и согласовать downtime; при полном disconnect возможна недоступность всех маршрутов тестового tunnel.

| Этап | Ожидаемая проверка |
| --- | --- |
| Две реплики | Обе видны, тестовый HTTP проходит |
| Disconnect одной | Состояние выбранной реплики, доступность через другую, возможный reconnect |
| Rotation без disconnect | Старые активные соединения могут сохраниться, новые со старым токеном не проходят |
| Rotation + disconnect existing | Старые соединения прекращены, старый токен не открывает новые |
| Запуск с актуальным токеном | Новые соединения, HTTP и HA восстановлены |
| Повторный запуск со старым токеном | Отрицательный контроль; не использовать production токен |

Проверить Dashboard и документированный API, не изобретать endpoints или обещать моментальную консистентность. Различать replica ID, connection status, process status, HTTP и возможность повторной регистрации. При planned rotation подготовить секрет и поэтапный rollout с учётом официальной процедуры; при компрометации containment важнее непрерывности теста. Rollback означает восстановление доверенной конфигурации с действующим новым секретом, не возврат к скомпрометированному токену. При неопределённом результате остановить эксперимент, сверить inventory и эскалировать.

Связано с issue #247. Фиксировать UTC, обезличенный alias реплики, результат регистрации, независимые HTTP-пробы, окно недоступности и версию cloudflared. Удалять только собственные тестовые ресурсы после проверки. Живые операции NOTRUN.

## Post-quantum authentication beta — 17 декабря

Проверено **19.12.2026**. [Релиз](https://developers.cloudflare.com/changelog/post/2026-12-17-pq-mldsa-certificates/) добавляет ML-DSA-44 certificate authentication для участка **cloudflared → Cloudflare** с версии **2026.12.2**. X25519MLKEM768 отвечает за согласование ключа, ML-DSA-44 — за аутентификацию endpoint; наличие одного не доказывает другое. Browser → edge и Cloudflare → HTTP origin проверяются отдельно в [TLS-рецепте](./cloudflare-post-quantum-tls.md).

[Конфигурация beta](https://developers.cloudflare.com/tunnel/configuration/#post-quantum-authentication-beta) требует обновить **каждую** реплику и разрешить `api.cftunnel.com:443` для получения trust anchor. Транспорт tunnel по-прежнему требует egress `7844`: UDP для QUIC, TCP для HTTP/2. Установка `--pq` (alias `--post-quantum`) или `TUNNEL_POST_QUANTUM=true` включает ML-DSA-44 и исключает классический fallback key agreement. В default-режиме такой fallback разрешён. Начальная загрузка cloudflared и trust anchor пока опирается на классический WebPKI; «полностью post-quantum от загрузки пакета до браузера» не является результатом этого теста.

Для отдельного тестового tunnel использовать защищённый файл, уже подготовленный оператором, вместо вывода токена в CLI history:

```bash
cloudflared --version
cloudflared tunnel run --pq --token-file /run/secrets/seo-test-tunnel
```

`--token-file` и семантика transport подтверждаются [run parameters](https://developers.cloudflare.com/tunnel/reference/run-parameters/). Команда приведена для изолированного стенда; файл в репозитории отсутствует. Для испытания QUIC/HTTP2 явно выбрать соответствующий `--protocol` в service configuration. `auto` означает выбор транспорта и не доказывает, какой реально установлен. Начиная с 2026.5.0 PQ key agreement поддерживается на обоих transport; вывод из старой документации «PQ только QUIC» для beta 2026.12.2 неприменим.

### Матрица квалификации

| Сценарий стенда | Evidence и критерий |
| --- | --- |
| Default, затем strict; отдельно QUIC и HTTP/2 | Версия, параметры процесса, действительный transport и свежие connection observations после restart |
| Все реплики strict | Для каждой известны X25519MLKEM768 и ML-DSA-44; неизвестная реплика не исключается из знаменателя |
| Одна старая или default-реплика | Отказ от общего утверждения «весь tunnel strict PQ», даже при зелёном HTTP |
| Заблокирован только CA fetch 443 | Новый холодный запуск: отдельная диагностика bootstrap; ранее кешированное состояние указать явно |
| Заблокирован UDP7844 / TCP7844 | Измерить выбранный transport и доступность; отказ транспорта не превращается в разрешение классического KEX |
| Потеря одной реплики, reconnect | Свежие connection IDs/UTC, независимый HTTP, время восстановления и подтверждение crypto после reconnect |
| Rotation без disconnect / с disconnect | Сохраняется предыдущая матрица отзыва: отдельно старые активные соединения и новые попытки со старым токеном |
| Версия/flag известны, negotiated evidence отсутствует | UNKNOWN; настройка режима и успешный HTTP не заменяют подтверждение соединения |

Перед запуском определить допустимый downtime и минимальный набор повторов для расчёта p95 recovery; в отчёте указать `n`, ошибки и неполные наблюдения. Сохранять ссылку на обезличенное свидетельство, не выдумывать имена полей реальных логов. Если данная сборка не экспортирует нужный crypto-признак, результат остаётся UNKNOWN до подтверждения другим документированным способом. Заголовок HTTP origin не является свидетельством tunnel-handshake.

Rollback выполнять к заранее разрешённой доверенной конфигурации с действующим токеном. Снятие `--pq` меняет security policy и допускает fallback; это отдельное согласованное решение оператора, а не автоматическое действие при первой ошибке. Проверить затем доступность, inventory и статус всех подключений. При компрометации не восстанавливать старый токен.

### Локальные fixtures

```bash
node --test scripts/cloudflare-december-regression/security.test.mjs
```

`reviewTunnelPq()` проверяет **нормализованный checklist**, а не запускает cloudflared и не парсит vendor-логи. Синтетический PASS требует все объявленные реплики, свежие evidence после restart, оба crypto-признака, transport, CA fetch и независимый HTTP. Корпус содержит mixed replicas, дубли/пропуски inventory, старую версию, classical fallback, отсутствие сертификатного evidence, заблокированный egress и ложный зелёный HTTP. Исторический корпус 17 декабря сохранён отдельно.

Продолжение [#247](https://github.com/ichinya/seo_recipes/issues/247); диагностика связана с [#253](https://github.com/ichinya/seo_recipes/issues/253), проверка certificate chain — с [#270](https://github.com/ichinya/seo_recipes/issues/270). Новая задача не создаётся. **Live beta, disconnect, rotation, reconnect и измерение p95 — NOTRUN.**

## Hostname routing — дополнение 21 декабря

[Exact/suffix routes и hostname targets beta](./cloudflare-hostname-route-authorization.md) проверяются отдельно от token rotation: выбранный connector не подтверждает Access decision, а старые активные соединения не квалифицируют новое правило маршрута. Рецепт содержит selector, независимые IPv4/IPv6/Local DNS fixtures и план проверки новых соединений. Региональная Gateway TLS inspection и доверие её сертификатам описаны в [отдельном материале](./cloudflare-regional-gateway-tls.md); это другой участок обработки трафика.
