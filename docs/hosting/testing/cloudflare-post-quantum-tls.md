---
title: Cloudflare — проверка постквантового TLS
description: Матрица совместимости TLS без изменения production
category: Хостинг
tag: [Cloudflare, TLS, Security]
---

# Cloudflare — Post-Quantum TLS Readiness

Проверено 06.12.2026. [Project Quantum Leap](https://blog.cloudflare.com/project-quantum-leap/) объявляет цель завершить постквантовый переход в 2027 году. Это roadmap, не подтверждение готовности всех продуктов. Гибридный обмен ключами и постквантовая аутентификация сертификатами — разные свойства.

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
