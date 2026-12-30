---
title: Google Developer Knowledge API — URI filter
description: Как ограничить выдачу Google Developer Knowledge API по URI и проверить, какие документы попали в результаты запроса.
category: Google
tag: [Google, API, Documentation]
---

# Developer Knowledge API — проверка URI-фильтрации

[Release notes 8 декабря 2026](https://developers.google.com/knowledge/release-notes), проверено 09.12: AnswerQuery и SearchDocumentChunks поддерживают wildcard * для поля uri. Это поиск по корпусу документации, не Search Console и не веб-индекс Google. Покрытие Search Central необходимо проверить по Corpus Reference, не предполагать его.

Пилот: выбрать 10 вопросов по документированным темам, зафиксировать query, method/version, дату и ожидаемые официальные URI. Сравнить без фильтра и с ограничением uri на документированный префикс; синтаксис фильтра брать из reference, не подставлять SQL или regex. Для каждого ответа записать источники и долю релевантных chunks, отдельно отсутствие результатов, ошибку и unsupported domain. Проверить возвращаемые URI независимо; wildcard не является authorization boundary. Не передавать приватные данные и не публиковать credentials.

Критерии: подтверждённое покрытие целевых разделов, корректность источников и меньшая доля нерелевантных результатов. AnswerQuery проверять отдельно от retrieval; текст ответа не заменяет первоисточник. API, квоты и стоимость аккаунта NOTRUN. При отсутствии Search Central использовать прямую официальную документацию.
