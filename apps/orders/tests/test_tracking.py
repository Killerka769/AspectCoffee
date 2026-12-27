from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.orders.models import Order
from apps.orders.tracking import get_order_tracking_info, get_tracking_url, resolve_carrier
from apps.users.models import User


class OrderTrackingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="buyer@example.com", phone="+79991112233", password="Strongpass1"
        )
        self.order = Order.objects.create(
            user=self.user,
            delivery_type=Order.DELIVERY_CDEK_DOOR,
            payment_method=Order.PAYMENT_CARD,
            contact_phone="+79991112233",
            contact_email="buyer@example.com",
            tracking_number="TRACK123",
            carrier="cdek",
            total_amount=Decimal("2600.00"),
        )

    # --- поиск и валидация доступа ---
    def test_track_by_tracking_number(self):
        response = self.client.get(reverse("orders:track_order"), {"tracking_number": "TRACK123"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "TRACK123")

    def test_track_by_cdek_track_number(self):
        order = Order.objects.create(
            user=self.user, delivery_type=Order.DELIVERY_CDEK_DOOR,
            payment_method=Order.PAYMENT_CARD, contact_phone="+79991112233",
            cdek_track_number="CDEK9988", total_amount=Decimal("1000.00"),
        )
        response = self.client.get(reverse("orders:track_order"), {"tracking_number": "CDEK9988"})
        self.assertContains(response, "CDEK9988")

    def test_track_by_order_number_and_email(self):
        response = self.client.get(reverse("orders:track_order"), {
            "order_number": str(self.order.pk), "contact": "buyer@example.com",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "TRACK123")

    def test_track_by_order_number_and_phone(self):
        response = self.client.get(reverse("orders:track_order"), {
            "order_number": str(self.order.pk), "contact": "+7 999 111 22 33",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "TRACK123")

    def test_order_number_requires_contact(self):
        response = self.client.get(reverse("orders:track_order"), {
            "order_number": str(self.order.pk),
        })
        self.assertContains(response, "Укажите телефон или email")

    def test_wrong_email_does_not_open_order(self):
        response = self.client.get(reverse("orders:track_order"), {
            "order_number": str(self.order.pk), "contact": "stranger@example.com",
        })
        self.assertNotContains(response, "TRACK123")
        self.assertContains(response, "Заказ не найден")

    def test_wrong_phone_does_not_open_order(self):
        response = self.client.get(reverse("orders:track_order"), {
            "order_number": str(self.order.pk), "contact": "+7 000 000 00 00",
        })
        self.assertNotContains(response, "TRACK123")

    def test_unknown_tracking_number(self):
        response = self.client.get(reverse("orders:track_order"), {"tracking_number": "NOPE"})
        self.assertContains(response, "не найден")

    # --- ссылки перевозчиков ---
    def test_cdek_tracking_url(self):
        self.assertEqual(get_tracking_url("cdek", "12345"), "https://www.cdek.ru/ru/tracking?order_id=12345")

    def test_pochta_tracking_url(self):
        self.assertEqual(get_tracking_url("pochta", "RA123456789RU"), "https://www.pochta.ru/tracking#RA123456789RU")

    def test_empty_tracking_url(self):
        self.assertEqual(get_tracking_url("cdek", ""), "")

    # --- определение перевозчика ---
    def test_resolve_carrier_from_delivery_type(self):
        order = Order.objects.create(
            user=self.user, delivery_type=Order.DELIVERY_CDEK_PVZ,
            payment_method=Order.PAYMENT_CARD, total_amount=Decimal("1000.00"),
        )
        self.assertEqual(resolve_carrier(order), "cdek")

    def test_resolve_carrier_explicit(self):
        order = Order.objects.create(
            user=self.user, delivery_type=Order.DELIVERY_PICKUP, carrier="pochta",
            tracking_number="RA123", payment_method=Order.PAYMENT_CARD,
            total_amount=Decimal("1000.00"),
        )
        self.assertEqual(resolve_carrier(order), "pochta")

    # --- кэширование статусов ---
    def test_tracking_info_cached(self):
        cache.clear()
        with patch("apps.orders.tracking._fetch_cdek", return_value=None) as mock_fetch:
            get_order_tracking_info(self.order)
            get_order_tracking_info(self.order)
        self.assertEqual(mock_fetch.call_count, 1)

    # --- статусы СДЭК ---
    def test_cdek_status_history_and_number(self):
        order = Order.objects.create(
            user=self.user, delivery_type=Order.DELIVERY_CDEK_DOOR,
            payment_method=Order.PAYMENT_CARD, total_amount=Decimal("1000.00"),
            cdek_order_uuid="11111111-1111-1111-1111-111111111111", carrier="cdek",
        )
        cache.clear()
        with patch("apps.orders.tracking._fetch_cdek", return_value={
            "statuses": [
                {"name": "Создан", "code": "Создан", "city": "Москва", "date_time": "2026-12-27T10:00:00+0300"},
                {"name": "В пути", "code": "В пути", "city": "Казань", "date_time": "2026-12-28T10:00:00+0300"},
            ],
            "cdek_number": "CDEK123",
        }):
            info = get_order_tracking_info(order)
        self.assertEqual(info["tracking_number"], "CDEK123")
        self.assertEqual(len(info["status_history"]), 2)
        self.assertEqual(info["current_stage"], "in_transit")
