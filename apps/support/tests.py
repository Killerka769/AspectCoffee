from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase

from apps.orders.models import Order
from apps.support.models import FaqBotItem, SupportRequest
from apps.users.models import User


class SupportApiTests(TestCase):
    def setUp(self):
        cache.clear()
        FaqBotItem.objects.create(
            question="Как работает доставка СДЭК?", keywords="сдэк, доставка",
            answer="Отправляем через СДЭК.", is_featured=True, order=0,
        )
        FaqBotItem.objects.create(
            question="Какой помол выбрать?", keywords="помол, зёрна",
            answer="Мелкий для турки.", is_active=False, order=1,
        )

    def test_faq_featured(self):
        resp = self.client.get("/api/support/faq/")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["featured"])

    def test_faq_search_matches(self):
        resp = self.client.get("/api/support/faq/?q=доставка")
        self.assertTrue(any("СДЭК" in r["answer"] for r in resp.json()["results"]))

    def test_faq_search_excludes_inactive(self):
        FaqBotItem.objects.create(
            question="Уникальный вопрос", keywords="единорог123", answer="Ответ", is_active=False,
        )
        resp = self.client.get("/api/support/faq/?q=единорог123")
        self.assertEqual(len(resp.json()["results"]), 0)

    def test_ticket_requires_fields(self):
        resp = self.client.post("/api/support/ticket/", {"name": "Иван"})
        self.assertEqual(resp.status_code, 400)

    def test_ticket_honeypot(self):
        resp = self.client.post("/api/support/ticket/", {
            "name": "Иван", "contact": "test@example.com", "message": "hi", "website": "spam",
        })
        self.assertEqual(resp.json(), {"ok": True})
        self.assertEqual(SupportRequest.objects.count(), 0)

    def test_ticket_created(self):
        resp = self.client.post("/api/support/ticket/", {
            "name": "Иван", "contact": "test@example.com", "message": "Привет",
        })
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(SupportRequest.objects.count(), 1)

    def test_track_api_by_tracking_number(self):
        user = User.objects.create_user(email="b@example.com", phone="+79991112233", password="x")
        order = Order.objects.create(
            user=user, delivery_type=Order.DELIVERY_PICKUP, payment_method=Order.PAYMENT_CARD,
            contact_phone="+79991112233", tracking_number="T123", total_amount=Decimal("100.00"),
        )
        resp = self.client.get("/api/support/track/", {"tracking_number": "T123"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["tracking_number"], "T123")

    def test_track_api_not_found(self):
        resp = self.client.get("/api/support/track/", {"tracking_number": "NOPE"})
        self.assertEqual(resp.status_code, 404)
