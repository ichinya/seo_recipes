---
title: "Cloudflare hostname routes и targets: маршрут, DNS и авторизация"
description: "Exact и longest suffix, hostname targets beta, независимые IPv4/IPv6 paths и исполняемая регрессия"
category: Хостинг
tag: [Cloudflare, Access, Tunnel, DNS, Тестирование]
---

# Cloudflare hostname routes и targets: маршрут, DNS и авторизация

Проверено **21 декабря 2026 года**. [Релиз exact hostname routes от 18 декабря](https://developers.cloudflare.com/changelog/post/2026-12-18-exact-hostname-routes/) добавил выбор между одним именем и именем со всеми поддоменами. Отдельный [релиз hostname targets](https://developers.cloudflare.com/changelog/post/2026-12-18-hostname-targets/) находится в **beta** и позволяет обращаться к Infrastructure target по DNS-имени. Это дополнение существующих [#247](https://github.com/ichinya/seo_recipes/issues/247) и [#253](https://github.com/ichinya/seo_recipes/issues/253), а не новая задача.

## Разделить три решения

| Уровень | Что определяет | Что проверить отдельно |
| --- | --- | --- |
| Hostname route | Какой Cloudflare Tunnel или Mesh node доставляет трафик | Работу connector и разрешение имени до текущего сервера |
| Hostname target | Какие Access application/policy соответствуют обращению по конкретному имени | Пользователя, метод подключения, protocol/port и фактическое решение |
| DNS и клиентский путь | Попадёт ли обращение в обработку hostname через Gateway | Split Tunnels, Local Domain Fallback, IPv4/IPv6 и альтернативные CIDR routes |

Сохранённый route не предоставляет доказательства авторизации. Сохранённый target без покрывающего route также не подтверждает доступность. Старый IP target использовал поле Hostname как label; это не превращает его автоматически в новый DNS hostname target. Подробности и различие способов подключения описаны в [Infrastructure applications](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/non-http/infrastructure-apps/#target-types).

## Exact, suffix и существующие маршруты

Приоритет: **exact для запрошенного имени, затем самый длинный подходящий suffix**. Suffix включает само имя и поддомены по границе DNS-метки. Например, `internal.local` не покрывает `notinternal.local` или `internal.local.example`.

Для локального корпуса заданы четыре разных route:

| Имя route | Тип | Connector |
| --- | --- | --- |
| `internal.local` | suffix | tunnel A |
| `ops.internal.local` | suffix | Mesh Ops |
| `ssh.internal.local` | exact | tunnel B |
| `api.ops.internal.local` | exact | Mesh API |

Результат выбора вычисляет код, независимо от порядка записей:

| Запрос | Выбранный route |
| --- | --- |
| `internal.local`, `db.internal.local` | `internal.local` |
| `ssh.internal.local` | `ssh.internal.local` |
| `x.ssh.internal.local` | `internal.local` |
| `api.ops.internal.local` | `api.ops.internal.local` |
| `x.api.ops.internal.local` | `ops.internal.local` |

По [документации routes](https://developers.cloudflare.com/cloudflare-one/networks/routes/add-routes/#match-types), отсутствие `match_type` при **создании** означает suffix; существующие маршруты сохраняют прежнее поведение. При **PATCH** пропуск поля сохраняет текущий тип. Эти операции нельзя объединять в один default. Один hostname может иметь только один route: попытка создать рядом exact и suffix для того же имени возвращает 409. Изменения применяются к новым соединениям.

Для exact требуется standard form: lowercase, Punycode для IDN, без wildcard и крайних точек. Допустимы single-label names и underscores. Suffix input может нормализоваться поставщиком; это не разрешение передавать тот же необработанный input в exact. Локальный selector принимает уже сохранённые standard hostnames и не воспроизводит весь vendor validator, включая список зарезервированных имён.

Перед изменением сохраните route ID, hostname, match type и connector. В dashboard используйте **Networking → Routes → Test a route** и сравните с локальным прогнозом. Для тестирования hostname и изменения match type требуется account-level role; resource-scoped роль на отдельном connector недостаточна. Отказ по permissions не является результатом теста маршрутизации.

## Hostname target beta: покрытие ограничено именем

Для SSH через hostname target нужен Cloudflare One Client в **Traffic and DNS** mode. Browser-based RDP также поддерживает hostname targets, но имеет отдельный способ подключения; успешный SSH не квалифицирует RDP. Текущий `cf` CLI ещё не создаёт hostname targets: используйте документированные dashboard/API операции, не переименовывайте старый IP-target command. Источник: [connection methods и hostname targets](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/non-http/infrastructure-apps/#hostname-targets).

При изменении IP обновляется DNS. Для квалификации нужны новое соединение, текущий destination и наблюдение connector; успешная старая сессия не проверяет новое разрешение имени. [Private hostname routing](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/private-net/cloudflared/connect-private-hostname/) сначала возвращает клиенту initial resolved IP. Этот адрес и реальный private IP сервера сохраняйте как разные evidence. Не переносите в рецепт устаревшие диапазоны из чужой конфигурации: проверьте свои DNS и Split Tunnels.

### Другие пути к тому же серверу

Hostname target не распространяет свою policy на прямое обращение к IPv4/IPv6. Local Domain Fallback также может вывести разрешение имени из Gateway hostname path. Поэтому запрет тестовому пользователю по hostname не закрывает автоматически CIDR-путь к серверу.

Для этих путей Cloudflare рекомендует отдельный IP target либо удаление ненужного CIDR route. Blanket Gateway network block на IP может заблокировать и легитимные соединения по hostname, поскольку network policy оценивает private IP. Это ограничение описано в [Other paths to the server](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/non-http/infrastructure-apps/#other-paths-to-the-server).

В собственном стенде явно перечислите каждый путь, который требуется контролировать. Для dual-stack сервера не пропускайте IPv6. Если family действительно отсутствует, приложите inventory evidence; отсутствие пробы само по себе этого не доказывает.

| Путь | Положительная проверка | Отрицательная проверка и evidence |
| --- | --- | --- |
| Hostname через Gateway DNS | Разрешённый пользователь, ожидаемый connector и приложение | Запрещённый пользователь: коррелированное Access decision нужных target/application/policy/protocol/port |
| Прямой IPv4 | Отдельный IP target при необходимости доступа | Независимая deny-policy либо подтверждённое отсутствие route |
| Прямой IPv6 | Самостоятельная строка inventory | Тот же критерий, без переноса IPv4 результата |
| Local Domain Fallback | Известны resolver и текущий resolved IP | Отдельный контроль IP-пути; hostname policy не подставляется как evidence |
| После DNS/IP или route change | Новое соединение к ожидаемому серверу | Старая сессия не засчитывается; потерянное наблюдение остаётся UNKNOWN |

Все live-строки **NOTRUN**. Проверяйте только свои тестовые endpoints и согласованные тестовые identities, без широкого сканирования адресов. Не отменяйте SSH host-key verification для получения зелёного результата.

## Исполняемый корпус

Из корня репозитория:

```bash
node --test scripts/cloudflare-december-regression/network-2026-12-21.test.mjs
node scripts/cloudflare-december-regression/network-2026-12-21-cli.mjs scripts/cloudflare-december-regression/network-2026-12-21.json
```

`network-2026-12-21.mjs` содержит работающие `effectiveMatchType()`, `selectHostnameRoute()`, `reviewHostnameConnection()` и `reviewAlternativePaths()`. JSON задаёт исходный inventory и observations; выводные результаты рассчитываются функциями. CLI читает только локальный файл до 4 MiB, не требует credentials и не меняет Cloudflare.

**68/68 PASS** на Node v24.24.0 и OpenSSL 3.5.10, включая связанные региональные TLS-сценарии. Отрицательные тесты покрывают suffix lookalike, child exact-hostname, duplicate routes, неполную выгрузку, старую сессию, чужой Access event, непроконтролированный IPv6 и timeout вместо доказательства удаления маршрута.

Это наш normalized evidence schema, не заявленные поля API/Logpush. `connectionId`, revisions и связность Access event должны подтверждаться реальными артефактами коллектора. `confirmedLegacySuffix` требует известного legacy-происхождения; missing `match_type` в неизвестной выгрузке остаётся UNKNOWN. Локальный PASS не сертифицирует beta, а `REPORT_ONLY` не включает enforcement.

Для восстановления сохраните прежние route/target/application criteria и проверьте новые соединения после возврата. Удаление target не удаляет route; rename не переписывает application criteria. Ротация token и отзыв активных replicas остаются отдельной процедурой в [Tunnel recipe](./cloudflare-tunnel-token-rotation.md). Сеть и HTTP outcomes сопоставляйте с [Network Path Diagnostics](./cloudflare-network-path-diagnostics.md).
