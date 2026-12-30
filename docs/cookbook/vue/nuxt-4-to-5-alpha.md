---
title: Миграция Nuxt 4 → 5 alpha.1
description: Что проверить при пробном переходе с Nuxt 4 на 5.0.0-alpha.1. Изменения сервера, CSP, аналитика, Server Islands и условия отката.
category: Vue
tag: [Nuxt, SSR, CSP, Nitro, SEO]
---

# Nuxt 5 alpha.1 — пробная миграция с Nuxt 4

[5.0.0-alpha.1 от 23 декабря](https://github.com/nuxt/nuxt/releases/tag/v5.0.0-alpha.1) — второй тестовый выпуск. Снимите baseline Nuxt 4 на копии проекта. Сохраните версии Node, модулей, адаптера и lockfile. Для каждой страницы запишите HTTP-статус, Location, Cache-Control, CSP, исходный HTML, title, canonical, robots, H1, внутренние ссылки и DOM после hydration. Включите 200, редирект, 404, страницу с островом и маршрут с аналитикой.

## Сначала разделите изменения платформы и сервера

В двух чистых рабочих каталогах повторите переход по [руководству Nuxt](https://nuxt.com/docs/5.x/getting-started/upgrade). Варианты выбора [Nitro](https://github.com/nuxt/nuxt/releases/tag/v5.0.0-alpha.0) ниже устанавливаются по отдельности. Зафиксируйте фактические peer versions и lockfile каждого варианта, особенно при использовании изменяемого тега 5x.

```bash
# Вариант A — Nuxt 5 с Nitro 2
pnpm add -E nuxt@5.0.0-alpha.1 nitropack@2 @nuxt/nitropack-server@5x
# Вариант B — Nuxt 5 с Nitro 3 в другой копии
pnpm add -E nuxt@5.0.0-alpha.1 nitro@3.0.26122300
```

Для Nitro 3 (h3 v2, srvx) временно включите `nitroLegacy: true`, затем перенесите handlers на `nuxt/server` и повторите тест без слоя совместимости. Проверьте импорты h3, event.node, runtime config, hooks, Set-Cookie, SSR streaming, обработку исключений и preset целевой платформы. Для каждого варианта выполните `pnpm exec nuxt build`, запустите production output и сравните с baseline при одинаковом контенте. На Nitro 2 при NUXT_B1040 проверьте перечисленные модули.

## CSP и аналитика

Встроенная политика по умолчанию выключена. Начните со сбора отчётов в тестовой среде.

```ts
export default defineNuxtConfig({
  csp: { reportOnly: true },
})
```

1. Получите два независимых SSR-ответа, включая streaming. Сопоставьте nonce заголовка со script и style в HTML, убедитесь в смене nonce. Для стороннего кода, создающего тег на клиенте, проверьте применение useCspNonce(). Для prerender и кешированных страниц проверьте хеш точных байтов inline-кода после CDN и минификации.
2. Для [Метрики](./nuxt-content-metrika.md) используйте тестовый счётчик или локальный перехват. До согласия и после отзыва в этом сценарии обращений нет. После согласия ожидается один просмотр на начальный URL и один на завершённый переход. Исключите повтор при hydration, редиректе и загрузке острова. Сверьте сетевые запросы с журналом CSP. Для нужных адресов ограниченно настройте script-src, connect-src и img-src. Не посылайте параметры с персональными данными.
3. Проверьте сериализацию согласия. useCookie теперь возвращает строки, для объектов нужен serializer со значением json. Проверьте старые строки с кавычками, отсутствующее значение и строку false. Разрешайте отправку только при явном согласии.
4. Перейдите к enforcing CSP на стенде. Убедитесь, что разрешённый запрос прошёл, а безвредный контрольный inline-скрипт без разрешения заблокирован. Отсутствие отчётов в режиме report-only недостаточно.

## Server Islands

В v2 границы отмечены HTML-комментариями. Проверьте их сохранность после оптимизации CDN, исходный текст острова до JS, вложенные слоты, переходы и scoped CSS. Замените nuxt-client на v-load-client, для изначально скрытого слота используйте v-load-client.slots. В defineProps объявите все входы, включая нужные class/style. Подключайте серверные компоненты по имени. Импорт из клиентского кода проверяйте отдельной отрицательной сборкой. Для известного URL /__nuxt_island/ из локального стенда проверьте GET и отказ 405 для POST. Исключите попадание персонального HTML в общий кеш.

## Приёмка и откат

Прогон `node --test scripts/vue-hydration-regression/nuxt5.test.mjs` проверяет синтетические наблюдения. При потере SEO-полей, ошибках CSP, дублировании просмотров или изменении маршрутизации остановите rollout. Верните предыдущие артефакт, настройки CDN и lockfile, повторите контрольные URL. Миграция целевого приложения, совместимость модулей, CSP в целевом браузере и доставка аналитики — NOTRUN.

### Воспроизводимый smoke test Nitro 3

В пустом временном каталоге, отдельно от сайта, создайте минимальное приложение. Для этого примера используйте Node.js 24.15.0 или новее в ветке 24.x и npm. Минимальную версию задаёт поле `engines.node` пакета `nuxt@5.0.0-alpha.1`.

```bash
npm install --ignore-scripts --save-exact nuxt@5.0.0-alpha.1 nitro@3.0.26122300
mkdir -p app/components
echo 'export default defineNuxtConfig({csp:true,experimental:{componentIslands:true}})' > nuxt.config.ts
echo '<template><main><h1>Local test</h1><Sample /></main></template>' > app/app.vue
echo '<template><p>Island preview</p></template>' > app/components/Sample.server.vue
NUXT_TELEMETRY_DISABLED=1 ./node_modules/.bin/nuxt build
HOST=127.0.0.1 PORT=39761 node .output/server/index.mjs
```

Из корня репозитория в другом терминале запустите `node --test scripts/vue-hydration-regression/nuxt5.smoke.mjs`, затем остановите сервер. 26 декабря проверена сборка node-server с Vue 3.5.48 и Vite 8.4.6. npm предупредил о peer dependency @nuxt/telemetry и @nuxt/kit. Два SSR-запроса получили разные nonce, совпадающие с исполняемыми тегами и importmap. Блок данных application/json не исполняется и исключён из этой проверки. По ключу из SSR проверены GET 200 с HTML и POST 405. Прогон Nitro 2, streaming и реальный счётчик остаются отдельными этапами.
