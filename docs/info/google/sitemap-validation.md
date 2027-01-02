---
title: Google — проверка Sitemap и Sitemap Index
description: Локальная проверка XML, вложенных индексов, URL и доступности
icon: fa-solid fa-sitemap
category: Google
tag: [Google, SEO, Sitemap, XML]
---

# Валидация Sitemap

[Обновление документации 27 ноября 2026](https://developers.google.com/search/updates) перенесло старые действующие рекомендации: вложенные sitemap index не поддерживаются, HTML-карта не является отправляемой в Search Console картой. Это не новые ограничения.

Используйте XML urlset или поддерживаемые форматы, а для больших наборов — один или несколько отдельных sitemap index, непосредственно перечисляющих карты. Один XML-файл: до 50 000 URL (или карт в index) и до 50 МБ без сжатия. URL абсолютные, предпочитаемые canonical, предназначенные для индексирования. См. [официальные правила](https://developers.google.com/search/docs/crawling-indexing/sitemaps/large-sitemaps) и [создание Sitemap](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap).

Если карта строится по каталогу готовых страниц, сравните её со списком материалов из CMS. Два маршрута могут записать один HTML-файл, и тогда в корректной карте будет отсутствовать целая страница. В [примере со статической сборкой](../../hosting/testing/hono-ssg-output-collisions.md) показано, как поймать такую ошибку до публикации.

## Локальный валидатор XML

Python 3, только доверенные локальные XML, без сетевых запросов и распаковки. Для gzip предварительно распакуйте с ограничением размера. Передайте корневой файл и, если это index, сопоставление URL дочерних карт с локальными файлами. Проверяются namespace, тип корня, лимиты, абсолютные HTTP(S) URL, повторы и вложенность. Не является полной XSD-валидацией.

```python
import sys
import re
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
LIMIT = 50 * 1024 * 1024
def valid_lastmod(value):
    # W3C Datetime profile: reduced dates, or time with explicit offset.
    if re.fullmatch(r"[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2})?)?", value):
        date.fromisoformat(value + {4: "-01-01", 7: "-01", 10: ""}[len(value)])
        return
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]+)?)?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])", value):
        raise ValueError("invalid lastmod format or missing timezone")
    datetime.fromisoformat(value.replace("Z", "+00:00"))

def read(path):
    with open(path, "rb") as f:
        data = f.read(LIMIT + 1)
    if len(data) > LIMIT or b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("size or unsupported XML declaration")
    # Restrict to UTF-8 before declaration checks to exclude UTF-16 bypass.
    data.decode('utf-8-sig', errors='strict')
    if b'\x00' in data:
        raise ValueError('unsupported XML encoding')
    root = ET.fromstring(data)
    kinds = {NS+"urlset": NS+"url", NS+"sitemapindex": NS+"sitemap"}
    if root.tag not in kinds:
        raise ValueError("unsupported root/namespace")
    entries = list(root)
    if not 1 <= len(entries) <= 50000:
        raise ValueError("entry count")
    urls = []
    for entry in entries:
        loc = entry.findall(NS+"loc")
        if entry.tag != kinds[root.tag] or len(loc) != 1:
            raise ValueError("invalid entry")
        url = (loc[0].text or "").strip()
        u = urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname or u.fragment or u.username or u.password or any(c.isspace() for c in url):
            raise ValueError("invalid URL: "+url)
        lastmods = entry.findall(NS+"lastmod")
        if len(lastmods) > 1:
            raise ValueError("duplicate lastmod")
        if lastmods:
            if len(lastmods[0]):
                raise ValueError("nested lastmod")
            valid_lastmod((lastmods[0].text or "").strip())
        urls.append(url)
    if len(set(urls)) != len(urls):
        raise ValueError("duplicate URL")
    return root.tag, urls

kind, urls = read(sys.argv[1])
mapping = dict(arg.split("=", 1) for arg in sys.argv[2:])
if kind == NS+"sitemapindex":
    if set(mapping) != set(urls):
        raise ValueError("provide each child as URL=local-file")
    seen = set()
    for url in urls:
        child_kind, pages = read(mapping[url])
        if child_kind != NS+"urlset":
            raise ValueError("nested index: "+url)
        if seen.intersection(pages):
            raise ValueError("duplicate across maps")
        seen.update(pages)
    print("OK", len(seen), "pages")
else:
    print("OK", len(urls), "pages")
```

Сохраните как validate_sitemap.py; вызов: python3 validate_sitemap.py sitemap.xml либо python3 validate_sitemap.py index.xml 'https://example.com/pages.xml=pages.xml'. Используйте отдельные фикстуры: корректная карта, HTML вместо XML, вложенный индекс, повтор URL, отсутствующий loc.

## Проверка опубликованных URL

Для небольшого заранее утверждённого списка собственных URL выполните GET с ограничением частоты и тайм-аутом:

```bash
while IFS= read -r url; do
  curl -sS --max-time 15 -o /dev/null -w '%{http_code} %{url_effective}\n' "$url" || exit 1
  sleep 1
done < approved-urls.txt
```

Не подавайте произвольные URL из непроверенной карты в сетевой сканер. Проверяйте 200, отсутствие soft 404, noindex и блокировок; сравнивайте HTML/HTTP canonical с URL карты, при необходимости используйте rendered DOM. Для cross-site sitemap и путей учитывайте правила владения и области действия Google. Исключайте редиректы и удалённые страницы; проверяйте lastmod на соответствие значимому изменению. Отправьте XML в подтверждённое свойство Search Console, проверьте отчёт Sitemaps; принятие не гарантирует индексацию.

Связано: [404/410](./404-410-soft-404.md). Проверка реального сайта не выполнялась.

## Уточнение 8 декабря — lastmod и XML

[Google, обновление 7 декабря](https://developers.google.com/search/updates): перенесены действующие рекомендации, не новый алгоритм. Формат W3C Datetime требует timezone при наличии времени. Валидатор проверяет календарь, синтаксис и повтор lastmod в urlset и index; не проверяет достоверность даты изменения. Python 3.11+; локальные доверенные UTF-8 файлы.

| Fixture | Результат |
| --- | --- |
| 2026-12-07 | PASS |
| 2026-12-07T12:00:00Z | PASS |
| 2026-12-07T12:00:00+05:00 | PASS |
| 2026-12-07T12:00:00 | FAIL |
| 2026-02-30 | FAIL |
| xmlns=“http://www.sitemaps.org/schemas/sitemap/0.9” | FAIL: XML syntax |
| Обычные типографские кавычки в текстовом содержимом | Не являются ошибкой XML |

См. [W3C Datetime](https://www.w3.org/TR/NOTE-datetime) и [Google Sitemap](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap). Проверить также даты в дочерних картах и в index; lastmod index относится к самой карте. Не заменять дату изменения датой каждого запуска генератора.
