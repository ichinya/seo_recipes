---
title: Cloudflare Observability — роли и минимальные разрешения
description: Account-scoped Observability Read/Write, member-only Dashboards и границы токенов для отдельных зон
category: Хостинг
tag: [Cloudflare, Observability, Analytics, Permissions, Regression]
---

# Cloudflare Observability — роли и минимальные разрешения

Проверено **22.12.2026** по [релизу 21 декабря](https://developers.cloudflare.com/changelog/post/2026-12-21-observability-and-dashboards-roles/), [member roles](https://developers.cloudflare.com/fundamentals/manage-members/roles/) и [API token permissions](https://developers.cloudflare.com/fundamentals/api/reference/permissions/). Материал продолжает [#226](https://github.com/ichinya/seo_recipes/issues/226) и ограничения read-only tooling в [#258](https://github.com/ichinya/seo_recipes/issues/258); новой задачи на сборщик нет.

## Выбирать роль по операциям и scope

| Роль | Где доступна | Документированный доступ |
| --- | --- | --- |
| **Observability Read** | Member role и API token permission | Читать account/zone analytics, dashboards, Workers analytics, Workers Observability, Zone Observability, Logpush jobs и notifications |
| **Observability Write** | Member role и API token permission | Всё из Read; создавать, изменять и удалять dashboards, Workers/Zone Observability, logs, Logpush jobs и notifications |
| **Dashboards** | Только member role | CRUD dashboards и чтение account/zone analytics |

Observability Read/Write — **account-scoped**. Их zone permissions распространяются на все зоны аккаунта. Запись одной зоны рядом с такой ролью не делает её ограниченной этой зоной. Для токена, которому нужны определённые зоны, Cloudflare указывает zone-level **Zone Observability** и **Logs** permissions: выбирать необходимые read/write действия и точные zone resources.

Не выводить из названия Read возможность читать любой произвольный payload или поле. Поддержка конкретного endpoint, dataset и продукта проверяется отдельно. [SQL Analytics account scoping](./cloudflare-sql-account-scoping.md) требует собственной проверки Account/Zone Analytics Read и продуктовых разрешений; роль Dashboard нельзя записать в API token как одноимённый permission.

| Задача | Кандидат для проверки | Что проверить отрицательно |
| --- | --- | --- |
| Читать наблюдаемость всего аккаунта | Observability Read | Создание dashboard, изменение/удаление Logpush jobs и notifications |
| Поддерживать dashboards вручную | Member Dashboards | Logpush write и другие операции вне роли; остальные назначения пользователя |
| Читать Zone Observability/logs одной зоны | Нужные zone-level read permissions | Sibling zone, чужой account, account analytics и write |
| Управлять Logpush/notifications | Отдельный профиль с явно необходимым write | Не использовать его credentials в read-only collector |

Read и Write, назначенные вместе, не взаимно исключаются. Проверять полный effective inventory, включая дополнительные member/group roles и token policies. Отсутствующий export не доказывает минимальность прав. Разрешение на операцию и фактическое выполнение операции — разные результаты: эта статья и helper не создают dashboards и не изменяют Logpush.

## Нормализованный локальный контракт

`reviewObservabilityAccess()` в `scripts/cloudflare-december-regression/sql-observability.mjs` принимает отдельные principal kind, profile/revision, account, zone ownership inventory, grants и одну operation. Это ограниченная модель проверки fixtures, **не интерпретатор Cloudflare RBAC**. Имена вроде `zoneObservability.read` и `Zone Observability Read` в JSON — локальные нормализованные labels; действительные permission IDs и resource selectors брать из API/UI, не из этого файла.

Перед сопоставлением grants проверяется владелец целевой зоны. Неполный inventory, неизвестная роль, zone-only ограничение account role или Dashboards у API token дают UNKNOWN; их нельзя объявить ни подтверждённым разрешением, ни доказанным отказом. Чужая зона блокируется. Полный synthetic inventory возвращает `ALLOWED_IN_MODEL` или `DENIED_IN_MODEL`; оба сохраняют **providerQualification: NOT_RUN**. Неизвестные операции вне allowlist блокируются локально — это не утверждение о полном наборе прав пользователя у провайдера.

SQL collector — отдельный executable boundary: только introspection и фиксированные read-only SELECT; даже `ALLOWED_IN_MODEL` на `logpushJobs.delete` не превращается в запрос удаления. Для каждого collector создаются отдельные immutable headers, snapshot principal и закрытая credential binding. Transport передаётся явно; глобального `fetch` и fallback на credentials среды нет.

## Regression fixtures

```bash
node --test scripts/cloudflare-december-regression/sql-observability.test.mjs
node scripts/cloudflare-december-regression/sql-observability-cli.mjs \
  scripts/cloudflare-december-regression/sql-observability-2026-12-22.json
```

Сценарии исполняют role evaluator и SQL collector: Read допускает чтение Logpush/notifications и отклоняет write; Write сохраняет свой grant вместе с Read; Dashboards работает только для member. Account-wide роль допускает sibling zone своего аккаунта, zone-only профиль её отклоняет; чужой owner блокируется в обоих случаях. Неполное описание прав не проходит как deny. Дополнительно проверены параллельные A/B credentials, профиль/revision в partition и отсутствие токенов в отчёте или обработанной ошибке.

## План квалификации — NOT_RUN

1. На собственном staging экспортировать member/group roles и token resource conditions; сохранить закрытый исходный evidence и обезличенный manifest. Поля `inventoryComplete` и grants в fixture не заменяют этот экспорт.
2. Сопоставить целевые read endpoints с точными API permissions, доступностью плана и ресурса. Проверить account-wide Read на двух собственных зонах и zone-only профиль на разрешённой зоне; не переносить удачный результат в другой account.
3. Для отрицательных проверок мутаций сначала проверить effective permissions/readback. Если нужен фактический write probe, использовать отдельную явно разрешённую одноразовую staging resource, предусмотреть cleanup и записать outcome отдельно. Не выполнять удаление рабочего Logpush job ради демонстрации отказа.
4. Проверить, что read-only job использует именно свой профиль после ротации и что отчёты/metadata не переиспользуются между аккаунтами. HTTP 403 и неизвестный entitlement должны остановить сбор без повышения прав.
5. Зафиксировать observed provider results, UTC, версии CLI/schema и полный набор тестируемых операций. Локальный PASS остаётся результатом regression logic; provider qualification меняется только по реальным артефактам.
