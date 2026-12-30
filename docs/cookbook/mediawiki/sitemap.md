---
title: Sitemap для Mediawiki
description: Как сформировать карту сайта MediaWiki через API, проверить адреса для Google и указать дату изменения страниц в lastmod.
icon: fa-solid fa-sitemap
category: Mediawiki
tag: [Mediawiki, Sitemap]
---

# Sitemap для Mediawiki

<SiteInfo name="Sitemap и YandexTurbo для Mediawiki" url="https://ichiblog.ru/my-projects/yandex_turbo_for_mediawiki/" desc="Скрипт для формирования страниц, работает через api" preview="/preview_site/github.com_ichinya_yandex_turbo_for_mediawiki.png" repo="https://github.com/Ichinya/yandex_turbo_for_mediawiki" />

Небольшое дополнение к движку MediaWiki, которая создает rss ленты. В основном, это нужно для добавления в [ЯндексТурбо](./turbo.md). Скачать можно с [GitHub](https://github.com/Ichinya/yandex_turbo_for_mediawiki)

Начиная с версии 1.2 появилась возможность построения sitemap

Шаблон сделан для webmaster Яндекса. Доступ к карте сайте получается по ссылке:

    https://site.ru/turbo/?template=sitemap

![Картинка](./sitemap-1.png)

## На счет оптимизации

Я проверяю на своем небольшом сайте на движке mediawiki, на котором примерно 100 статей. Скорость вывода страницы sitemap — примерно 600мс.

![Картинка](./sitemap-2.png)

## Проверка Sitemap для Google (28 ноября 2026)

Проверьте фактический XML endpoint, HTTP 200, namespace и абсолютные canonical URL. HTML-карта не подходит для отправки в Search Console; вложенные sitemap index не поддерживаются. Удалённые страницы, редиректы и noindex исключайте. Для крупных вики разбивайте карты на urlset и перечисляйте их непосредственно в index. См. [универсальный валидатор](../../info/google/sitemap-validation.md). Исторический замер скорости выше не перепроверялся.

## Уточнение 8 декабря — lastmod и XML

Для статьи используйте дату последней значимой правки, не время генерации. Дата без времени допустима; время должно иметь Z или явный UTC offset. Для MediaWiki API сохраняйте timezone исходного timestamp, не добавляйте Z к локальному времени. XML формируйте сериализатором, не ручной конкатенацией: обычные кавычки для атрибутов, экранирование амперсанда в URL; типографские кавычки в тексте допустимы. Проверить локальный экспорт [валидатором](../../info/google/sitemap-validation.md), включая отсутствующий offset, невозможную дату, curly quotes в атрибутах и корректный UTF-8. Реальный генератор не изменялся.
