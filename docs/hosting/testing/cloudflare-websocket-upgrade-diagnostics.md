---
title: Cloudflare Gateway — диагностика WebSocket Upgrade
description: Разделение попытки Upgrade, решения Gateway и результата HTTP handshake
category: Хостинг
tag: [Cloudflare, Gateway, WebSocket, Diagnostics]
---

# Cloudflare Gateway — WebSocket Upgrade diagnostics

Проверено **17.12.2026**. [Релиз 16 декабря](https://developers.cloudflare.com/changelog/post/2026-12-16-websocket-upgrade-filtering/) добавляет `ws.upgrade` для HTTP Allow/Block policies Gateway. Селектор отмечает попытку клиента, даже если соединение не перешло в WebSocket. Для заблокированной попытки ожидается HTTP **403**, а не 302 на block page. Gateway не инспектирует содержимое WebSocket-сообщений.

Рецепт развивает [Network Path Diagnostics #253](https://github.com/ichinya/seo_recipes/issues/253). Ошибки DNS/TCP/TLS, решение HTTP policy и результат приложения сохраняются раздельно. Сам по себе 403 не доказывает ни Gateway block, ни географическое ограничение.

## Точные поля наблюдения

| Поверхность | Имя | Значение |
| --- | --- | --- |
| Gateway HTTP policy | `ws.upgrade` | Boolean selector попытки Upgrade |
| Gateway HTTP Logpush | `IsWebSocketUpgrade` | Boolean для HTTP-запроса |
| GraphQL `gatewayL7RequestsAdaptiveGroups` | `isWebsocketUpgrade` | `1` для попытки, `0` для остальных запросов |

Имена и различие типов подтверждены [HTTP policies](https://developers.cloudflare.com/cloudflare-one/traffic-controls/http-policies/common-policies/#filter-websocket-traffic) и [Logpush dataset](https://developers.cloudflare.com/logs/logpush/logpush-job/datasets/account/gateway_http/). Регистр в `isWebsocketUpgrade` отличается от Logpush. Не применять `Boolean(value)` к строке `"false"`; отсутствие поля сохранять как UNKNOWN. GraphQL aggregate не является индивидуальным handshake и не сопоставляется с одной HTTP-ошибкой только по времени.

## Диагностическая матрица

| Наблюдение | Допустимый вывод |
| --- | --- |
| Попытка Upgrade, HTTP/1.1 101 | HTTP Upgrade успешен; дальнейший обмен сообщениями ещё не проверен |
| Попытка, 403, коррелированное Gateway Block и rule ID | Блокировка Gateway подтверждена для этого запроса |
| Попытка, 403 без корреляции или после Allow | HTTP-отказ; источник требует проверки |
| Попытка, 200 | Обычный HTTP-ответ; Upgrade не завершён |
| Попытка, 302 | Редирект; не считать ожидаемым ответом Gateway WS Block |
| 401 / 429 | Отдельно аутентификация / ограничение частоты |
| Нет HTTP-ответа | Продолжить DNS/TCP/TLS/timeout диагностику; не присваивать HTTP-причину |
| Флаг false при 101, Block при 101 | Противоречивые данные: проверить корреляцию, типы и схему |
| Нет поля / неверный тип | UNKNOWN или ошибка качества данных |

Для подтверждения Block нужны выбранная policy revision, matched rule/action и связь с тем же HTTP-запросом. Совпадения hostname и соседней минуты недостаточно. Данные Gateway и origin собирать в отдельных полях; не додумывать origin status при остановке на edge. Logpush `HTTPStatusCode: 0` означает отсутствие возвращённого ответа, а не HTTP-код. HTTP/2 extended CONNECT этим HTTP/1.1 сценарием не квалифицируется.

Если запрос дошёл до сервера и вы видите 101, проверьте, какой подпротокол согласован и удалось ли обменяться сообщениями. В [примере с Hono, Bun и локальным workerd](./hono-websocket-negotiation.md) клиент отклоняет один из ответов 101 ещё до события `open`.

## Regression fixtures

[Корпус и runner](https://github.com/ichinya/seo_recipes/tree/main/scripts/cloudflare-december-regression) содержат разные normalizers для Logpush boolean и GraphQL `0/1`, отсутствующие/повреждённые поля, успешный 101, коррелированный Block, постороннюю policy, Allow с последующим 403, redirect, 401/429 и противоречивые наблюдения. Попытка передать GraphQL aggregate в per-request diagnosis отклоняется.

```bash
node --test scripts/cloudflare-december-regression/contracts.test.mjs
```

Объект `gatewayPolicy` в fixtures — наша аннотация о проверенной корреляции, не заявленный формат Logpush. Локальная модель не определяет, какая реальная policy сработала.

## План квалификации — NOTRUN

1. Подготовить staging hostname с контролируемым WebSocket echo и обычным HTTPS endpoint. Снять baseline policy/order, доступность HTTP-инспекции, версии клиента, UTC и таймаут. Существующий Do Not Inspect учитывать при анализе порядка правил.
2. Через разрешённый Gateway path проверить обычный GET, Upgrade с ответом 101, намеренный отказ тестового origin и тестовую WS Block policy. Зафиксировать request-level correlation, статус, matched action/rule и признак Upgrade.
3. После Allow проверить handshake и небольшой синтетический echo отдельно. Успешная Allow policy не обещает 101; успешный 101 не обещает отсутствие последующих разрывов.
4. Сравнить IPv4/IPv6 и доступные тестовые ASN при одинаковом URL/клиенте. Отсутствие DNS/TCP/TLS-связности не включать в число Gateway HTTP blocks. Повторы Logpush учитывать отдельно; агрегаты GraphQL не складывать с ними как дополнительные события.
5. Проверить обычные страницы, robots.txt и sitemap при неизменных прикладных правилах. Вернуть staging policy revision и сохранить обезличенный результат. Публичный SEO-трафик и трафик устройства через Gateway имеют разные пути.

Реальный Gateway, handshake/echo, Logpush delivery и GraphQL queries **NOTRUN**. Проверка содержимого WebSocket frames не заявляется.

## Продолжение диагностики 19 декабря

[CDN latency, HTTP 499 и WARP GeoIP](./cloudflare-network-path-diagnostics.md) добавляет две независимые ветви #253: cache HIT при медленном ответе и dedicated egress с неверным third-party GeoIP. Попытка WebSocket Upgrade, cancellation в HTTP-логе и geographic policy не объединяются в одну причину по совпадению времени.
