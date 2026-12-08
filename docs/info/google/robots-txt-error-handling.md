---
title: Google robots.txt — ошибки HTTP, DNS и WAF
description: Диагностика доступности robots.txt и регрессионные проверки
category: Google
tag: [Google, SEO, robots.txt, Мониторинг]
---

# Google robots.txt — обработка ошибок

[Документация Google](https://developers.google.com/crawling/docs/robots-txt/robots-txt-spec), проверена 4 декабря 2026. Уточнение от 2 декабря описывает поведение краулера, не новый алгоритм.

| Ответ | Ожидаемое поведение Google |
| --- | --- |
| 2xx | Обработка полученных правил |
| 3xx | Как минимум пять переходов; при исчерпании лимита трактуется как 404 |
| 4xx кроме 429 | Нет ограничений robots.txt; 403 не защищает контент |
| 429/5xx, первые 12 часов | Приостановка обхода, повторные попытки получения файла |
| 429/5xx далее до 30 дней | Последняя корректная копия; без неё обход остановлен |
| Ошибка дольше примерно 30 дней | Если сайт в целом доступен, поведение как без файла; иначе обход остановлен |
| DNS, timeout, reset | Обычно обход остановлен до восстановления, без fallback на кэш |

Кэш Google обычно до 24 часов, при ошибках может храниться дольше. Это не гарантия точного расписания обхода. RFC 9309 и реализация Google не тождественны. robots.txt не механизм авторизации.

## Проверка собственного сайта

```bash
: "${SITE:?set your authorized HTTPS origin}"
curl -sS --connect-timeout 5 --max-time 15 -D headers.txt -o robots.txt "$SITE/robots.txt"
curl -sS -L --max-redirs 5 --max-time 20 -o /dev/null -w '%{http_code} %{num_redirects}\n' "$SITE/robots.txt"
```

Проверять GET, а не только HEAD; статус, тело UTF-8, отсутствие HTML challenge, размер не более 500 KiB, ожидаемые правила, cache headers, DNS A/AAAA и TLS. Проверять обычный URL и origin отдельно, если разрешено; независимые IPv4/IPv6 точки. User-Agent Googlebot в curl не подтверждает идентичность Google. Сопоставлять реальные проверенные запросы с Search Console, WAF events и origin logs.

## Матрица тестов (только staging)

| Fixture | Проверка |
| --- | --- |
| 200 с ожидаемыми правилами | Тело и MIME, хеш, доступность |
| 200 HTML challenge | Не считать успешным получением правил |
| 301/302, цепочка и loop | Каждый Location, конечный статус |
| 401/403/404 | Ошибка конфигурации, если правила обязательны |
| 429/503 | Отдельный alert, не считать главную 200 доказательством |
| NXDOMAIN/SERVFAIL/timeout | Отдельная классификация DNS/transport |
| CDN stale cache | Сравнить версию и возраст с origin |
| WAF challenge | Проверить событие и точечную политику без общего отключения защиты |

Nginx: выделить location = /robots.txt, проверить реальный файл и отсутствие fallback на SPA. WordPress: проверить виртуальный robots.txt и конфликт физического файла. Laravel: проверить middleware, auth, rate limits и route fallback. Cloudflare: сверить cache key, WAF и фактический HTTP-ответ, не разрешать доступ по одному UA. Не индуцировать ошибки на production ради теста Googlebot. Для мониторинга сохранять UTC, регион, HTTP/exit code, hash и идентификатор запроса, без секретов. После исправления проверить независимые пробы и последующее сканирование; не обещать мгновенную переиндексацию.

[Google Crawling Changelog](https://developers.google.com/crawling/docs/changelog) · [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309). Живые тесты не выполнялись.

## Проверка robots.txt каждого перехода URL (8 декабря)

[Google, уточнение 7 декабря](https://developers.google.com/search/docs/crawling-indexing/troubleshoot-crawling-errors): разрешённый исходный URL с редиректом на запрещённый может отображаться как blocked by robots.txt. Это не редирект самого файла robots.txt. На согласованном списке origins проверять каждый URL до запроса: scheme/host/port, правила Googlebot для текущего origin, путь и query, HTTP-статус и Location. Разрешать относительный Location через URL resolution; неизвестный origin, downgrade, loop или превышение лимита остановить. При недоступном robots.txt применять отдельно описанную политику ошибок; не считать UNKNOWN разрешением. Не переносить credentials между origins. Фикстуры: allow→allow, allow→disallow на том же и другом origin, blocked start, loop, 503 robots, неизвестный origin. Не запрашивать запрещённую цель в режиме эмуляции обхода; ручная диагностика только разрешённой инфраструктуры. Search Console и verified crawler logs — отдельная проверка.
