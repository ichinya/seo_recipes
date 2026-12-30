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
- test_reports проверяет агрегацию, синтетическую разметку и сверку пакетных ответов. batch.py создаёт JSONL внутри JSON-отчёта и проверяет повторную обработку.

### Контрольные прогоны 30.12.2026

| Опыт | Локальный результат | Что осталось без запуска |
| --- | --- | --- |
| [Аналитика ботов](../../docs/hosting/testing/ai-bot-server-analytics.md) | `traffic.py` на DuckDB 2.0.1 сверил таблицу и Parquet. После повтора сохранилось 7 запросов, у 4 нет подтверждённой идентичности | Реальные журналы, Basin и расходы |
| [Аудит изображений](../../docs/hosting/testing/cloudflare-multimodal-seo-audit.md) | `render-corpus.mjs` в Chrome 159.0.8154.113 сохранил 120 пар HTML и PNG. Загружено 84 изображения. По 12 отсутствовали, не декодировались или имели отложенную загрузку. Совпадений снимков между выборками нет | Browser Run, сравнение Clef и Clef2, фактическое потребление |
| [Артефакты Git](../../docs/hosting/testing/cloudflare-artifacts-browser.md) | `artifacts.mjs` с имитатором SDK 0.2.0 вернул 8 путей, две ветки, один тег и две страницы истории. SHA-256 README совпал с опубликованным примером | Работа с настоящим binding, CORS и тарификация |
| [Туннель](../../docs/hosting/testing/cloudflare-tunnel-token-rotation.md) | `test_replicas` требует подтверждения регистрации каждой реплики. Строка `unknown` в поле регистрации не считается подтверждением | Ротация учётных данных и внешний контроль доступности |
| [Nebula](../../docs/hosting/testing/nebula-compatibility.md) | `test_vpn` принимает только явные логические значения этапов. При строке `unknown` или числе вместо подтверждения итог неопределён | Два узла, реальное соединение и измерения сети |

## PHP 8.5.0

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

Первая проверка читает готовый сайт после `npm run docs:build`. Вторая записывает 120 синтетических HTML, PNG и manifest.json в отдельный каталог. Браузер блокирует внешние запросы. Для Artifacts скопируйте artifacts.mjs рядом с установленным `@cloudflare/artifacts@0.2.0`. Запустите `node artifacts.mjs` с доступным Git. Временная база объектов создаётся и удаляется самим примером.

## Worker и workerd

Для [миграции Worker](../../docs/hosting/testing/cloudflare-cli-migration.md) скопируйте worker в пустую папку. Для каждого режима до следующей сборки выполняйте из корня репозитория `python -B scripts/recipe-checks/output_manifest.py /path/to/.cloudflare/output/v1 /path/to/demo default` или замените default на staging. Проверка рассчитана на конкретную конфигурацию примера и неизменяемые локальные копии.

Для [кластерного теста](../../docs/hosting/testing/workerd-cluster-recovery.md) установите отдельно workerd 1.20261217.1 для Windows x64, а в изолированное окружение Python — moto==5.2.7, boto3==1.45.9, Flask==3.1.3 и flask-cors==6.1.0. Используйте нативный исполняемый файл. Скопируйте workerd в отдельный каталог для однопроцессного теста. Второй пример запускает только свои процессы на loopback и завершает их при выходе. У имитатора S3 нет внешнего хранилища. Не подставляйте рабочие credentials или адрес облака.
