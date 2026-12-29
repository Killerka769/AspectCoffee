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
            "name": "Иван", "contact": "test@example.com", "message": "Привет", "consent": "yes",
        })
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(SupportRequest.objects.count(), 1)
        ticket = SupportRequest.objects.get()
        self.assertTrue(ticket.consent_given_at)
        self.assertEqual(ticket.consent_version, "2026-12-28")

    def test_ticket_requires_consent(self):
        resp = self.client.post("/api/support/ticket/", {
            "name": "Иван", "contact": "test@example.com", "message": "Привет",
        })
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(SupportRequest.objects.count(), 0)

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


class MiniAiFaqTests(TestCase):
    """Тесты «мини-ИИ» поиска: опечатки, интенты, количество сценариев."""

    def setUp(self):
        cache.clear()

    def test_faq_count_at_least_100(self):
        self.assertGreaterEqual(FaqBotItem.objects.filter(is_active=True).count(), 100)

    def test_typo_poddezhka_opens_ticket(self):
        resp = self.client.get("/api/support/faq/?q=поддежка")
        self.assertEqual(resp.status_code, 200)
        results = resp.json().get("results", [])
        self.assertTrue(results)
        self.assertTrue(any(r.get("action") == "open_ticket" for r in results))

    def test_typo_espreso(self):
        resp = self.client.get("/api/support/faq/?q=эспресо")
        self.assertTrue(resp.json().get("results"))

    def test_intent_operator_opens_ticket(self):
        resp = self.client.get("/api/support/faq/?q=связи с оператором")
        results = resp.json().get("results", [])
        self.assertTrue(any(r.get("action") == "open_ticket" for r in results))

    def test_intent_track(self):
        resp = self.client.get("/api/support/faq/?q=где моя посылка")
        results = resp.json().get("results", [])
        self.assertTrue(any(r.get("action") == "open_track" for r in results))

    def test_fallback_has_suggestions(self):
        resp = self.client.get("/api/support/faq/?q=кщшгнекщшг")
        data = resp.json()
        self.assertTrue(data.get("fallback"))
        self.assertIn("suggestions", data)

    def test_greeting_single_answer_no_action_mix(self):
        resp = self.client.get("/api/support/faq/?q=Привет")
        data = resp.json()
        results = data.get("results", [])
        self.assertTrue(results)
        self.assertEqual(results[0]["question"].lower(), "привет")
        self.assertEqual(results[0].get("action") or "", "")
        for r in results:
            self.assertEqual(r.get("action") or "", "")

    def test_single_word_does_not_match_answer_fuzzy(self):
        resp = self.client.get("/api/support/faq/?q=Привет")
        results = resp.json().get("results", [])
        self.assertFalse(any("СДЭК" in r.get("answer", "") for r in results))

    def test_track_intent_does_not_mix_ticket(self):
        resp = self.client.get("/api/support/faq/?q=где моя посылка")
        results = resp.json().get("results", [])
        self.assertTrue(any(r.get("action") == "open_track" for r in results))
        self.assertFalse(any(r.get("action") == "open_ticket" for r in results))
