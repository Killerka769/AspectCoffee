# Корзина, каталог, PWA и как править

## Корзина и деньги

Состояние корзины — модель `Cart` в `apps/orders/models.py`. У гостя она связана с `session_key`, у пользователя с `user`. Позиция — `CartItem`: вариант товара и количество. Цена берётся с варианта (`effective_price`), не из localStorage.

Сумма, скидка промокода и вес пересчитываются на сервере. Промокод висит на `Cart.promo_code`. Применение: POST `/basket/promo/` (`orders:apply_promo`). Снятие: GET `/basket/?remove_promo=1` обрабатывается в начале `apps/orders/views.py`. Клиент только показывает уже посчитанные числа из контекста и из `/basket/data.json`.

Помол и обжарка — поля `ProductVariant` (связки `GrindType`, `RoastType`, `ProductPackaging`). В карточке `apps/catalog/templates/catalog/detail.html` и в `_product_card.html` Alpine-компонент `productCard` переключает вариант и цену из JSON, который шаблон уже вложил в страницу. В корзину уходит id варианта через POST `/basket/add/`.

Оформление — один экран `apps/orders/templates/orders/basket.html`, функция `checkoutApp`. Способы оплаты в разметке:

- `card` — подпись «Карта, СБП или SberPay на странице ЮKassa». Отдельной кнопки СБП и своего виджета банка на сайте нет. После создания платежа браузер уходит на `confirmation_url` ЮKassa.
- `internal` — списание с баланса, если хватает суммы.
- `cod` — оплата при получении, если её не выключили настройкой.

Создание заказа и платежа — POST `/basket/` в `basket_view`. Логику ЮKassa не дублируйте в шаблоне: шаблон передаёт `payment_method` и адрес. Вебхук `/payments/webhook/` подтверждает оплату по повторному запросу к API, не по телу уведомления. Возврат к неоплаченному заказу: `/order/<id>/resume-payment/`.

Доставка СДЭК считается запросами из `checkoutApp` на `/api/cdek/cities/`, `/api/cdek/offices/`, `/api/cdek/calc/`. Телефон отправителя СДЭК в коде интеграции — служебный плейсхолдер, его не подменяют публичным номером магазина.

Успешный заказ: `apps/orders/templates/orders/success.html`.

## Заявки

Отдельных форм «запись на приём» и «бронь стола» нет.

Заявка с сайта — `apps/pages/templates/pages/_contact_form.html` и `ContactForm`. Она стоит на контактах, у партнёров и на страницах, которые этот фрагмент включают. Письмо уходит через почту хоста. Получатель: email из `SiteSettings`, иначе `CONTACT_EMAIL`. Запись также сохраняется как обращение, его видно в админке Inquiry.

Пост сообщества и отзыв — не заявка менеджеру. Они попадают в базу со статусом «на модерации» и на витрине не видны, пока в админке не нажать «Опубликовать». Фильтр в админке называется «Опубликовано / На модерации».

## Поиск, фильтры, каталог

Шапка, `base.html`: Alpine, поле не уходит само. `submitSearch()` ведёт на `/catalog/?q=`. Подсказки: `/search/suggest/` (`catalog:search_suggest`).

Каталог `apps/catalog/views.py`, функция `catalog`. Фильтры — query string, страница перезагружается:

| Параметр | Смысл |
| --- | --- |
| `q` | имя и короткое описание, `icontains` |
| `category` | slug категории, плюс её дети |
| `sort` | иначе сортировка из `CatalogFilterSettings` |
| `roast` | уровни обжарки через запятую |
| `methods` | slug способов заваривания |
| `acidity`, `body` | `low` / `medium` / `high` по числам 1–10 |
| `flavor` | slug вкусовых нот |
| `processing` | можно несколько, `getlist` |
| `country` | страна |
| `features` | `micro_lot`, `decaf`, `running_out`, `single_origin`, `for_milk` |
| `qfilter` | оценка Q |
| `bought_before` | уже покупал, только для вошедшего |
| `page` | пагинатор |

Разметка фильтров и чипов — `apps/catalog/templates/catalog/catalog.html`. Чипы должны сохранять остальные GET-параметры. Если ссылка чипа собирает URL с нуля, сбрасывается сортировка и поиск.

ЧПУ раздела: `/coffee/` и `/coffee/<slug>/` в `apps/catalog/urls.py`. Slug товара только латиница: конвертер `<slug:slug>` не принимает кириллицу. Импорт лотов пишет латинский slug через `slugify_ru`.

Главная считает эспрессо и фильтр по `category__slug='kofe'` точно, без дочерних категорий. Товар, который `update_prices` переложил в «Кофе под фильтр», в этих двух цифрах на герое может не участвовать. Список каталога при этом дочерние категории включает.

Журнал: `apps/blog/templates/blog/index.html`, сортировка GET `sort=new|old`, категории `/blog/category/<slug>/`. Лайки — POST, см. файл форм.

Сообщество: поиск без перезагрузки, `communityAjax` в `community_live.html`, параметры `q` и `scope` (`all`, `authors`, `products`).

## Картинки

Поля `ImageField` / `ProcessedImageField` (imagekit). Файлы лежат в `media/` и отдаются Nginx как `/media/`. Компонента `next/image` нет. В шаблоне это `{{ product.main_image.url }}` или `<img src="...">`.

Загрузка посетителем: аватар, картинка поста сообщества, картинки CKEditor в `/ckeditor/`. Скрипты в `/media/` Nginx режет правилом `location ~* /media/.*\.(php|py|pl|sh|cgi)$`.

Общая пачка 250 г для импорта: `apps/catalog/data/coffee-pack-250.jpg`. Её ставит команда `import_coffee`, только если у товара ещё нет своего фото.

## PWA

Манифест: `static/manifest.json`. Подключение и `theme-color` — в `base.html`. Иконки: `static/pwa/`. Service worker регистрируется как `/sw.js` (view `pwa_worker` в `config/urls.py`). Офлайн-страница: `/offline/`, шаблон `pages/offline.html`.

Кнопка `.aspect-pwa-install` есть в шапке/меню и в подвале. Скрипт в конце `base.html`:

- слушает `beforeinstallprompt`;
- на ширине больше 1099px событие не перехватывает, свою кнопку не показывает;
- не показывает, если сайт уже открыт как установленное приложение (`display-mode: standalone` или `navigator.standalone`);
- по клику вызывает `prompt()` сохранённого события.

Кнопки нет в Safari на iOS (события не бывает), в Firefox, в приватном режиме и часто в Chrome, пока браузер сам не решит, что сайт можно ставить. Таймера «показать через N секунд» нет. Скрытие на десктопе продублировано в `static/css/aspect-redesign.css`.

Web Push для вошедшего пользователя — следующий скрипт в том же файле. Ключ берётся с `{% url "users:push_config" %}`. Подписка POST `{% url "users:push_subscribe" %}`.

## Аналитика и связь

`static/asset/js/metric.20260718.js` подключён в `base.html`, но файл — заглушка: старый загрузчик Метрики был битый и отключён. Счётчик сам не заработает, пока в этот файл не вставят рабочий код счётчика.

WhatsApp и телефон берутся из `SiteSettings`: подвал `catalog/partials/site_footer.html`, страница `pages/contact_us.html`. Если WhatsApp в базе пустой, подвал подставляет запасную ссылку `https://api.whatsapp.com/send?phone=79882919392`. Telegram — поле `contact_telegram`, в подвал попадает, когда значение начинается с `http`.

Плавающей кнопки мессенджера поверх всех страниц нет. Контакты — в подвале и на `/contact-us/`.

## Сторонние библиотеки витрины

| Что | Где |
| --- | --- |
| Alpine.js 3 | CDN в `base.html`. Состояние страницы: корзина, вход, регистрация, карточка, отзывы, поиск. |
| htmx 1.9.11 | CDN в `base.html`. Почти не используется витриной. |
| Google Fonts | Open Sans, Roboto Condensed. |
| Tailwind 3 | Сборка `npm run build:css`. На рантайме Node не нужен. |
| django-imagekit | Картинки товаров на бэкенде, в шаблоне уже готовый URL. |
| CKEditor | Тексты товаров и статей в админке, не формы покупателя. |

Иконок React-пакетов нет. Иконки — SVG-спрайты в `static/asset/sprites/` и инлайновые `<svg>`.

Свои функции, не хуки:

- `static/asset/js/phone_utils.js` — справочник кодов, маска, `selectCode`, `stripInput`. Его читают регистрация, дозаполнение телефона и корзина.
- `static/asset/js/custom.js` — старые поведения витрины (меню, мелкие клики). Перед правкой откройте файл: часть уже перекрыта Alpine в `base.html`.
- `static/js/aspect-cinematic.js` — анимация корзины и избранного, не установка PWA.
- `static/js/aspect-motion.js` — движение блоков, стили в `aspect-motion.css`.
- `productCard` — инлайн в `_product_card.html` / `detail.html`.
- `checkoutApp` — инлайн в `basket.html`.
- `reviewFilters` — инлайн в `reviews.html`.
- `communityAjax`, `aspectPostRequest` — инлайн в `community_live.html`.

## Как добавить страницу в общую оболочку

1. Шаблон `apps/pages/templates/pages/moy_razdel.html`:

```django
{% extends "catalog/base.html" %}
{% block title %}Мой раздел{% endblock %}
{% block content %}
<main class="aspect-container">
  <h1 class="aspect-doc__title">Мой раздел</h1>
</main>
{% endblock %}
```

Класс заголовка добавьте в список `:not(...)` в `base.html`, если заголовок не должен стать жирным uppercase.

2. View в `apps/pages/views.py` и путь в `apps/pages/urls.py`. Не вешайте путь на общий `<slug:section>` в конце `config/urls.py`: он перехватит короткий адрес, если более точного маршрута нет.
3. Ссылку в шапку — разметка навигации в `base.html`. В подвал — `catalog/partials/site_footer.html`.
4. Пересборка образа, потому что шаблон внутри образа.

Страница кабинета наследует `users/base_account.html` и попадает в `mob-account-nav` / боковую колонку этого файла. Иначе у неё не будет меню кабинета.

## Как добавить поле в форму

Пример: новое необязательное поле в заявке.

1. Поле в `ContactForm` (`apps/pages/forms.py`).
2. Вывод в `pages/_contact_form.html`: `{{ form.имя }}` и `{{ form.имя.errors }}`.
3. View, который делает `ContactForm(request.POST)`, должен передать новое значение в письмо или в модель Inquiry. Иначе поле проверится и пропадёт.
4. Для AJAX-формы (отзыв, корзина) одного поля в HTML мало: его имя нужно добавить в `URLSearchParams` или `FormData` в `<script>` того же шаблона и прочитать в view через `request.POST.get`.

Обязательное поле на регистрации: разметка в `register.html`, проверка в Alpine `formValid` и отдельно во view. Клиентская проверка только прячет кнопку.

## Как сделать уведомление или модалку

Тост:

```javascript
window.dispatchEvent(new CustomEvent('notify', {
  detail: { message: 'Сохранили', type: 'success' }
}));
```

Модалка кабинета — копия блока `.asp-modal` из `users/profile.html`: скрытый слой, Alpine `x-show`, закрытие по фону. Для одноразового предупреждения сообщество и комментарии используют `alert`, потому что ответ приходит JSON-ом без перезагрузки и тост из новой страницы не монтируется.

Попап акции — `pages/_popup.html`. Он сам смотрит `localStorage` и больше не показывается после закрытия. Новый попап с новым ключом, иначе старый ключ спрячет и новый текст.

## Сборка и что ломается без Node-линтера

`npm run build` для витрины нет. Есть только `npm run build:css`. TypeScript-проверки нет. Ошибки шаблона вылезают в рантайме: `TemplateSyntaxError` или пустой блок.

Перед выкладкой фронтенда:

- HTML менялся → `docker compose build && docker compose up -d`;
- CSS/JS в `static/` → `collectstatic` и новый `?v=` в `base.html`;
- Tailwind-класс, которого нет в собранном CSS → `npm run build:css`, затем collectstatic;
- миграции контента (контакты, оферта, модерация) → `migrate` в контейнере `web`.

`python manage.py check --deploy` смотрит настройки Django, не вёрстку. Предупреждения `security.W008`, `ckeditor.W001` и схема API к шаблонам не относятся.

## Захардкоженное и хрупкое

- Телефон `+7 988 291-93-92` и почта `aspectcoffeeroasters@gmail.com` есть и в шаблонах (запасной вариант), и в `SiteSettings`. На сайте побеждает база, пока поле не пустое.
- Запасной WhatsApp в подвале зашит числом `79882919392`.
- Часы на `pages/contact_us.html`: пн–пт 9:00–18:00, суббота выходной, воскресенье 9:00–18:00. Это текст шаблона, не поле модели.
- Юридические страницы `/public-offer/`, `/privacy/`, `/user-agreement/` читают `LegalDocument` из базы. Файлы `public_offer.html` и `privacy.html` маршрутами не отдаются. Правка только HTML оферту на сайте не меняет.
- ОГРНИП в живой оферте пишет миграция `apps/pages/migrations/0021_offer_seller_requisites.py`.
- Квиз на каталоге выключен комментарием в `catalog.html`. Разметка оверлея и скрипт могут оставаться в файле. Хештеги `.aspect-hashtags` рисуются, если есть избранные категории.
- Герой может показывать «Нет новинок» и нули, если флаги `is_new` / категория `kofe` не совпали с текущим деревом категорий прайса.
- Текст «По Санкт-Петербургу» в блоке преимуществ — старая строка, не вычисленный город.
- Цены лотов не в шаблоне. Их ставит `python manage.py update_prices` из словаря в `apps/catalog/management/commands/update_prices.py`. Повторный `import_coffee` не затирает уже существующую цену фасовки, но снова назначает категорию по колонке «Обжарено под». После импорта нужен `update_prices`, иначе новые лоты останутся в эспрессо и с заглушкой 1750 ₽ там, где прайс её не подтверждает.
- У «Уганда Другар» в прайсе в колонке «Розница» прочерк. Скрипт не подставляет оптовую 1950 ₽.
- `community.html` и `community_feed_partial.html` легко принять за боевую ленту. Боевой шаблон — `community_live.html`.
- Две базы SQLite: локальный `db.sqlite3` и боевой `data/db.sqlite3`. Бэкап `scripts/backup.sh` берёт `data/db.sqlite3`.
- Редактор CKEditor 4.22 без бесплатных обновлений безопасности. Это админка, не витрина. Замена — отдельная задача, не правка CSS.
