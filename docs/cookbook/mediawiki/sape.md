---
title: Sape в Mediawiki
description: Как найти старый блок ссылок Sape в боковой панели Vector и проверить его расположение после обновления MediaWiki.
icon: fa-solid fa-s
category: Mediawiki
tag: [Mediawiki, Sape]
---

# Sape в Mediawiki

Когда я переносил тестовую вики на Vector, мне хотелось оставить ссылки Sape в боковой панели. Для этого я менял метод `buildSidebar()` прямо в `VectorTemplate.php`. При следующем обновлении такую правку легко потерять.

## Как найти старую интеграцию

В [старой инструкции](https://github.com/ichinya/seo_recipes/blob/f54a3555e3132313f781bd938f8d0c133ac7e3ae/docs/cookbook/mediawiki/sape.md) клиент подключался из `LocalSettings.php`, а шаблон получал готовый HTML вызовом `$sape->return_block_links()`. Проверьте оба места на резервной копии. Если вместо вызова клиента вы нашли контейнер с идентификатором `SRTB_`, см. [разбор Sape.RTB](./sapertb.md).

## Как проверить боковую панель в новой теме

В [SkinBuildSidebar](https://www.mediawiki.org/wiki/Manual:Hooks/SkinBuildSidebar) расширение меняет структуру меню. Для готовой разметки после раздела панели предусмотрен [SkinAfterPortlet](https://www.mediawiki.org/wiki/Manual:Hooks/SkinAfterPortlet).

На тестовой копии в `LocalSettings.php` добавьте обработчик, который выводит подпись только после раздела инструментов с именем `tb`.

```php
$wgHooks['SkinAfterPortlet'][] = static function ( $skin, $portletName, &$html ) {
    if ( $portletName === 'tb' ) {
        $html .= '<span id="sape-position-test">Место для ссылок</span>';
    }
};
```

Откройте боковую панель и найдите в HTML `sape-position-test`. Проверьте, где размещён раздел инструментов в выбранной версии Vector. Если оформление не выводит этот раздел, выберите другое место и повторите тест. Затем удалите пробный обработчик.

Перед подключением клиента в расширении проверьте его совместимость с вашей версией PHP и [порядок переноса изменений Vector](./README.md#как-перенести-изменения-vector). В обработчик попадает готовый HTML. Проверяйте адреса ссылок и экранируйте текст перед выводом. При недоступности сервиса страница и меню должны продолжать работать.
