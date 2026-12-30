---
title: Agent skills — статическая проверка происхождения
description: Как проверить происхождение навыка ИИ-агента, состав архива и соответствие файлов исходной версии до запуска стороннего кода.
category: Хостинг
tag: [Security, Agent Skills, Supply Chain, Regression]
---

# Проверка происхождения agent skills до установки

[JFrog LeaderboardCoup, 21–22 декабря 2026](https://research.jfrog.com/post/leaderboardcoup-skills-sh-campaign-windows-infostealer/) описывает кампанию продвижения подозрительных skills через directory и свежие репозитории. Рейтинг и число установок не доказывают происхождение; количество найденных записей не равно количеству заражённых машин. [Формат Agent Skills](https://agentskills.io/home) включает SKILL.md, scripts, references и ресурсы. [SKIS draft](https://www.ietf.org/ietf-ftp/internet-drafts/draft-martin-skis-00.html) — проект требований intake, не окончательный стандарт.

## Безопасный intake

1. Найти upstream независимо от каталога: owner, canonical repository, неизменяемый revision, publisher/signing evidence, дата проверки advisory. Независимо сравнить опубликованные байты с manifest; валидная подпись при подорванном доверии к signer недостаточна (#254).
2. Получить только согласованный статический snapshot в изоляции: без installation hooks, checkout filters, submodules, build, исполнения scripts или открытия в агентном IDE. Не загружать образцы кампании. Архив предварительно проверить на path traversal, symlink, hardlink, special files, размер и количество. Проверять immutable staging, доступный только reviewer, исключить concurrent writers.
3. Инвентарь SKILL.md и всех bundled files, digest каждого файла; вручную читать как недоверенные данные обычным viewer, не как prompt. Проверить инструкции и ссылки на удалённые ресурсы, dependency closure/lock, команды, credential access, network destinations, side effects, persistence, installation/update и approval overrides. Отсутствие scanner alert не гарантирует безопасность.
4. Unknown provenance, mutable ref, unresolved dependency, remote instruction reload, изменённый digest или advisory требуют hold/quarantine. Согласование привязать к immutable manifest, scopes, reviewer и expiry; повторная проверка перед установкой и обновлением. При отзыве доверия отключить skill, сохранить evidence и по согласованному incident plan проверить возможный доступ к credentials. Не выводить секреты.
5. Runtime authorization отдельно: deny-by-default network, scoped read/write/exec, ограниченные credentials, явное approval для side effects. Даже статический PASS не подтверждает безопасное поведение. Workspace trust (#274) и Actions permissions (#245) не заменяют intake.

## Offline regression

`python3 -B -m unittest discover -s scripts/agent-skill-provenance -v`

Helper сравнивает файлы и SHA-256 с локальным review manifest; fixture metadata синтетическая, не проверяет реальную подпись/репутацию и не является универсальным scanner. Проверяет drift, дополнительные файлы, symlink, размер, отсутствие SKILL.md, неизвестный signer/publisher, неполное dependency resolution, удалённые инструкции и неактуальные advisory. Работает только с неподвижной изолированной директорией, не предназначен для безопасной распаковки произвольного архива или враждебного concurrent writer. Содержимое не исполняется, сеть не используется.

Следующий этап отдельно: на собственном инертном skill сверить pin/digest через утверждённые инструменты, проверить отказ при замене байтов и revocation, сгенерировать audit record. Live registry, signature verification, sandbox runtime и malicious payload execution — **NOTRUN**; последнего не требуется для этого рецепта.

Связанные темы: [Chrome DevTools MCP](./chrome-devtools-mcp.md), #274, #254, #245.
