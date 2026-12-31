---
title: "Когда Vercel обходит кеш для бота"
description: "Проверяем afterCacheBypass для предварительно отрисованных страниц с неполным head."
category: Хостинг
tag: [Хостинг, Тестирование]
---

# Когда Vercel обходит кеш для бота

Боту, который читает только исходный HTML, нужны метаданные уже в первом ответе. Если они есть в кеше, повторный запуск функции может оказаться лишним.

Сверено 29.12.2026 по [анонсу Vercel](https://vercel.com/changelog/vercel-cdn-adds-cache-bypass-rules-for-frameworks) и [Build Output API](https://vercel.com/docs/build-output-api/configuration). Первый указанный фреймворк — Next.js. Минимальная версия Next.js по этим источникам не установлена. Проверьте lock и результат сборки своего адаптера. Автоматическую поддержку VuePress не предполагаем.

## Какое правило собрал Next.js

30.12.2026 в Linux с Node.js 22.24.0 проверили Next.js 16.5.3, React и React DOM 19.2.3, [адаптер @vercel/next 43.0.2](https://www.npmjs.com/package/@vercel/next/v/43.0.2) и @vercel/build-utils 15.17.0. В сборке webpack с cacheComponents создано правило HTML Limited Bots. В коде этой версии адаптера оно включается при cacheComponents и размере регулярного выражения до 5120 байт UTF-8. Это один проверенный набор версий.

Для повторения возьмите пустой каталог вне VuePress. Сохраните путь к файлу vercel-cache.json из репозитория в переменной REFERENCE. Пример использует Linux и Bash, не создаёт деплой и не требует токена.

```sh
export REFERENCE=/absolute/path/to/seo_recipes/scripts/recipe-checks/vercel-cache.json
npm init -y
npm install --ignore-scripts --save-exact next@16.5.3 react@19.2.3 react-dom@19.2.3 @vercel/build-utils@15.17.0
tar -xf "$(npm pack --silent --ignore-scripts @vercel/next@43.0.2)" package/dist/adapter
mkdir app
echo 'module.exports = {cacheComponents:true,htmlLimitedBots:/FixtureBot/i}' > next.config.js
echo 'export default function Layout({children}) { return <html lang="en"><body>{children}</body></html> }' > app/layout.jsx
echo 'export const metadata={title:"Fixture"}; export default function Page(){return <main>Article</main>}' > app/page.jsx
NEXT_TELEMETRY_DISABLED=1 NEXT_ADAPTER_PATH="$PWD/package/dist/adapter/index.js" node node_modules/next/dist/bin/next build --webpack
node -e 'require("node:assert/strict").deepEqual(require("./.next/output/config.json").afterCacheBypass,require(process.env.REFERENCE).afterCacheBypass)'
```

В этой проверке REFERENCE должен быть экспортирован как абсолютный путь. В Windows нативная сборка остановилась в onBuildComplete при создании пути с повторным именем диска. В Linux массив правил из `.next/output/config.json` совпал с примером. Сборка предупредила о невыбранном partialPrefetching. Предупреждение и автоматическое создание правила сами по себе не подтверждают поведение CDN.

## Минимальный config.json

Сравните `.vercel/output/config.json` с `scripts/recipe-checks/vercel-cache.json`. Для этого адаптера признак неполного head — значение 0 у x-next-prelude-metadata в сохранённом ответе. Одноимённый заголовок запроса клиента не меняет этот признак.

```json
{
  "version": 3,
  "afterCacheBypass": [
    {
      "name": "HTML Limited Bots",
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
          "key": "x-next-prelude-metadata",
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

31.12.2026 `test_prerender_http` отправил шесть запросов к локальному HTTP-серверу. Для каждой страницы обычный клиент дважды запросил один URL, затем его открыл FixtureBot. У страницы с неполными метаданными получилась последовательность MISS → HIT → BYPASS, у полной — MISS → HIT → HIT. Заголовок с нулём в запросах не заменил метку сохранённого ответа. Счётчик модели зарегистрировал три вызова отрисовки. Заголовок `X-Fixture-Cache` принадлежит тесту. Данных о вызовах функций Vercel этот опыт не даёт.

Для разрешённого preview повторите каждую пару на холодном и прогретом URL с одинаковым ключом кеша.

```sh
curl -sS --max-time 10 -D regular.headers -o regular.html https://preview.example.org/page
curl -sS --max-time 10 -A FixtureBot -D bot.headers -o bot.html https://preview.example.org/page
```

Сопоставьте ожидаемый `X-Vercel-Cache: BYPASS` с вызовами функции и журналом рендеринга. Сверьте статус, Location, title, robots, canonical, Open Graph, основной текст и структурированные данные. Подмена UA проверяет условие без подтверждения личности. Для оценки расходов сравните число запусков, длительность и объём передачи на одном трафике. Результат чужого сайта не задаёт процент экономии. Если меняется смысл или растут ошибки, верните предыдущий артефакт. Edge и счёт провайдера — NOTRUN.
