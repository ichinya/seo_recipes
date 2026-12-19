---
title: Node.js — проверка runtime после CVE-2026-143945
description: Версии работающих процессов, обновление контейнеров и безопасная регрессия JSON, SSR и SEO-маршрутов
category: Хостинг
tag: [Node.js, Security, Cloudflare, Тестирование]
---

# Node.js — проверка runtime после CVE-2026-143945

Проверено **19.12.2026**. [Node.js advisory](https://nodejs.org/en/blog/vulnerability/december-2026-json-parse-vulnerability) описывает критическое повреждение памяти в `JSON.parse()`. Перехват `SyntaxError` не исправляет состояние процесса. Наличие reverse proxy не является достаточным основанием считать приложение защищённым.

| Версия upstream Node.js | Статус именно этой CVE |
| --- | --- |
| 22.x и 24.x | Не затронуты |
| 26.x до 26.15.1 | Затронуты |
| 26.15.1 и последующие исправленные 26.x | Исправление включено |
| 27.0.0 alpha до alpha.0.4.0 | Затронуты |
| 27.0.0-alpha.0.4.0 | Исправление включено; alpha не становится рекомендацией для production |
| Неизвестная ветка, vendor/backport build | UNKNOWN до проверки сборки и vendor advisory |

[Release notes 26.15.1](https://nodejs.org/en/blog/release/v26.15.1) и [27 alpha.0.4.0](https://nodejs.org/en/blog/release/v27.0.0-alpha.0.4.0) датированы **17 декабря 2026 года**. [WAF emergency](https://developers.cloudflare.com/changelog/post/2026-12-18-emergency-waf-release/) вышел 18 декабря. Дата 12 декабря из ранней сводки не подтверждается release notes и не используется в хронологии.

## Инвентаризация: что именно исполняет JSON

Для каждого приложения создать строку с ролью процесса, средой, image digest или package build, фактической версией Node.js и временем наблюдения. Разделить build job, SSR/API server, фоновые workers, контейнеры, serverless runtime и неиспользуемые образы. Источник версии — запущенный процесс или достоверная информация о его бинарном файле; новый image tag на диске не подтверждает обновление старого PID.

| Наблюдение | Что требуется дальше |
| --- | --- |
| В CI используется Node.js для статической сборки | Проверить входные данные сборки и фактическую версию; не объявлять публичный Node endpoint без evidence |
| SSR/API на затронутой версии | Обновить runtime и контейнерный образ, затем все работающие экземпляры |
| Новый образ исправлен, процесс старый | Rollout/restart ещё не завершён |
| Shell `node --version` исправлен, service version неизвестна | Проверить service/container executable; текущий shell может использовать другой Node |
| Vendor build с заявленным backport | Сохранить vendor advisory, build identity и соответствие фактическому процессу |
| WAF Block активен или тестовый GET успешен | Продолжить runtime-проверку; это отдельные наблюдения |

В этом репозитории `package.json` задаёт `vuepress-vite build docs`; сам факт такой статической сборки не подтверждает уязвимый публичный SSR/API. Настройки runtime в аккаунте хостинга и production-процессы при подготовке не читались. Локальный corpus запущен на **Node.js v24.24.0**, что не определяет версию чужого CI или deployment.

Безопасная локальная команда для выбранного окружения:

```bash
node --version
node --input-type=module -e 'console.log(JSON.stringify({ node: process.version, v8: process.versions.v8, executable: process.execPath }))'
```

Команду выполнять внутри нужного контейнера или service environment. До публикации отчёта обезличить host/path/container identifiers; не добавлять environment dump, cookies, headers авторизации или конфигурацию secret store.

## Порядок квалификации обновления

1. Зафиксировать текущий image/package и работающие версии всех реплик. Отдельно отметить неизвестные процессы и внешние JSON-входы. Для origin проверить разрешённые ingress paths; список DNS-записей сам по себе не доказывает отсутствие обхода edge.
2. Собрать исправленный образ в используемой ветке, закрепить его digest и проверить установку зависимостей. Не менять major-ветку только ради этого security fix без отдельной совместимости приложения.
3. Прогнать корректные небольшие JSON-объекты, Unicode, пустой массив и контрактный отказ для обычного неверного content type. Проверять status, body, schema и ожидаемые побочные действия в изолированных данных; не использовать глубокие malformed payload из описания CVE.
4. Обновить тестовый service и подтвердить новую версию каждого процесса. Сравнить health endpoint, SSR HTML без JS, canonical, robots.txt, sitemap, авторизацию, валидные webhooks и error rate. Старый PID или реплика делает rollout неполным.
5. Проверить WAF отдельной [матрицей](./cloudflare-waf-regression-testing.md). Correlation по request ID и полному rule ID должна объяснять отказ; `Block` и `Log` не взаимозаменяемы.
6. После допустимого deployment сохранить процессную инвентаризацию, errors/latency и сведения о перезапуске. Rollback приложения должен оставлять исправленный runtime; возврат уязвимого образа не является завершением remediation.

Границы времени и критерии ошибок задаёт владелец сервиса до запуска. Здесь нет результатов production rollout, exploit reproduction или доказательства полной WAF-защиты: **NOTRUN**.

## Regression fixtures

```bash
node --test scripts/cloudflare-december-regression/security.test.mjs
```

`classifyNodeVersion()` проверяет известные upstream-границы без лексикографического сравнения версий. Неизвестные строки и vendor suffix остаются UNKNOWN. `reviewNodeRuntime()` сохраняет разницу между установленной и работающей версиями, ролью статической сборки и публичным runtime. Названия `fixture-*`, IP из documentation ranges и наблюдения в JSON синтетические.

Corpus не запускает уязвимый Node, не обращается к production и не доказывает устранение CVE на реальном сервере. Его PASS проверяет классификацию и отсутствие ложного вывода «WAF/новый образ/HTTP 200 означает, что старый процесс исправлен».
