---
title: Cloudflare Turnstile — региональные проверки
description: Проверка китайских endpoints, Siteverify и форм
category: Хостинг
tag: [Cloudflare, Тестирование]
---

# Cloudflare Turnstile — региональные проверки

[Релиз 2 декабря 2026](https://developers.cloudflare.com/changelog/post/2026-12-02-turnstile-in-china/): регион China доступен Enterprise, China Network subscription не требуется. Регион задаётся при создании виджета и не меняется. Заявление об ускорении — данные поставщика, независимой проверки нет.

Для тестового домена создать отдельный managed widget с region=china. Хранить secret только на сервере; sitekey публичен. Клиентский script https://challenges.cloudflare-cn.com/turnstile/v0/api.js, серверный POST https://challenges.cloudflare-cn.com/turnstile/v0/siteverify. Глобальный и китайский режимы не смешивать без подтверждения документации. CSP разрешает необходимый origin в script-src/frame-src без широкого wildcard. Проверить настройки CDN и прокси; не отключать TLS.

## Серверная проверка

В WordPress (серверный wp_remote_post) и Laravel (HTTP client) проверять success, ожидаемые hostname и action, ошибки и timeout. Endpoint выбирается из фиксированной конфигурации, не из пользовательского URL. Ограничить размер входного токена, не логировать secret/token. При недоступности проверки защищённая операция не выполняется; показать повторяемую ошибку и новый challenge. Для timeout не повторять бизнес-операцию без идемпотентности; проверить правила idempotency Siteverify. Токен не переиспользовать для другой операции.

| Сценарий | Ожидание |
| --- | --- |
| Корректный challenge и hostname/action | Разрешение единственной операции |
| Пустой, просроченный или повторный token | Отказ |
| Ошибочный secret / hostname / action | Отказ |
| Script заблокирован CSP или недоступен | Ошибка интерфейса, без обхода |
| Siteverify timeout / 5xx | Fail closed, контролируемая повторная попытка |
| Глобальный widget и China endpoint | Не считать совместимость подтверждённой |
| Параллельные отправки формы | Нет повторного побочного эффекта |

Сравнить DNS, TLS, TTFB, challenge completion rate, Siteverify latency и долю ошибок с одинаковыми формами в независимых сетях материкового Китая и зарубежных контрольных точках. Не переносить выводы на РФ. Проверить privacy/consent и условия обработки данных. Для rollback сохранить прежний widget и конфигурацию; не удалять до проверки. Реальные виджеты и клиентские сети не тестировались.
