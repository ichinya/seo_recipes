---
title: Cloudflare WAN — проверка BGP redistribution
description: Лабораторная проверка экспорта маршрутов и rollback
category: Хостинг
tag: [Cloudflare, Тестирование]
---

# Cloudflare WAN — проверка BGP redistribution

## Статус документации

Сводка 3 декабря сообщает о новой настройке отключения экспорта статических маршрутов в BGP поверх GRE/IPsec, с сохранением иных BGP и additional advertised prefixes, областью всего аккаунта и без перезапуска сессий. [Карточка релиза](https://developers.cloudflare.com/changelog/post/2026-12-02-static-route-redistribution/) повторно недоступна; точные свойства переключателя требуют подтверждения до применения. Доступны общие [traffic steering](https://developers.cloudflare.com/cloudflare-wan/reference/traffic-steering/) и [диагностика BGP](https://developers.cloudflare.com/cloudflare-wan/troubleshooting/routing-and-bgp/). Ниже — лабораторная методика, не подтверждение реализации Cloudflare.

## Изолированный стенд

Три FRRouting-инстанса в отдельных network namespaces: R1 (AS65001), transit (AS65002), R2 (AS65003). Только private ASN и тестовые префиксы 192.0.2.0/24 (static), 198.51.100.0/24 (R1 BGP), 203.0.113.0/24 (дополнительный явный network на transit). Запретить экспорт вне стенда; не подключать публичных peers. Создать связность и обратные маршруты; на transit настроить static к тестовой цели, redistribute static и network для дополнительного префикса с соответствующей записью RIB. Убедиться, что остальные префиксы не совпадают и R2 получает все три до эксперимента. Сохранить running-config.

На transit в BGP address-family ipv4 unicast убрать только redistribute static; явный network оставить. На R2 сравнить вывод:

```bash
vtysh -c 'show bgp summary'
vtysh -c 'show bgp ipv4 unicast json'
vtysh -c 'show ip route json'
```

Ожидаемый withdrawal только 192.0.2.0/24, сохранение остальных префиксов и Established. Проверить uptime сессии, next hop, RIB/FIB, достижимость тестовых адресов в обе стороны. Default или более общий маршрут может скрывать withdrawal на уровне ping, поэтому проверять точный префикс и путь. Вернуть redistribute static и повторить сравнение.

## Cloudflare pilot

Только после проверки актуальной документации, наличия настройки и её scope: экспортировать конфигурацию всех туннелей аккаунта, таблицы peers и список обязательных префиксов. Использовать отдельный тестовый аккаунт, согласовать окно и альтернативный путь. Сравнить входящие и исходящие RIB собственных peers; RIPE RIS/RouteViews не обязаны видеть внутренние маршруты. Проверить IPv4/IPv6 отдельно, если поддерживаются. При unexpected withdrawal, потере связности, flap или несогласованности остановить rollout и восстановить исходную настройку; подтвердить маршруты и HTTP после возврата. Не менять ROA/BYOIP для этого эксперимента: [BYOIP](./cloudflare-byoip-asn-validation.md) относится к публичному origin ASN. FRR и Cloudflare стенды не запускались.
