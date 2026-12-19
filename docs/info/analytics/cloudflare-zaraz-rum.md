---
title: Cloudflare Zaraz — RUM и consent
category: Аналитика
tag: [Cloudflare, RUM, Consent]
---

# RUM через Zaraz

[Changelog 09.12.2026](https://developers.cloudflare.com/changelog/post/2026-12-09-real-user-monitoring-in-zaraz/), проверен 10.12. Zaraz может загружать RUM beacon; для загрузки после согласия назначить компоненту consent purpose. Географические условия — отдельная настройка CMP. Не считать сам факт установки Zaraz гарантией согласия или правового соответствия.

На тестовом сайте отключить дублирующий legacy beacon только после инвентаризации, записать baseline. В чистых браузерных contexts с разрешённым тестовым трафиком фиксировать сетевые запросы, время consent, navigation и lifecycle. Проверять URL beacon по текущей документации, не по предположению.

| Fixture | При обязательном consent |
| --- | --- |
| До выбора / отказ | Нет RUM beacon |
| Согласие | Beacon только после разрешения, без двойной загрузки |
| Отзыв | Проверить прекращение дальнейшего сбора; ранее отправленные данные не исчезают автоматически |
| Разные регионы | Соответствие явной политике, не подмена географии заголовком |
| Vue SPA | Route transitions, отсутствие повторной инициализации |
| WordPress | CMP, кеш, HTML и отсутствие дублей |

Сравнить p75 LCP/INP/CLS при достаточной выборке, coverage, долю consent, географию и версию приложения. RUM, CrUX и Lighthouse не взаимозаменяемы; consent создаёт selection bias. Не сохранять cookies, IP и персональные данные в публичных отчётах. Локальный fixture проверяет только контракт событий, браузер и Zaraz NOTRUN. См. [CrUX](./crux-ad-metrics.md).
