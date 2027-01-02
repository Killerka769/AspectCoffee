from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.orders.models import Order
from apps.users.models import User

from .models import (
    COMMISSION_APPROVED,
    COMMISSION_CANCELLED,
    COMMISSION_PENDING,
    PARTNER_ROLE_BLOGGER,
    ContractAcceptance,
    GlobalReferralSettings,
    Partner,
    PartnerCommission,
    PartnerContract,
    ReferralAttribution,
    ReferralClick,
    ReferralLink,
)
from .services import create_order_commission, on_order_paid, on_order_refunded


class PartnerCycleTests(TestCase):
    def _make_partner(self, email="partner@example.com"):
        user = User.objects.create_user(email=email, password="Strongpass1")
        return Partner.objects.create(user=user, role=PARTNER_ROLE_BLOGGER)

    def _make_order(self, user, total="1000.00"):
        return Order.objects.create(
            user=user,
            delivery_type=Order.DELIVERY_PICKUP,
            payment_method=Order.PAYMENT_CARD,
            total_amount=Decimal(total),
        )

    def test_referral_landing_records_click_and_cookie(self):
        partner = self._make_partner()
        link = ReferralLink.objects.create(partner=partner, name="hello", slug="hello", target_url="/catalog/")
        resp = self.client.get(reverse("partners:referral_landing", args=["hello"]))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp["Location"], "/catalog/")
        self.assertTrue(ReferralClick.objects.filter(link=link).exists())
        self.assertIn("partners_referral", self.client.session)

    def test_web_register_creates_attribution_from_cookie(self):
        partner = self._make_partner()
        ReferralLink.objects.create(partner=partner, name="hello", slug="hello", target_url="/catalog/")
        self.client.get(reverse("partners:referral_landing", args=["hello"]))
        resp = self.client.post("/register/", {
            "full_name": "Иван Петров",
            "email": "buyer@example.com",
            "password": "Strongpass1",
            "password2": "Strongpass1",
            "phone": "+79990000001",
            "phone_code": "+7",
            "agree_terms": "on",
        })
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(
            ReferralAttribution.objects.filter(
                user__email="buyer@example.com", partner=partner,
            ).exists()
        )

    def test_commission_pending_then_approved_then_refunded(self):
        partner = self._make_partner()
        buyer = User.objects.create_user(email="buyer@example.com", password="Strongpass1")
        ReferralAttribution.objects.create(user=buyer, partner=partner)
        order = self._make_order(buyer)

        commission = create_order_commission(order)
        self.assertIsNotNone(commission)
        self.assertEqual(commission.status, COMMISSION_PENDING)
        self.assertGreater(commission.commission_amount, 0)

        on_order_paid(order)
        commission.refresh_from_db()
        self.assertEqual(commission.status, COMMISSION_APPROVED)

        on_order_refunded(order)
        commission.refresh_from_db()
        self.assertEqual(commission.status, COMMISSION_CANCELLED)

    def test_self_purchase_is_blocked_by_email(self):
        partner = self._make_partner()
        buyer = User.objects.create_user(email="buyer@example.com", password="Strongpass1")
        ReferralAttribution.objects.create(user=buyer, partner=partner)
        order = self._make_order(buyer)
        order.contact_email = partner.user.email
        order.save(update_fields=["contact_email"])
        commission = create_order_commission(order)
        self.assertEqual(commission.status, COMMISSION_CANCELLED)
        self.assertIn("email", commission.block_reason)

    def test_contract_version_change_requires_reaccept(self):
        partner = self._make_partner()
        contract = PartnerContract.objects.create(
            title="Договор", version="1", require_reaccept=True, file="x.pdf",
        )
        partner.contract = contract
        partner.save(update_fields=["contract"])
        self.assertTrue(partner.needs_contract_reaccept())

        ContractAcceptance.objects.create(
            user=partner.user, contract=contract, full_name="Тест",
            contract_version=contract.version, file_sha256=contract.file_sha256,
        )
        self.assertFalse(partner.needs_contract_reaccept())

        contract.version = "2"
        contract.save(update_fields=["version"])
        partner.refresh_from_db()
        self.assertTrue(partner.needs_contract_reaccept())

    def test_min_order_amount_blocks_commission(self):
        partner = self._make_partner()
        GlobalReferralSettings.load()
        s = GlobalReferralSettings.load()
        s.min_order_amount = Decimal("2000.00")
        s.save(update_fields=["min_order_amount"])
        buyer = User.objects.create_user(email="buyer2@example.com", password="Strongpass1")
        ReferralAttribution.objects.create(user=buyer, partner=partner)
        order = self._make_order(buyer, total="500.00")
        commission = create_order_commission(order)
        self.assertEqual(commission.status, COMMISSION_CANCELLED)
