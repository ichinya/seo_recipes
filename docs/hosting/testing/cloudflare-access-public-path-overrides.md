---
title: Cloudflare Access — Public Path Overrides
description: Как проверить публичный путь в Cloudflare Access и убедиться, что соседние адреса приложения по-прежнему требуют авторизации.
category: Хостинг
tag: [Cloudflare, Access, Security]
---

# Public Path Overrides

[Анонс 09.12.2026](https://developers.cloudflare.com/changelog/post/2026-12-09-access-public-path-overrides/), проверен 10.12. В self-hosted application → Destinations → Manage public paths можно открыть конкретный путь без отдельного Bypass app. Совпадение исключает Access authentication и policy checks, включая catch-all. Origin authorization остаётся обязательной там, где она нужна.

На выделенном staging hostname создать минимальный публичный health endpoint без конфигурации и секретов, и защищённые dummy endpoints. Сохранить исходную конфигурацию и проверить effective access до изменения. Использовать только точные необходимые исключения, не открывать весь staging. Webhook проверяет подпись независимо от Access.

| Fixture | Ожидание |
| --- | --- |
| /health | Public override |
| /health/ | Не совпадает с exact /health |
| /health-details | Protected |
| /assets/a.css при /assets/* | Public |
| /assets-private/a.css | Protected |
| /admin | Protected |
| Другой hostname | Не получает override |
| Encoded path, dot segments, двойной slash | Не раскрывают защищённые данные; фактическое поведение измерить |
| POST к health | Origin отвергает ненужный метод |
| Удаление override | Защита восстановлена после propagation |

Проверить без cookies и с разрешённым тестовым аккаунтом; отсутствие 403 само по себе не доказывает публичность, проверять маркер ответа origin. Никаких production mutations. При отклонении удалить тестовое исключение и повторить negative tests; учитывать [задержки Access 8 декабря](https://www.cloudflarestatus.com/incidents/uyxfli4eltgp). Синтетический oracle в scripts/cf-path-consent/fixtures.py не моделирует URL normalization Cloudflare. Live NOTRUN.
