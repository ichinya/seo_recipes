---
title: Cloudflare Workers — Federated Credentials beta
description: Граница доверия fetch bindings, отдельные OIDC issuers и план квалификации без статических ключей
category: Хостинг
tag: [Cloudflare, Workers, OIDC, Security, Beta]
---

# Cloudflare Workers — Federated Credentials beta

Статус **BETA**, проверено **17.12.2026** по [анонсу 16 декабря](https://developers.cloudflare.com/changelog/post/2026-12-16-federated-credential-bindings/). Это отдельный рецепт с offline-проверками; пригодность для production ещё не квалифицирована.

`federated_credentials` предоставляет встроенные адаптеры AWS, Google Cloud, Anthropic и OpenAI. Код вызывает `env.<BINDING>.fetch(...)`; Cloudflare выполняет обмен и хранит временные credentials вне isolate Worker. Ни исходный OIDC JWT, ни полученный provider token не возвращаются прикладному коду. Это ограничивает извлечение credentials, но скомпрометированный Worker всё ещё способен выполнять разрешённые его роли действия.

## Две границы доверия

| Binding | Интерфейс | Issuer | Видимость токенов |
| --- | --- | --- | --- |
| `federated_credentials` | `fetch()` | `https://oidc.cloudflare.com/accounts/<ACCOUNT_ID>/federated` | Вне прикладного Worker |
| `oidc_tokens` | `getToken()` | `https://oidc.cloudflare.com/accounts/<ACCOUNT_ID>` | JWT доступен коду Worker |

По [reference/security model](https://developers.cloudflare.com/workers/configuration/federated-credentials/oidc-identity/) trust для встроенного binding должен принимать только `/federated`, точный `worker:<WORKER_ID>` и ожидаемый provider audience. Prefix/wildcard subject может захватить Preview; production и Preview trust разделяются. Ни у одного из этих bindings нет локального signer. Provider HTTP 4xx/5xx возвращается как Response, ошибка авторизации самого binding может выбрасывать исключение.

Права роли/service account, доступность федерации на стороне провайдера и возможность конкретной операции проверяются отдельно. Наличие адаптера не даёт прав ко всем сервисам AWS/GCP или API любого аккаунта. Роли, audiences и scopes выбирать по актуальному provider guide, без универсального шаблона «полный доступ».

## Ограничить разрешённое действие

По [описанию binding](https://developers.cloudflare.com/workers/configuration/federated-credentials/) Cloudflare проверяет адрес назначения, убирает клиентские authentication headers и управляет credentials за пределами Worker. Дополнительно приложение задаёт собственные разрешённые hostname, path и method. Provider allowlist не заменяет авторизацию пользователя или минимальные IAM permissions.

В [offline-примере](https://github.com/ichinya/seo_recipes/tree/main/scripts/cloudflare-december-regression) `fetchApprovedObject` разрешает один HTTPS origin и один read-only path, отправляет только GET и собственный Accept header, использует `redirect: "manual"` и не следует Location. Это узкая прикладная политика, не копия allowlist Cloudflare. Входные URL с другим host/path, userinfo, нестандартным port, query или fragment отбрасываются до вызова fake binding.

Пример не является публичным proxy/готовым Worker deployment. При подключении к приложению его handler должен отдельно проверять вызывающую сторону и возвращать только разрешённый результат. Встроенный binding не делает широкую роль безопасной: возможность удалить объект или вызвать дорогую модель должна отсутствовать в provider permissions, если она не нужна задаче.

## Другие OIDC-провайдеры

Azure, Vault, Kubernetes и собственный backend используют отдельный путь [`oidc_tokens`](https://developers.cloudflare.com/workers/configuration/federated-credentials/oidc-tokens/). JWT становится доступен этому Worker; такую схему нельзя описывать как встроенную неизвлекаемую федерацию. При собственном gateway Worker ограничить интерфейс Service Binding, host/path/method и исходящие назначения, отключить ненужный публичный endpoint. Изоляция application Worker от gateway не скрывает токен от кода самого gateway.

Для собственного verifier отдельно квалифицировать signature/JWKS, `iss`, `aud`, точный `sub`, срок действия и `execution`. Offline checklist ниже не выполняет криптографическую проверку JWT и не разбирает реальную IAM policy.

## Regression fixtures

```bash
node --test scripts/cloudflare-december-regression/contracts.test.mjs
```

Trust cases отвергают raw issuer, одновременно разрешённые оба issuers, чужой account, wildcard subject, Preview в production, другой audience и неподдерживаемый built-in provider. Fetch cases проверяют, что запрещённый URL вообще не достигает fake binding, `getToken()` не вызывается, редирект не порождает второй запрос, HTTP 401/403/429 отделён от исключения binding и нет автоматического retry. Текст исключения не попадает в диагностический результат.

Все credentials, account/worker IDs и ответы в корпусе синтетические. Fake host `provider.example.test` не является разрешённым доменом какого-либо реального адаптера. Успех теста не подтверждает runtime enforcement Cloudflare, token exchange, IAM или кэширование.

## План beta-квалификации — NOTRUN

| Gate | Что зафиксировать | Статус |
| --- | --- | --- |
| Доступность | Версии CLI/runtime, поддержка выбранного binding, provider prerequisites | NOTRUN |
| Identity | Реальные account/Worker IDs, точный issuer/subject/audience, отдельная staging/Preview identity | NOTRUN |
| Least privilege | Один тестовый ресурс и необходимая операция; отдельно отрицательная проба запрещённого ресурса | NOTRUN |
| Runtime boundary | Credential-minting endpoints, чужие hosts, redirects и переданные auth headers по provider-specific правилам | NOTRUN |
| Ошибки | Trust mismatch, unavailable binding, provider 401/403/429/5xx; без утечки токенов в logs/response | NOTRUN |
| Доступность приложения | Deadline, ограниченные retries только для допустимых операций, наблюдаемость без secrets | NOTRUN |
| Откат | Возврат прежней revision и отзыв пилотного trust/grant после проверки | NOTRUN |

Для end-to-end использовать отдельный deployed staging Worker или Preview с собственной trust policy. Offline fake не заменяется `dev --remote` как доказательством identity. Во время подготовки рецепта deploy, выдача прав, получение JWT и обращения к платным API не выполнялись.
