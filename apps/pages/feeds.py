"""Товарные фиды для Яндекс Бизнеса (YML) и Google Merchant Center (XML).

Оба фида отдают валидный XML с заголовком ``application/xml; charset=utf-8``
и строятся исключительно из опубликованных товаров и активных категорий.

Правила, которые здесь соблюдаются:
* Яндекс Бизнес — описание очищается от телефонов, ссылок и email;
* Google Merchant Center — наличие отдаётся через ``in_stock``/``out_of_stock``;
* цена — минимальная среди активных фасовок (или вариантов для старых товаров);
* фото — главное изображение товара с абсолютным URL.
"""

import re

from django.utils import timezone
from django.utils.html import strip_tags
from django.http import HttpResponse

from apps.catalog.models import Category, Product

XML_CONTENT_TYPE = "application/xml; charset=utf-8"

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_PHONE_RE = re.compile(
    r"(?:\+?[78])[\s\-()]*\d{3}[\s\-()]*\d{3}[\s\-()]*\d{2}[\s\-()]*\d{2}"
)
_WHITESPACE_RE = re.compile(r"\s{2,}")


def _abs(request, path_or_url):
    """Абсолютный URL для относительного пути (или оставляет абсолютный как есть)."""
    value = (path_or_url or "").strip()
    if not value:
        return ""
    if value.startswith(("http://", "https://")):
        return value
    return request.build_absolute_uri(value)


def _xml_escape(value):
    from xml.sax.saxutils import escape
    return escape(str(value or ""))


def _min_price(product):
    """Минимальная положительная цена среди активных фасовок/вариантов."""
    prices = [p.price for p in product.packagings.all() if p.price and p.price > 0]
    if not prices:
        prices = [v.price for v in product.variants.all() if v.price and v.price > 0]
    if not prices:
        return None
    return min(prices)


def _primary_image_url(product):
    image = getattr(product, "primary_image", None)
    if not image or not getattr(image, "name", None):
        return ""
    try:
        return image.url
    except (ValueError, OSError):
        return ""


def _clean_description(text):
    """Чистое текстовое описание для фида (без HTML, телефонов, ссылок и email)."""
    text = strip_tags(str(text or ""))
    text = _EMAIL_RE.sub("", text)
    text = _URL_RE.sub("", text)
    text = _PHONE_RE.sub("", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    return text


def _product_description(product):
    """Краткое описание, пригодное для фидов (без запрещённых контактов)."""
    description = _clean_description(
        product.short_description
        or product.seo_description
        or product.name
    )
    return description or product.name




def yandex_business_feed(request):
    """YML-фид (`/feeds/yandex-business.yml`) для Яндекс Бизнеса.

    Содержит все активные категории и товары в наличии с ценой > 0.
    """
    categories = _feed_categories()
    products = [
        p for p in _feed_products()
        if p.in_stock and (_min_price(p) is not None)
    ]

    now = timezone.now().strftime("%Y-%m-%d %H:%M")

    lines = ['<?xml version="1.0" encoding="UTF-8"?>']
    lines.append(f'<yml_catalog date="{now}">')
    lines.append("  <shop>")
    lines.append("    <name>Aspect Coffee</name>")
    lines.append("    <company>Aspect Coffee</company>")
    lines.append("    <url>https://aspectcoffee.ru/</url>")
    lines.append("    <platform>aspectcoffee</platform>")
    lines.append('    <currencies><currency id="RUB" rate="1"/></currencies>')
    lines.append("    <categories>")
    for category in categories:
        parent_id = f' parentId="{category.parent_id}"' if category.parent_id else ""
        lines.append(
            f'      <category id="{category.id}"{parent_id}>{_xml_escape(category.name)}</category>'
        )
    lines.append("    </categories>")
    lines.append("    <offers>")
    for product in products:
        price = _min_price(product)
        image_url = _abs(request, _primary_image_url(product))
        offer_id = f"A{product.id}"
        lines.append(f'      <offer id="{offer_id}" available="true">')
        lines.append(f"        <name>{_xml_escape(product.name)}</name>")
        lines.append(
            f"        <url>{_xml_escape(request.build_absolute_uri(product.get_absolute_url()))}</url>"
        )
        lines.append(f"        <price>{price:.2f}</price>")
        lines.append("        <currencyId>RUB</currencyId>")
        if product.category_id:
            lines.append(f"        <categoryId>{product.category_id}</categoryId>")
        if image_url:
            lines.append(f"        <picture>{_xml_escape(image_url)}</picture>")
        lines.append(
            f"        <description>{_xml_escape(_product_description(product))}</description>"
        )
        lines.append("      </offer>")
    lines.append("    </offers>")
    lines.append("  </shop>")
    lines.append("</yml_catalog>")

    return HttpResponse("\n".join(lines), content_type=XML_CONTENT_TYPE)

def _feed_categories():
    return list(Category.objects.filter(is_active=True).order_by("order", "id"))


def _feed_products():
    return list(
        Product.objects.filter(is_active=True)
        .select_related("category")
        .prefetch_related("packagings", "variants", "images")
        .order_by("id")
    )


def google_merchant_feed(request):
    """RSS 2.0 / XML-фид (`/feeds/google-merchant.xml`) для Google Merchant Center."""
    products = _feed_products()

    lines = ['<?xml version="1.0" encoding="UTF-8"?>']
    lines.append('<rss xmlns:g="http://base.google.com/ns/1.0" version="2.0">')
    lines.append("  <channel>")
    lines.append("    <title>Aspect Coffee</title>")
    lines.append("    <link>https://aspectcoffee.ru/</link>")
    lines.append("    <description>Свежеобжаренный спешалти-кофе с доставкой по России</description>")
    for product in products:
        price = _min_price(product)
        availability = "in_stock" if product.in_stock else "out_of_stock"
        image_url = _abs(request, _primary_image_url(product))
        link = request.build_absolute_uri(product.get_absolute_url())
        lines.append("    <item>")
        lines.append(f"      <g:id>{_xml_escape(product.slug)}</g:id>")
        lines.append(f"      <g:title>{_xml_escape(product.name)}</g:title>")
        lines.append(f"      <g:description>{_xml_escape(_product_description(product))}</g:description>")
        lines.append(f"      <g:link>{_xml_escape(link)}</g:link>")
        if image_url:
            lines.append(f"      <g:image_link>{_xml_escape(image_url)}</g:image_link>")
        lines.append(f"      <g:availability>{availability}</g:availability>")
        if price is not None:
            lines.append(f"      <g:price>{price:.2f} RUB</g:price>")
        lines.append("      <g:brand>Aspect Coffee</g:brand>")
        lines.append("      <g:condition>new</g:condition>")
        lines.append("    </item>")
    lines.append("  </channel>")
    lines.append("</rss>")

    return HttpResponse("\n".join(lines), content_type=XML_CONTENT_TYPE)
