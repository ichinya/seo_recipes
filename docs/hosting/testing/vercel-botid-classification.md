---
description: Как связать решение Vercel BotID с категорией classificationCategory и журналом запроса, учитывая ограничения SDK и тарифа.
---

# Vercel BotID: classificationCategory и проверяемая диагностика

Проверено **22 декабря 2026 года**. [Анонс 21 декабря](https://vercel.com/changelog/botid-checks-now-include-reason-categories) добавляет reason categories в результат BotID: в SDK поле доступно начиная с `botid@1.5.17`, а выдача категорий относится к **Priority projects**. Возможность использовать BotID, тариф команды, Observability Plus и Priority конкретного проекта — разные условия.

Цель рецепта — сохранить объяснение проверки и связать его с наблюдаемыми запросами. Действующий access policy приложения остаётся отдельным решением. В статический VuePress-сайт SEO Recipes пакет BotID не устанавливается.

## Verdict и diagnostic category

`checkBotId()` возвращает `isBot` для выбора ветки обработки и `classificationCategory` для журналирования и расследования. В опубликованном [botid@1.5.17](https://registry.npmjs.org/botid/-/botid-1.5.17.tgz) проверены `dist/server/index.d.ts` и `dist/server/index.mjs`: категория имеет тип `string | undefined` и передаётся независимо от `isBot`. Она не является закрытым SDK enum.

Фрагмент обработчика своего приложения:

```ts
import { checkBotId } from 'botid/server';

const result = await checkBotId();
console.info('BotID diagnostic', {
  isBot: result.isBot,
  classificationCategory: result.classificationCategory,
});

if (result.isBot) {
  return Response.json({ error: 'Access denied' }, { status: 403 });
}
// Продолжить существующую авторизацию и обработку запроса.
```

Категория не заменяет boolean-проверку. Новый строковый код сохраняется без переименования в `Passed`, `Unclassified` или ошибку. Ошибка вызова SDK проходит существующий error handler; отсутствующая категория не превращает исключение или неизвестный verdict в разрешённый запрос. Пример журналирует только диагностические поля, без тела, cookies, Authorization и deprecated `classificationReason`.

На дату проверки [официальный список](https://vercel.com/docs/botid#reason-categories) содержит:

| Категория | Смысл для расследования |
| --- | --- |
| `Passed` | Проверка допускает обычного пользователя, разрешённого verified bot либо исключение |
| `ChallengeFailed` | Challenge не завершён |
| `AutomationDetected` | Обнаружены признаки автоматизации |
| `VerifiedBot` | Проверка классифицировала клиента как verified bot |
| `FirewallBypass` | Проверка пропущена по правилу bypass |
| `CheckUnavailable` | Проверку не удалось завершить |
| `Unclassified` | Результат вне остальных категорий |

Сохраните Priority setting именно нужного проекта и его применимость к исследуемому окну. В SDK проекта без Priority поле может быть `undefined`; после JSON serialization оно отсутствует. При неизвестной eligibility отсутствие поля остаётся UNKNOWN. Даже подтверждённая Priority eligibility не позволяет восстановить потерянное поле из ожидаемой категории. Документированный список может расширяться.

## Проверка настройки и границы идентичности

[Client/server setup](https://vercel.com/docs/botid/get-started) должен совпадать по route и HTTP method. Вызов `checkBotId()` для маршрута, отсутствующего в client `protect`, может давать bot verdict и реальным посетителям. Сначала сопоставьте этот контракт и check level, затем изучайте category. В local development SDK по умолчанию возвращает `isBot: false`; такой результат не квалифицирует production detection.

`classificationCategory: VerifiedBot` не сообщает имя конкретного crawler. Отдельно сохраняются SDK-поля `isVerifiedBot`, `verifiedBotName`, `verifiedBotCategory`, а также `bypassed`. Это заявление провайдера в результате серверной проверки. Локальный helper не выполняет независимую DNS/IP-проверку личности и не выводит Googlebot, назначение AI-запроса или факт обучения по одному коду категории. Непроверенный JSON клиента и User-Agent не получают статус серверного результата.

В отчёте `application_branch` — **локальный предикат по сохранённому `isBot`**, а не наблюдённый HTTP 403, WAF action или подтверждение выполнения handler. Фактический HTTP status и решение приложения исследуются по своим источникам. `NON_BOT_BRANCH` сохраняет остальные требования авторизации.

## SDK evidence и CDN observations

Анонс описывает reason categories в четырёх поверхностях: SDK, BotID details конкретного CDN request в Logs, Firewall dashboard и группировке/фильтрах Observability query builder. Их доступность и экспорт проверяются отдельно для своей команды. SDK field не следует автоматически считать полем любого CLI export.

Для корреляции используйте [существующий log-export контракт](./vercel-log-export-diagnostics.md): подтверждённые team/project/environment/deployment, одинаковое окно и записанную ассоциацию с provider request ID. Текущий parser CLI сохраняет request observations и не извлекает BotID categories. Категории поступают из отдельно зафиксированного server SDK result. В новом manifest `request_context` и `association_evidence` — локальные поля SEO Recipes, а не новые поля ответа `checkBotId()` или Vercel API.

Один request может сопровождаться несколькими проверками; повтор на границе CDN pages также остаётся отдельным наблюдением. Helper возвращает все совпавшие CDN observation references с отношением `SHARED_REQUEST_ID_ONLY`. Он не схлопывает проверки по requestId и не объявляет сумму двух источников числом уникальных HTTP-операций. Отсутствие совпадения означает UNCONFIRMED; неполный CDN export остаётся неполным.

Повторно прочитанный тот же локальный capture убирается только при совпадении всех фактов **и типов**. `true` и `1` различаются; конфликт одного capture ID отклоняется. Разные capture IDs сохраняются. Category counts считают сохранённые result observations, а не все CDN requests, людей или SEO-конверсии.

## Исполняемые fixtures и квалификация

```bash
python3 -B scripts/vercel-request-diagnostics/diagnose.py botid \
  scripts/vercel-request-diagnostics/fixtures/botid.json \
  --cdn-manifest scripts/vercel-request-diagnostics/fixtures/cdn-manifest.json
python3 -B -m unittest discover -s scripts/vercel-request-diagnostics -p 'test_botid.py' -v
```

**29 BotID tests** проверяют независимость verdict/category, unknown values, Priority и SDK version, отсутствующее/null/неверное поле, development, verified identity, чувствительные поля, повторные checks, type-sensitive capture identity и CDN scope/window. CLI действительно вызывает существующий локальный parser; аккаунт Vercel при этом не запрашивается. Поля `result_evidence`, `priority_evidence` и IDs в fixtures синтетические.

Для live-квалификации на собственном staging deployment сохраните version lock, client/server routes и методы, check levels, Priority setting и окно. Выполните ограниченный набор разрешённых сценариев через своё приложение; сопоставьте server result, фактическое решение handler и BotID details конкретного CDN request. Отдельно проверьте недоступную категорию, bypass и ошибку SDK. Проверьте форму доступного export до добавления новых полей в адаптер. При подготовке **SDK production checks, CDN UI/account export и изменения policy — NOT_RUN**.

Материал развивает evidence-часть [№226](https://github.com/ichinya/seo_recipes/issues/226). [№246](https://github.com/ichinya/seo_recipes/issues/246) относится к `afterCacheBypass` и Bot-Aware CDN Cache; наблюдение BotID category не доказывает применение этой cache-функции. Для измерения задержек в одинаковых cache-условиях есть [отдельный рецепт HTTP latency](./vercel-http-latency-diagnostics.md).
