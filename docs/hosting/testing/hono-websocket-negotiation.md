---
title: Почему WebSocket не открывается после HTTP 101
description: Как отличить HTTP Upgrade от открытия WebSocket, проверить выбор подпротокола и получить эхо. Локальный пример на Hono, Bun и Node.js с результатами workerd.
icon: fa-solid fa-network-wired
category: Хостинг
tag: [Хостинг, WebSocket, Hono, Bun, Cloudflare Workers, Тестирование]
checked_at: "2027-01-02"
---

# Почему WebSocket не открывается после HTTP 101

В журнале сервера — `101 Switching Protocols`. На стороне клиента — `Server sent no subprotocol`. Событие `open` так и не наступило. Первое сообщение отправить не удалось.

Я получил оба результата на одном подключении. Клиент предложил протокол `chat.v1`, а сервер согласился переключиться на WebSocket и пропустил заголовок `Sec-WebSocket-Protocol`. Клиент проверил ответ и отклонил его. Если бы мониторинг смотрел только на код 101, он показал бы, что чат работает.

## Четыре наблюдения для одного подключения

| Что записать | Где посмотреть | Что проверяем |
| --- | --- | --- |
| Статус HTTP | Ответ на запрос Upgrade в сетевой панели или событие `upgrade` клиента Node.js | Сервер вернул 101 |
| Подпротокол | Предложения клиента, заголовок ответа и `socket.protocol` после открытия | Выбрано одно из предложенных значений, которое поддерживает приложение |
| Событие `open` | В самом клиенте | Клиент принял рукопожатие |
| Ответ приложения | Событие `message` | В тесте вернулось именно то сообщение, которое отправил клиент |

Свяжите наблюдения по одной попытке и укажите, где измерен статус. Если браузер сообщил только об ошибке, оставьте причину неизвестной до сверки с журналом. [Решение Cloudflare Gateway](./cloudflare-websocket-upgrade-diagnostics.md) относится к прохождению запроса через шлюз. После разрешения запроса сервер приложения ещё может отказать.

Если вы пишете проверку внутри Hono, условие `c.res.ok` здесь подведёт. По [стандарту Fetch](https://fetch.spec.whatwg.org/#ok-status) оно истинно для кодов от 200 до 299. При исправном переключении с кодом 101 вы получите `false`.

## Что изменилось в Hono и адаптерах

Я проверил Hono 5.0.7 и 5.0.8 с каждой из четырёх версий адаптеров. Клиент — Node.js 24.13.0 и [ws 8.23.4](https://github.com/websockets/ws/blob/8.23.4/doc/ws.md). Серверы — Bun 1.4.2 и локальный workerd 1.20261229.1 с датой совместимости `2026-12-01` без дополнительных флагов. При одном предложении `chat.v1` обе версии ядра дали одинаковые результаты для каждого адаптера.

| Пакет | Статус в Hono | HTTP у клиента | Протокол в ответе | Открытие и эхо |
| --- | ---: | ---: | --- | --- |
| `@hono/bun` 1.0.3 | 200 | 101 | `chat.v1` | Да |
| `@hono/bun` 1.0.4 | 101 | 101 | `chat.v1` | Да |
| `@hono/cloudflare-workers` 1.0.1 | 101 | 101 | Отсутствует | Нет |
| `@hono/cloudflare-workers` 1.0.2 | 101 | 101 | `chat.v1` | Да |

У старого адаптера Bun эхо работало даже тогда, когда промежуточный обработчик Hono видел 200. [Версия 1.0.4](https://github.com/honojs/hono/releases/tag/%40hono%2Fbun%401.0.4) исправила статус, который видит этот обработчик. У [адаптера Workers 1.0.2](https://github.com/honojs/hono/releases/tag/%40hono%2Fcloudflare-workers%401.0.2) изменился заголовок ответа. При диагностике запишите из файла зависимостей обе версии — ядра и адаптера.

### Что произойдёт, если поменять предложения местами

Я оставил на сервере обычный возврат сообщения и убрал проверку протокола приложения. С предложением `other, chat.v1` оба новых адаптера выбрали `other`. В обратном порядке они выбрали `chat.v1`. В обоих случаях эхо работало. Для чата, который понимает только `chat.v1`, первый результат ошибочен.

По [RFC 6455, раздел 4.2.2](https://www.rfc-editor.org/rfc/rfc6455#section-4.2.2) сервер может выбрать предложенный клиентом протокол, который сам согласен использовать, либо опустить заголовок. Если браузер предложил хотя бы один протокол, [алгоритм браузера](https://websockets.spec.whatwg.org/#opening-handshake) требует отклонить ответ без выбора. Когда подпротокол обязателен для приложения, проще явно отказать до переключения.

## Локальная проверка на Bun и Node.js

Создайте пустой каталог. Понадобятся Bun и Node.js с npm. В примере сервер слушает только `127.0.0.1`, клиент передаёт условный Origin, а вместо пользовательских данных отправляет строку `ping-320`.

```bash
npm init -y
npm install --save-exact --ignore-scripts hono@5.0.8 @hono/bun@1.0.4 ws@8.23.4
```

Сохраните файл `server.mjs`. Для этого стенда я выбрал строгое правило — первым в списке должен идти `chat.v1`. Если клиент предлагает его вторым, сервер отвечает 400. Такое ограничение удобно, когда используемый адаптер выбирает первое предложение.

```js
import { Hono } from 'hono'
import { upgradeWebSocket, websocket } from '@hono/bun'

const app = new Hono()
app.get('/echo', async (c, next) => {
  if (c.req.header('Origin') !== 'https://demo.test') {
    return c.text('Unexpected origin', 403)
  }
  const offered = c.req.header('Sec-WebSocket-Protocol') ?? ''
  if (offered.split(',')[0].trim() !== 'chat.v1') {
    return c.text('Expected chat.v1 first', 400)
  }
  await next()
  console.log('Hono', c.res.status)
}, upgradeWebSocket(() => ({
  onMessage(event, socket) {
    socket.send(event.data)
  },
})))

Bun.serve({ hostname: '127.0.0.1', port: 8310, fetch: app.fetch, websocket })
```

Запустите `bun server.mjs` и оставьте терминал открытым. В том же каталоге сохраните клиент `probe.mjs`. Он получает список протоколов из командной строки. На всю проверку отведено пять секунд.

```js
import WebSocket from 'ws'

const socket = new WebSocket('ws://127.0.0.1:8310/echo', process.argv.slice(2), {
  origin: 'https://demo.test',
})
process.exitCode = 1
const timer = setTimeout(() => {
  console.error('Нет ответа за 5 секунд')
  socket.terminate()
}, 5000)

socket.on('upgrade', res => {
  console.log('HTTP', res.statusCode, res.headers['sec-websocket-protocol'])
})
socket.on('unexpected-response', (req, res) => {
  clearTimeout(timer)
  console.log('HTTP', res.statusCode)
  req.destroy()
})
socket.on('open', () => {
  console.log('open', socket.protocol)
  socket.send('ping-320')
})
socket.once('message', data => {
  console.log('echo', data.toString())
  if (socket.protocol === 'chat.v1' && data.toString() === 'ping-320') {
    process.exitCode = 0
  }
  socket.close()
})
socket.on('error', error => console.error(error.message))
socket.on('close', () => clearTimeout(timer))
```

Во втором терминале по очереди выполните команды. Первую проверку клиент завершит с кодом 0. Для двух ожидаемых отказов код клиента будет 1, поскольку обмен сообщениями не состоялся.

| Команда | Что увидит клиент |
| --- | --- |
| `node probe.mjs chat.v1 other` | `HTTP 101 chat.v1`, затем `open chat.v1` и `echo ping-320` |
| `node probe.mjs other chat.v1` | HTTP 400, без открытия |
| `node probe.mjs` | HTTP 400, обязательный протокол отсутствует |

Для проверки отказа по Origin замените в клиенте `https://demo.test` на `https://second.test` и повторите первую команду. Ожидается HTTP 403. После проверки остановите сервер сочетанием Ctrl+C.

У обработчика `unexpected-response` есть важная деталь. В первой версии клиента я только читал ответ через `res.resume()`. Код 400 появлялся в терминале сразу, но процесс продолжал ждать. После явного `req.destroy()` клиент завершился с кодом 1 во всех трёх проверках отказа.

В этом примере Origin задаёт сам клиент. Для рабочего приложения отдельно проверьте полномочия пользователя до upgrade. Если нужно принимать `chat.v1` на любой позиции, проверьте, как ваш сервер явно передаёт выбранное значение в ответе, и повторите обе перестановки. Просто найти `chat.v1` где-то в списке недостаточно.

Проверка относится к WebSocket поверх HTTP/1.1. Управляемые Workers, браузер и HTTP/2 Extended CONNECT в этом опыте не запускались. Для диагностики обычных страниц после публикации пригодится [проверка потери файлов при статической сборке](./hono-ssg-output-collisions.md).
