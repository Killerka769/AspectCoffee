# Карта фронтенда

Витрина — серверные шаблоны Django. Страница собирается на сервере и приходит готовым HTML. Интерактив добавляют Alpine.js 3 (CDN), точечный `fetch` и несколько файлов в `static/`. React, Next.js, TypeScript, Zod, React Hook Form, shadcn, Zustand и Redux в проекте нет.

Общая оболочка всех публичных страниц: `apps/catalog/templates/catalog/base.html`. Остальные шаблоны делают `{% extends "catalog/base.html" %}`. Личный кабинет наследует ту же оболочку через `apps/users/templates/users/base_account.html`.

Шаблоны копируются в образ Docker командой `COPY` в `Dockerfile`. Правка HTML на сервере видна только после `docker compose build` и `docker compose up -d`. CSS и JS из `static/` Nginx берёт с хоста из `./staticfiles`, поэтому после правки стилей нужен ещё `docker compose run --rm web python manage.py collectstatic --noinput`. Иначе браузер продолжит старый файл. У ссылок в `base.html` стоит `?v=...`: после замены CSS поднимите эту метку, иначе браузер может держать старый файл по тому же адресу.

## Дерево

```
apps/catalog/templates/catalog/
  base.html                 оболочка: head, шапка, тосты, PWA, метрики
  index.html                главная
  catalog.html              каталог и фильтры
  detail.html               карточка товара
  compare.html              сравнение
  _product_card.html        карточка в сетке, Alpine productCard
  _banner_card.html
  _review_card.html
  partials/site_footer.html
  partials/product_list.html
  partials/product_list_items.html

apps/orders/templates/orders/
  basket.html               корзина и оформление, Alpine checkoutApp
  success.html
  partials/mini_cart.html
  partials/cart_badge.html
  partials/wishlist_badge.html
  partials/compare_badge.html

apps/users/templates/users/
  base_account.html         сетка кабинета и боковое меню
  login.html, register.html, complete_phone.html, unlock_account.html, verify_email.html
  profile.html, orders.html, order_detail.html, wishlist.html, my_favorites.html
  balance.html, change_password.html, notifications.html, community_profile.html
  partials/mini_wishlist.html, partials/mini_notifications.html

apps/pages/templates/pages/
  contact_us.html, partners.html, about.html, faq.html, reviews.html
  community_live.html       живое сообщество
  community.html, community_feed_partial.html, community_edit.html
  _contact_form.html, _popup.html, _banners.html
  legal_document.html       живые /privacy/, /public-offer/, /user-agreement/
  public_offer.html, privacy.html   запасные HTML, маршруты их не отдают

apps/blog/templates/blog/
  index.html, detail.html

templates/
  socialaccount/signup.html
  admin/                    админка Unfold, не витрина

static/css/
  tailwind_input.css        исходник Tailwind
  tailwind.css              собранный файл, его подключает сайт
  aspect-brand.css
  aspect-redesign.css       основной визуальный слой витрины
  aspect-stage3.css
  aspect-forms-pages.css    формы, вход, регистрация
  aspect-motion.css, aspect-cinematic.css
  theme_update.css, mobile_app.css
  asset/css/custom.css      старый слой до редизайна

static/js и static/asset/js/
  asset/js/custom.js
  asset/js/phone_utils.js
  asset/js/metric.20260718.js   заглушка, счётчик выключен
  js/aspect-cinematic.js        анимации корзины и избранного, не PWA
  js/aspect-motion.js

static/manifest.json
static/sw.js                  исходник service worker
static/pwa/                   иконки 180, 192, 512, maskable
```

Переиспользуемое лежит в `partials/`, файлах с `_` и в `base.html`. Страничные блоки живут внутри своего шаблона, часто вместе со своим `<style>` и `<script>`. Отдельной библиотеки UI-компонентов нет: кнопка, поле и карточка — это CSS-классы, а не функции.

Типы TypeScript и схемы Zod не хранятся. Проверка полей — в Django forms (`apps/pages/forms.py`, `apps/users/forms.py`) и в JavaScript прямо в шаблоне (рейтинг отзыва, пустой текст, маска телефона).

## Что рисует оболочка

`apps/catalog/templates/catalog/base.html`:

- SEO, Open Graph, JSON-LD организации и поиска. Поиск в разметке ведёт на `/catalog/?q=`.
- Переменные бренда в `<style id="aspect-vars">`.
- Скрипты: htmx 1.9.11 с unpkg, Alpine 3 с jsDelivr. Оба грузятся из интернета. Без CDN Alpine-формы (вход, регистрация, корзина, каталог) не оживут.
- Шрифты Google: Open Sans и Roboto Condensed.
- Стек CSS в фиксированном порядке, см. ниже.
- Блок `<style id="aspect-brand-hard">`: принудительные шрифты, цвет ссылок, исключения для заголовков страниц.
- Шапка, поиск, меню. Поиск — Alpine `searchOpen` и `submitSearch()`.
- Подвал `catalog/partials/site_footer.html`.
- Тосты: Alpine слушает `notify`. Сообщения Django превращаются в это событие.
- PWA и Web Push — в конце файла, не в `aspect-cinematic.js`.

htmx подключён, но почти все действия витрины идут через `fetch` и обычный POST формы. Искать поведение страницы нужно в её собственном `<script>`, а не в одном общем хуке.

## Сборка Tailwind

`tailwind.config.js`:

- Экраны: `xs` 375, `sm` 576, `md` 758, `xl` 1100, `2xl` 1440.
- Экрана `lg` нет. Класс `lg:...` в разметке ничего не делает, пока его нет в конфиге и пока не пересобран `static/css/tailwind.css`.
- `preflight: true`.
- Скрипт сборки: `npm run build:css` в `package.json`. Он читает `static/css/tailwind_input.css` и пишет `static/css/tailwind.css`.

Готовый `tailwind.css` уже лежит в репозитории. Правка только `tailwind.config.js` на сайт не попадает, пока не выполнен `npm run build:css` и `collectstatic`.

Кабинет на ширине от 1100px собран отдельной сеткой в `apps/users/templates/users/base_account.html`, потому что класса `xl:col-span-3` в собранном Tailwind нет.

## Цвета, шрифты, тема

Источник цвета — `:root` в `apps/catalog/templates/catalog/base.html`:

| Переменная | Значение | Роль |
| --- | --- | --- |
| `--aspect-green` | `#2A4A34` | кнопки, ссылки акцента, theme-color |
| `--aspect-green-2` | `#1E3626` | наведение |
| `--aspect-gray` | `#5A5A5A` | текст body |
| `--aspect-bg` | `#FFFFFF` | фон |
| `--aspect-bg-soft` | `#F4F6F4` | мягкие блоки |
| `--aspect-border` | `#E5E8E5` | рамки |
| `--aspect-radius` | `18px` | карточки |
| `--aspect-radius-btn` | `4px` | кнопки |
| `--aspect-container-max` | `1440px` | ширина колонки |

Тёмной темы нет. Класса `dark` и `prefers-color-scheme` в витрине нет.

Текст: Open Sans. Заголовки: Roboto Condensed, uppercase, чёрный. Это задаёт и `:root`, и более поздний блок `aspect-brand-hard` с `!important`. Знак рубля в Roboto Condensed рисуется чёрным квадратом. Класс `.rub` в `static/css/aspect-redesign.css` переключает знак на Open Sans. Новую цену помечайте `<span class="rub">₽</span>`.

## Как сменить цвет, шрифт или кнопку

Цвет кнопки «везде» не сводится к одной переменной. `--aspect-green` красит то, что написано через `var(--aspect-green)`. Много кнопок в `static/css/aspect-redesign.css` покрашены прямо `#2A4A34` и `#1E3626` с `!important`. Там же фон `#2A4A34` у submit.

Безопасный порядок:

1. Поменять `--aspect-green` и `--aspect-green-2` в `base.html`.
2. Тем же цветом заменить `#2A4A34` / `#1E3626` в `static/css/aspect-redesign.css` и в `static/css/aspect-forms-pages.css`.
3. `theme-color` и `manifest.json` (`background_color`, `theme_color`) — отдельно, это цвет панели браузера и PWA.
4. Поднять `?v=` у изменённого CSS в `base.html`.
5. `collectstatic`, для HTML — пересборка образа.

Шрифт: ссылка Google Fonts в `base.html`, затем `font-family` в `:root` и в `aspect-brand-hard`. Второй блок побеждает, потому что у него `!important`. Менять нужно оба.

Кнопки submit ловит правило в `aspect-redesign.css` примерно такого вида: `html body button[type="submit"]:not(.aspect-search-submit):not(.icon-btn)`. У него выше специфичность, чем у класса страницы. Скругление 0 на странице входа визуально почти квадратное, но вычисленный радиус остаётся 4px из этой кнопки. Новый вид кнопки добавляйте в этот же селектор или ещё более узкий, с `!important`, и ниже по файлу.

Поля входа и регистрации принудительно подчёркнуты в `static/css/aspect-forms-pages.css`. Класс карточки `.aspect-auth` там же.

## Порядок CSS и почему правка «не применяется»

В `base.html` файлы идут так:

1. `static/css/tailwind.css`
2. `static/asset/css/custom.css`
3. `static/css/theme_update.css`
4. `static/css/mobile_app.css`
5. `static/css/aspect-brand.css`
6. `static/css/aspect-redesign.css`
7. `static/css/aspect-stage3.css`
8. `static/css/aspect-motion.css`
9. `static/css/aspect-forms-pages.css`
10. позже в body: `static/css/aspect-cinematic.css`

Правило без `!important` проигрывает более раннему правилу с `!important` при той же или большей специфичности. Ссылки серые из-за `body { color: #5A5A5A !important }` и правил `html body a`. Зелёная ссылка должна повторить `!important` и `-webkit-text-fill-color`, иначе WebKit оставит серую заливку.

`!important` уже стоит на шрифтах, кнопках, контейнере и части карточек. Новое `!important` добавляйте только когда старое правило иначе не перебить. Пример, где хватило порядка без нового флага: кнопка установки PWA на десктопе скрыта в `aspect-redesign.css` медиазапросом `min-width: 1100px` для `.aspect-pwa-install.is-ready` — он идёт после правила, которое её показывает.

Жёсткие места, о которых помнить при адаптиве:

- z-index шапки и тостов в `aspect-redesign.css` (около 200 у тостов).
- Фиксированные сетки кабинета с `min-width: 1100px` в `base_account.html`, не через Tailwind `lg`.
- Высоты кнопок и полей в пикселях внутри страничных `<style>` (`reviews.html`, `detail.html`, `basket.html`).
- `community_live.html` держит большой кусок CSS и JS прямо в шаблоне. Правка сообщества не в отдельном CSS-файле.
- Глобальные `h1–h6` становятся uppercase и чёрными. Исключения перечислены в `:not(...)` внутри `base.html`. Новый заголовок страницы, который должен остаться обычным, добавляйте в этот список, а не снимайте правило целиком.
- Курсор `aspect-cursor` на скриншоте выглядит кружком. Это не элемент страницы.
- Кэш браузера и `?v=`. Без новой метки кажется, что CSS «не задеплоился».
