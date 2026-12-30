---
title: Аналитика
description: Как изучать источники трафика и действия посетителей. Практические разборы дублирующихся покупок в GA4 и обращений ИИ-ботов по журналам сервера.
index: true
icon: fa-solid fa-chart-line
---

# Аналитика

- [Обращения AI-ботов по серверным журналам](../../hosting/testing/ai-bot-server-analytics.md)

- [Как сверить дубли покупок из разных источников в GA4](./ga4-multi-source-purchase-deduplication.md)

![Пример](./analytics-1.png)

Наиболее популярные системы аналитика:

* Яндекс.Метрика
* Google Analytics
* Mail.Ru

## Зачем использовать аналитику

* Подготовка к рекламным кампаниям – анализ целевой аудитории
* Анализ результатов рекламных кампаний: тестирование и контроль

## Что можно получить

* Пол
* Возраст
* Геоположение
* Интересы
* Доход
* Сколько смотрят телевизор
* Какие соцсети интересны
* Какие соцсети продают
* Устройства

## Практические материалы

- [Рекламные метрики CrUX](./crux-ad-metrics.md) — реальные пользовательские данные, ads.txt, p75, CrUX API и History API без подмены пропусков нулями.
- [Атрибуция Google AI UK и отчёт Generative AI в GA4](./google-ai-traffic-attribution.md) — проверка редиректов и отдельная сверка показов и кликов с Search Console.
- [Cloudflare GraphQL canonical names](./cloudflare-graphql-canonical-names.md) — миграция selection/filter/orderBy, warnings отдельно от данных и ошибок, regression fixtures для #226.
- [Cloudflare Precursor: outcome analytics](./cloudflare-precursor-outcome-analytics.md) — Passed, Failed, Bypassed и Suppressed, семидневное окно, request denominators и regression fixtures без автоматической настройки WAF.
- [Cloudflare SQL Analytics: account scoping](../../hosting/testing/cloudflare-sql-account-scoping.md) — account-path endpoints, effective account, CLI migration, zone ownership и разделение результатов токенов.
- [Cloudflare Observability permissions](../../hosting/testing/cloudflare-observability-permissions.md) — Read/Write, member-only Dashboards и границы zone-level токенов.
