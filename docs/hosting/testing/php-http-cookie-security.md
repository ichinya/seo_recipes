---
title: HTTP Client Security — доменные границы cookies в PHP
description: CVE-2026-163755 в php-http/message, расхождение версий GHSA и CNA, инвентаризация Composer и локальные проверки cookie scope
category: Хостинг
tag: [PHP, HTTP, Cookies, Безопасность, Тестирование]
checked_at: "2027-01-02"
---

# HTTP Client Security: доменные границы cookies в PHP

Если импорт каталога, проверка страниц или API-интеграция использует `php-http/message` и общий cookie jar, проверьте пакет и обработку каждого перехода. [CVE-2026-163755](https://www.cve.org/CVERecord?id=CVE-2026-163755) относится к `Http\Message\Cookie::matchDomain()`: прежнее регулярное выражение считало дефис границей домена. Cookie для `shop.test` мог пройти проверку для постороннего `other-shop.test`. Все имена и значения в примерах вымышлены.

По [advisory разработчика](https://github.com/php-http/message/security/advisories/GHSA-3586-q26c-8wh6), риск возникает у `CookiePlugin` из `php-http/client-common` и собственного кода, выбирающего cookies через этот метод. Для раскрытия нужен запрос к постороннему host с тем же хранилищем cookies, например при обработке URL или редиректа. Наличие PHP либо WordPress само по себе такую цепочку не подтверждает. Приоритет P1 в этом рецепте означает очередность проверки соответствующих интеграций; это не замена оценки severity из advisory.

## Версии: что подтверждено первоисточниками

Сверено 2 января 2027 года. Источники содержат расхождение, поэтому номер из одного поля GHSA нельзя автоматически считать проверенным исправленным артефактом.

| Источник | Наблюдаемые данные | Как использовать |
| --- | --- | --- |
| [GHSA-3586-q26c-8wh6](https://github.com/php-http/message/security/advisories/GHSA-3586-q26c-8wh6), опубликован 28.12.2026 | Affected `<=1.16.2`, patched `1.16.3`; поле CVE пока содержит `No known CVE` | Сохранить метаданные как заявленные разработчиком. Они расходятся с CNA и доступным релизом |
| [Запись CNA в CVEProject](https://github.com/CVEProject/cvelistV5/blob/main/cves/2026/163xxx/CVE-2026-163755.json), опубликована 01.01.2027 | Заголовок и диапазон: до `1.17.0`; `lessThan: 1.17.0`, `versionType: semver`. Ссылки на тот же GHSA, patch и release | Основание для консервативной границы обновления в inventory; не доказательство существования каждого промежуточного номера |
| [Patch c504ec151dc50d32f9f86af18caa37bd4b3b5bf4](https://github.com/php-http/message/commit/c504ec151dc50d32f9f86af18caa37bd4b3b5bf4) | Проверка границы слова заменена точкой перед суффиксом; добавлены строгий конец строки и экранирование разделителя regex | Проверять реальное поведение и происхождение кода |
| [Release 1.17.0](https://github.com/php-http/message/releases/tag/1.17.0), опубликован 28.12.2026 | Release notes прямо перечисляют исправление `Cookie::matchDomain()` | Подтверждённый baseline для этого рецепта |
| [Tag 1.17.0](https://api.github.com/repos/php-http/message/git/ref/tags/1.17.0) и [объект tag](https://api.github.com/repos/php-http/message/git/tags/e366a06e4b066dc3b1f3d446c5c436550578f960) | Tag указывает на commit `580b25e3f0f5485960264d903a2b850e7808b2b2`; [Cookie.php на этом commit](https://github.com/php-http/message/blob/580b25e3f0f5485960264d903a2b850e7808b2b2/src/Cookie.php) содержит исправление | Привязка отдельного PHP smoke к неизменяемому исходнику |
| [Проверка ref/tags/1.16.3](https://api.github.com/repos/php-http/message/git/ref/tags/1.16.3) | На момент проверки HTTP 404 | Релиз `1.16.3` этой проверкой не подтверждён; не объявлять его установленным исправлением по полю GHSA |

Практическая цель — совместимый стабильный `1.x` не ниже `1.17.0` из доверенной сборки с подтверждённым reference. Значение `1.16.3` в локальных метаданных остаётся ниже подтверждённого baseline. Для форка, alias, prerelease, vendor backport или другой major-ветки нужны отдельное происхождение, diff исправления и тесты. Скрипт не выдаёт им автоматический PASS. CVSS v3.1 в GHSA равен 5.9; CNA также приводит v4.0 8.2. Эти оценки относятся к разным версиям CVSS, а не к двум разным исправлениям. Источник CVSS — та же запись CNA и GHSA из таблицы.

## Инвентаризация Composer и работающих процессов

В самом SEO Recipes на проверяемом baseline нет `composer.lock`: это документационный VuePress-проект. Этот факт не подтверждает отсутствие пакета в PHP-приложениях читателя, плагинах CMS, отдельных CLI-сборках или контейнерах. Инвентаризируйте каждую фактически используемую сборку.

В доверенной копии PHP-проекта выполните команды [Composer](https://getcomposer.org/doc/03-cli.md). Параметры `--no-plugins` и `--no-scripts` отключают соответствующее исполнение; `audit` обращается к настроенным источникам advisory и не входит в офлайн-тесты рецепта.

```bash
composer --no-plugins --no-scripts show --locked php-http/message
composer --no-plugins --no-scripts show php-http/message
composer --no-plugins --no-scripts why php-http/message --tree
composer --no-plugins --no-scripts audit --locked
```

Проверьте `packages` и `packages-dev`, прямые и транзитивные зависимости, Composer `replace`/`provide`, вложенные vendor-каталоги плагинов и форки. Поиск только строки в корневом `composer.json` пропускает транзитивный пакет. Отдельно установите, используются ли `CookiePlugin`, общий jar и автоматические редиректы в нужном workload.

После сборки сопоставьте lock с [Composer\InstalledVersions](https://getcomposer.org/doc/07-runtime.md#installed-versions): `getPrettyVersion('php-http/message')` и `getReference('php-http/message')`. Сохраните workload ID, artifact ID, время с часовым поясом и принадлежность наблюдения конкретному процессу. Эти методы читают метаданные Composer; сами по себе они не доказывают, что старый worker или OPcache уже исполняет новый класс. Штатно замените долгоживущие процессы и снимите evidence из каждого. CLI не заменяет проверку очереди или FPM. Метаданные версии не подтверждают подлинность содержимого vendor: сверяйте артефакт с доверенной сборкой.

### Локальный отчёт

Скрипт `scripts/php-http-cookie-security/inventory.py` только читает JSON. Он не запускает Composer/PHP, не устанавливает пакеты и не обнаруживает процессы. Из корня SEO Recipes:

```bash
python3 -B scripts/php-http-cookie-security/inventory.py /path/to/composer.lock
python3 -B scripts/php-http-cookie-security/inventory.py /path/to/composer.lock --observed /path/to/observed.json
```

`observed.json` должен содержать `package`, `version`, `reference`, `workload_id`, `artifact_id`, `observed_at`. Формат показан в синтетическом `observed.fixture.json`; заменять собственное наблюдение этим примером нельзя. Проверка одного файла не устанавливает полноту списка реплик и не оценивает свежесть наблюдения — это условия сборочного процесса.

| Результат | Значение и действие |
| --- | --- |
| `LOCKFILE_MISSING` | Файл отсутствует. Получить lock именно развёрнутого артефакта; отсутствие пакета не подтверждено |
| `NOT_LISTED_IN_LOCK` | Пакет не перечислен в обеих прочитанных секциях одного lock. Это ограниченное свидетельство, не вывод обо всех сборках и vendor-копиях |
| `ALTERNATIVE_IMPLEMENTATION`, `UNRESOLVED_REQUIREMENT` | Найден `replace`/`provide` либо зависимость без разрешённого пакета. Исследовать фактический код |
| `BELOW_CONFIRMED_BASELINE` | Версия ниже `1.17.0`, включая спорную `1.16.3`. Обновить либо отдельно подтвердить исправление |
| `UNKNOWN_VERSION`, `OUTSIDE_MATRIX` | Нераспознанная версия, alias или другая major-ветка. Автоматического допуска нет |
| `BASELINE_IN_LOCK` | Порог выполнен только в lock; наблюдение работающего артефакта не представлено |
| `OBSERVATION_INCOMPLETE`, `ARTIFACT_MISMATCH` | Не хватает evidence либо различаются пакет, версия или reference. Выпуск интеграции блокируется |
| `BASELINE_AND_ARTIFACT_MATCH` | Совпали заданные version/reference для одного workload. Это сверка инвентаризации, не аттестация безопасности приложения |

Код выхода 0 выдаётся только для `BASELINE_AND_ARTIFACT_MATCH`; остальные результаты дают 1, ошибки чтения/JSON/схемы — 2. Дубликаты пакетов и неполные секции lock не превращаются в свидетельство отсутствия зависимости. `packages-dev` сохраняется в отчёте: для production нужно отдельно подтвердить, что dev-пакет не попал в артефакт.

## Граница домена и политика cookie jar

Алгоритм [RFC 6265 §5.1.3](https://datatracker.ietf.org/doc/html/rfc6265#section-5.1.3), на который ссылается advisory, допускает точное имя или суффикс, перед которым стоит точка. Дефис не отделяет DNS-метку. Для cookie с `Domain=shop.test` ожидаются следующие результаты:

| Host запроса | Domain cookie | Host-only cookie, полученная с shop.test |
| --- | --- | --- |
| `shop.test`, `SHOP.TEST` | Разрешён после нормализации регистра | Разрешён |
| `www.shop.test`, `a.b.shop.test` | Разрешён доменным правилом | Запрещён |
| `other-shop.test`, `x.other-shop.test` | Запрещён | Запрещён |
| `othershop.test`, `other.test`, `shop.test.other.test` | Запрещён | Запрещён |

Последний столбец — требование к хранилищу/интеграции, не свойство исправленного `Cookie::matchDomain()`. У [Cookie в 1.17.0](https://github.com/php-http/message/blob/580b25e3f0f5485960264d903a2b850e7808b2b2/src/Cookie.php) нет поля исходного host или флага host-only. Более того, при `domain === null` метод возвращает true для любого переданного host. Нельзя создавать такой объект и считать его автоматически привязанным к источнику. Простая подстановка `Domain=origin` тоже не сохраняет host-only: suffix matching допускает дочерние имена. Храните происхождение и host-only отдельно либо используйте проверенный jar, обеспечивающий эту семантику по [модели хранения и выбора cookies](https://datatracker.ietf.org/doc/html/rfc6265#section-5.3).

Обновление matcher не реализует Public Suffix List, IDNA и полную проверку допустимости Domain. `isValid()` этого класса проверяет имя, значение и Max-Age, а `normalizeDomain()` лишь меняет регистр и удаляет начальные точки. Поэтому при приёме cookie отдельно проверяйте, вправе ли исходный host задавать scope, и применяйте политику публичных суффиксов или конечный разрешённый список принадлежащих интеграции доменов. Не считайте нормализованную строку автоматически допустимым scope.

Локальная модель `scope.py` принимает только ASCII DNS-имена: отвергает IP, неоднозначные числовые формы, URL вместо host, порт, wildcard, управляющие символы, пустые метки, IDN и завершающую точку. Метки `xn--` также исключены, пока не согласован отдельный IDNA-профиль; числовая или hex-числовая последняя метка отклоняется без попытки преобразования в IPv4. Модель допускает одну начальную точку в Domain, сохраняет host-only при отсутствии атрибута и принимает Domain только из явного списка `shop.test`. Это узкий контракт примера, не универсальная реализация RFC/PSL и не патч библиотеки.

## Обновление и приёмка интеграции

1. До проверки исправления приостановите передачу чувствительных cookies при обходе произвольных URL. Ограничьте назначения и редиректы; по возможности используйте отдельные jar и учётные данные для независимых интеграций. Общая разрешённая область обхода не означает, что каждая cookie разрешена всем её host.
2. Обновите пакет на сборочном стенде, просмотрите diff lock, проверьте совместимость зависимостей и создайте новый артефакт. Не редактируйте regex вручную в production vendor. Разверните и замените workers штатной процедурой; затем повторите inventory.
3. На изолированном стенде замените HTTP transport локальным mock. Синтетическая cookie должна отправляться на exact host и допустимый дочерний host только в Domain-режиме. На unrelated/hyphen sibling не должно быть ни cookie, ни побочного переноса `Authorization`. В host-only режиме дочерний host также исключён. Проверьте автоматический и ручной redirect path: выбор credentials выполняется заново перед каждой отправкой.
4. Проверьте приём `Set-Cookie`: допустимый parent scope, попытку scope постороннего домена, пустой/неоднозначный Domain, публичный суффикс по выбранной политике, нормализацию и отсутствие Domain. Затем отдельно проверьте expiry, Path, Secure и изоляцию jar между пользователями и заданиями. Тест одного matcher эти условия не покрывает.
5. При отказе импорта сохраните прежний каталог и очередь: HTTP-ответы карточек, title, canonical и sitemap должны остаться согласованными. Для отката используйте проверенный артефакт с отключённой проблемной интеграцией. Если уже подтверждена отправка чувствительных cookies постороннему получателю, сохраните обезличенный журнал и отзовите соответствующие сессии по процедуре приложения.

## Исполняемые регрессионные проверки

Python 3.10+ и стандартная библиотека; запуск из корня репозитория:

```bash
python3 -B -m unittest discover -s scripts/php-http-cookie-security -v
python3 -B scripts/php-http-cookie-security/inventory.py scripts/php-http-cookie-security/composer.fixture.json --observed scripts/php-http-cookie-security/observed.fixture.json
```

Корпус содержит только `.test`, синтетическое значение `synthetic-only` и модельные метаданные. Проверяются точный host, дочерние метки, hyphen sibling, host-only, нормализация, недопустимый scope, версии, замена пакета, отсутствие lock и несоответствие артефакта. Успешный прогон Python подтверждает работу контрактной модели; настоящий PHP-класс им не исполняется.

При подготовке рецепта локально выполнены 68 тестов на Python 3.12.16; все прошли. Синтетическая сверка inventory завершилась кодом 0. Это результаты примеров, а не наблюдения production-процессов.

Для доверенного установленного Composer-пакета предусмотрен отдельный PHP smoke без HTTP и без вывода значения cookie:

```bash
php -l scripts/php-http-cookie-security/smoke.php
php -d allow_url_fopen=0 scripts/php-http-cookie-security/smoke.php --autoload /path/to/vendor/autoload.php
```

Можно проверить только самодостаточный upstream `Cookie.php`: возьмите локальную доверенную копию с commit `580b25e3f0f5485960264d903a2b850e7808b2b2` и сохраните рядом [upstream MIT LICENSE](https://github.com/php-http/message/blob/580b25e3f0f5485960264d903a2b850e7808b2b2/LICENSE). Режим `--source` до `require` проверяет SHA-256 `d19cc21bdf5cb92edf312b0a3d7505576ceaf8040d76dad2aafe69615bd82640`; другой файл не исполняется.

```bash
php -d allow_url_fopen=0 scripts/php-http-cookie-security/smoke.php --source /path/to/Cookie.php
```

Smoke выполняет 17 проверок: domain cases и нормализация, завершающий перевод строки, пустые домены, а также диагностические проверки отсутствия host-only/PSL policy у класса. Он не загружает `CookiePlugin`, не создаёт сетевой transport и не квалифицирует jar приложения. Доверенный autoloader может исполнять код проекта, поэтому запускайте его только из проверенной сборки в изолированном окружении. Для новой реализации с другой семантикой диагностические ожидания нужно пересмотреть явно.

### Наблюдавшийся прогон 2 января

На PHP **8.4.29 CLI**, с `-n -d allow_url_fopen=0`, проверен настоящий отдельный `Cookie.php` из указанного commit: **17 из 17 проверок прошли**, сам smoke не отправлял HTTP-запросов. PHP lint прошёл; отдельный отрицательный запуск отверг файл с другой контрольной суммой до `require` с кодом 1. Результат и происхождение исходника сохранены в `scripts/php-http-cookie-security/standalone-smoke-2027-01-02.json`.

Этот прогон подтверждает поведение отдельного upstream-класса. Режим с Composer autoloader, `CookiePlugin`, jar приложения и production-workload в нём не запускались: их статус **NOTRUN**. Наблюдение нельзя подставлять в inventory вместо evidence конкретного развёрнутого процесса.

Связанные материалы: [PHP XML-RPC и метаданные клиента](./php-xmlrpc-metadata.md), [границы доменов браузерного аудита](./browser-domain-boundary.md), [инвентаризация PHP-процессов](./php-december-2026-security.md). Эти рецепты решают другие задачи и не заменяют проверку cookies PHP HTTP-клиента.
