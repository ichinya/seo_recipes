---
title: "Когда Vercel обходит кеш для бота"
description: "Проверяем afterCacheBypass для предварительно отрисованных страниц с неполным head."
category: Хостинг
tag: [Хостинг, Тестирование]
---

# Когда Vercel обходит кеш для бота

Боту, который читает только исходный HTML, нужны метаданные уже в первом ответе. Если они есть в кеше, повторный запуск функции может оказаться лишним.

Сверено 29.12.2026 по [анонсу Vercel](https://vercel.com/changelog/vercel-cdn-adds-cache-bypass-rules-for-frameworks) и [Build Output API](https://vercel.com/docs/build-output-api/configuration). Первый указанный фреймворк — Next.js. Минимальная версия Next.js по этим источникам не установлена. Проверьте lock и результат сборки своего адаптера. Автоматическую поддержку VuePress не предполагаем.

## Минимальный config.json

Сравните `.vercel/output/config.json` с `scripts/recipe-checks/vercel-cache.json`. Поле `x-has-head-metadata` выставляет приложение в сохраняемом ответе. Значение `0` обозначает неполный head. Клиент не может подменить это условие своим заголовком.

```json
{
  "version": 3,
  "afterCacheBypass": [
    {
      "name": "Only incomplete metadata",
      "hasAll": [
        {
          "type": "request.header",
          "key": "user-agent",
          "value": {
            "re": "FixtureBot"
          }
        },
        {
          "type": "cache.response.header",
          "key": "x-has-head-metadata",
          "value": {
            "eq": "0"
          }
        }
      ]
    }
  ]
}
```

| Страница | Кеш | Обычный UA | FixtureBot |
| --- | --- | --- | --- |
| Prerender | Холодный | Нет записи | Нет записи |
| Prerender | В кеше, head полный | Использовать | Использовать |
| Prerender | В кеше, метка 0 | Использовать | Обойти |
| Prerender | Нет метки | Нет совпадения | Нет совпадения |
| SSR или API | Любой | Вне сценария | Вне сценария |

30.12.2026 повторно сверил [описание afterCacheBypass](https://vercel.com/docs/build-output-api/configuration#aftercachebypass). При наличии свежей или устаревшей предварительно отрисованной страницы проверяется первое полностью совпавшее правило. Регистр имени заголовка не важен. В примере сопоставление значения также не зависит от регистра.

Из корня проекта запустите `python -B -m unittest discover -s scripts/recipe-checks -p test_network.py -k prerender -v`. Локальная модель перебирает 81 сочетание типа страницы, User-Agent, состояния кеша и метки. Получены четыре совпадения — по два написания FixtureBot для свежей и устаревшей записи с меткой 0. Одноимённый заголовок запроса не повлиял на выбор. Проверяются только условия `re` и `eq` из примера.

Для разрешённого preview повторите каждую пару на холодном и прогретом URL с одинаковым ключом кеша.

```sh
curl -sS --max-time 10 -D regular.headers -o regular.html https://preview.example.org/page
curl -sS --max-time 10 -A FixtureBot -D bot.headers -o bot.html https://preview.example.org/page
```

Сопоставьте ожидаемый `X-Vercel-Cache: BYPASS` с вызовами функции и журналом рендеринга. Сверьте статус, Location, title, robots, canonical, Open Graph, основной текст и структурированные данные. Подмена UA проверяет условие без подтверждения личности. Для оценки расходов сравните число запусков, длительность и объём передачи на одном трафике. Результат чужого сайта не задаёт процент экономии. Если меняется смысл или растут ошибки, верните предыдущий артефакт. Edge и счёт провайдера — NOTRUN.
