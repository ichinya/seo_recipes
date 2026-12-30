---
title: R2 — миграция custom domain API
description: Какие пути API и поля запроса изменились для доменов Cloudflare R2 и как сохранить прежнее поведение при подключении домена.
category: Хостинг
tag: [Cloudflare, R2, API]
---

# Миграция legacy R2 custom domains

[Анонс 7 декабря](https://developers.cloudflare.com/changelog/post/2026-12-07-r2-legacy-custom-domain-routes-deprecated/), проверено 09.12. Старые маршруты прекращают работать 30.06.2027. В рамках /accounts/{account_id}/r2/buckets/{bucket_name} заменить /custom_domains на /domains/custom при list/attach/remove. При attach заменить zoneTag на zoneId и явно передать enabled: false для сохранения прежнего поведения. Новый API показывает состояние enabled и поддерживает TLS options.

В локальных исходниках искать custom_domains и zoneTag (CLI, SDK, CI, Terraform и wrappers); не считать совпадение имени Terraform resource доказательством обращения к старому API. Проверить версии и [API reference](https://developers.cloudflare.com/api/). Сохранить read-only inventory domain, zone, enabled, TLS и DNS до изменений; минимальный scoped token, без записи секретов в лог.

На выделенном тестовом bucket сравнить list, attach disabled, отдельное согласованное enable, GET/HEAD объекта с проверкой TLS и canonical/cache, remove только тестового домена. При timeout сверить состояние до retry. Не отключать действующий production домен для миграции клиента. Не удалять DNS автоматически. Проверить deprecated headers при наличии; после cutoff rollback должен использовать новый API, а не legacy route.

Пример тела attach для тестового домена:

```json
{"domain":"assets.example.com","zoneId":"ZONE_ID","enabled":false}
```

Матрица: missing enabled/zoneId, ошибочная зона, повтор attach, read-only token, disabled domain, TLS и DNS. Ожидаемые HTTP-коды сверить с актуальным контрактом; не выполнять destructive production operations. Живой API NOTRUN.
