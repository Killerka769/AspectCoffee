"""Автотесты SEO: robots.txt, sitemap.xml, JSON-LD и товарные фиды."""

import re
import xml.etree.ElementTree as ET

import pytest
from django.urls import reverse

from apps.catalog.models import Category, Product, ProductPackaging, ProductVariant
from apps.blog.models import BlogPost


@pytest.fixture
def category(db):
    return Category.objects.create(name="Кофе", slug="kofe", is_active=True)


@pytest.fixture
def product(db, category):
    product = Product.objects.create(
        name="Эфиопия Иргачиффе",
        slug="ethiopia-yirgacheffe",
        category=category,
        short_description="Свежеобжаренный кофе из Эфиопии с доставкой по России.",
        is_active=True,
        in_stock=True,
    )
    packaging = ProductPackaging.objects.create(
        product=product, weight=250, price=790, is_active=True,
    )
    ProductVariant.objects.create(
        product=product, packaging=packaging, weight=250, price=790, stock_qty=10,
    )
    return product


@pytest.fixture
def article(db):
    return BlogPost.objects.create(
        title="Как выбрать кофе",
        slug="kak-vybrat-kofe",
        short_description="Гид по выбору свежеобжаренного кофе.",
        content="<p>Текст статьи</p>",
        is_published=True,
    )


# ---------------------------------------------------------------- robots.txt

@pytest.mark.django_db
def test_robots_txt(client):
    response = client.get("/robots.txt")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/plain")

    body = response.content.decode("utf-8")
    assert "Sitemap: https://aspectcoffee.ru/sitemap.xml" in body
    for blocked in ["/admin/", "/account/", "/basket/", "/orders/", "/api/"]:
        assert f"Disallow: {blocked}" in body
    assert "Allow: /" in body
    assert "Allow: /feeds/" in body


# ---------------------------------------------------------------- sitemap.xml

@pytest.mark.django_db
def test_sitemap_xml(client, category, product, article):
    response = client.get("/sitemap.xml")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/xml")

    body = response.content.decode("utf-8")

    # Главная и каталог
    assert "/</loc>" in body or "<loc>" in body
    for path in (
        "/catalog/", "/coffee/", "/delivery/", "/payment/", "/contacts/",
        "/privacy/", "/pd-consent/", "/offer/", "/cookies/",
    ):
        assert path in body

    # Товар и статья с lastmod
    assert "/coffee/ethiopia-yirgacheffe/" in body
    assert "/blog/kak-vybrat-kofe/" in body
    assert "<lastmod>" in body

    # В sitemap не должно быть GET-параметров
    locs = re.findall(r"<loc>(.*?)</loc>", body)
    assert locs, "sitemap должен содержать <loc>"
    for loc in locs:
        assert "?" not in loc, f"URL с GET-параметрами в sitemap: {loc}"


# ---------------------------------------------------------------- JSON-LD

@pytest.mark.django_db
def test_homepage_json_ld(client, category, product):
    response = client.get("/")
    assert response.status_code == 200
    body = response.content.decode("utf-8")
    assert '"@type": "Organization"' in body
    assert '"@type": "WebSite"' in body


@pytest.mark.django_db
def test_product_json_ld(client, product):
    url = reverse("catalog:coffee_detail", kwargs={"slug": product.slug})
    response = client.get(url)
    assert response.status_code == 200
    body = response.content.decode("utf-8")
    assert '"@type": "Product"' in body
    assert '"@type": "Offer"' in body
    assert '"priceCurrency": "RUB"' in body
    assert '"@type": "BreadcrumbList"' in body


@pytest.mark.django_db
def test_article_json_ld(client, article):
    url = reverse("blog:detail", kwargs={"slug": article.slug})
    response = client.get(url)
    assert response.status_code == 200
    body = response.content.decode("utf-8")
    assert '"@type": "Article"' in body


@pytest.mark.django_db
def test_info_pages_render_with_canonical(client):
    for path in ("/delivery/", "/payment/", "/contacts/"):
        response = client.get(path)
        assert response.status_code == 200, path
        body = response.content.decode("utf-8")
        assert '<link rel="canonical"' in body


@pytest.mark.django_db
def test_canonical_without_query(client, product):
    url = reverse("catalog:coffee_detail", kwargs={"slug": product.slug})
    response = client.get(url)
    assert response.status_code == 200
    body = response.content.decode("utf-8")
    match = re.search(r'<link rel="canonical" href="([^"]+)"', body)
    assert match is not None
    assert "?" not in match.group(1)


# ---------------------------------------------------------------- фиды

@pytest.mark.django_db
def test_yandex_business_feed(client, category, product):
    response = client.get("/feeds/yandex-business.yml")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/xml")
    assert "charset=utf-8" in response["Content-Type"]

    root = ET.fromstring(response.content)
    assert root.tag == "yml_catalog"
    assert root.find("shop") is not None

    body = response.content.decode("utf-8")
    assert "<name>Aspect Coffee</name>" in body
    assert "<currencyId>RUB</currencyId>" in body
    assert "ethiopia-yirgacheffe" in body
    assert "<price>790.00</price>" in body


@pytest.mark.django_db
def test_google_merchant_feed(client, category, product):
    response = client.get("/feeds/google-merchant.xml")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/xml")
    assert "charset=utf-8" in response["Content-Type"]

    root = ET.fromstring(response.content)
    assert root.tag == "rss"
    assert root.find("channel") is not None

    body = response.content.decode("utf-8")
    assert "xmlns:g=\"http://base.google.com/ns/1.0\"" in body
    assert "<g:id>ethiopia-yirgacheffe</g:id>" in body
    assert "<g:availability>in_stock</g:availability>" in body
    assert "<g:price>790.00 RUB</g:price>" in body
    assert "<g:brand>Aspect Coffee</g:brand>" in body
    assert "<g:condition>new</g:condition>" in body
