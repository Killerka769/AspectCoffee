from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.catalog.models import Product, ProductVariant
from apps.orders.models import Cart, CartItem, Order, PromoCode
from apps.payments.gateway import amount_payload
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
    PartnerPromoCode,
    ReferralAttribution,
    ReferralClick,
    ReferralLink,
)
from .services import (
    buyer_discount_amount,
    create_order_commission,
    get_effective_buyer_discount,
    on_order_paid,
    on_order_refunded,
)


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

class ReferralBuyerDiscountTests(TestCase):
    """Реальная скидка покупателя по реферальной ссылке и партнёрскому промокоду."""

    def _make_partner(self, email="partner@example.com", phone="+79990000001"):
        user = User.objects.create_user(email=email, password="Strongpass1", phone=phone)
        return Partner.objects.create(user=user, role=PARTNER_ROLE_BLOGGER)

    def _make_buyer(self, email="buyer@example.com", phone="+79990000002"):
        return User.objects.create_user(email=email, password="Strongpass1", phone=phone)

    def _make_variant(self, price="1000.00", weight=1000):
        product = Product.objects.create(name="Кофе", slug="coffee-1")
        return ProductVariant.objects.create(
            product=product, weight=weight, price=Decimal(price), stock_qty=10,
        )

    def _make_cart(self, user=None, variant=None, qty=1):
        cart = Cart.objects.create(user=user)
        CartItem.objects.create(cart=cart, variant=variant or self._make_variant(), qty=qty)
        return cart

    def _req_with_session(self, client, user):
        return SimpleNamespace(session=client.session, COOKIES={}, user=user)

    def test_buyer_discount_applies_by_referral_link(self):
        partner = self._make_partner()
        link = ReferralLink.objects.create(partner=partner, name="Месяц кофе", slug="bno", target_url="/catalog/")
        self.client.get(reverse("partners:referral_landing", args=["bno"]))
        self.assertIn("partners_referral", self.client.session)

        buyer = self._make_buyer()
        variant = self._make_variant()
        cart = self._make_cart(user=buyer, variant=variant)
        request = self._req_with_session(self.client, buyer)

        percent = get_effective_buyer_discount(request=request, user=buyer, cart_or_order=cart)
        self.assertEqual(percent, GlobalReferralSettings.load().buyer_discount_percent or 5)
        self.assertEqual(buyer_discount_amount(cart.subtotal, percent), Decimal("50.00"))
        self.assertIsNotNone(link)

    def test_buyer_discount_applies_by_partner_promo_code(self):
        partner = self._make_partner()
        partner.buyer_discount_percent = 7
        partner.save(update_fields=["buyer_discount_percent"])

        now = timezone.now()
        promo = PromoCode.objects.create(
            code="PARTNERFREE",
            discount_type=PromoCode.DISCOUNT_PERCENT,
            discount_value=Decimal("0"),
            valid_from=now - timedelta(days=1),
            valid_to=now + timedelta(days=365),
        )
        PartnerPromoCode.objects.create(partner=partner, promo_code=promo, is_active=True)

        buyer = self._make_buyer()
        cart = self._make_cart(user=buyer)
        cart.promo_code = promo
        cart.save(update_fields=["promo_code"])

        percent = get_effective_buyer_discount(request=None, user=buyer, cart_or_order=cart)
        self.assertEqual(percent, 7)

    def test_self_purchase_does_not_get_discount_by_user(self):
        partner = self._make_partner()
        ReferralAttribution.objects.create(user=partner.user, partner=partner)
        cart = self._make_cart(user=partner.user)

        percent = get_effective_buyer_discount(request=None, user=partner.user, cart_or_order=cart)
        self.assertEqual(percent, 0)

    def test_self_purchase_does_not_get_discount_by_contacts(self):
        partner = self._make_partner(email="partner@example.com", phone="+79990000001")
        buyer = self._make_buyer(email="other@example.com", phone="+79990000002")
        ReferralAttribution.objects.create(user=buyer, partner=partner)
        cart = self._make_cart(user=buyer)
        cart._buyer_email = "partner@example.com"
        cart._buyer_phone = "+79990000001"

        percent = get_effective_buyer_discount(request=None, user=buyer, cart_or_order=cart)
        self.assertEqual(percent, 0)

    def test_checkout_and_commission_use_discounted_total(self):
        partner = self._make_partner()
        partner.reward_type = "percent"
        partner.reward_percent = Decimal("10.00")
        partner.save(update_fields=["reward_type", "reward_percent"])

        buyer = self._make_buyer()
        ReferralAttribution.objects.create(user=buyer, partner=partner)

        variant = self._make_variant(price="1000.00", weight=1000)
        cart = self._make_cart(user=buyer, variant=variant)

        from apps.orders.checkout_service import CheckoutService

        request = SimpleNamespace(
            session=self.client.session,
            COOKIES={},
            user=buyer,
        )
        data = {
            "delivery_type": Order.DELIVERY_PICKUP,
            "payment_method": Order.PAYMENT_CARD,
            "first_name": "Иван",
            "last_name": "Петров",
            "phone": "+79990000002",
            "email": "buyer@example.com",
            "phone_code": "+7",
        }
        order = CheckoutService(request).place_order(data, order_user=buyer)

        self.assertEqual(order.total_amount, Decimal("950.00"))
        self.assertEqual(order.referral_discount_percent, 5)
        self.assertEqual(order.referral_discount_amount, Decimal("50.00"))
        self.assertEqual(amount_payload(order.total_amount)["value"], "950.00")

        commission = create_order_commission(order, request=request)
        self.assertIsNotNone(commission)
        self.assertEqual(commission.commission_amount, Decimal("95.00"))
        self.assertEqual(commission.order_amount, Decimal("950.00"))

