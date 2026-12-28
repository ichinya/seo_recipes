---
title: Cloudflare Access — OAuth Device Authorization Grant
description: Проверка browser authorization context, polling и expiration для CLI без browser callback
category: Хостинг
tag: [Cloudflare, Access, OAuth, Тестирование]
---

# Cloudflare Access: Device Authorization Grant

Проверено **21 декабря 2026 года**. [Анонс от 18 декабря](https://developers.cloudflare.com/changelog/post/2026-12-18-access-oauth-device-flow/) добавляет вход в Access-приложение из SSH или контейнера через код, подтверждаемый пользователем в браузере. Это дополнение PR #259 к диагностике #247/#253; отдельная задача не создаётся. Device flow не является unattended-аутентификацией.

## Контракт приложения и контекст авторизации

По [Managed OAuth](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/managed-oauth/#device-authorization-grant), flow выключен по умолчанию и доступен self-hosted/MCP server приложениям; MCP portals и Access for SaaS его не поддерживают. В существующей конфигурации включаются `oauth_configuration.enabled` и `oauth_configuration.device_authorization.enabled`. При GET → merge → PUT остальные настройки сохраняются.

Зарегистрированный клиент должен поддерживать RFC 8628 и resource indicators RFC 8707. Endpoints берутся из metadata; наличие grant в metadata организации не доказывает включение flow у конкретного приложения. Device request передаёт `client_id` и URL приложения в `resource`; `unauthorized_client` требует проверки настройки приложения.

**IP и posture оцениваются для одобряющего браузера.** Это не свидетельство posture удалённой CLI-машины. Клиент показывает `verification_uri` и `user_code`, включая случай ссылки `verification_uri_complete`; `device_code` остаётся приватным. Возвращаемый Managed OAuth access token непрозрачен: его нельзя интерпретировать как JWT.

В нашем qualification inventory дополнительно фиксируются application/client/resource, revision политики и browser context ID. Это локальные поля evidence, **не API-схема Cloudflare**. `MATCHED_CONTEXT` означает совпадение этих привязок; сохранённое `allow`/`deny` не пересчитывается по нашему предикату. Наличие контекста не заменяет проверку политики в Access.

## Polling и expiration

[RFC 8628, §3.5](https://www.rfc-editor.org/rfc/rfc8628#section-3.5) задаёт повторные запросы: интервал из ответа, при отсутствии — пять секунд; `authorization_pending` сохраняет ожидание, каждый `slow_down` добавляет пять секунд ко всем следующим интервалам. После connection timeout частота уменьшается; пример использует удвоение. Другие OAuth errors завершают polling.

Локальный runner ждёт и перед первым запросом. Он разделяет срок device code и срок выданного access token, прекращает работу при отказе, expiration, отмене или отдельном лимите polling. Успешный ответ, пришедший на границе/после локального deadline, не возобновляет истёкшую сессию. Неизвестный срок access token остаётся `null`; автоматического перезапуска device flow нет.

## Исполняемый корпус

Из корня репозитория, Node.js 22+:

```bash
node --test scripts/cloudflare-december-regression/device-authorization.test.mjs
node scripts/cloudflare-december-regression/device-authorization-cli.mjs
```

Проверено на Node **24.24.0: 75/75 PASS**. [Файлы корпуса](../../../scripts/cloudflare-december-regression/README.md) содержат state machine с внедряемыми transport/clock/wait и девять JSON-сценариев. CLI исполняет только локальную последовательность ответов. У него нет сетевого transport; реальные endpoints, аккаунт, credentials и логин не используются. Отчёт выводится по allowlist полей и не содержит device/access tokens.

| Группа | Проверяемое поведение | Что остаётся отдельной квалификацией |
| --- | --- | --- |
| Configuration | Неизменность исходного объекта; сохранение policies, grant settings и неизвестных вложенных параметров | Read-modify-write реального приложения и проверка его версии |
| Discovery/resource | Явно разрешённые HTTPS origins, issuer, поддержка grant, точный resource из inventory | Подлинность metadata, реальный client registration и разрешённые application domains |
| Browser context | Другие app/client/resource/revision, CLI context и неполное evidence не дают `MATCHED_CONTEXT` | Access policy execution, IdP и настоящие device posture checks |
| Polling | Первая задержка, persistent slow-down, timeout backoff, latency ответа и монотонность часов | Сетевые deadlines/abort и ответы облачного endpoint |
| Termination | Denied, expiry до/после первого poll, поздний token, cancellation, HTTP/OAuth error | Отзыв сессии, поведение refresh tokens и доставка отказа клиенту |
| Evidence | Оpaque token не декодируется; prompt сохраняет user code; секреты не попадают в CLI JSON | Редактирование production logs и экспорт коррелированных Access events |

`prepareDeviceRequest` строит форму, но не отправляет её. `enableDeviceFlowCopy` меняет только копию объекта. `pollDeviceGrant` не содержит transport по умолчанию; подключаемый transport обязан соблюдать переданные `timeoutMs`/`signal`, запрещать redirect follow и не журналировать body. Helper не является готовым OAuth SDK и не проверяет серверную подпись, политики или TLS; для эксплуатации требуется отдельно квалифицированный клиент. В fixture используется локальное ограничение на положительные целые секунды.

## План live-квалификации — NOTRUN

1. В отдельном тестовом приложении сохранить исходную конфигурацию и её revision; зарегистрировать один public client, проверить поддерживаемый тип приложения и фактическую доступность flow. Подготовить восстановление исходной настройки.
2. Собрать четыре комбинации browser allow/deny и CLI posture known/unknown. Сохранять минимальное обезличенное evidence browser context, app/client/resource и решения Access. Успех CLI не превращать в подтверждение его posture.
3. Пройти интерактивное approval и denial, затем expiry без подтверждения. Сопоставить последовательность polling и реальные ошибки с локальным корпусом; не запускать автоматически новую авторизацию.
4. Проверить остановку на transport timeout/abort, отсутствие token/device code в stdout, stderr и collector logs; access token использовать только для согласованного контрольного URL приложения.
5. Проверить HTTP-доступ и origin response отдельно от выдачи токена. Для альтернативных hostname/IP путей использовать [матрицу маршрутов](./cloudflare-hostname-route-authorization.md), для регионального TLS — [отдельный рецепт](./cloudflare-regional-gateway-tls.md).

Все live-пункты **NOTRUN**. Локальный PASS подтверждает поведение helpers на synthetic inputs и не подтверждает доступность feature в аккаунте или итоговое состояние production policy.
