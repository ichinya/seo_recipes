---
title: Vue 3.5.48 и 3.6 RC17–RC21 — регрессионная проверка SSR и hydration
description: Сравнение SSR HTML, DOM после hydration, SEO-метаданных и интерактивности через Playwright
icon: fa-brands fa-vuejs
category: Vue
tag: [Vue, SSR, Hydration, Vapor, Playwright, SEO]
---

# Vue 3.5.48 и 3.6 RC17–RC21: тестирование SSR и hydration

## Контрольный прогон 29 декабря — ввод до гидратации

Для [RC19](https://github.com/vuejs/core/releases/tag/v3.6.0-rc.19) перепроверил поведение на одном серверном HTML. До гидратации в поле внесено `typed`. После неё сравниваются значение DOM, вывод связанной модели, фокус и ссылка на исходный узел `b` внутри `v-html`. В каждом профиле версии vue, compiler-sfc и server-renderer совпадают. Запускался `scripts/vue-hydration-regression/rc19.browser.mjs` в отдельных проектах с npm lockfile, Node 24.13.0 и Chromium 161.0.8219.4. Результаты dev и production совпали.

| Профиль | Поле / модель | Фокус | Сохранился исходный b | KeepAlive и снятие Suspense |
| --- | --- | --- | --- | --- |
| 3.5.48, VDOM | typed / typed | да | да | да |
| 3.6.0-rc.18, Vapor | initial / initial | да | нет | да |
| 3.6.0-rc.19, Vapor | typed / typed | да | нет | да |

Для этой разметки RC19 сохранил ввод, но заменил вложенный элемент. Отсутствие сообщений консоли не выявило замену. В контроле без JavaScript текст виден. Canonical и уникальность ID после гидратации сохранились. Кеширование и асинхронную ветку проверяли в отдельном VDOM-корне. Проверены возврат к A после B, вытеснение при max=2, порядок монтирований A–B–C–B–A, вызовы ref и очистка отложенной ветки. Порядок событий записан в JSON. Вкладка без JS, профиль stable и режим Vapor не взаимозаменяемы.

Решение — отложить переход по результатам одного RC. Для остальных браузеров и вариантов interop нужны отдельные прогоны. Указанные ниже прежние статусы NOTRUN относятся к соответствующим старым матрицам.

Предыдущая дельта проверена 19 декабря 2026 года: [stable 3.5.48](https://github.com/vuejs/core/releases/tag/v3.5.48) и [3.6.0-rc.20](https://github.com/vuejs/core/releases/tag/v3.6.0-rc.20) выпущены 18 декабря. Ниже сохранена история RC17/RC18; раздел «18 декабря» добавляет отсутствующую RC19-матрицу из [задачи №266](https://github.com/ichinya/seo_recipes/issues/266) и новые RC20/stable проверки. Зависимости самого SEO Recipes не обновляются.

[Vue 3.6.0-rc.17](https://github.com/vuejs/core/releases/tag/v3.6.0-rc.17) опубликован 27 ноября 2026, проверено 29 ноября. Это предварительный релиз, не рекомендация обновлять production. Детальный changelog тега при повторной проверке не загрузился; точные исправления RC17 не переаттестованы. Матрица ниже предназначена для проверки SSR, межрежимных slots, useId и отложенной гидратации независимо от конкретного fix. См. [Vue SSR](https://vuejs.org/guide/scaling-up/ssr.html).

## Стенд и матрица версий

Два изолированных checkout одного тестового приложения: текущая стабильная версия проекта и 3.6.0-rc.17. Дополнительно RC16 для локализации регрессии. Зафиксировать Node, package manager, lockfile, браузер, сборщик, SSR adapter и все версии Vue compiler/runtime/server-renderer; не смешивать версии Vue. В каждом checkout выполнить штатную production build и запуск на localhost; повторить в dev для диагностических предупреждений. Не обновлять зависимости самого SEO Recipes.

Для RC в отдельном проекте с npm: npm install --save-exact vue@3.6.0-rc.17 @vue/compiler-sfc@3.6.0-rc.17 @vue/server-renderer@3.6.0-rc.17. Проверить npm ls vue @vue/compiler-sfc @vue/server-renderer, совместимость плагина сборщика и сохранить lockfile. Для стабильной ветки сохранить исходные версии. Vapor проверять только там, где версия и сборщик поддерживают этот режим; стабильный Vue 3.5 не обязан поддерживать Vapor.

| Фикстура | Проверка |
| --- | --- |
| VDOM SSR | Основной текст, ссылки, заголовки |
| Vapor SSR | Те же пользовательские результаты |
| Vapor → VDOM и VDOM → Vapor | Slots, fallback, атрибуты, вложенность |
| useId | Стабильные ID до/после, уникальность, связь label/input |
| Lazy hydration | Контент присутствует до активации; интерактивность после выбранного триггера |
| Async/Suspense | Детерминированный fixture и явный сигнал готовности |
| Два независимых SSR-запроса | Нет утечки состояния между запросами |
| Несуществующий маршрут | Реальный HTTP 404, не пустая страница 200 |

Для каждого режима создайте маршрут /fixtures/vdom, /fixtures/vapor, /fixtures/mixed, /fixtures/lazy с одинаковым публичным содержимым: title SSR fixture, description Fixture description, canonical на собственный маршрут, robots index,follow, один h1 Fixture heading, main с текстом Searchable fixture, ссылка /about, label for с input id из useId, кнопка с data-testid=counter и начальным текстом 0. Сигнал data-testid=hydrated со значением yes установите при завершении гидратации именно проверяемого компонента (не только root mounted). Для lazy предусмотрите кнопку activate, которая запускает выбранную стратегию, и тот же сигнал. Используйте локальные детерминированные данные; не маскируйте mismatch через data-allow-mismatch.

## Playwright: сравнение до и после JS

В отдельном тестовом проекте установите @playwright/test, зафиксируйте его точную версию и lockfile, выполните npx playwright install chromium. Сохраните пример как tests/ssr.spec.mjs. BASE_URL указывает на запущенный локальный стенд; FIXTURES задаёт реализованные маршруты. Не запускайте против чужих сайтов.

```javascript
import { test, expect } from '@playwright/test';

const base = process.env.BASE_URL || 'http://localhost:3000';
const fixtures = (process.env.FIXTURES || 'vdom').split(',');

async function snapshot(page) {
  return page.evaluate(() => {
    const attr = (selector, key) =>
      document.querySelector(selector)?.getAttribute(key) ?? null;
    const input = document.querySelector('main input');
    const label = document.querySelector('main label');
    return {
      title: document.title,
      description: attr('meta[name="description"]', 'content'),
      canonical: attr('link[rel="canonical"]', 'href'),
      canonicalCount: document.querySelectorAll('link[rel="canonical"]').length,
      robots: attr('meta[name="robots"]', 'content'),
      h1: [...document.querySelectorAll('main h1')].map(x => x.textContent.trim()),
      text: document.querySelector('main')?.textContent.replace(/\s+/g, ' ').trim(),
      links: [...document.querySelectorAll('main a[href]')].map(x =>
        [x.getAttribute('href'), x.textContent.trim()]),
      id: input?.id ?? null,
      labelFor: label?.htmlFor ?? null,
      duplicateIds: [...document.querySelectorAll('[id]')].map(x => x.id)
        .filter((x, i, all) => all.indexOf(x) !== i),
    };
  });
}

for (const name of fixtures) {
  test(name + ': SSR/hydration', async ({ browser }, testInfo) => {
    const url = new URL('/fixtures/' + name, base).href;
    const ssr = await browser.newContext({ javaScriptEnabled: false });
    const js = await browser.newContext();
    try {
      const before = await ssr.newPage();
      const response = await before.goto(url);
      expect(response?.status()).toBe(200);
      await testInfo.attach('server.html', {
        body: await response.body(), contentType: 'text/html'
      });
      const a = await snapshot(before);
      expect(a.title).toBe('SSR fixture');
      expect(a.description).toBe('Fixture description');
      expect(new URL(a.canonical, url).href).toBe(url);
      expect(a.canonicalCount).toBe(1);
      expect(a.robots).toBe('index,follow');
      expect(a.h1).toEqual(['Fixture heading']);
      expect(a.text).toContain('Searchable fixture');
      expect(a.links.some(([href]) => href === '/about')).toBe(true);
      expect(a.id).toBeTruthy();
      expect(a.labelFor).toBe(a.id);
      expect(a.duplicateIds).toEqual([]);

      const after = await js.newPage();
      const errors = [];
      after.on('pageerror', e => errors.push(e.message));
      after.on('console', m => {
        if (m.type() === 'error' ||
            (m.type() === 'warning' && /hydrat|mismatch/i.test(m.text())))
          errors.push(m.text());
      });
      expect((await after.goto(url))?.status()).toBe(200);
      if (name === 'lazy') await after.getByTestId('activate').click();
      await expect(after.getByTestId('hydrated')).toHaveText('yes');
      const b = await snapshot(after);
      await testInfo.attach('comparison.json', {
        body: JSON.stringify({ before: a, after: b, errors }, null, 2),
        contentType: 'application/json'
      });
      // Fixture readiness markers must be outside main; counter not clicked yet.
      expect(b).toEqual(a);
      await expect(after.getByTestId('counter')).toHaveText('0');
      await after.getByTestId('counter').click();
      await expect(after.getByTestId('counter')).toHaveText('1');
      expect(errors).toEqual([]);
    } finally {
      await Promise.all([ssr.close(), js.close()]);
    }
  });
}

test('missing route returns 404', async ({ request }) => {
  const response = await request.get(new URL('/missing-fixture', base).href);
  expect(response.status()).toBe(404);
});
```

Запуск на двух сборках:

```bash
BASE_URL=http://localhost:3000 FIXTURES=vdom npx playwright test
BASE_URL=http://localhost:3001 FIXTURES=vdom,vapor,mixed,lazy npx playwright test
```

В стабильной версии прогоняйте также совместимые lazy/async fixtures; сравнение Vapor со стабильной VDOM — сравнение функционального контракта, а не побайтового HTML. Для смешанных slots добавьте оба направления как отдельные маршруты. Сигнал ready и activate расположите вне main, чтобы диагностические элементы не изменяли сравниваемый текст. Для async и межзапросного состояния добавьте отдельные тесты: два запроса с различными синтетическими ID, ни один ответ не содержит чужого ID.

## Интерпретация

Сравниваются семантические поля, а не точный HTML: технические SSR anchors, пробелы и атрибуты могут различаться. DOM с отключённым JS уже обработан HTML parser; сырой response сохранён отдельно для диагностики. Для динамических метаданных сравнивайте ожидаемые значения по маршруту и отдельно после клиентской навигации. Отсутствие предупреждений не доказывает отсутствие регрессии; production может их подавлять. Ошибки и несовпадения проверяйте в dev и production.

Приёмка: статус и SEO-контракт совпадают, нет потери текста или ссылок, ID уникальны, интерактивность работает, нет необъяснённых ошибок. Сохраняйте версии, отчёт и trace приватно. Успех тестов не гарантирует индексацию Google. При регрессии оставьте стабильную сборку, подготовьте минимальную репродукцию и повторите после исправления.

Связанные материалы: [Nuxt migration](./nuxt-3-to-4.md), [Browser Run SEO Audit](../../hosting/testing/cloudflare-browser-run-seo-audit.md). Новый краулер не создаётся. Источник по тестам: [Playwright assertions](https://playwright.dev/docs/test-assertions). Живой стенд и браузерные тесты при подготовке не запускались.

## Дополнение 7 декабря — RC18

[Релиз 3.6.0-rc.18](https://github.com/vuejs/core/releases/tag/v3.6.0-rc.18), 04.12.2026; [changelog тега](https://github.com/vuejs/core/blob/v3.6.0-rc.18/CHANGELOG.md) проверен 07.12. Сохранить RC17 как baseline, RC18 как candidate и стабильную версию проекта как контроль. Все compiler/runtime/server-renderer должны совпадать по версии в каждом отдельном lockfile. Не менять зависимости SEO Recipes.

| Fixture | Ожидаемый контракт |
| --- | --- |
| v-show (VDOM, Vapor и смешанный root) | Скрытый элемент после hydration остаётся скрытым, при переключении восстанавливается исходный display |
| Vapor v-model | Начальное значение доступно в mounted hook |
| useId в async и slot | Уникальность, стабильность ID и связей label/input; не сравнивать абсолютные ID между версиями |
| Teleport | Корректная цель, содержимое и обработчики после hydration |
| TransitionGroup | Сохранение идентичности keyed rows при перестановке, отдельно ShadowRoot |
| Dynamic events in v-for | Нажатие строки вызывает обработчик именно её ID |
| Vapor script setup без template | Компиляция пустого блока, без ложного содержимого |

Источники конкретных исправлений: [v-show](https://github.com/vuejs/core/issues/16548), [v-model](https://github.com/vuejs/core/issues/16545), [useId](https://github.com/vuejs/core/issues/16541), [Teleport](https://github.com/vuejs/core/issues/16556), [TransitionGroup](https://github.com/vuejs/core/issues/16531), [events](https://github.com/vuejs/core/issues/16559), [SFC](https://github.com/vuejs/core/issues/16535).

### Дополнительный браузерный контракт

На локальном стенде создать маршруты /fixtures/show, /fixtures/model, /fixtures/events. На каждом сигнал hydrated=yes вне проверяемого компонента; show содержит panel с исходным display:inline-flex и кнопку toggle, model содержит input и mounted-value, events содержит row-a, row-b и selected. Начальные значения model — initial, selected — none. Дополнительный файл тестов:

```javascript
import { test, expect } from '@playwright/test';
const base = process.env.BASE_URL || 'http://localhost:3000';
async function open(page, name) {
  expect((await page.goto(new URL('/fixtures/' + name, base).href))?.status()).toBe(200);
  await expect(page.getByTestId('hydrated')).toHaveText('yes');
}
test('RC18 v-show restores display', async ({ page }) => {
  await open(page, 'show');
  const panel = page.getByTestId('panel');
  await expect(panel).toBeHidden();
  await page.getByTestId('toggle').click();
  await expect(panel).toBeVisible();
  await expect(panel).toHaveCSS('display', 'inline-flex');
  await page.getByTestId('toggle').click();
  await expect(panel).toBeHidden();
});
test('RC18 model initialized before mounted', async ({ page }) => {
  await open(page, 'model');
  await expect(page.getByTestId('input')).toHaveValue('initial');
  await expect(page.getByTestId('mounted-value')).toHaveText('initial');
});
test('RC18 dynamic event per row', async ({ page }) => {
  await open(page, 'events');
  await expect(page.getByTestId('selected')).toHaveText('none');
  await page.getByTestId('row-b').click();
  await expect(page.getByTestId('selected')).toHaveText('b');
  await page.getByTestId('row-a').click();
  await expect(page.getByTestId('selected')).toHaveText('a');
});
```

Повторить на RC17/RC18 в dev и production с прежним SEO-аудитором; неподдерживаемый Vapor в stable отмечать N/A, отсутствующий маршрут — NOTRUN, не PASS. Для оставшихся строк матрицы нужны отдельные компоненты и assertions; код стенда не входит в этот рецепт. Browser/runtime тесты NOTRUN.

## Дополнение 18 декабря — stable 3.5.48, RC19 и RC20

[Changelog stable 3.5.48](https://github.com/vuejs/core/blob/v3.5.48/CHANGELOG.md) подтверждает исправления scheduler при hydration, повторной записи неизменённого HTML, v-show, перемещения static content с keyed fragment и очистки async Suspense. Отдельно исправлен обход ошибки Safari JIT; успешный Chromium-прогон не квалифицирует Safari. Не используйте `data-allow-mismatch` для сокрытия дефекта в контрольной фикстуре.

[RC19 от 11 декабря](https://github.com/vuejs/core/blob/v3.6.0-rc.19/CHANGELOG.md) добавил важные для Vapor исправления ввода до hydration, DOM identity при v-html, KeepAlive/cache pruning и момента вызова function refs. [RC20 от 18 декабря](https://github.com/vuejs/core/blob/v3.6.0-rc.20/CHANGELOG.md) продолжает работу с Teleport hydration cursor, native slot/fallback в SSR custom elements, ожиданием async loaders в Suspense и rollback значения select. Это подтверждённые release-note изменения; отсутствие регрессии в конкретном приложении проверяется стендом.

### Сопоставимые профили

| Профиль | Версии vue / compiler-sfc / server-renderer | Назначение |
| --- | --- | --- |
| stable-control | 3.5.47 / 3.5.47 / 3.5.47 | Контроль перед stable patch |
| stable-candidate | 3.5.48 / 3.5.48 / 3.5.48 | Кандидат в стабильной ветке |
| rc18 | 3.6.0-rc.18 / 3.6.0-rc.18 / 3.6.0-rc.18 | Предыдущий RC baseline |
| rc19 | 3.6.0-rc.19 / 3.6.0-rc.19 / 3.6.0-rc.19 | Промежуточная локализация |
| rc20 | 3.6.0-rc.20 / 3.6.0-rc.20 / 3.6.0-rc.20 | Новый prerelease candidate |

Каждый профиль получает собственный lockfile и идентичные fixture inputs. Запишите Node, compiler options, Vue plugin/SSR adapter, браузер и build mode. Root lockfile этого репозитория не подходит как доказательство запуска перечисленных профилей. Vapor в stable — N/A; отсутствие Vapor adapter в RC — NOTRUN. VDOM, Vapor и оба направления interop не объединяйте в один результат.

### Наблюдаемые регрессии

| Fixture ID | Действия | Условие приёмки |
| --- | --- | --- |
| `input-before-hydration` | Задержать hydration именно input-компонента, ввести `typed-before`, затем активировать | Совпадают DOM value и bound model, фокус остаётся в input |
| `unchanged-html` | Сохранить ссылку на DOM child до hydration, наблюдать subtree через MutationObserver | Тот же child, нет повторной замены совпадающего HTML |
| `keepalive` | Ввести локальное состояние, переключить A→B→A, сменить key и выполнить pruning | Возврат сохраняет identity/state; удалённая запись размонтирована; function ref вызывается после вставки один раз на активацию |
| `teleport` | Hydrate с внешней target и перейти в соседнюю ветку | В target ровно один узел, обработчик срабатывает один раз; родитель hydration не потерян |
| `suspense` | Управляемый async loader; отдельный запуск с timeout/unmount до resolve | Ожидание заканчивается, mount не дублируется, pending dependency очищена |
| `v-show` | Исходно скрытый `display:inline-flex`, toggle туда и обратно | Исходный display восстановлен, финальное скрытие работает |
| `select-rollback` | Изменить select, отклонить изменение моделью | DOM selected value и модель возвращены к прежнему значению |
| `custom-element-slot` | SSR custom element с переданным native slot и отдельный с fallback | Оба варианта содержат ожидаемый текст без лишних узлов |
| `keyed-fragment` | Переставить keyed rows со static descendants | Меняется порядок, сохраняется identity строк и static descendants |

Основной SSR-контракт из начала статьи сохраняется для каждого маршрута: код ответа, indexable text, title/description/canonical, robots, ссылки, уникальные ID, отсутствие утечки между запросами. Для проверки v-html используйте только фиксированную строку собственного fixture; sanitization пользовательского HTML — отдельная задача.

### Файлы regression набора

В `scripts/vue-hydration-regression/` добавлены:

- `fixtures.json` — шесть точных профилей, девять сценариев и synthetic observations;
- `contracts.mjs` и `contracts.test.mjs` — исполняемый офлайн-контракт для SEO и частичной/противоречивой evidence;
- `components/DeferredInput.vue` и `components/ContentIdentity.vue` — исходные компоненты для isolated SSR fixture app;
- `browser.spec.mjs` — Playwright assertions для pre-hydration input и HTML identity;
- `README.md` — контракт host adapter и последовательность квалификации.

```bash
node --test scripts/vue-hydration-regression/contracts.test.mjs
```

Компоненты подключаются к отдельному SSR-приложению на `/fixtures/input-before-hydration` и `/fixtures/unchanged-html`. Adapter обязан выдать SSR HTML до hydration и выполнить hydration только после `window.startFixtureHydration()`; тест проверяет этот барьер. Нельзя имитировать задержку одним `setTimeout` и считать гарантированным ввод до hydration. Для Vapor используется квалифицированный compiler adapter соответствующего RC; эти VDOM SFC сами по себе не доказывают запуск Vapor.

Сначала собрать все профили без изменения сайта, затем выполнить dev/production в Chromium и Firefox, WebKit и отдельный Safari для Safari JIT. Добавить оставшиеся маршруты матрицы на том же adapter; JSON-контракты уже фиксируют необходимые observations. Отдельно снять network/console, raw SSR HTML, DOM snapshots и версии с digest lockfile. После дефекта сохранять минимальный case и профиль, не переносить результат между браузерами.

Офлайн-тесты проходят на synthetic data и проверяют оценку evidence, а не исправления Vue. Сборка isolated SSR app, установка новых версий Vue и browser matrix при подготовке **NOTRUN**. Решение adopt/defer принимается после этих прогонов; ни RC20, ни PASS контракта не меняет stable policy проекта.

## 26 декабря — Vue 3.6.0-rc.21

[Релиз 25 декабря](https://github.com/vuejs/core/releases/tag/v3.6.0-rc.21) и [changelog тега](https://github.com/vuejs/core/blob/v3.6.0-rc.21/CHANGELOG.md). Сохраняйте RC20 как контроль и используйте совпадающие версии runtime, compiler и server-renderer. Для изолированного прогона см. раздел RC21 в `scripts/vue-hydration-regression/README.md`.

В Chromium проверены две пары development/production. HTML получен через renderToString из VDOM, клиентский SFC собран в Vapor. У select с объектным v-bind после hydration выбрана вторая опция без замены узла. После изменения порядка keyed v-for и активной строки совпали порядок текста, class, data-key и ссылка на прежний элемент. В тесте ошибки и предупреждения браузера останавливают прогон.

До перехода приложения отдельно повторите сценарии на реальной разметке. Проверьте select через унаследованные attrs, ранний ввод, повторный вход в KeepAlive во время leave, первый onActivated в production и уход slot-root с fallback. Сверьте title, canonical, robots, ссылки и видимый текст исходного HTML с DOM после навигации. Полная матрица приложения и сравнение всех RC в браузере остаются NOTRUN. При расхождении верните согласованный комплект пакетов и lockfile.
