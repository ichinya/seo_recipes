---
title: Cloudflare — проверка постквантового TLS
description: Матрица совместимости TLS без изменения production
category: Хостинг
tag: [Cloudflare, TLS, Security]
---

# Cloudflare — Post-Quantum TLS Readiness

Проверено 06.12.2026. [Project Quantum Leap](https://blog.cloudflare.com/project-quantum-leap/) объявляет цель завершить постквантовый переход в 2027 году. Это roadmap, не подтверждение готовности всех продуктов. Гибридный обмен ключами и постквантовая аутентификация сертификатами — разные свойства.

Отдельно проверьте [цепочку доверия и сроки замены CA](./tls-certificate-chain-readiness.md). По группе обмена ключами её определить нельзя.

## Методика

На разрешённом тестовом домене записать версии OpenSSL, curl, ОС, браузера и cloudflared. Проверить доступные группы клиента, не считать неизвестный алгоритм отключённой поддержкой на сервере.

```bash
openssl version -a
openssl list -tls-groups
curl -V
# Подставить собственный тестовый домен
HOST=staging.example.org
openssl s_client -connect "$HOST:443" -servername "$HOST" -verify_hostname "$HOST" -verify_return_error -tls1_3 -groups X25519MLKEM768 </dev/null
openssl s_client -connect "$HOST:443" -servername "$HOST" -verify_hostname "$HOST" -verify_return_error -tls1_3 -groups X25519 </dev/null
```

Команды требуют клиента с соответствующими группами; unsupported помечать отдельно. Проверять реально согласованную группу, сертификат и успешность верификации, не только exit code. Не использовать insecure-флаги. Для CDN → origin проверять фактическое соединение по серверной телеметрии; прямой тест origin не доказывает параметры соединения CDN. Tunnel проверять отдельно по версии, транспорту и доступным метрикам.

| Срез | Проверка |
| --- | --- |
| Edge TLS | Гибридная и классическая группы, SNI, сертификат |
| Origin TLS | Реальные negotiated параметры CDN → origin |
| Tunnel | Тестовый connector, reconnect, доступность HTTP |
| IPv4/IPv6 и несколько ASN | DNS, TCP, handshake, HTTP, p50/p95 ошибок и задержек |
| SEO | Контроль публичных страниц, robots.txt и sitemap; фактические crawler logs отдельно |

Повторить одинаковые URL и таймауты до/после на staging. UA поисковика не доказывает реальное поведение робота. Не менять production TLS policy ради эксперимента; при деградации остановить пилот, вернуть тестовую конфигурацию и сохранить обезличенный отчёт. Отдельно фиксировать отсутствие данных, fallback и ошибки сертификата. Реальные тесты NOTRUN.

## Согласованная группа TLS — дельты 11 и 15 декабря

Проверено **17.12.2026**: [Rules field от 11 декабря](https://developers.cloudflare.com/changelog/post/2026-12-11-tls-client-key-exchange-group/) и [Workers metadata от 15 декабря](https://developers.cloudflare.com/changelog/post/2026-12-15-tls-client-key-exchange-group/). Закрывается пробел файлов, отмеченный в [#253 от 16 декабря](https://github.com/ichinya/seo_recipes/issues/253#issuecomment-7766131119); новая задача не требуется.

| Поверхность | Поле |
| --- | --- |
| Rules language | `cf.tls_client_key_exchange_group` |
| Worker incoming request | `request.cf.tlsClientKeyExchangeGroup` |
| HTTP Requests Logpush | `ClientTLSKeyExchangeGroup` |

По [Workers Request reference](https://developers.cloudflare.com/workers/runtime-apis/request/#incomingrequestcfproperties) metadata описывает согласованную группу **client → Cloudflare**. Worker получает её после handshake; ответ Worker не меняет уже согласованный обмен. `UNK` означает отсутствие сообщённой группы при TLS; `NONE` — соединение без named group. Отсутствие свойства означает недоступные metadata. Классическая группа не доказывает, что клиент вообще не поддерживает PQ.

| Raw value | Класс локального адаптера | Интерпретация |
| --- | --- | --- |
| `X25519MLKEM768` | `hybrid_pq` | Наблюдается известная гибридная группа |
| `X25519`, `P-256` | `classical` | Наблюдается известная классическая группа |
| `UNK` | `unknown_reported` | Не считать классической автоматически |
| `NONE` | `no_named_group` | Отдельное наблюдение, не пропуск |
| Нет cf/свойства, null, пустая строка | `metadata_missing` | Пропуск; сохранять признак presence и raw |
| Другая строка или неверный тип | `unrecognized` | Сохранить исходное значение для проверки схемы |

Для Workers пустая строка/null — защитная обработка адаптера, не обещанные значения свойства. У Rules пустая строка, напротив, документирована для недоступных metadata; у Logpush `NONE` также может означать отсутствие TLS. Поэтому таблица адаптера Workers не заменяет правила нормализации каждой поверхности. Новая группа с подстрокой MLKEM не классифицируется автоматически. Таблица не является полным реестром криптографических групп.

Данные [Rules](https://developers.cloudflare.com/ruleset-engine/rules-language/fields/reference/cf.tls_client_key_exchange_group/) и [Logpush](https://developers.cloudflare.com/logs/logpush/logpush-job/datasets/zone/http_requests/) сверять с конкретным запросом и актуальной схемой. Client-supplied diagnostic header не считать TLS metadata. Если передавать диагностику к origin через header, edge должен перезаписать его и origin должен доверять только проверенному edge path.

[Regression fixtures](https://github.com/ichinya/seo_recipes/tree/main/scripts/cloudflare-december-regression) проверяют перечисленные классы, отсутствующее cf, неизвестную будущую группу, неверный тип и spoofed header, который не подменяет metadata. `classifyTlsRequest` сохраняет raw/presence и всегда маркирует leg как client_to_cloudflare; origin TLS остаётся отдельной проверкой.

В staging-квалификации сопоставить известные hybrid/classical клиенты с фактическим handshake, Workers и доступными Rules/Logpush данными. Для 403 искать HTTP action/rule: WAF block после handshake не равен TLS failure. По прежней матрице проверить HTML, robots.txt, sitemap и API отдельно. Не вводить PQ-only правило для публичного сайта по результату этой классификации. Live TLS/Worker/Logpush и поведение поисковых роботов **NOTRUN**.

## Origin TLS: отдельное наблюдение от 22 декабря

[Rules changelog](https://developers.cloudflare.com/rules/changelog/) и [field reference](https://developers.cloudflare.com/ruleset-engine/rules-language/fields/reference/cf.tls_origin_key_exchange_group/) описывают `cf.tls_origin_key_exchange_group` в response phases. В отличие от client→edge, это edge→origin; при Tiered Cache — DC, обратившийся к origin. Hybrid X25519MLKEM768, X25519/P-256 classical, UNK — TLS с неизвестной группой; пустая строка — нет origin TLS для этого запроса (HIT, HTTP или edge-generated response). Missing header не равен пустой строке; неизвестный enum сохраняется отдельно. Ни одна группа не доказывает chain authentication или миграцию CA (#270).

На тестовом hostname с явным разрешением временно добавить Response Header Transform с динамическим значением поля. Проверить независимые client/edge и origin observations; сравнить MISS, повторный HIT, Tiered Cache и edge response, исключить spoofed header, удалить диагностический header после проверки. Не изменять production TLS/сертификаты. Offline: `node --test scripts/cloudflare-december-regression/december23.test.mjs`; live NOTRUN.
