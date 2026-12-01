---
title: Cloudflare BYOIP — собственный ASN и проверка маршрутов
description: Проверка IRR, RPKI, ASPA, BGP и доступности перед переключением BYOIP
icon: fa-solid fa-network-wired
category: Хостинг
tag: [Cloudflare, BYOIP, BGP, RPKI, Тестирование]
---

# Cloudflare BYOIP — собственный ASN и проверка маршрутов

Проверено по документации 1 декабря 2026 года. 30 ноября Cloudflare объявила самостоятельное подключение BYOIP с клиентским origin ASN вместо AS13335. Поддерживаются ASN в RIPE, ARIN, APNIC, AFRINIC; для LACNIC нужен account team. Это не обещание доступности из любой страны и не гарантия улучшения SEO.

## Подготовка и границы

Требуются собственные или надлежащим образом делегированные адреса, подтверждённое право управления ASN и IRR/RPKI, доступ к BYOIP для соответствующей услуги и согласованное окно. Не использовать чужие префиксы или примеры документации для реального анонса. Сохранить конфигурацию DNS, адресных привязок, анонсов, ROA, ASPA, исходные метрики и план возврата; проверить ограничения услуги и минимальную длину префикса в onboarding guide. Не менять одновременно DNS и маршрутизацию без необходимости.

## Контроль регистрации и валидации

| Проверка | Критерий |
| --- | --- |
| RIR | Право управления префиксом и редактируемый aut-num собственного ASN |
| IRR | route/route6 для точного префикса, origin соответствует выбранному ASN |
| ROA | Авторизован выбранный origin и длина префикса не превышает maxLength; проверить двумя валидаторами |
| Prefix ownership | Токен опубликован в соответствующем IRR объекте или требуемых reverse DNS зонах |
| ASN ownership | Тот же токен в aut-num; результат valid, повторно используется в аккаунте |
| ASPA | Публикация необязательна; если существует, должна авторизовать AS13335, не удаляя других необходимых провайдеров |

ROA проверяет origin, ASPA — авторизацию провайдеров в AS-path; одно не заменяет другое. AS13335 в ASPA не означает, что его нужно ставить origin в ROA при выборе клиентского ASN.

В панели Prefix Details либо через read-only API получить состояния. Для чтения использовать минимально необходимый токен; не публиковать полный ответ с идентификаторами и токенами.

```bash
curl --fail --silent --show-error --max-time 20 \
  -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
  "https://api.cloudflare.com/client/v4/accounts/$ACCOUNT_ID/addressing/prefixes/$PREFIX_ID" |
  jq -e 'select(.success == true) | .result | {
    cidr, asn, approved, advertised, irr_validation_state,
    rpki_validation_state, ownership_validation_state,
    asn_ownership_validation_state, aspa_validation_state
  }'
```

Проверить cidr/asn и все применимые ownership, IRR и RPKI состояния. Pending — дождаться, invalid/missing/mismatch — исправить соответствующую запись, а не повторять запросы вслепую. Отсутствующий ASPA state — UNKNOWN, не доказательство отсутствия ASPA; независимо проверить наличие опубликованного объекта. Invalid ASPA блокирует approval. Не удалять токен до прохождения обеих проверок владения. Одобрение префикса ещё не означает, что маршрут анонсируется.

## Снимок BGP и RPKI

До переключения, после и при возврате сохранить UTC, выбранный префикс, ASN, список видящих коллекторов, AS-path и статус валидации. Пример read-only запроса RIPEstat для собственного префикса:

```bash
: "${PREFIX:?set your authorized prefix}"
: "${ASN:?set numeric origin ASN}"
curl -fsS --max-time 20 --get \
  --data-urlencode "resource=$PREFIX" \
  https://stat.ripe.net/data/bgp-state/data.json > bgp-state.json
curl -fsS --max-time 20 --get \
  --data-urlencode "resource=AS$ASN" --data-urlencode "prefix=$PREFIX" \
  https://stat.ripe.net/data/rpki-validation/data.json > rpki-validation.json
```

Проверить содержимое, статус и время данных, а не только HTTP 200. Сопоставить с [RouteViews](https://www.routeviews.org/) и [RIPE RIS](https://ris.ripe.net/); учитывать различия наблюдателей. Origin должен соответствовать проектному ASN; AS-path может различаться. Unexpected origin, неожиданная более специфичная сеть или RPKI Invalid требуют остановки переключения. NotFound и устаревшие данные не считать Valid. Проверить ROA через [Cloudflare RPKI Portal](https://rpki.cloudflare.com/) и независимый валидатор, ASPA — через инструменты RIR с поддержкой ASPA. Отсутствие видимости в одном коллекторе не доказывает глобальный отказ.

## Независимые пробы

Для каждого реально поддерживаемого семейства IP — несколько независимых ASN, включая фиксированные и мобильные сети РФ/Урала и зарубежные контрольные точки. До и после: одинаковый URL, небольшой контрольный объект, DNS A/AAAA, TLS, HTTP, TTFB и тело. Прямую привязку к edge IP проверять отдельно от обычного DNS, только для своих адресов. Не отключать TLS-проверку.

```bash
: "${TEST_URL:?set https URL of your test site}"
for family in 4 6; do
  curl "-$family" --silent --show-error --connect-timeout 5 --max-time 15 \
    --output "body-$family.txt" \
    --write-out 'http=%{http_code} ip=%{remote_ip} tls=%{ssl_verify_result} ttfb=%{time_starttransfer} total=%{time_total}\n' \
    "$TEST_URL"
  printf 'curl_exit=%s\n' "$?"
done
```

Проверить ожидаемый статус и хеш контрольного тела, robots.txt и sitemap, отсутствие неожиданных редиректов. Сохранить время, ASN пробы, семейство, HTTP/exit code и метрики; ошибки DNS, TCP, TLS и HTTP различать. Не поддерживаемое тестовой сетью семейство — N/A, не DOWN. По данным Search Console проверить crawl errors позднее: единичная проба не измеряет индексирование.

## Gate и возврат

Согласовать заранее минимальное число доступных независимых точек, допустимые ошибки и задержку относительно baseline, срок наблюдения и ответственного. Начать с непроизводственного префикса/сервиса, если условия позволяют. При unexpected origin, Invalid ROA, устойчивой потере видимости или ухудшении HTTP прекратить rollout. Возврат выполнять согласованно с прежним оператором и Cloudflare: убедиться, что прежний origin авторизован и готов, восстановить исходные привязки/анонс, проверить независимую видимость и HTTP, затем убрать ненужные временные разрешения. Не отзывать рабочий маршрут до готовности согласованного альтернативного пути; конкретный порядок зависит от режима анонса и сервиса.

| Сценарий | Ожидание |
| --- | --- |
| ROA с другим ASN или недостаточным maxLength | STOP |
| ASPA существует без AS13335 | STOP |
| ASPA state отсутствует | UNKNOWN, независимая проверка |
| Коллектор недоступен | UNKNOWN, второй источник |
| BGP корректен, HTTP не проходит | Диагностика data plane, не PASS |
| Возврат | Исходный origin/видимость и HTTP подтверждены |

Сценарии — план проверок, не результаты живых измерений. ASN, ROA, ASPA и анонсы при подготовке статьи не изменялись.

## Источники

- [Changelog 30.11.2026](https://developers.cloudflare.com/changelog/post/2026-11-30-bring-your-own-asn/)
- [BYOIP onboarding](https://developers.cloudflare.com/byoip/get-started/)
- [Prefix validation](https://developers.cloudflare.com/byoip/troubleshooting/prefix-validation/)
- [RIPEstat](https://stat.ripe.net/)
