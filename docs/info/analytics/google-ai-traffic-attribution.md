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

## Как сверить отчёт Generative AI в GA4 с Search Console

В [обновлении GA4 от 10 декабря](https://support.google.com/analytics/answer/9164320) появился [отчёт Generative AI](https://support.google.com/analytics/answer/19061024). Он получает из Search Console данные о показах и кликах в AI Overviews и AI Mode. Сравнивайте одну страницу, страну и устройство. Отчёт не даёт оснований приписывать конкретному клику сеанс или покупку.

Для [настройки связи](https://support.google.com/analytics/answer/10737381) нужны роль редактора ресурса GA4 и подтверждённое владение ресурсом Search Console. Проверьте выбранный веб-поток, совпадение охвата страниц и публикацию коллекции Search Console. История отчёта начинается 18 мая 2026 года. Для конкретного ресурса учитывайте также даты создания потока и подтверждения владения.

| Наблюдение | Как интерпретировать |
| --- | --- |
| Связи нет | Уточнить ресурс и поток. Данных для сравнения нет |
| Коллекция не опубликована | Проверить видимость отчёта |
| Данные ещё не поступили | Отложить сравнение и сохранить дату наблюдения |
| Весь период до 18 мая | Период вне доступной истории |
| Страница вне охвата | Проверить хост, путь и выбранный ресурс |
| Данные есть с двух сторон | Сверить клики, показы и рассчитанный CTR |

**Пример на вымышленных данных.** Ресурс Search Console `https://shop.example/`, GA4 `demo`, поток `web-1`, страница `/catalog/`, страна GBR, мобильные устройства. Период 1–7 декабря 2026 года, границы суток America/Los_Angeles, область `generativeAi`, дата источника 10 декабря, `observed_at=2026-12-29T07:00:00Z`. В [выгрузке Search Console](./google-generative-ai-api.md) 12 кликов и 300 показов. В отчёте GA4 сначала видно 11 и 280. Проверьте задержку и охват. После появления тех же 12 и 300 CTR равен 4% в обоих отчётах. При нуле показов оставьте CTR неопределённым.

Тест `test_search_console` в `scripts/recipe-checks/test_reports.py` сравнивает только агрегаты. Сеансы GA4, переходы по метке и серверный журнал остаются отдельными измерениями. Связь между ресурсами не создавалась, проверка в аккаунте — `NOTRUN`.
