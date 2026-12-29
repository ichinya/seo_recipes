---
title: WordPress 7.0 и 7.1
description: WordPress 7.0 и 7.1, проверка исправлений CVE-2026-87902 по веткам, границы защиты WAF и безопасное обновление сайта
icon: fa-brands fa-wordpress
category: WordPress
tag: [WordPress, WordPress 7.0, WordPress 7.1, Security, Обновление, AI, Gutenberg]
---

# WordPress 7.0 и 7.1: изменения и безопасное обновление

WordPress 7.0 «Armstrong» вышел 20 мая 2026 года, а WordPress 7.1 «Mary Lou» — 19 августа 2026 года. Ветка 7.x добавляет AI-инфраструктуру, меняет административный интерфейс, развивает адаптивные стили и переносит часть обработки изображений в браузер.

**Проверка 29 декабря 2026 года.** Для рабочего сайта выберите поддерживаемый стабильный выпуск с актуальными исправлениями. Уточните ветку, фактически установленную сборку и совместимость расширений. Номер из HTML или заголовка ответа может относиться к кешу.

## Как проверить исправление CVE-2026-87902

[Бюллетень WordPress](https://github.com/WordPress/wordpress-develop/security/advisories/GHSA-7hp8-65ch-5whp) опубликован 22 сентября. В тот же день вышел [выпуск 7.1.2](https://wordpress.org/news/2026/09/wordpress-7-1-2-release/). При выборе шаблона страницы ошибка обработки пути могла привести к включению локального PHP-файла. Возможность выполнения кода без авторизации зависела от темы и конфигурации сервера. Оценка **9,2 по CVSS v4** относится к этой записи. Условия прежней проблемы с ролью автора, Imagick и Ghostscript сюда не переносятся.

| Ветка | Пример до исправления | Первая исправленная сборка в этой ветке |
| --- | --- | --- |
| 7.1 | 7.1.1 | 7.1.2 |
| 7.0 | 7.0.5 | 7.0.6 |
| 6.9 | 6.9.8 | 6.9.9 |

Полный список бюллетеня доходит до 4.7.37. Такие отдельные исправления не гарантируют дальнейшую поддержку старой ветки. Статус `patch_status` определите по своей строке и подтверждению происхождения сборки. RC, nightly, изменённый пакет или неизвестная версия требуют ручной проверки. Условия применимости на сайте и наличие признаков инцидента фиксируйте отдельно.

**25 сентября** [Cloudflare опубликовала правило](https://developers.cloudflare.com/changelog/post/2026-09-25-emergency-waf-release/) с действием Block. Для `waf_status` проверьте тариф, подключённый Managed Ruleset, фактическое действие, исключения и все пути к origin. Полный идентификатор берите из конфигурации зоны. Публикация сокращённого ID не подтверждает защиту сайта. Обновляйте ядро даже при активной фильтрации.

Пример строки для внутреннего журнала с вымышленными данными.

| site_id | Ветка и версия | Источник и checked_at | patch_status | waf_status | Копия и проверка | Заметка оператора |
| --- | --- | --- | --- | --- | --- | --- |
| demo-1 | 7.0 / 7.0.6 | Панель, 2026-12-29 UTC | Исправлена эта CVE | UNKNOWN | Восстановление ожидается | Проверить последующие выпуски |

Сопоставьте показания панели с локальным пакетом в разрешённой установке. Не исполняйте неизвестный PHP-файл версии ради чтения данных. Приведённые ниже команды и действия на сайте — план, `NOTRUN`. Команды обновления изменяют файлы или БД. Сначала пройдите проверку на изолированной копии.

## Обновление безопасности 18 ноября 2026: WordPress 7.1.5

**18 ноября 2026 года** вышел [WordPress 7.1.5 Security Release](https://wordpress.org/news/2026/11/wordpress-7-1-5-release/). Полный перечень исправлений опубликован на [странице версии 7.1.5](https://wordpress.org/documentation/wordpress-version/version-7-1-5/).

### Подтверждённые классы исправленных проблем

| Поверхность | Что сообщает WordPress | Практический риск / проверка |
| --- | --- | --- |
| Multisite / Customizer | Site Administrator мог повысить привилегии до Super Admin через preview меню | Проверить разграничение ролей и обновление multisite |
| `WP_Meta_Query` | SQL injection через вложенные значения `relation` | Обновить ядро, проверить приложения/плагины, строящие сложные meta queries |
| Customizer changeset previews | SQL injection через параметр front page | Применить исправление до тестирования customizer-расширений |
| REST API | Неавторизованное раскрытие приватных терминов; также Author+ раскрытие email через endpoint комментариев | Проверить разрешения API и отсутствие приватных данных в ответах |
| Comments / shortcodes | Неавторизованный stored XSS через атрибуты shortcode | После патча проверить отображение комментариев, модерацию и фильтрацию |
| Legacy media / Interactivity API / oEmbed | Исправления reflected XSS и других XSS при определённых условиях | Проверить frontend, редактор, media popup и плагины, внедряющие сторонний контент |
| XML-RPC | Неавторизованный DoS через пакетные pingback-запросы | Проверить политику XML-RPC и наблюдение за аномальным трафиком |
| Обработка JSON media types | Уточнено слишком широкое сопоставление MIME из-за регулярного выражения (hardening) | Не считать это доказательством эксплуатации или отдельного RCE |

Таблица содержит выборку ноябрьских исправлений. Условия для каждого случая сверяйте по его карточке. Сентябрьское исправление шаблонов рассмотрено выше.

### План безопасного обновления production

1. Зафиксировать текущие `wp core version`, версию PHP, список плагинов/тем, состояние автообновлений и наличие отдельного staging.
2. Создать независимую резервную копию **файлов и БД**; для критичной площадки выполнить restore-test вне production. Не считать успех cron-job доказательством пригодности копии.
3. Проверить доступность конкретной безопасной версии для сайта. На поддерживаемых старых ветках исправления могут выпускаться отдельными backport-релизами; **не считать все ранние версии автоматически исправленными**.
4. Обновить ядро через панель **Dashboard → Updates** либо предусмотренную инфраструктурой процедуру развёртывания. Пример для WP-CLI: `wp core update`; после — `wp core version` и `wp core verify-checksums` (для стандартной официальной сборки).
5. После обновления проверить главную и важные посадочные страницы, `robots.txt`, sitemap, canonical, форму входа, комментарии, медиабиблиотеку, REST API, WP-Cron, почту, кеш/CDN и журналы ошибок. Для multisite отдельно проверить super-admin и роли.
6. Сохранить дату/время установки, установленную версию и результаты smoke-test. Мониторить ошибки 4xx/5xx, задержки, непредвиденные редиректы и административные действия.

WAF и ограничение XML-RPC могут снижать отдельные риски, но **не заменяют security-патч**. Эксплуатация перечисленных уязвимостей на сайте SEO Recipes или каком-либо WordPress-проекте не проверялась, production не менялся.

**Источники:** [официальный анонс 18.11.2026](https://wordpress.org/news/2026/11/wordpress-7-1-5-release/); [документация релиза](https://wordpress.org/documentation/wordpress-version/version-7-1-5/).

## Короткий вывод

- Новый сайт разворачивайте на текущей поддерживаемой стабильной версии после проверки совместимости.
- Не следует устанавливать исходный WordPress 7.0 или ранний 7.0.x только потому, что инструкция написана под 7.0.
- В июле–августе 2026 в ветке 7.0 вышло несколько security-релизов.
- Рабочий сайт на WordPress 6.x или 7.0 сначала нужно проверить на staging.
- Основные зоны риска — старые Gutenberg blocks, admin CSS/JS, плагины редактора и image pipeline.
- Обновление ядра не заменяет backup и restore-test.
- После обновления нужно проверить SEO endpoints, формы, почту и cron.

## Что появилось в WordPress 7.0

### AI Client и Connectors

WordPress 7.0 добавил инфраструктуру, через которую plugins могут работать с AI providers более единообразно.

Ключевые компоненты:

- **WP AI Client**;
- **Connectors API**;
- управление подключениями в admin UI;
- **Client-Side Abilities API**.

Само наличие этих API не означает, что WordPress автоматически отправляет контент внешней модели. Реальное поведение зависит от установленного plugin и настроенных connectors.

Перед использованием AI plugin проверяйте:

- какие данные отправляются;
- кому;
- где они хранятся;
- retention policy;
- кто оплачивает запросы;
- какие capabilities доступны пользователю или агенту.

### Обновленная административная панель

WordPress 7.0 начал модернизацию admin UI. Собственные plugins/themes, которые зависят от внутренней DOM-разметки админки или глобально переопределяют CSS, нужно проверять отдельно.

### Gutenberg и editor

В 7.0 развивались:

- responsive controls;
- custom CSS для блоков;
- iframe editor architecture;
- server-side block registration;
- command/editor extension points.

Особое внимание требуется старым blocks/plugins, которые напрямую обращаются к DOM editor вместо публичных API.

## Хронология WordPress 7.0.x

### WordPress 7.0.1 — maintenance

9 июля 2026 года вышел maintenance release 7.0.1 с исправлениями ошибок.

### WordPress 7.0.2 — security

17 июля 2026 года вышел **security release 7.0.2**.

WordPress сообщил о двух проблемах безопасности — critical и high severity — и из-за серьезности включил forced update через auto-update system для затронутых версий.

Практический вывод: production-сайт на ранней ветке 7.0 нельзя было считать безопасно обновленным, остановившись на 7.0.1.

### WordPress 7.0.3 — security

6 августа 2026 года вышел **7.0.3** с несколькими security fixes. WordPress рекомендовал обновить сайты немедленно.

### WordPress 7.0.4 — security

12 августа 2026 года вышел **7.0.4**.

В нем исправлена возможность authenticated Author+ remote code execution через специально подготовленную загрузку файла на сайтах, использующих комбинацию **Imagick + Ghostscript**.

WordPress снова рекомендовал немедленное обновление.

### Что из этого следует сейчас

После выхода WordPress 7.1 нет смысла целенаправленно разворачивать новый production на 7.0.4 без отдельной причины.

Для существующего сайта на 7.0.x:

1. проверить текущую версию;
2. убедиться, что она как минимум содержит необходимые security fixes;
3. проверить plugins/themes на staging с 7.1;
4. перейти на актуальную поддерживаемую ветку.

Проверка:

```bash
wp core version
wp core check-update
```

## Проверить Imagick и Ghostscript

Для контекста vulnerability 7.0.4 полезно понимать, используется ли этот image stack.

PHP extension:

```bash
php -m | grep -i imagick
```

Информация ImageMagick:

```bash
convert -version 2>/dev/null || magick -version 2>/dev/null
```

Ghostscript:

```bash
gs --version
```

Наличие Imagick/Ghostscript само по себе не означает уязвимость на актуальном WordPress. Это только проверка того, относится ли historical attack surface к конфигурации сайта.

Не удаляйте Ghostscript или Imagick вслепую: они могут быть нужны plugins и image/PDF pipelines.

## Что добавилось в WordPress 7.1

### Адаптивные стили

WordPress 7.1 позволяет задавать responsive styles блоков непосредственно в editor. Block themes могут управлять breakpoints через `theme.json`.

После обновления проверьте:

- custom media queries;
- visibility blocks;
- specificity/order styles;
- соответствие editor и frontend.

### iframe editor для всех themes

Post editor теперь использует iframe для всех themes.

Риск для старых extensions:

- `document.querySelector()` ищет DOM не в том document;
- CSS подключается в parent admin page, а не editor canvas;
- plugin напрямую вставляет элементы в DOM;
- event handlers рассчитывают на старую window hierarchy.

Лучше использовать официальные editor APIs.

### Browser-side image processing

Часть image processing может выполняться в браузере через WebAssembly/libvips.

Также развита поддержка современных форматов, включая AVIF/HEIC/HDR-related scenarios.

После обновления проверьте:

- JPEG/PNG/WebP/AVIF/HEIC upload;
- thumbnails;
- registered image sizes;
- optimizer plugins;
- S3/offload;
- EXIF orientation;
- качество и размер итоговых файлов.

### Новый media editor

Crop/rotate/metadata tools переработаны. Plugins, расширявшие прежний media editing UI через внутренние hooks/DOM, могут потребовать обновления.

### Новые blocks и UI

WordPress 7.1 включает новые editor capabilities, в том числе Tabs/Playlist и развитие interactive/responsive styles.

Перед использованием интерактивных blocks проверьте:

- keyboard navigation;
- content availability without JS;
- semantic HTML;
- accessibility;
- Core Web Vitals.

### Abilities API

Abilities API развивается как база для автоматизации и AI tools.

Для custom ability:

- проверять permissions;
- валидировать input;
- ограничивать destructive actions;
- не раскрывать secret data;
- вести audit trail для критичных операций.

## Архив испытаний WordPress 7.1.1 RC1

**10 сентября 2026 года** опубликован [7.1.1 RC1](https://make.wordpress.org/core/2026/09/10/wordpress-7-1-1-rc1-is-now-available/). Ниже сохранён исторический план для одноразового изолированного стенда. Эта сборка предшествует исправлению 7.1.2. На рабочий сайт её не ставьте.

### Приоритетные регрессионные проверки

| Исправление в RC1 | Что проверить на отдельном стенде |
| --- | --- |
| [Native sitemap: HTTP 404 без опубликованных записей, #65945](https://core.trac.wordpress.org/ticket/65945) | Ответ `/wp-sitemap.xml` и XML, когда native sitemap включена и нет опубликованных posts |
| [Multisite: пропавший выбор переназначения контента, #66012](https://core.trac.wordpress.org/ticket/66012) | Удаление только специально созданного тестового пользователя с fixture-контентом; контент после переназначения сохранён |
| [Числовые ключи `WP_Hook::$callbacks`, #65919](https://core.trac.wordpress.org/ticket/65919) | Плагины, работающие с callbacks и строковыми функциями; отсутствие PHP fatal errors |
| [Увеличенные thumbnails indexed PNG, #65922](https://core.trac.wordpress.org/ticket/65922) | Размеры и вес миниатюр; отдельно сохранение crop и ссылок в Image/Gallery blocks |
| [Query Loop без `postType`, Gutenberg #82465](https://github.com/WordPress/gutenberg/pull/82465) | Вывод записей на frontend и в редакторе после обновления |

Не удаляйте реальные публикации или пользователей для воспроизведения этих ошибок. Для sitemap используйте расходный стенд с fixture-страницей и без опубликованных posts, затем сравните с вариантом, где posts есть. Если sitemap отключена или заменена SEO-плагином, сначала установите ожидаемый endpoint: любой `404` не следует автоматически относить к этой регрессии.

### Как зафиксировать RC1 для теста

Сохраните backup файлов и БД staging, запишите версии PHP, ядра, темы и плагинов. В каталоге **только тестового сайта** выполните официальный вариант установки конкретного архива:

```bash
# Только staging: команда изменяет WordPress в текущем каталоге.
wp core version
wp core update https://wordpress.org/wordpress-7.1.1-RC1.zip
wp core update-db
wp core version
```

Альтернатива — WordPress Beta Tester с **Point Release → Nightlies**. Этот поток может содержать коммиты после RC1, поэтому не называйте его результат тестом неизменного RC1: всегда фиксируйте фактически установленную версию.

Для проверки HTTP-кода нужен GET, а не только просмотр XML в браузере:

```bash
curl -sS --max-time 30 -o /tmp/wp-sitemap.xml \
  -w 'HTTP %{http_code}\n' https://staging.example.com/wp-sitemap.xml
```

Проверьте также тело ответа: `200` со страницей авторизации или HTML-ошибкой не является исправной XML sitemap. Сравнивайте одинаковую конфигурацию до и после обновления, учитывая cache/CDN. Не снимайте защиту staging от посторонних ради проверки.

- [ ] Выполнены sitemap, media, Query Loop и plugin-hook проверки.
- [ ] Multisite проверен на fixture-пользователе без production-данных.
- [ ] Есть проверенный откат согласованной пары файлов и БД.
- [ ] Перед production-деплоем проверены фактический выход final и его release notes; RC не установлен на рабочий сайт автоматически.

Это план проверки, а не отчёт об испытании RC1 на конкретном сайте. Материал про WordPress 7.2 и Playground/WebMCP не заменяет тестирование maintenance-ветки 7.1.

## Что может сломаться

### Старые Gutenberg extensions

Проверьте plugins, добавляющие:

- blocks;
- format controls;
- editor sidebar;
- custom panels;
- DOM-level integrations.

### Admin CSS/JS

Selectors, завязанные на внутреннюю разметку WordPress, наиболее хрупкие.

### Image plugins / CDN

Несколько уровней обработки изображения могут конфликтовать:

```text
browser processing
→ WordPress sizes
→ optimization plugin
→ CDN transform
→ S3/offload
```

Проверьте, нет ли двойного compression или отсутствующих variants.

### Cache

После update может понадобиться очистить:

- page cache;
- object cache;
- OPcache;
- CDN cache;
- minification/bundler cache.

Не очищайте все большие cache layers в пиковое время без необходимости: cold-cache rebuild может создать нагрузку.

## Чек-лист перед обновлением

1. Проверить текущую версию core.
2. Проверить PHP/database requirements.
3. Сделать backup DB и `wp-content`.
4. Выполнить restore-test или иметь проверяемый snapshot.
5. Обновить plugins/themes до совместимых версий.
6. Проверить PHP error log и Site Health.
7. Создать staging с похожей инфраструктурой.
8. Зафиксировать основные SEO endpoints.
9. Зафиксировать CWV/TTFB baseline.
10. Документировать rollback.

## WP-CLI

Проверка:

```bash
wp core version
wp core check-update
wp plugin list --update=available
wp theme list --update=available
```

Backup DB:

```bash
mkdir -p backups
wp db export "backups/before-wordpress-update-$(date +%F-%H%M).sql"
```

Обновление:

```bash
wp maintenance-mode activate
wp core update
wp core update-db
wp maintenance-mode deactivate
```

После успешной проверки обновляйте plugins/themes контролируемо:

```bash
wp plugin update plugin-slug
wp theme update theme-slug
wp cache flush
```

## Автоматические security updates

WordPress умеет автоматически применять часть minor/security releases.

Проверьте, не отключены ли background core updates custom code или hosting panel.

Не стоит отключать security updates только из-за страха изменений и при этом не иметь собственной системы оперативного patch management.

Если auto-update запрещен политикой production:

```text
security announcement
→ staging smoke-test
→ controlled production deploy
```

должен занимать часы/дни, а не месяцы.

## Что проверить после обновления

### Функциональность

- home;
- posts/pages;
- login/logout/password reset;
- editor и Site Editor;
- publish/drafts/revisions;
- forms/comments/search;
- image upload;
- email;
- cron;
- REST API;
- integrations;
- mobile layout.

### SEO

- HTTP status;
- `robots.txt`;
- meta robots;
- `X-Robots-Tag`;
- canonical;
- XML sitemap;
- title/description;
- structured data;
- hreflang;
- Open Graph;
- 404/redirects;
- resource crawlability;
- Core Web Vitals.

Выполните GET на разрешённой копии. Сверьте ожидаемый текст главной и статьи, canonical, robots и XML-карту ядра либо SEO-плагина. Проверьте вход в админку, формы, cron и журнал PHP. Ответ 200 от CDN с формой входа не подходит. Сохраните защиту стенда.

```bash
curl -fsS https://example.com/
curl -fsS https://example.com/robots.txt
curl -fsS https://example.com/wp-sitemap.xml | head
curl -fsS https://example.com/article/ | grep -i canonical
```

## Откат

Если update сломал сайт:

1. ограничить запись данных/включить maintenance;
2. сохранить логи;
3. восстановить совместимую исправленную пару файлов и БД с учётом новых записей. Если доступна только уязвимая копия, сохранить изоляцию до установки патча.
4. очистить cache;
5. проверить core/plugin/schema versions;
6. воспроизвести regression на staging.

Не заменяйте просто core-файлы старой версии поверх уже измененной базы без понимания DB upgrade.

## Связанные материалы

- [WordPress Playground](./playground.md)
- [WordPress Browser Extension](./browser-extension.md)
- [Плагин кэширования Breeze](./optimization/caching/breeze.md)

## Официальные источники

- [WordPress 7.0 «Armstrong»](https://wordpress.org/news/2026/05/armstrong/)
- [WordPress 7.0 Field Guide](https://make.wordpress.org/core/2026/05/14/wordpress-7-0-field-guide/)
- [WordPress 7.0.1 Maintenance Release](https://wordpress.org/news/2026/07/wordpress-7-0-1-maintenance-release/)
- [WordPress 7.0.2 Security Release](https://wordpress.org/news/2026/07/wordpress-7-0-2-release/)
- [WordPress 7.0.3 Security Release](https://wordpress.org/news/2026/08/wordpress-7-0-3-release/)
- [WordPress 7.0.4 Security Release](https://wordpress.org/news/2026/08/wordpress-7-0-4-release/)
- [WordPress 7.1 «Mary Lou»](https://wordpress.org/news/2026/08/mary-lou/)
- [WordPress 7.1 Field Guide](https://make.wordpress.org/core/2026/08/05/wordpress-7-1-field-guide/)
- [WordPress 7.1.1 RC1](https://make.wordpress.org/core/2026/09/10/wordpress-7-1-1-rc1-is-now-available/)
- [Расписание WordPress 7.1.1](https://make.wordpress.org/core/2026/09/02/wordpress-7-1-1-release-schedule/)
