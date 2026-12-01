# Формы, состояние, сессия

Валидации Zod и React Hook Form нет. Поле либо проверяет Django Form на сервере, либо короткий JavaScript в шаблоне, либо оба. Ошибки Django рисуются через `{{ form.errors }}` или `field.errors`. Ошибки fetch чаще попадают в `alert` или в соседний абзац. Успех — редирект, тост `notify`, Alpine-флаг `sent` или текст в скрытом блоке.

CSRF: в обычной форме `{% csrf_token %}`. В `fetch` заголовок `X-CSRFToken` берётся из cookie `csrftoken`. Поэтому в `config/settings/prod.py` стоит `CSRF_COOKIE_HTTPONLY = False`. Если поставить `True`, все AJAX-отправки начнут получать 403.

Тосты живут в `apps/catalog/templates/catalog/base.html`. Событие:

```javascript
window.dispatchEvent(new CustomEvent('notify', { detail: { message: 'Текст', type: 'success' } }));
```

`type: 'error'` красит тост иначе. Сообщения Django (`messages.success` / `messages.error`) на полной перезагрузке превращаются в тот же `notify`. На странице сообщества после AJAX-подмены HTML скрипт из `messages` может не выполниться: успех поста показывается через `alert`, потому что ответ JSON, а не новая страница.

## Карта форм

### Вход и регистрация

| Форма | Файл | Куда | Как |
| --- | --- | --- | --- |
| Вход | `apps/users/templates/users/login.html` | POST `{% url 'login' %}` → `/login/` | Обычный POST, Django auth. Alpine только показывает пароль. Ошибки — поля формы. |
| Регистрация | `apps/users/templates/users/register.html` | POST на тот же URL view `register` | Alpine: маска телефона, сила пароля, `formValid`. Кнопка disabled, пока форма невалидна. Серверная проверка во view. |
| Телефон после соцсети | `apps/users/templates/users/complete_phone.html` | POST view дозаполнения | Группа `data-aspect-phone-group`, логика в `static/asset/js/phone_utils.js`. |
| Соцрегистрация | `templates/socialaccount/signup.html` | POST `socialaccount_signup` | allauth. Стили проще, чем у `/register/`. |
| Код разблокировки | `apps/users/templates/users/unlock_account.html` | POST `/unlock-account/` и `/unlock-account/resend/` | Две формы. |
| Подтверждение почты | `apps/users/templates/users/verify_email.html` | POST | Код из письма. |
| Сброс пароля | `users/password_reset.html`, `password_reset_confirm.html` | `/password-reset/`, `/password-reset/<uidb64>/<token>/` | Django auth views. Письмо собирает `AspectCoffeePasswordResetForm` в `apps/users/forms.py`. Маршруты `/accounts/password/reset/` редиректят сюда. |

Выход только ссылкой `href="/logout/"`. `{% url 'logout' %}` резолвится в API `/api/v1/auth/logout/` и ломает выход с сайта.

VK и Яндекс переопределены в `config/urls.py` до `allauth.urls`: `apps/users/oauth_views.py`.

### Каталог и отзывы

| Форма | Файл | Отправка |
| --- | --- | --- |
| Отзыв на товар | `apps/catalog/templates/catalog/detail.html`, `#review-form` | `fetch` POST `{% url "pages:reviews_create" %}` → `/reviews/create/`. Тело: `rating`, `delivery_rating`, `text`, `delivery_text`, `delivery_operator`. Пустой текст блокируется в JS. Успех показывает абзац `#review-success`. На сайт отзыв не попадает, пока в админке статус не «Опубликован». |
| Отзыв магазина | `apps/pages/templates/pages/reviews.html`, `#review-form` | Тот же `/reviews/create/`. Alpine `sent` на 4.5 с. Текст: «Ваш отзыв отправлен на модерацию…». |
| Комментарий к отзыву | `reviews.html` и `pages/reviews_list_partial.html`, класс `asp-rev-reply-form` | POST `/reviews/<id>/comment/`. Ответ `pending_moderation` → `alert`, комментарий в список не вставляется. |
| Фильтры отзывов | `reviews.html`, `x-data="reviewFilters()"` | GET `/reviews/ajax/?...`. Выбор хранится в `localStorage` ключ `reviews_filters`. |
| Промокод в каталоге | `apps/catalog/templates/catalog/catalog.html` | POST `{% url 'orders:apply_promo' %}` → `/basket/promo/`. |

Создание отзыва в `apps/pages/views.py`, функция `reviews_create`. Статус всегда `new`, `is_approved` становится False в `Review.save`. Публичные списки фильтруют `is_approved=True`.

### Корзина

Файл `apps/orders/templates/orders/basket.html`, корень `x-data="checkoutApp()"`.

Форма `#basket-form` не уходит сама: `@submit.prevent`. Поля доставки, получателя, способа оплаты живут в Alpine. Отправка заказа — `fetch` POST на текущий `/basket/` с `FormData` и заголовком `X-Requested-With: XMLHttpRequest` (около строки 2060). `payment_method` кладётся в FormData из `this.paymentMethod`.

Состояния: методы `checkValidation`, `scheduleAccountCheck` (POST `/basket/account-status/`), загрузка городов и ПВЗ СДЭК. Ошибка сервера приходит JSON-ом и пишется в состояние компонента. Успех — переход на `/order/success/<id>/` или на страницу ЮKassa, это решает view `basket_view`.

Мелкие действия корзины — отдельные POST, после успеха событие `cartUpdated`:

- `/basket/add/`
- `/basket/update/<variant_id>/`
- `/basket/remove/<variant_id>/`
- `/basket/promo/`
- `/basket/address/<id>/edit/` и `/delete/`

Мини-корзина `apps/orders/templates/orders/partials/mini_cart.html` дергает те же URL и тоже шлёт `cartUpdated`. Шапка слушает событие и обновляет бейдж через `/basket/badge/` и `/basket/mini/`.

### Кабинет

| Форма | Файл | Куда |
| --- | --- | --- |
| Аватар | `users/profile.html` | POST `{% url 'users:profile' %}`, `multipart` |
| Профиль | `#edit-profile-form` в том же файле | POST `/account/profile/` |
| Адрес | `#address-form` и форма в модалке | POST `{% url 'users:addresses' %}`, часть через `fetch` |
| Смена пароля | `users/change_password.html` и fetch в `profile.html` | POST `{% url 'users:change_password' %}` |
| Удаление аккаунта | `users/delete_account.html` | POST |
| Пополнение баланса | `users/balance.html` | POST `{% url 'users:topup_balance' %}` → ЮKassa. Зачисление по вебхуку `/balance/webhook/`, не по ответу формы. |
| Повтор заказа | `users/orders.html`, `order_detail.html` | POST `{% url 'users:reorder' order.pk %}` |
| Отмена подписки на заказ | `order_detail.html` | POST `users:cancel_recurring_order` |
| Заметка к товару | `wishlist.html`, `my_favorites.html` | POST `/account/notes/save/<id>/` и `/account/notes/delete/<id>/` |
| Чёрный список | `blacklist.html`, `community_profile.html` | POST `users:unblock_user` |

Модалки профиля — блоки с классом `asp-modal`, их открывает Alpine или переключение класса в скрипте `profile.html`. Отдельного компонента Modal нет.

### Сообщество, блог, заявки

| Форма | Файл | Куда | Успех |
| --- | --- | --- | --- |
| Пост | `pages/community_live.html`, `.aspect-compose form` | POST `{% url 'pages:community' %}` через `fetch` + `FormData` | JSON `pending_moderation`, `alert`, форма сбрасывается. Пост скрыт, `is_published=False`. |
| Комментарий к посту | `.aspect-comment-form` | POST `/community/post/<id>/comment/` | Тот же `alert`, в ленту не добавляется. |
| Правка поста | `pages/community_edit.html` | Обычный POST | После сохранения пост снова снимается с публикации. Сообщение Django на странице кабинета. |
| Удаление поста | `pages/community.html` | POST `community_post_delete` | `confirm`, затем редирект. Живая лента — `community_live.html`. `community.html` — старый шаблон, маршрут сообщества его не рендерит. |
| Комментарий к статье | `blog/detail.html`, `#comment-form` | POST `/blog/<slug>/comment/` | `pending_moderation`, `alert`. В список JS больше не вставляет. |
| Лайк статьи | та же страница | POST `/blog/<slug>/like/` | JSON `liked` и счётчик. |
| Заявка | `pages/_contact_form.html` | POST на текущий URL, якорь `#inquiry` | Django `ContactForm` в `apps/pages/forms.py`. Скрытое поле `website` — ловушка для ботов. Письмо уходит на email из `SiteSettings`, затем `CONTACT_EMAIL`. |
| Контакты, партнёры, офис | страницы, которые включают `_contact_form.html` | то же | |

Класс `ContactForm` проверяет имя, email, согласие. Телефон необязателен. Виджеты всё ещё с классами Tailwind `rounded-xl`: на этих полях визуальный слой старее, чем у входа.

### Склад

`apps/warehouse/templates/warehouse/stock.html` и `order_detail.html` — POST в свои view. Это внутренний экран, не витрина. Стили там свои, белые карточки, не слой `aspect-redesign`.

## Откуда страница берёт данные

Сервер собирает контекст во view и отдаёт HTML. Отдельного React Query, SWR и `revalidateTag` нет. Кэш Django для витрины почти не используется: в `base.html` стоят `Cache-Control: no-cache` на сам HTML.

Повторные куски без перезагрузки:

- подсказки поиска: GET `catalog:search_suggest` → `/search/suggest/`;
- фильтры отзывов: GET `/reviews/ajax/`;
- сообщество: `fetch` той же страницы с `X-Requested-With` и подмена `main` в `community_live.html`, функция `communityAjax`;
- корзина: JSON `/basket/data.json`, HTML `/basket/mini/`;
- СДЭК: `/api/cdek/cities/`, `/api/cdek/offices/`, `/api/cdek/calc/`.

Пагинация каталога и журнала — обычные ссылки `?page=` и `{% if page_obj.has_next %}`. Бесконечной ленты нет, кроме обрезки сообщества: view берёт 24 последних опубликованных поста.

## Сессия и защита кусков интерфейса

Авторизация — сессионная cookie Django. Глобального стора пользователя на клиенте нет. Шаблон смотрит `{% if user.is_authenticated %}`.

Закрытые view помечены `@login_required` в `apps/users/views.py` и части `apps/pages/views.py`. Неавторизованный POST отзыва, комментария или лайка получает JSON `login_required` и редирект на `/login/?next=...`, либо 302 на логин у обычного POST.

Гость может положить товар в корзину: корзина ищется по `session_key`. После входа позиции привязываются к пользователю на бэкенде (`apps/orders`), не в localStorage.

Роль сотрудника для `/admin/` и склада проверяет Django (`is_staff`), не скрытое меню витрины. Пункт меню, которого не видно, не является защитой: закрывать нужно view.

Сравнение товаров хранится на сервере (бейдж `/compare/badge/`). Избранное — модели пользователя, страницы `/account/` и `/my-favorites/`.

`localStorage` на витрине используется мало: фильтры отзывов (`reviews_filters`) и ключ закрытия попапа в `apps/pages/templates/pages/_popup.html`. Корзина, заказы и черновик оформления там не лежат. Обновление страницы корзины заново читает корзину из базы.
