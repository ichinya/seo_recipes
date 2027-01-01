# Локальные проверки рецептов

Запускайте команды из корня проекта в отдельной среде. Примеры используют синтетические данные. Для повторения измерений сохраняйте версии, вывод, lock-файлы и коды завершения. Установка сторонних пакетов требует доступа к реестрам. Не устанавливайте их в проект VuePress. Для самих проверок не нужны рабочие учётные данные.

## Python 3.12.10

Для `test_offers.py` нужен Git и локальная история с коммитом из ссылки в `ProviderComparison.vue`. Номера строк в архиве относятся к этой версии карточек. Тест читает её локально через `git cat-file`.

```sh
python -B -m unittest discover -s scripts/recipe-checks -p "test_*.py" -v
python -B scripts/cloudflare-radar-cve-monitoring.py
python -B scripts/recipe-checks/test_reports.py > multimodal.json
python -B scripts/recipe-checks/batch.py
```

Обычные тесты работают на стандартной библиотеке. Используйте обычный режим без оптимизации Python, чтобы сохранялись проверки assert. HTTP-приёмник слушает только 127.0.0.1. Для отдельного сравнения DuckDB и Parquet используйте `duckdb==2.0.1` и `python -B scripts/recipe-checks/traffic.py`. Не передавайте в примеры пользовательские журналы.

- test_content проверяет таблицы версий, уведомления, локальную модель сверки покупок, готовность UGC и решения по предоставленным данным цепочки.
- test_network использует модели маршрутизации, доверия, условий публикации, порогов и снимков телеметрии. Он также читает vercel-cache.json.
- test_gateway проверяет шесть профилей запросов к условному домену. Заголовки содержат вымышленные метки, сетевых обращений нет.
- test_storage проверяет временную SQLite, журнал и выгрузку. test_output сверяет состав демонстрационного артефакта. test_offers проверяет источник и формат каждой архивной записи.
- test_reports проверяет агрегацию, синтетическую разметку и сверку пакетных ответов.

### Восстановление пакета после потери ответа

В [рецепте Batch](../../docs/hosting/testing/vercel-ai-gateway-batch.md) команда `python -B scripts/recipe-checks/batch.py` выводит исходные 20 строк JSONL, контрольные суммы и журнал `ledger` в одном JSON. Каждая операция заново открывает временную SQLite. После завершения скрипт удаляет базу. Вызовов провайдера нет.

Для отдельной проверки выполните `python -B -m unittest discover -s scripts/recipe-checks -p "test_batch_recovery.py" -v`. Тесты проверяют конкурирующие отправки, привязку квитанции, дубли и конфликты строк, отмену и истечение срока. В списке расходов позиция задаёт номер попытки, а `None` означает неизвестную сумму. Сбой при вставке в `published` должен откатить и последнюю порцию ответов, и запись о расходах.

### Контрольные прогоны 30.12.2026

| Опыт | Локальный результат | Что осталось без запуска |
| --- | --- | --- |
| [Аналитика ботов](../../docs/hosting/testing/ai-bot-server-analytics.md) | `traffic.py` на DuckDB 2.0.1 сверил таблицу и Parquet. После повтора сохранилось 7 запросов, у 4 нет подтверждённой идентичности | Реальные журналы, Basin и расходы |
| [Аудит изображений](../../docs/hosting/testing/cloudflare-multimodal-seo-audit.md) | `render-corpus.mjs` в Chrome 159.0.8154.113 сохранил 120 пар HTML и PNG. Загружено 84 изображения. По 12 отсутствовали, не декодировались или имели отложенную загрузку. Совпадений снимков между выборками нет | Browser Run, сравнение Clef и Clef2, фактическое потребление |
| [Артефакты Git](../../docs/hosting/testing/cloudflare-artifacts-browser.md) | `artifacts.mjs` с имитатором SDK 0.2.0 вернул 8 путей, две ветки, один тег и две страницы истории. SHA-256 README совпал с опубликованным примером | Работа с настоящим binding, CORS и тарификация |
| [Туннель](../../docs/hosting/testing/cloudflare-tunnel-token-rotation.md) | `test_replicas` требует подтверждения регистрации каждой реплики. Строка `unknown` в поле регистрации не считается подтверждением | Ротация учётных данных и внешний контроль доступности |
| [Nebula](../../docs/hosting/testing/nebula-compatibility.md) | `nebula_lab.py` проверил две пары процессов на loopback, перезапуск, задержку, потерю и ограничение датаграммы | Разные машины, реальный MTU и смешанные версии |
| [Балансировка](../../docs/hosting/testing/coolify-preview-load-balancing.md) | `preview-proxy.sh` проверяет nginx, остановку и возврат реплики. `test_gateway_controls.py` проверяет снимки canary и смену commit | Настоящие preview и fork в Coolify |
| [Бюджеты](../../docs/hosting/testing/cloudflare-ai-gateway-policies.md) | `test_gateway_controls.py` проверяет пересечение лимитов, кеш и запоздалый расход | Вызовы модели и доставка уведомлений |
| [Восстановление пакета](../../docs/hosting/testing/vercel-ai-gateway-batch.md) | `batch.py` проверяет два открытия SQLite, смену квитанции и неполные данные о расходах | Счета и реальное сравнение sync с Batch |
| [Доставка изображений](../../docs/hosting/testing/cloudflare-images-delivery-audit.md) | `test_delivery` отделяет пропущенный размер, ошибки и порог 1024 байта | Фактический usage и счёт Images |
| [Боты и кеш](../../docs/hosting/testing/vercel-bot-aware-cache.md) | Next.js 16.5.3 и @vercel/next 43.0.2 в Linux выдали массив afterCacheBypass из vercel-cache.json. У статической страницы в index.prerender-config.json значение initialHeaders для x-next-prelude-metadata отсутствовало | Реальный ответ CDN, число запусков функции и расходы |

В `test_network.py` команда с `-k prerender` проверяет 81 сочетание условий и отдельно сравнивает два синтетических документа XHTML. Перестановка ключей JSON-LD и дополнительная разметка текста допустимы. Изменения статуса, Location, canonical, robots, title, Open Graph, основного текста и JSON-LD обнаруживаются. Парсер рассчитан только на встроенные примеры.


### Дополнительные проверки 31.12.2026 и 01.01.2027

Для [проверки RLS](../../docs/hosting/testing/supabase-rls-realtime.md) тесты Python входят в обычный запуск. Они читают синтетические примеры ответов. Чтобы отдельно проверить политики в PostgreSQL, запустите вторую команду. Для неё нужен локальный Docker с образом PostgreSQL 18.7 для Linux amd64. Сценарий не скачивает образ, не запрашивает пароль и не использует существующую базу.

```sh
python -B -m unittest discover -s scripts/recipe-checks -p test_supabase.py -v
python -B scripts/recipe-checks/supabase/run.py
```

Миграция и 32 проверки выполняются в изолированной транзакции. Для проверки записи без чтения столбцов используем команды без `RETURNING`. При удалении без `WHERE` и `RETURNING` должна исчезнуть только строка проекта А. Сверяем число затронутых строк и снимок таблицы, затем откатываем удаление.

В пяти отдельных контейнерах по очереди вносим ошибки. Расширяем доступ на чтение, подменяем проект участника, ослабляем `WITH CHECK` отдельно для `INSERT` и `UPDATE`, разрешаем удаление всех строк через `USING (true)`. Каждый прогон должен остановиться на ожидаемом расхождении.

В синтетических тестах Realtime каждому ID из `delivered` соответствует время получения в `received_ms`. Момент отправки в `probes` нужен для проверки порядка событий. Отдельно сохраняйте результат SQL, контрольные суммы файлов и дату проверки. Действующие Supabase API и Realtime остаются NOTRUN.

| Как повторить | Наблюдение |
| --- | --- |
| `traffic.py` с DuckDB 2.0.1 | При конфликте ID откатились новая строка и продвижение отметки импорта |
| `test_reports.py`, проверка `test_delivery_usage_window` | При неизвестном размере ответа определены границы числа оплачиваемых запросов. Реальный счёт не использован |
| `batch.py` | Два соединения SQLite получили один результат в разном порядке, публикация одна |
| `test_network.py`, проверки `test_spend_notice_replay`, `test_replicas` и `test_prerender_http` | Сверены повторы уведомлений, повторное использование слота регистрации и шесть локальных запросов к кешу |
| [Инструкция для Artifacts](../../docs/hosting/testing/cloudflare-artifacts-browser.md), `node artifacts.mjs --binding` | В Miniflare прочитаны две страницы ссылок и истории, три файла и обе версии отчёта |
| [Контейнер nginx](../../docs/hosting/testing/coolify-preview-load-balancing.md), `preview-proxy.sh` | Одна cookie привела к последовательности A → B → A при остановке и возврате A |
| `python -B scripts/recipe-checks/udp_mtu.py` | Два Linux-контейнера, временная внутренняя сеть Docker с MTU 1280 и одна фрагментированная датаграмма IPv4. Туннель не создаётся |

Для опытов с Docker используйте команды из статей. Нужны Linux-контейнеры. Порты на хосте не публикуются, ключи Nebula создаются только внутри временной файловой системы контейнера. Временный каталог с загруженными бинарными файлами подключайте только для чтения.

## PHP 8.5.0

Для [проверки публикации sitemap](../../docs/cookbook/laravel/queue-worker-sitemap.md) запустите `php scripts/recipe-checks/sitemap-worker.php` из корня репозитория. Нужны SimpleXML и PDO SQLite с SQLite 3.35 или новее. Тест не использует Composer, возвращает `PASS` и код 0 либо останавливается на расхождении.

Отдельный прогон `python -B scripts/recipe-checks/queue-restart/run.py /path/to/disposable-project` использует PHP CLI и временную установку `laravel/framework:13.49.0` по инструкции в рецепте. Не передавайте путь к рабочему приложению. Проверяются завершение текущего задания после `queue:restart`, причина выхода, PID двух процессов, версии, каталоги релизов и остаток очереди SQLite. Плагины RoadRunner не требуются.

В пустом каталоге Composer зафиксируйте одну версию одновременно для illuminate/database, illuminate/validation, illuminate/support, illuminate/translation и illuminate/collections. Например, для контрольного запуска выполните в этом каталоге

```sh
composer require --no-plugins --no-scripts illuminate/database:13.49.0 illuminate/validation:13.49.0 illuminate/support:13.49.0 illuminate/translation:13.49.0 illuminate/collections:13.49.0
```

Вернитесь в корень репозитория и передайте путь к этому каталогу как аргумент `php scripts/recipe-checks/laravel.php /path/to/fixture`. Нужны SQLite3 и pdo_sqlite. Код 1 означает расхождение, смотрите failures в JSON. В наблюдениях за 29.12.2026 поле с точкой осталось у 12.76.0, 13.45.0 и 13.46.0. На версиях 12.77.0, 13.47.0, 13.48.0 и 13.49.0 расхождений не было. Для повторения исторических версий используйте только изолированные окружения.

Для теста клиента скопируйте github.php в другой пустой каталог. В нём выполните

```sh
composer require --no-plugins --no-scripts knplabs/github-api:3.17.0 guzzlehttp/guzzle:7.10.0
php github.php
```

Ожидается один вызов имитатора и три отказа политики приложения.

## Chromium и Node.js 24.13.0

Для [опыта Vue](../vue-hydration-regression/README.md) используйте отдельное окружение каждой версии. Скопируйте providers.mjs и render-corpus.mjs в папку с playwright-core 1.61.1. В CHROMIUM укажите путь к исполняемому файлу браузера. Выполните в этой папке

```sh
node providers.mjs /path/to/docs/.vuepress/dist
node render-corpus.mjs /path/to/multimodal.json /path/to/new-output-directory
```

Первая проверка читает готовый сайт после `npm run docs:build`. Вторая записывает 120 синтетических HTML, PNG и manifest.json в отдельный каталог. Браузер блокирует внешние запросы.

## Чтение одного Git-артефакта

Для [проверки закреплённой версии отчёта](../../docs/hosting/testing/cloudflare-artifacts-browser.md) нужны только Git и Node.js 24. Команды запускаются из корня проекта.

```sh
node scripts/recipe-checks/artifacts.mjs --git
node --test scripts/recipe-checks/artifact-reader.test.mjs
```

Флаг `--git` исключает загрузку SDK. Временный репозиторий создаётся и удаляется самим примером. В `local.benchmark` проверьте 100 успешных чтений старого отчёта и 20 отказов без чтения. Тест в Chromium запускается отдельно через `node artifact-browser.mjs` в папке с `artifact-reader.mjs`, `playwright-core@1.66.1` и установленным браузером. Для него нужны два временных порта на 127.0.0.1.

Для дополнительной проверки SDK скопируйте `artifacts.mjs` и `artifact-reader.mjs` в отдельную папку с `@cloudflare/artifacts@0.2.0` и Miniflare 5.20261217.1. Запустите `node artifacts.mjs --binding`. В `binding.worker` появятся ответы локального Worker. Флаг `--tokens` добавляет проверку отзыва и истечения тестовых Git-токенов с ожиданием 60 секунд. Учётные данные облака не используются.

## Worker и workerd

Для [миграции Worker](../../docs/hosting/testing/cloudflare-cli-migration.md) скопируйте worker в пустую папку. Для каждого режима до следующей сборки выполняйте из корня репозитория `python -B scripts/recipe-checks/output_manifest.py /path/to/.cloudflare/output/v1 /path/to/demo default` или замените default на staging. Проверка рассчитана на конкретную конфигурацию примера и неизменяемые локальные копии.

Для [кластерного теста](../../docs/hosting/testing/workerd-cluster-recovery.md) установите отдельно workerd 1.20261217.1 для Windows x64, а в изолированное окружение Python — moto==5.2.7, boto3==1.45.9, Flask==3.1.3 и flask-cors==6.1.0. Используйте нативный исполняемый файл. Скопируйте workerd в отдельный каталог для однопроцессного теста. Второй пример запускает только свои процессы на loopback и завершает их при выходе. У имитатора S3 нет внешнего хранилища. Не подставляйте рабочие credentials или адрес облака.

Для полного прогона запустите `python -B scripts/recipe-checks/workerd/cluster.py /path/to/workerd --storage-outage --restart-exited --restore`. Для установки меток узлов пример читает файл wrangler.jsonc как строгий JSON. Режим restore останавливает все три процесса до восстановления журнала в новом префиксе.

Чтобы ограничить отказ хранилища одним исполнителем, замените `--storage-outage` на `--owner-outage`. Проверьте поле `outage.target`, число отклонённых обращений и число записей перед повтором. Эти режимы запускаются отдельно. Связь между узлами в обоих опытах сохраняется.
