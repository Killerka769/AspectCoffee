from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.test import TestCase

from apps.catalog.models import Product, ProductVariant, SiteSettings
from apps.orders.models import Cart, CartItem, Order
from apps.payments.gateway import create_saved_card_payment
from apps.users.models import SavedCard, User


class CheckoutPaymentConsentTests(TestCase):
    def setUp(self):
        self.site_settings = SiteSettings.load()
        self.site_settings.enable_pickup = True
        self.site_settings.save(update_fields=["enable_pickup"])
        self.product = Product.objects.create(name="Тестовый сорт", slug="test-sort")
        self.variant = ProductVariant.objects.create(
            product=self.product, weight=250, price=Decimal("500.00"), stock_qty=10,
        )
        self.user = User.objects.create_user(
            email="buyer@example.com", password="Strongpass1", phone="+79991112233",
        )

    def _user_cart(self, user):
        cart, _ = Cart.objects.get_or_create(user=user)
        CartItem.objects.create(cart=cart, variant=self.variant, qty=1)
        return cart

    def _checkout_data(self, **overrides):
        data = {
            "action": "checkout",
            "full_name": "Иван Иванов",
            "phone": "9991112233",
            "phone_code": "+7",
            "email": "buyer@example.com",
            "agree_terms": "on",
            "pd_consent": "on",
            "delivery_type": Order.DELIVERY_PICKUP,
            "payment_method": Order.PAYMENT_CARD,
        }
        data.update(overrides)
        return data

    def _post_checkout(self, data):
        with (
            patch("apps.orders.tasks.send_order_confirmation.delay"),
            patch("apps.orders.tasks.send_admin_order_notification.delay"),
        ):
            return self.client.post("/basket/", data, HTTP_X_REQUESTED_WITH="XMLHttpRequest")

    def test_checkout_requires_both_consent_flags(self):
        self._user_cart(self.user)
        self.client.force_login(self.user)
        with patch("apps.payments.gateway.create_order_redirect_payment") as mock_payment:
            mock_payment.return_value = MagicMock(confirmation_url="https://conf")
            response = self._post_checkout(self._checkout_data(pd_consent=""))
        self.assertEqual(response.status_code, 400)
        self.assertIn("согласие", response.json()["error"])

    def test_checkout_rejects_foreign_saved_card(self):
        self._user_cart(self.user)
        self.client.force_login(self.user)
        other = User.objects.create_user(email="other@example.com", password="Strongpass1")
        SavedCard.objects.create(user=other, payment_method_id="other-card-1", card_last4="4242")

        with patch("apps.payments.gateway.create_saved_card_payment") as mock_saved, \
             patch("apps.payments.gateway.create_order_redirect_payment"):
            response = self._post_checkout(self._checkout_data(saved_card_id="other-card-1"))

        self.assertEqual(response.status_code, 400)
        self.assertIn("карта", response.json()["error"])
        mock_saved.assert_not_called()
        self.assertFalse(Order.objects.exists())

    @patch("apps.payments.gateway.configure_client")
    def test_create_saved_card_payment_passes_payment_method_id(self, mock_configure):
        mock_yookassa = MagicMock()
        remote = MagicMock()
        remote.id = "pay-1"
        remote.confirmation = None
        mock_yookassa.Payment.create.return_value = remote
        mock_configure.return_value = mock_yookassa

        order = Order.objects.create(
            user=self.user,
            delivery_type=Order.DELIVERY_PICKUP,
            payment_method=Order.PAYMENT_CARD,
            total_amount=Decimal("500.00"),
            contact_email="buyer@example.com",
        )

        create_saved_card_payment(order, "saved-method-1", "https://return")

        payload = mock_yookassa.Payment.create.call_args[0][0]
        self.assertEqual(payload["payment_method_id"], "saved-method-1")
        self.assertEqual(payload["amount"]["value"], "500.00")
        self.assertIn("receipt", payload)
