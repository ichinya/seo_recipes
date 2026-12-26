---
title: PHP — security-релизы 17 декабря 2026 года
description: Обновление PHP 8.2–8.6, CVE-2026-150728, проверка работающих FPM и CLI, backport evidence и regression fixtures
icon: fa-brands fa-php
category: Хостинг
tag: [PHP, Security, WordPress, Laravel, FPM, Regression]
---

# PHP: security-релизы 17 декабря 2026 года

Проверено 19 декабря 2026 года. Это продолжение [ноябрьского release checklist](./november-2026-release-checklist.md). [PHP](https://www.php.net/index.php) выпустил security-обновления всех пяти поддерживаемых веток. Обновляйте используемую ветку; переход между minor-ветками требует отдельной проверки приложения.

| Ветка | Security-релиз от 17 декабря | Первоисточник |
| --- | --- | --- |
| 8.2 | 8.2.37 | [Release announcement](https://www.php.net/releases/8_2_37.php) |
| 8.3 | 8.3.38 | [Release announcement](https://www.php.net/releases/8_3_38.php) |
| 8.4 | 8.4.29 | [Release announcement](https://www.php.net/releases/8_4_29.php) |
| 8.5 | 8.5.14 | [Release announcement](https://www.php.net/releases/8_5_14.php) |
| 8.6 | 8.6.1 | [Release announcement](https://www.php.net/releases/8_6_1.php) |

В [changelog](https://www.php.net/ChangeLog-8.php) есть исправления Apache module, обработки временных файлов, DateTimeZone, FPM status page, MySQLnd, Session и SOAP. Состав и применимость конкретной CVE сверяются с разделом выбранной ветки и advisory. Наличие PHP само по себе не доказывает эксплуатируемость каждой ошибки: имеют значение SAPI, extensions, настройки и входные данные.

## CVE-2026-150728: границы проблемы

[Advisory PHP GHSA-8mvj-9vcm-2r68](https://github.com/php/php-src/security/advisories/GHSA-8mvj-9vcm-2r68) опубликован 17 декабря. Проблема native `files` session handler при включённом `session.use_strict_mode` позволяет различать существование пути при дополнительных условиях к session directory. Подтверждённое раскрытие касается существования пути, а не содержимого файлов. Для веток 8.2–8.6 исправлены версии из таблицы; старые EOL-ветки не считать безопасными по отсутствию в этой таблице.

Отключение strict mode ослабляет защиту от session fixation и не рекомендуется advisory как общий обход. Для backport нужен бюллетень именно поставщика установленного пакета с точной revision и CVE. Одного `PHP_VERSION` с номером ниже upstream threshold недостаточно ни для подтверждения исправления, ни для опровержения документированного backport.

[Cloudflare WAF release](https://developers.cloudflare.com/changelog/post/2026-12-17-emergency-waf-release/) от 17 декабря обновлён 18 декабря в 07:25 UTC: Managed rule suffix `79d4c0a8` и Free rule suffix `e13e782e`, действие Block. Это отдельное событие от выпуска PHP. Правила дополняют patch runtime; origin, непроходящие через WAF запросы и другие CVE требуют самостоятельной проверки. Детали HTTP-атрибуции — в [WAF regression recipe](./cloudflare-waf-regression-testing.md).

## Инвентаризация работающего приложения

До обновления составьте список workload IDs: каждый FPM pool/replica, Apache module, queue worker, cron, CLI deployment job. Запишите источник пакета, revision или image digest, SAPI, loaded PHP version, extensions и время наблюдения. Отдельно сохраните установленную на диске версию. Новое `php -v` не подтверждает, что долгоживущий FPM или queue worker уже заменён.

Команды для **CLI** дают только CLI evidence:

```bash
php -v
php --ini
php -r 'echo PHP_VERSION, " ", PHP_SAPI, PHP_EOL;'
```

Loaded version веб-процесса проверяйте через существующий защищённый диагностический механизм приложения или изолированный staging endpoint, затем удалите временный endpoint. Не публикуйте `phpinfo()` на внешнем сайте. Список процессов, образов и deployed revision берите из своей системы деплоя; для managed hosting запрашивайте статус именно площадки/версии/аккаунта. Объявление провайдера о rollout ещё не доказывает обновление вашего процесса.

После patch/rebuild и штатного обновления workload повторно снимите evidence из каждого процесса. Сравните с inventory: исчезнувшая replica и пропущенный cron должны получить UNKNOWN, а не PASS. Не перезапускайте все реплики одновременно, если это нарушает доступность; применяйте штатную стратегию своего сервиса.

## Матрица квалификации на staging

| Проверка | Данные и условие приёмки |
| --- | --- |
| Patch level | Все перечисленные workload IDs имеют наблюдаемую исправленную loaded version или проверенный vendor backport с областью покрытия |
| WordPress | Anonymous post/archive/search/404, login/logout, REST, media upload, cron; title/canonical/robots/sitemap сохранились |
| Laravel | Health, JSON API, validation, session renewal, queue/cron; приложение не сообщает об ошибке совместимости extensions |
| Session | Собственные синтетические пользователи A/B: нет переноса авторизации или данных, обычная смена session ID работает |
| Database | Обычные prepared queries с используемой кодировкой и round-trip собственных тестовых данных |
| FPM / Apache | После ротации нет старых workers, всплеска 5xx и зависших requests; контроль логов и latency |
| WAF | Легитимные login/API/robots/sitemap проходят; блокировка атрибутирована правилу, полному rule ID и ruleset, а не одному HTTP 403 |
| Rollback | Известный исправленный image/package и совместимая конфигурация; возврат к уязвимой сборке не объявлять успешным восстановлением |

Сначала измерьте baseline на старой staging-сборке, затем повторите на исправленной с теми же данными. Для результатов храните `observed_at`, workload ID, digest/revision, SAPI и источник vendor evidence. Время patch-публикации, обновления диска, запуска процесса и проверки — разные поля. Реальный PHP runtime и клиентские сайты при подготовке **NOTRUN**; эксплуатационные payload в набор не входят.

## Офлайн-regression fixtures

Каталог `scripts/php-december-security/` содержит `inventory.py`, dated synthetic fixtures и unittest. Он проверяет границы версий, несовпадение дисковой и loaded version, отсутствие обязательной replica, чужую vendor revision, prerelease и EOL. `PATCH_LEVEL_MET` относится к декабрьскому upstream baseline; `VENDOR_FIX_CONFIRMED` ограничен CVE-2026-150728 и указанным vendor evidence. Это не результат сканирования приложения и не аттестация остальных декабрьских CVE.

```bash
python3 -B -m unittest discover -s scripts/php-december-security -p 'test_*.py' -v
```

Отчёт живой квалификации оставляется NOTRUN до сбора фактических наблюдений. В CI можно проверять полноту inventory, но доверие к vendor advisory и принадлежность evidence запущенному workload требуют проверки в используемой инфраструктуре.
