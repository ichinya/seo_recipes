---
title: "Cloudflare regional Gateway TLS: сертификаты, переключение и восстановление"
description: "Инвентаризация сертификатов и trust stores, ручной failover, Selected/In-use, expiry и локальная TLS-регрессия"
category: Хостинг
tag: [Cloudflare, Gateway, TLS, Тестирование]
---

# Cloudflare regional Gateway TLS: сертификаты, переключение и восстановление

Проверено **21 декабря 2026 года**. [Релиз 18 декабря](https://developers.cloudflare.com/changelog/post/2026-12-18-regional-gateway-certificates/) добавил regional Cloudflare-managed/customer-managed Gateway certificates и самостоятельное переключение processing region. Для каждого региона с TLS inspection нужен отдельный сертификат. Cloudflare описывает ограничение использования его private key через Geo Key Manager; приведённый ниже лабораторный тест не измеряет и не воспроизводит географическое enforcement.

Рецепт продолжает [#253](https://github.com/ichinya/seo_recipes/issues/253). Он проверяет конфигурацию, доверие и функциональное восстановление HTTPS, не криптографическую стойкость.

## Где действует processing region

Регион относится к **Gateway HTTPS decryption и HTTP inspection** на поддерживаемых on-ramps. Он не определяет, к какому ingress PoP подключился клиент или Tunnel, и не переносит Gateway DNS/network-policy processing в выбранный регион. Cloudflare One Client должен использовать Traffic and DNS mode. Эти границы описаны в [Data residency for Cloudflare One](https://developers.cloudflare.com/data-localization/how-to/zero-trust/).

Региональная настройка не заменяет проверку origin TLS, сертификата публичного сайта, Tunnel authentication или WARP dedicated egress GeoIP. Успешный HTTP и географическое имя в subject сертификата не доказывают, где выполнялась inspection.

**Failover выполняется явно оператором.** Подготовленный резервный регион не включает автоматическое переключение. Переход может прерывать соединения и вызывать потерю пакетов несколько минут или дольше; обещание бесшовного переключения из этого релиза не следует. Источник: [официальная процедура](https://developers.cloudflare.com/data-localization/how-to/gateway-regional-services/).

## Inventory до переключения

Сохраните приватный снимок с UTC и ссылками на подтверждающие артефакты:

| Объект | Evidence |
| --- | --- |
| Account и политика | Разрешённые processing regions, текущий регион, DLS entitlement и утверждённые границы fallback |
| Region settings | Region key из account inventory, TLS inspection setting, выбранный certificate ID |
| Сертификат | Management type, assigned region, status, validity interval и fingerprint публичного сертификата |
| Клиенты | Представительные устройства, system trust store и отдельные trust stores приложений |
| Контрольные endpoints | Известный HTTPS content marker, ожидаемый HTTP-код, допустимый бюджет interruption и recovery |
| Восстановление | Прежний регион, сохранённый certificate/configuration и критерии ручного возврата |

Используйте фактические region keys аккаунта; display name и country code не являются их заменой. Доступны только provisioned regions и Earth (default). `EARTH` в нашем JSON — **локальный sentinel**, не значение для отправки в vendor API.

Для каждой предполагаемой destination заранее создать/активировать региональный сертификат и распространить его по нужным trust stores. Регион certificate не меняется после создания. Public certificate можно распространять устройствам вне региона; это не переносит разрешение на использование private key. Не помещайте private keys в отчёт, fixtures или PR.

Для custom CA проверьте также требования [Deploy custom certificate](https://developers.cloudflare.com/cloudflare-one/team-and-resources/devices/user-side-certificates/custom-certificate/), включая CA constraints и key usage. Проверка только одного браузера не квалифицирует приложения с собственным хранилищем доверия.

## Available, Selected и In-use

| Состояние | Интерпретация для проверки |
| --- | --- |
| Available | Сертификат активирован и может быть выбран при выполнении условий |
| Selected | Выбран для региона; регион может быть неактивен или inspection выключена |
| In-use | Выбранный сертификат используется для inspection активного региона |
| Selected/In-use после истечения срока | Не считать автоматически выведенным из эксплуатации; проверить expiry и свежие TLS-соединения |

Новый expired certificate выбрать нельзя, но уже выбранный сертификат может продолжать использоваться после expiry, вызывая ошибки клиентов. Поэтому `In-use` и HTTP 200 не заменяют validity check. После переключения проверьте active region, TLS setting и именно используемый certificate, как описано в [Verify the configuration](https://developers.cloudflare.com/data-localization/how-to/gateway-regional-services/#verify-the-configuration).

Существующий регионализованный аккаунт может временно продолжать работать с прежним global certificate. Это compatibility path при миграции, а не доказательство новой региональной границы private-key use. Включение regional inspection квалифицируется отдельно от просто работающего старого TLS.

## Матрица квалификации

| Этап | Что измерить | Что не засчитывать |
| --- | --- | --- |
| Подготовка A и B | Entitlement, distinct certificate per region, validity, доверие каждого required store | Только наличие PEM-файла или доверие system store вместо application store |
| Baseline в A | Новое TLS-соединение, нужный certificate, HTTP/content, inspection evidence | Старую persistent session без нового handshake |
| Явное A → B | UTC изменения, readback active region, In-use B, свежие соединения всех клиентов | Только сохранённую dashboard настройку или статус Selected |
| Отказ доверия одного приложения | Ошибка trust/chain/hostname отдельно от TCP/HTTP | Выключение TLS verification как способ «исправить» результат |
| Пропуск/expiry certificate B | Отдельные ошибки подготовки и соединения | Нулевые метрики вместо неизвестного результата |
| Явный возврат B → A | Сохранённый certificate/config A, readback и новые успешные пробы | Возврат к удалённому или недоверенному certificate |
| Возврат в Earth | Разрешённое расширение географической политики и default TLS settings | Автоматическое сохранение прежней regional restriction |

Все проверки реального Cloudflare account **NOTRUN**. До выполнения зафиксируйте допустимый interruption budget, sample count и период наблюдения; recovery time считайте по реально собранным пробам. Для p95 нужен заранее выбранный достаточный набор повторов. Не приписывайте provider latency или outage событию переключения только по времени.

Возврат в **Earth (default)** снимает ограничение processing одним выбранным регионом и использует account default TLS settings. Это самостоятельное решение о политике. Если такой fallback допустим и inspection включена, его сертификат и доверие тоже готовят заранее. Возврат в Earth не удаляет provisioned regions и их конфигурацию.

Во время rotation сохраните старый certificate/config до проверки replacement на клиентах. Лишь затем выводите прежний сертификат из эксплуатации и удаляйте вручную установленные копии из соответствующих stores. Успешный rollout нового сертификата не доказывает удаление старого из всех приложений. TLS inspection и trust requirements: [Gateway TLS decryption](https://developers.cloudflare.com/cloudflare-one/traffic-controls/http-policies/tls-decryption/).

## Реальные локальные проверки и их предел

```bash
node --test scripts/cloudflare-december-regression/network-2026-12-21.test.mjs
node scripts/cloudflare-december-regression/network-2026-12-21-cli.mjs scripts/cloudflare-december-regression/network-2026-12-21.json
```

**68/68 PASS** на Node v24.24.0 и OpenSSL 3.5.10. В этот корпус входят также [hostname route/target проверки](./cloudflare-hostname-route-authorization.md).

`reviewRegionalSnapshot()` проверяет соответствие settings/certificate/trust stores и свежих probe observations; `reviewRegionalSwitch()` отдельно оценивает подготовку, активный destination после изменения и rollback. Нет implicit fallback в Earth, а missing, stale, duplicate и foreign evidence не дают PASS. Другая региональная принадлежность сертификата, истечение срока или недоверие клиента дают FAIL. PASS означает согласованность переданного evidence, не разрешение на production switch.

`inspectPublicCertificate()` действительно разбирает публичный X.509 через [Node.js crypto](https://nodejs.org/docs/latest-v24.x/api/crypto.html#class-x509certificate), проверяет CA и validity, возвращает fingerprint. Он не выводит assigned region из subject и не заменяет certificate-chain verification клиентом.

Отдельный интеграционный тест генерирует две эфемерные CA и server certificates, запускает два HTTPS server **только на 127.0.0.1** и открывает новые TLS-соединения с `rejectUnauthorized: true`. Проверяются рабочий A, отказ B при доверии только A, переход к B после подготовки обоих trust anchors, возврат к A и отказ при неверном hostname. Ключи находятся во временном закрытом каталоге и удаляются; ключей в репозитории нет. При отсутствии OpenSSL 3 этот тест явно SKIP/NOTRUN, а не фиктивный PASS.

Локальные server A/B — функциональная модель смены доверенной CA, а не региональные Cloudflare edge. Она не доказывает Geo Key Manager, реальное расположение private key, распространение настроек по сети или поведение настоящих browser/app trust stores. JSON содержит synthetic normalized evidence, не Cloudflare API response; assignment и inspection observations требуют своих подтверждений. В отчёте сохранены `geographicEnforcement: NOT_MEASURED`, `providerQualification: NOTRUN` и `action: REPORT_ONLY`.

Для диагностики DNS/TCP/TLS/HTTP и независимого egress см. [Network Path Diagnostics](./cloudflare-network-path-diagnostics.md); отзыв Tunnel replicas остаётся в [отдельном рецепте](./cloudflare-tunnel-token-rotation.md).
