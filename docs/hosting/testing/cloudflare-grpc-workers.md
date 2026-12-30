---
title: Cloudflare Workers — gRPC, HTTP/2 и региональные 522
description: Как проверить gRPC и HTTP/2 в Cloudflare Workers и сопоставить ошибки 522 с регионом запроса и доступностью исходного сервера.
category: Хостинг
tag: [Cloudflare, Workers, HTTP2, gRPC, Streaming]
---

# Как проверить gRPC в Workers и локализовать HTTP 522

[Workers gRPC](https://developers.cloudflare.com/workers/runtime-apis/grpc/) описывает преобразование между native gRPC по HTTP/2 и gRPC-Web на границе Fetch API. Клиент передаёт protobuf, финальный grpc-status идёт в HTTP/2 trailers. В Worker трейлеры представлены последним фреймом тела [бинарного gRPC-Web](https://github.com/grpc/grpc/blob/master/doc/PROTOCOL-WEB.md). Отдельно проверяйте HTTP-статус и результат RPC. При HTTP 200 и grpc-status 14 вызов завершился ошибкой. Если статус потерян, результат неизвестен.

## Подготовка стенда

Для входящего native gRPC нужны включённый gRPC в зоне, TLS на 443 и согласованный h2. При выключенной опции возможен 403 до вызова Worker. Проверяйте аутентификацию в сервисе, поскольку Cloudflare Access не защищает проксируемый gRPC. На входе преобразование автоматическое. Возвращайте потоковый Response непосредственно из обработчика, в том числе для unary. Буферизация и фиксированный Content-Length способны оставить Web-трейлер в теле у native клиента (invalid envelope flags 128).

При вызове native upstream из Worker задайте `cf.grpcWeb: "convert"` в параметрах fetch. Для обычного HTTP без флага auto_grpc_convert штатный режим passthrough. Явный passthrough переопределяет этот флаг. Проверьте content type upstream, так как application/grpc-web+proto превращается в application/grpc+proto. Если поддерживается только application/grpc, согласуйте application/grpc-web. Преобразование формата данных остаётся задачей клиентской библиотеки.

| Транспорт | Unary и server stream | Client stream | Bidi |
| --- | --- | --- | --- |
| Native клиент → Worker | Да | Да | Full duplex |
| Worker → native через convert | Да | Да | Full duplex |
| Прямой gRPC-Web или Connect HTTP | Да | При потоковом теле запроса | Half duplex |
| createGrpcWebTransport из connect-web | Да | Нет | Нет |

На стенде задайте deadline и лимиты. Запишите время первого сообщения, первого ответа, закрытия отправки, последнего ответа и trailers. Для bidi отправьте одно сообщение и дождитесь ответа до второго сообщения и half-close. Для half duplex завершите отправку перед ожиданием. Отдельно проверьте отмену, backpressure, разрыв без trailers, отсутствие повторной записи после timeout и сохранность порядка сообщений.

## Что проверяет локальный тест

`node --test scripts/cloudflare-december-regression/grpc.test.mjs` поднимает эфемерный HTTP/2 h2c на loopback. Четыре метода используют синтетические protobuf-сообщения с одним varint, длину big-endian и настоящие HTTP/2 trailers. В bidi отправка второго сообщения зависит от получения первого ответа. Отдельный декодер ограниченного профиля проверяет разбивку по байтам, 0x80, обрыв, размер, отсутствие или повтор статуса, данные после трейлера. Поддерживаются только несжатые бинарные сообщения. Внешние соединения и deploy не нужны.

## Диагностика регионального 522

В [карточке FRA 24 декабря](https://www.cloudflarestatus.com/incidents/dhbos9v47xo3) зафиксирован региональный рост 522. Причину конкретного вызова устанавливайте по его собственным данным. [Документация 522](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/cloudflare-5xx-errors/error-522/) различает отсутствие SYN+ACK за 19 секунд и отсутствие данных выше TCP за 90 секунд после соединения. По одной длительности клиентского запроса фазу определить нельзя.

1. Запишите UTC, Ray ID, фактический colo, host, path, метод, версию deployment, cache, HTTP и grpc-status. Удалите токены и параметры с личными данными. Для обычного сайта дополнительно проверьте HTML, robots.txt и sitemap по отдельности.
2. Сравните с независимым colo в том же окне при одинаковых условиях. FRA 522 и AMS 200 дают региональный сигнал. Два 522 требуют расширения проверки. Пропущенный Ray ID, одинаковый colo или отличающийся маршрут лишают сравнение силы.
3. Проверьте DNS и Origin Rules, адрес Custom Domain на случай обращения Worker к собственному hostname, журналы firewall, состояние listener, нагрузку, ошибки TLS и соединения к origin. Отсутствие HTTP-записи само по себе не локализует отказ. Для gRPC отличайте отказ установки соединения от RPC deadline и потери трейлера.
4. После восстановления повторите контролируемую операцию чтения с тех же точек. Для изменяющих операций сначала проверьте состояние по ID. Не выводите длительность простоя из времени существования карточки.

Live NOTRUN — реальные зоны, ALPN/TLS, vendor conversion, внешние региональные пробы, отмена и нагрузка на стенде. Проверки loopback не подтверждают эти свойства.
