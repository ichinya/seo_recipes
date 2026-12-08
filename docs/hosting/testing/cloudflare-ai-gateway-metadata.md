---
title: Cloudflare AI Gateway — метаданные, бюджеты и маршрутизация
description: Десять полей, UTF-8 лимит 12288 байт и проверка потери метаданных
icon: fa-solid fa-chart-line
category: Хостинг
tag: [Cloudflare, AI Gateway, Аналитика, Тестирование]
---

# Cloudflare AI Gateway — метаданные, бюджеты и маршрутизация

Проверено по документации 1 декабря 2026 года. Релиз 30 ноября увеличил лимит пользовательских метаданных с 5 до 10 записей. Они применяются к фильтрам логов, spend limits и условиям Dynamic Routing. Лимит сохранённых пользовательских записей — 12 288 байт UTF-8 JSON. При превышении числа полей остаются первые десять, затем при превышении размера убираются записи с конца. Системные поля не входят в оба лимита. Метаданные не являются самостоятельным механизмом авторизации.

## Схема

Передавать заголовок cf-aig-metadata из доверенного backend, а не напрямую из пользовательского запроса. Сначала критичные для бюджета/маршрутизации ключи.

```json
{
  "project": "seo-recipes",
  "cost_center": "content",
  "environment": "staging",
  "tenant": "site-01",
  "workflow": "article-generation",
  "stage": "fact-check",
  "agent": "editor",
  "region": "eu",
  "test": true,
  "run_id": "run-123"
}
```

Допустимы строки, числа и boolean. Не отправлять объекты, массивы, null, секреты, email, промпты и произвольные клиентские идентификаторы. Ключи cf.* зарезервированы и удаляются при сохранении пользовательских метаданных. cf.user_id может добавляться при прохождении через custom domain с Cloudflare Access и валидным пользовательским JWT sub; service token не гарантирует наличие этого поля.

## Локальный fail-closed контроль

Не рассчитывать на обрезку Gateway: потеря поля может изменить учёт расходов или маршрутизацию. Пример Python 3 для backend, который уже аутентифицировал клиента и определил tenant/project по серверной конфигурации:

```python
import json
import math

ALLOWED = ("project", "cost_center", "environment", "tenant", "workflow",
           "stage", "agent", "region", "test", "run_id")
REQUIRED = ALLOWED[:4]

def metadata_header(data):
    if type(data) is not dict:
        raise ValueError("metadata must be a dict")
    if len(data) > 10 or any(k not in ALLOWED for k in data):
        raise ValueError("unsupported metadata keys")
    if any(type(data.get(k)) is not str or not data[k].strip()
           for k in REQUIRED):
        raise ValueError("missing trusted budget dimensions")
    for value in data.values():
        if type(value) not in (str, int, float, bool):
            raise ValueError("unsupported metadata value")
        if type(value) is float and not math.isfinite(value):
            raise ValueError("non-finite number")
    ordered = {k: data[k] for k in ALLOWED if k in data}
    # ASCII-safe HTTP header; conservative limit includes JSON escaping.
    header = json.dumps(ordered, ensure_ascii=True, separators=(",", ":"),
                        allow_nan=False)
    if len(header.encode("utf-8")) > 12288:
        raise ValueError("metadata exceeds byte budget")
    return header
```

Это сознательно более строгая клиентская политика, не точный эмулятор Gateway. Unicode может занимать больше места после ASCII escaping. HTTP proxy/CDN/SDK могут ограничивать заголовки раньше Gateway; проверить полный путь и держать production metadata компактными. При ошибке валидации не отправлять запрос без критичных ключей.

Пример отправки через OpenAI-compatible Cloudflare endpoint по официальной документации. Использовать отдельный тестовый аккаунт/проект, разрешённую модель и минимальный лимит ответа. Не запускать в цикле без согласованного бюджета.

```bash
curl --fail-with-body --silent --show-error --max-time 30 \
  "https://api.cloudflare.com/client/v4/accounts/$CLOUDFLARE_ACCOUNT_ID/ai/v1/chat/completions" \
  -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
  -H 'Content-Type: application/json' \
  -H 'cf-aig-metadata: {"project":"seo-recipes","cost_center":"content","environment":"staging","tenant":"site-01","test":true}' \
  --data '{"model":"openai/gpt-4.1","messages":[{"role":"user","content":"Reply OK"}],"max_tokens":8}'
```

Убедиться, что используется нужная конфигурация Gateway, а не другой endpoint. Проверить фактический доступ модели, правила аутентификации и стоимость перед отправкой.

## Бюджеты, логирование и маршрутизация

1. В изолированном Gateway настроить фильтры project/tenant/cost_center и минимальный согласованный spend limit. Проверить обычный запрос и контролируемое превышение лимита без производственного трафика. Отдельно учесть provider-side лимит и резерв на конкурентные запросы; метаданные не гарантируют атомарный hard cap.
2. Настроить явное условие маршрута для environment/tenant и безопасное поведение при отсутствующем или неизвестном поле. Доверенные правила должны задаваться сервером; нельзя принимать tenant, модель или cost_center как авторизацию от клиента.
3. Сравнить фактически выбранного провайдера/модель, итоговый статус, usage, стоимость и сохранённые поля с ожидаемыми. Сопоставить по run_id и доступному request ID, исключить повторный учёт retry и сверить с биллингом провайдера. Ограничить срок хранения и доступ к логам.
4. При расхождениях отключить пилотный маршрут или остановить отправку, вернуть предыдущую конфигурацию и сверить незавершённые запросы. Не повторять автоматически запросы с неизвестным финансовым результатом.

См. также [контроль финансовых действий](./cloudflare-agent-billing-controls.md).

## Матрица граничных тестов

| Вход | Ожидаемая локальная политика | Проверка Gateway в изолированном стенде |
| --- | --- | --- |
| 5, 6, 10 допустимых полей | PASS при наличии обязательных | Все сохраняются |
| 11 полей | Reject | Первые 10, остальные не сохранены |
| JSON 12287 / 12288 байт | PASS при прочих условиях | Все поля сохраняются, если запрос дошёл |
| JSON 12289 байт | Reject | Удаление последних полей до лимита |
| Unicode и escaping | Считать сериализованные байты | Сверить фактически сохранённые записи |
| Объект, массив, null, NaN | Reject | Не полагаться на недокументированное поведение |
| cf.user_id от клиента | Reject | Зарезервированный ключ удаляется |
| Access JWT с user subject | Не подставлять вручную | Системное поле сверх 10 пользовательских |
| Service token без user subject | Не требовать cf.user_id | Отсутствие поля допустимо |
| Нет tenant / cost_center | Reject до сети | Проверить безопасный default route без расходов |
| Низкий spend limit | Не обходить повторной отправкой | Проверить фактическое ограничение и учёт |
| Ошибка upstream или timeout | Сверка перед retry | Проверить usage и биллинг, не только HTTP |

Для boundary fixtures использовать компактный JSON с ASCII padding в последнем поле, чтобы длина была однозначна; измерять именно UTF-8 сериализацию. Для проверки обрезки нужен отдельный тестовый клиент без production fail-closed фильтра. Если инфраструктура отвергла слишком длинный заголовок до Gateway, результат UNKNOWN для поведения Gateway, а не подтверждение обрезки.

Фиксировать версии клиента, конфигурацию тестового Gateway, время UTC, количество/размер входных и сохранённых полей, ожидаемый и фактический результат; не сохранять credentials и полный чувствительный payload. Указанные сценарии не выполнялись на живом Gateway.

## Источники

- [Changelog 30.11.2026](https://developers.cloudflare.com/changelog/post/2026-11-30-custom-metadata-limit/)
- [Custom metadata](https://developers.cloudflare.com/ai-gateway/observability/custom-metadata/)
- [AI Gateway documentation](https://developers.cloudflare.com/ai-gateway/)

## Уточнение 5 декабря — Policies

Новые [AI Gateway Policies](./cloudflare-ai-gateway-policies.md) заменяют Spend Limits для новых правил; существующие продолжают работать. Проверить миграцию и доверенную identity, не считать metadata самостоятельной авторизацией.
