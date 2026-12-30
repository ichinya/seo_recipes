---
title: WordPress Browser Extension
description: Официальное расширение WordPress для Chrome, Chromium, Safari и Firefox Desktop; проверка функций, разрешений и сохранения сессии
icon: fa-brands fa-wordpress
category: WordPress
tag: [WordPress, Browser Extension, Chrome, Safari, Firefox, Разработка, Тестирование, SEO]
---

# WordPress Browser Extension

13 августа 2026 года WordPress представил официальное open-source расширение для браузеров:

- Google Chrome;
- Chromium-based browsers;
- Safari на macOS.

17 декабря 2026 года опубликован [анонс Firefox Desktop](https://wordpress.org/news/2026/12/wp-browser-extension-firefox/). Минимальная версия — Firefox 140. Это расширение на общей кодовой базе с Chrome/Safari; дата анонса не равна дате загрузки пакета в магазин. При проверке 19 декабря [Firefox Add-ons](https://addons.mozilla.org/en-US/firefox/addon/wordpress-browser-extension/) показывал версию 1.1.0 и обновление 12 декабря. Поддержка Firefox Android этим анонсом не подтверждена.

Расширение работает с уже существующими WordPress-сайтами и не требует устанавливать отдельный plugin на каждый сайт.

## Что оно решает

Обычная WordPress admin bar удобна для администратора, но меняет реальный viewport страницы и иногда мешает проверять:

- sticky headers;
- scroll effects;
- full-height blocks;
- mobile layout;
- fixed elements;
- визуальные сдвиги.

Расширение позволяет скрыть admin bar, но оставить основные административные shortcuts в toolbar браузера.

## Возможности

По официальному анонсу расширение умеет:

- определять WordPress-сайт;
- показывать, выполнен ли вход;
- быстро открывать Dashboard;
- открывать редактор текущего post/page/taxonomy/template;
- открывать Site Editor для template-backed pages;
- хранить launcher сайтов, где пользователь авторизован;
- скрывать/показывать admin bar;
- отображать block boundaries на готовой странице;
- открывать phone-sized preview;
- reload с cache busting;
- очищать данные текущего сайта с сохранением входа в WordPress;
- открывать Random Post в версии 1.1, когда сайт поддерживает random redirect WordPress 7.2.

## Где установить

Официальная публикация WordPress содержит ссылки на:

- Chrome Web Store;
- Mac App Store;
- [Firefox Add-ons — WordPress Browser Extension](https://addons.mozilla.org/en-US/firefox/addon/wordpress-browser-extension/);
- исходный код расширения на GitHub.

Перед установкой лучше переходить именно из официального материала WordPress.org или репозитория проекта, чтобы не перепутать расширение с одноимённой копией.

## Несколько WordPress-сайтов

Расширение особенно удобно, если администрируется много сайтов.

Обычная схема:

```text
site-a.ru
site-b.ru
client-site.ru
staging.example.ru
```

После входа сайты попадают в локальный launcher браузера, поэтому переходить между ними можно без отдельной страницы закладок.

## Быстрый переход к текущей странице

Если открыта публичная страница:

```text
https://example.ru/example-article/
```

расширение может предоставить shortcut к редактору именно этого объекта, если пользователь авторизован и WordPress способен определить соответствующий content entity.

Это полезнее, чем вручную:

```text
Dashboard → Posts → search → Edit
```

## Проверка страницы без admin bar

Для визуального QA полезный сценарий:

1. открыть страницу авторизованным администратором;
2. скрыть admin bar через расширение;
3. проверить desktop layout;
4. проверить sticky/fixed UI;
5. сравнить с anonymous/incognito session.

Важно: отсутствие admin bar всё равно не делает сессию полностью анонимной. WordPress и plugins могут менять HTML для logged-in пользователя.

Поэтому для финального visitor-test нужен incognito/отдельный browser profile или неавторизованный запрос.

## Block boundaries

Расширение умеет рисовать границы блоков на rendered frontend.

Это удобно для диагностики:

- неожиданного padding/margin;
- вложенности Group/Columns;
- full-width blocks;
- конфликтов block styles;
- элементов, визуально выглядящих как один блок, но состоящих из нескольких вложенных блоков.

Это frontend-debug tool, а не замена редактору Gutenberg.

## Phone-sized preview

Phone-sized preview полезен для быстрой проверки:

- navigation;
- hero section;
- CTA;
- таблиц;
- horizontal overflow;
- cookie banners;
- mobile ads;
- sticky buttons.

Но это не полноценная device emulation.

Для проверки реального mobile rendering дополнительно используйте:

- Chrome DevTools device mode;
- настоящий смартфон;
- Lighthouse/PageSpeed;
- remote device testing при необходимости.

## Reload с cache busting

После изменения CSS/JS браузер/CDN/plugin cache может показывать старую версию.

Расширение предоставляет быстрый cache-busting reload.

Это полезно для QA, но не доказывает, что cache invalidation сайта работает корректно у обычных пользователей.

Отдельно проверяйте:

```text
browser cache
page cache
object cache
CDN cache
CSS/JS optimization cache
service worker / PWA cache
```

## Очистка cookies и localStorage

Эта функция удобна при тестировании:

- consent banner;
- feature flags;
- onboarding;
- login/session issues;
- cart state;
- local preferences;
- A/B experiments.

Функция Clear site data рассчитана на сохранение WordPress login, но удаляет другое локальное состояние. Проверяйте отдельно корзину, consent и custom SSO cookies на staging: сохранение обычного WordPress входа не гарантирует сохранение каждой дополнительной сессии. Отдельная команда Clear all extension data в настройках удаляет preferences, detection cache и My Sites самого расширения.

## Firefox: квалификация версии 1.1.0

Сначала зафиксируйте browser/OS/extension build, WordPress/theme/plugins и manifest permissions. Используйте отдельный профиль со staging-сайтами `site-a.example.test` и `site-b.example.test`, без production cookie. Профиль без расширения — контроль. Для каждого опыта сохраняйте обезличенный результат и время; расширение при подготовке рецепта не устанавливалось, browser qualification **NOTRUN**.

| Сценарий | Наблюдаемый результат |
| --- | --- |
| Firefox 140 и актуальный Desktop | Popup открывается и прокручивается; все действия доступны при клавиатурной навигации |
| Firefox 139 / неизвестная платформа | Не выдавать результат поддерживаемой конфигурации; мобильную версию отдельно квалифицировать |
| Admin bar выключена | Shortcuts остаются доступны; anonymous HTML/SEO проверены отдельной сессией |
| Post/page/template | Editor URL соответствует текущему объекту и сайту, без перехода на другой staging |
| Clear site data на A | Вход A сохранён, synthetic localStorage A удалён; cookie/storage B не затронуты |
| My Sites / popup icons | Сетевые запросы к сайтам/аватарам описаны; чувствительные URL, cookies и данные аккаунта не попадают в публичный отчёт |
| Random Post поддерживается | Redirect ведёт только на разрешённый опубликованный объект; проверяется существующим `check_redirect.py` |
| Random Post отсутствует | Отсутствие capability не трактуется как неисправность всего расширения |

Заявление «нет analytics» не означает отсутствие сети: [privacy policy от 14 декабря](https://wordpress.github.io/browser-extension/privacy-policy/) описывает обращения к самому WordPress-сайту, изображениям аватаров и иконок. Браузер может добавлять cookies назначения. Перед установкой сверяйте именно пакет из официального магазина и список разрешений, а не только название.

Офлайн-файлы [`scripts/wp72-regression/browser_extension.py`](https://github.com/ichinya/seo_recipes/blob/f54a3555e3132313f781bd938f8d0c133ac7e3ae/scripts/wp72-regression/browser_extension.py), `browser-extension-fixtures.json` и `test_browser_extension.py` проверяют интерпретацию synthetic evidence: потеря login, изменение чужого storage и отсутствие anonymous control не получают PASS. Тесты не управляют Firefox и не подтверждают работоспособность расширения.

```bash
python3 -B -m unittest discover -s scripts/wp72-regression -p 'test_*.py' -v
python3 -B scripts/wp72-regression/check_redirect.py
```

## SEO-сценарий после публикации статьи

Пример короткого QA:

```text
1. открыть опубликованную страницу
2. скрыть admin bar
3. проверить desktop layout
4. открыть phone preview
5. проверить block boundaries при проблеме верстки
6. cache-busting reload
7. затем отдельно проверить anonymous response через curl/incognito
```

После этого технические проверки:

```bash
curl -I https://example.ru/article/
curl -fsS https://example.ru/article/ | grep -i canonical
```

И проверить:

- title;
- meta description;
- canonical;
- robots;
- structured data;
- Open Graph;
- изображения;
- Core Web Vitals.

Browser Extension ускоряет ручную часть, но не заменяет эти проверки.

## Проверка после обновления WordPress/plugin/theme

Практический smoke-test:

```text
home
category/archive
post
page
search
404
form
mobile menu
logged-in editor shortcut
```

С расширением проще быстро переключаться между frontend и editor.

## Staging

Если расширение запоминает staging-сайт, не забывайте, что сам staging должен быть защищён от индексации и случайных внешних действий.

Лучше:

- HTTP Basic Auth/VPN;
- отдельные test credentials;
- `noindex` как дополнительный, а не единственный слой;
- отключенная реальная отправка email/payment/webhook;
- тестовые API keys.

## Privacy

Официальный анонс указывает:

- обработка происходит на устройстве;
- preferences хранятся в браузере;
- список сайтов хранится локально;
- нет tracking/analytics расширения.

Это хороший baseline, но как и для любого browser extension следует проверять permissions при каждом существенном обновлении.

## Security

Browser extension работает в контексте сайтов, где пользователь может иметь административный доступ.

Правила:

- устанавливать только официальный build;
- не использовать случайные fork/копии с такими же названиями;
- обновлять браузер;
- не держать production admin sessions в небезопасном profile;
- использовать MFA для WordPress/admin SSO;
- проверять permissions extension.

## Чем отличается от WordPress Playground

В SEO Recipes уже есть отдельный материал про WordPress Playground.

| Инструмент | Основной сценарий |
| --- | --- |
| Browser Extension | Работа и QA существующих сайтов |
| Playground | Изолированные воспроизводимые WordPress-окружения |
| Playground + MCP | Безопасный стенд для AI/coding agents |
| DevTools | Низкоуровневая browser/network/debug диагностика |

Они не заменяют друг друга.

## Практический набор инструментов

Для разработки WordPress удобно сочетать:

```text
Browser Extension
+ DevTools
+ WP-CLI
+ Playground
+ staging
+ external monitoring
```

Расширение закрывает главным образом «последнюю милю» между публичной страницей и административным интерфейсом.

## Что проверить при первом запуске

1. Определяет ли расширение ваш WordPress-сайт.
2. Видит ли logged-in state.
3. Открывает ли правильный editor для текущей страницы.
4. Работает ли Site Editor shortcut на block theme.
5. Корректно ли скрывается admin bar.
6. Работает ли phone preview.
7. Работают ли block boundaries.
8. Что именно удаляется при clear cookies/localStorage.
9. Не конфликтует ли extension с корпоративной browser policy.
10. Какие permissions запрошены.

## Источники

- [Introducing the WordPress Browser Extension — 13 августа 2026](https://wordpress.org/news/2026/08/browser-extension/)
- [WordPress Browser Extension для Firefox — 17 декабря 2026](https://wordpress.org/news/2026/12/wp-browser-extension-firefox/)
- [Firefox Add-ons: официальный пакет и permissions](https://addons.mozilla.org/en-US/firefox/addon/wordpress-browser-extension/)
- [Privacy policy — 14 декабря 2026](https://wordpress.github.io/browser-extension/privacy-policy/)
- [Исходный код WordPress Browser Extension](https://github.com/WordPress/browser-extension)
- [WordPress Playground](./playground.md)
