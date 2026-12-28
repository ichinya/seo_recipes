---
title: Атрибуция Google AI UK
description: Сегментация googsrc=ai-uk и проверка сохранения query string
icon: fa-solid fa-chart-line
category: Аналитика
tag: [Google, Аналитика, AI Mode]
---

# Атрибуция Google AI UK

[Документация Google от 1 декабря 2026 года](https://developers.google.com/search/docs/monitor-debug/identify-google-search-traffic): параметр googsrc=ai-uk добавляется к органическим ссылкам генеративных функций для пользователей Великобритании, включая Discover. Не применяется к Ads; не влияет на индексирование или ранжирование. Это частичный сигнал, который можно подделать.

## Сегментация

GA4: извлечь параметр из landing URL через GTM или серверный слой, записать контролируемый признак ai_uk_marker как event-scoped custom dimension; в Explorations отфильтровать landing page_view. Яндекс.Метрика: сегмент по URL входа либо параметр визита, переданный после согласия. Не переписывать source/medium и не добавлять UTM автоматически. В Nginx, Laravel и Cloudflare анализировать исходный URL только HTML landing requests, исключать ассеты и ботов, не сохранять секретные query fields. Если query скрыт в логах, результат UNKNOWN.

## Локальная классификация

```python
from urllib.parse import urlsplit, parse_qs

def classify(url):
    values = parse_qs(urlsplit(url).query, keep_blank_values=True).get("googsrc", [])
    if len(values) > 1:
        return "ambiguous"
    return "ai_uk_marker" if values == ["ai-uk"] else "unmarked"
```

| URL query | Результат |
| --- | --- |
| googsrc=ai-uk | ai_uk_marker |
| x=1&googsrc=ai-uk | ai_uk_marker |
| googsrc=ai%2Duk | ai_uk_marker |
| googsrc=ai-uk&googsrc=other | ambiguous |
| googsrc=ai-uk&googsrc=ai-uk | ambiguous |
| googsrc=AI-UK | unmarked |
| xgoogsrc=ai-uk | unmarked |
| googsrc= | unmarked |

## Редиректы и canonical

На тестовом домене проверить HTTP→HTTPS, canonical host, CMS-редиректы и URL с существующими параметрами. Для фиксированного доверенного хоста Nginx допустим return 301 https://example.com$request_uri; сохранить path и query без открытого редиректа. В Laravel передавать исходную query string в заранее определённый адрес, не в произвольный пользовательский destination. Проверить правила Cloudflare Preserve query string. Записать маркер до очистки URL и только с необходимым согласием. Canonical указывает на эквивалентный чистый URL, сохраняет функциональные параметры, не удаляет маркер редиректом до аналитики. Проверить цепочку curl -I и браузерное событие после перехода.

Сверять Search Console AI Performance с GA4/Метрикой на сопоставимых периодах и свойствах: click, page view и session различаются; блокировщики, consent, география и пропуски параметров влияют на результат. Отсутствие маркера не означает отсутствие AI-трафика; присутствие не удостоверяет источник. Реальная интеграция аналитики не выполнялась.

[Search Console Generative AI API](./google-generative-ai-api.md): агрегаты показов/кликов отдельно от маркеров и серверных логов.
