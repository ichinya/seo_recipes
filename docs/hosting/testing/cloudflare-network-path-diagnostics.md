---
title: Cloudflare — CDN latency, HTTP 499 и WARP GeoIP
description: Разделение задержки, отмены запроса клиентом, cache HIT и геолокации dedicated egress
category: Хостинг
tag: [Cloudflare, CDN, WARP, Diagnostics, Тестирование]
---

# Cloudflare — CDN latency, HTTP 499 и WARP GeoIP

## Как различить маршрут и ответ приложения

Если используете Hiddify, запишите версию клиента и сверьтесь с [примечаниями к её выпуску](https://github.com/hiddify/hiddify-app/releases). После обновления повторите проверку с тем же профилем. Поведение конкретного устройства здесь не измерялось.

Используйте только свой HTTPS-стенд с уникальным маркером страницы и журналом входящего соединения. Заранее задайте ожидаемые резолвер и выход для каждой пары «прямой путь или назначенный прокси» × «IPv4 или IPv6». Ограничьте каждый опыт одним запросом с таймаутом и без входа, повторов и переходов по Location. Сопоставьте ответы A и AAAA, семейство фактического соединения, псевдоним выхода на приёмнике, SNI, проверку сертификата, статус и маркер. При прокси DNS может выполняться удалённо. Отключённый IPv6 помечайте как неприменимый. Предусмотренный split DNS не является признаком утечки.

| Локальная запись в test_path | Ожидали и получили |
| --- | --- |
| Ошибка DNS, timeout, отказ TLS | Три разных результата до интерпретации HTTP |
| Другой выход, 200 без маркера | Неожиданный маршрут или посторонняя страница. Возможен captive portal |
| 301, 302, 303, 307, 308 при ожидаемом выходе | `redirect`, адрес назначения не запрашиваем |
| 304 или отсутствующий статус | `unknown`, доступность содержимого по этой записи не определить |
| 401, 403, 429 | Требуется вход, отказ, ограничение частоты. Причина отказа и география требуют независимой проверки |
| 200 и маркер при ожидаемом выходе | Получено ожидаемое содержимое |

30.12.2026 проверил классификацию в памяти командой `python -B -m unittest discover -s scripts/recipe-checks -p test_network.py -k test_path`. В тестах поочерёдно убирал из успешного примера каждое поле. Если нет результата DNS или TLS, ожидаемого или фактического выхода, HTTP-кода либо наблюдения за маркером при 200, итог остаётся `unknown`. Для распознавания редиректа маркер страницы не нужен. Сбой TLS или неожиданный выход имеют приоритет над записанным HTTP-кодом.

В той же команде test_path_loopback запускает локальный HTTP-сервер и посредник с фиксированным адресом назначения в отдельных потоках. Для каждого семейства адресов проверяются прямое соединение и запрос через посредника. Сервер получил ровно по 20 запросов на IPv4 и IPv6 в Linux с Python 3.13.18. Все пять кодов редиректа сохранили Location, ни один переход по нему не выполнен. Контрольные ответы 200, 304, 401, 403 и 429 также совпали. В Windows с Python 3.12.10 IPv4 прошёл, подключение к ::1 было запрещено системой с WinError 10013. Такой пропуск выводится отдельно.

Повторить обе проверки в Linux можно из корня репозитория в Bash без доступа контейнера к внешней сети.

```sh
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  -v "$PWD/scripts/recipe-checks:/tests:ro" \
  python@sha256:e7eb637a371cde6969075753238611dfda78dc9eeea4b5790708ebf4f1addee7 \
  python -B -m unittest discover -s /tests -p test_network.py -k test_path -v
```

Этот опыт измеряет HTTP только на loopback. Успех DNS и TLS и соответствие внешнего адреса в классификатор переданы как синтетические данные. Параметры маршрутизации операционной системы не меняются.

В отдельном профиле браузера и только с согласия участника используйте собственный STUN. Сопоставьте тип ICE-кандидата и наблюдение сервера. Локальное имя mDNS не раскрывает внешний маршрут. Отсутствие кандидата может зависеть от ОС и разрешений браузера. Не сохраняйте IP, SDP и учётные данные. Удалите временный профиль и журналы. Реальные DNS, прокси, WebRTC и проверка kill switch — NOTRUN.

Проверено **19.12.2026**. Рецепт продолжает [Network Path Diagnostics #253](https://github.com/ichinya/seo_recipes/issues/253) вместе с [WebSocket Upgrade](./cloudflare-websocket-upgrade-diagnostics.md) и [TLS metadata](./cloudflare-post-quantum-tls.md). Он задаёт протокол сбора evidence; локальные fixtures не имитируют измерения Cloudflare.

## Кейс 17–18 декабря: HIT ещё не означает быстрый ответ

В [карточке `kd9clyqk8rp5`](https://www.cloudflarestatus.com/incidents/kd9clyqk8rp5) Cloudflare зарегистрировала повышенную HTTP latency **17 декабря 17:15 UTC**, закрыла карточку **18 декабря 17:12 UTC**. В сообщении от 18 декабря 02:33 UTC развёртывание fix было назначено на 06:00 UTC. Провайдер предупредил о задержке начала ответа 2–10 секунд для небольшой доли запросов, включая cached content, и возможных 499 при коротких клиентских timeout. В первоначальной записи также упоминались отдельные R2 409. Эти интервалы описывают публичную карточку, а не непрерывный downtime каждой зоны.

Для собственного сайта собрать контрольный URL с неизменным содержимым, одинаковым cache key и измерить DNS/TCP/TLS/TTFB/total. Регистрировать HTTP protocol, deadline клиента, cache status, PoP, CF-Ray и UTC. Проверить реальный marker тела: 200 с challenge или неполным ответом не проходит проверку страницы.

| Наблюдение | Допустимый вывод |
| --- | --- |
| Cache HIT и большой TTFB | Ответ из кеша может быть медленным; измерение задержки всё равно необходимо |
| 499 в Cloudflare logs | Клиент отменил запрос до полного завершения; это не отправленный клиенту HTTP response |
| 499 и отсутствующий OriginIP | Причина и этап не установлены; cache hit может не требовать origin |
| 499 при положительных body bytes | Передача тела началась; отсутствие/ноль байтов не доказывает обратного |
| MISS/BYPASS или высокий upstream timing | Направление расследования; необходимы связанные origin/client observations |
| Рост 499 совпал с provider incident | Временное пересечение, не автоматическая атрибуция каждого запроса |
| 499 после операции записи | Исход операции UNKNOWN до reconciliation; автоматический повтор запрещён в этом рецепте |

Семантика 499 и ограничения атрибуции подтверждены [Error 499](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-499/). По одному коду нельзя отличить закрытие вкладки, deadline, задержку origin, edge или доставки. История изменений [HTTP/3 cancellation reporting](https://developers.cloudflare.com/changelog/post/2026-10-09-http3-499-reporting-improvement/) — дополнительная причина сравнивать одинаковые протоколы и учитывать изменения telemetry, а не объявлять рост счётчика аварией.

### Сопоставимые группы и знаменатель

Для каждой группы фиксировать endpoint, client population, protocol и UTC window; PoP сравнивать только при сопоставимом составе этих групп. Экспорт должен включать и 499, и остальные eligible requests. Доля отмен — взвешенное количество 499 / взвешенное количество всех запросов группы. Для sampled export применять документированный вес к обоим числам. Если неизвестен знаменатель, вес или полнота выгрузки, результат UNKNOWN, не ноль и не 100%.

Latency завершившихся запросов считать отдельно от отменённых: отмена цензурирует наблюдение. Для p50/p95 указать размер выборки, ошибки и распределение deadlines. `OriginResponseDurationMs` может включать путь до origin, Argo/Tiered Cache; не объявлять это чистым временем CPU приложения. Нужны связанные origin-side timings. Успех повторной GET-пробы не доказывает причину предыдущего отказа; для операций записи сначала проверить транзакцию по application ID.

### План проверки — NOTRUN

1. Выбрать read-only HTML, robots.txt, sitemap и небольшой cached объект в собственном staging. Зафиксировать baseline из разрешённых сетей и лимит числа запросов.
2. При неизменных URL/headers/client сравнить HIT и MISS, нормальный deadline и короткий тестовый timeout. Сохранить клиентские timings; 499 искать в логах, не ожидать его в curl response.
3. Сопоставить тот же CF-Ray и UTC с Logpush и origin; для статистики выгрузить всю группу, удалить повторы и сохранить sampling metadata. Поля конкретной экспортной схемы сверить с [HTTP requests dataset](https://developers.cloudflare.com/logs/logpush/logpush-job/datasets/zone/http_requests/).
4. Сравнить завершившиеся запросы и cancellation rate до/во время/после provider window. Для собственной зоны resolution подтвердить повторными probes; время закрытия карточки не является измерением восстановления клиента.
5. Сохранить обезличенные данные, настройки и итог CONFIRMED/UNKNOWN для каждой причины. Не повышать production timeout и не выключать кеш/защиту по одному 499. Отдельно проверять R2 409 и application retry contract.

## WARP dedicated egress: GeoIP не равно доступности

[Карточка `qknwl1v68721`](https://www.cloudflarestatus.com/incidents/qknwl1v68721) открыта **18 декабря 07:25 UTC**, последнее отображённое обновление — 07:26 UTC. На проверку 19 декабря состояние **Investigating**. Область: некоторые third-party services неверно определяют местоположение **WARP dedicated egress IPs**. Карточка не подтверждает сбой всех consumer WARP-клиентов или всей сети Cloudflare.

Для разрешённого тестового устройства отдельно сохранить:

- фактически наблюдаемый egress IP и IPv4/IPv6 family;
- configured dedicated egress и ожидаемую страну этого выхода;
- third-party GeoIP provider, версию/дату базы при доступности, результат для **того же IP** и UTC;
- HTTP availability, Cloudflare PoP, физическую страну клиента и client mode как разные поля.

Неверный GeoIP может наблюдаться при успешном HTTP. PoP и физическая страна не подменяют ожидаемую страну dedicated egress. Отказ конкретного сайта может быть связан с его geographic policy, но для этого нужна собственная корреляция decision/request; один неверный lookup не доказывает причину 403 или timeout.

Квалификация: сравнить свой normal path и WARP path на одинаковом URL/клиенте, выполнить разрешённые lookup через две независимые базы, зафиксировать IP change и повторить после обновления provider status. Не менять production egress policy ради пробы. Для обращения в поддержку сохранить redacted client diagnostics по [официальной инструкции](https://developers.cloudflare.com/cloudflare-one/team-and-resources/devices/cloudflare-one-client/troubleshooting/diagnostic-logs/); диагностический архив может содержать персональные сведения и не предназначен для публичного PR.

Provider report, собственный GeoIP mismatch и transport failure остаются отдельными результатами. Live WARP и внешние GeoIP lookup при подготовке **NOTRUN**.

## WARP transport и Conditional Access — 22 декабря

Успешные TCP/TLS и получение HTTP-ответа подтверждают соединение с наблюдаемым endpoint. Они не доказывают, что IdP разрешил доступ или приложение вернуло ожидаемую страницу. Cloudflare документирует [Conditional Access policies Entra ID в Access](https://developers.cloudflare.com/cloudflare-one/tutorials/entra-id-conditional-access/) и [повторную аутентификацию client sessions](https://developers.cloudflare.com/cloudflare-one/team-and-resources/devices/cloudflare-one-client/configure/client-sessions/). Доступность IdP и team domain необходима для аутентификации, но не гарантирует прохождение policy.

| Наблюдение | Transport | Conditional Access | Содержимое приложения |
| --- | --- | --- | --- |
| Успешные TCP/TLS, HTTP 403 и связанный IdP policy deny | AVAILABLE | DENIED | Проверяется отдельно |
| HTTP 403 без связанного IdP evidence | AVAILABLE при подтверждённых TCP/TLS | UNKNOWN | Не подтверждено одним status |
| HTTP 200 с login/challenge page | AVAILABLE при подтверждённых TCP/TLS | По IdP evidence | Ожидаемый marker отсутствует |
| Успешный контрольный URL другого приложения | Не подтверждает transport нужного приложения | UNKNOWN для нужного flow | UNKNOWN |

Сопоставлять обезличенные flow/request, application, device и UTC с correlation evidence IdP. Нормализованное общее `observedAt` в fixture — идентификатор связанного эпизода; сырые события разных систем не обязаны иметь одинаковые timestamps. При сборе нужна явная карта корреляции, а не соединение любых событий в одном минутном окне. Generic 403, geolocation lookup, PoP или физическая страна не определяют решение Conditional Access. При противоречивых наблюдениях сохранить независимые результаты и исследовать корреляцию; не отключать WARP или policy как автоматическое исправление.

`warp-conditional-access.mjs` возвращает отдельные `transport`, `conditionalAccess` и `application`; raw IdP token, email и device IDs не попадают в отчёт. Регрессии проверяют успешный transport с отказом, login page, чужое/устаревшее evidence и TLS failure:

```bash
node --test scripts/cloudflare-december-regression/warp-conditional-access.test.mjs
```

Live qualification **NOT_RUN**: на собственном staging связать разрешённый и отклонённый policy flow с client trace, redacted IdP sign-in outcome и ожидаемым content marker; повторить для того же приложения и клиента через согласованные пути. Отдельно записать transport, authorization, content и GeoIP. Локальные synthetic inputs не подтверждают отказ Microsoft/Cloudflare и не атрибутируют его provider incident.

## Regression fixtures

```bash
node --test scripts/cloudflare-december-regression/security.test.mjs
```

`diagnoseHttpLatency()` не выводит причину из cache status/OriginIP и запрещает автоматический retry. `summarize499Cohort()` требует явной полноты группы, проверяет weights, duplicates и одинаковую cohort identity. `diagnoseWarpGeoip()` связывает lookup только с наблюдаемым egress IP; сохраняет UNKNOWN при отсутствии времени/ожидаемой страны и не связывает consumer WARP с dedicated-egress incident.

`security-2026-12-19.json` — синтетические observations, не Logpush capture. `fixture-*`, documentation IPs и указанные latency служат только входами отрицательных тестов. Реальный origin, Cloudflare logs и производительность не квалифицированы.

## Hostname paths и региональная TLS inspection — 21 декабря

[Hostname route/target qualification](./cloudflare-hostname-route-authorization.md) разделяет exact/longest-suffix selection, Gateway DNS и авторизацию; прямые IPv4/IPv6 и Local Domain Fallback требуют независимого evidence. [Regional Gateway TLS](./cloudflare-regional-gateway-tls.md) добавляет certificate/trust inventory, свежие соединения после ручного переключения и rollback. Processing region не подменяет ingress PoP, DNS/network-policy location или GeoIP. Новый исполняемый корпус — `network-2026-12-21.test.mjs`; исторические latency/499/WARP fixtures сохранены.
