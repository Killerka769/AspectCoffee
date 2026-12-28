from decimal import Decimal

from django.test import TestCase, override_settings

from apps.payments.gateway import card_binding_limit_error
from apps.payments.services import (
    apply_verified_card_binding,
    apply_verified_notification,
    credit_card_binding_compensation,
)
from apps.users.models import BonusTransaction, CardBinding, SavedCard, User


class CardBindingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="cards@example.com",
            password="Strongpass1",
        )

    def _binding(self, amount="10.00"):
        return CardBinding.objects.create(
            user=self.user,
            payment_id="card-binding-payment-1",
            amount=Decimal(amount),
            status=CardBinding.STATUS_PENDING,
        )

    def _values(self, **overrides):
        values = {
            "payment_id": "card-binding-payment-1",
            "status": "succeeded",
            "amount": Decimal("10.00"),
            "currency": "RUB",
            "user_id": str(self.user.pk),
            "service": "card_binding",
            "saved_payment_method_id": "saved-method-42",
            "payment_method_saved": True,
            "payment_method_type": "bank_card",
            "card_last4": "4242",
            "card_type": "Visa",
            "first6": "424242",
            "expiry_month": "12",
            "expiry_year": "2027",
        }
        values.update(overrides)
        return values

    def test_succeeded_binding_creates_card_and_credits_balance(self):
        self._binding()

        result = apply_verified_card_binding(self._values())

        self.assertEqual(result["reason"], "succeeded")
        card = SavedCard.objects.get(user=self.user)
        self.assertEqual(card.payment_method_id, "saved-method-42")
        self.assertEqual(card.card_last4, "4242")
        self.assertEqual(card.card_type, "Visa")
        self.assertEqual(card.expiry_month, "12")
        self.assertEqual(card.expiry_year, "2027")
        self.assertTrue(card.is_default)
        self.user.refresh_from_db()
        self.assertEqual(self.user.balance, Decimal("10.00"))

    def test_binding_is_idempotent(self):
        self._binding()
        apply_verified_card_binding(self._values())

        result = apply_verified_card_binding(self._values())

        self.assertEqual(result["reason"], "already_succeeded")
        self.assertEqual(SavedCard.objects.count(), 1)
        self.user.refresh_from_db()
        self.assertEqual(self.user.balance, Decimal("10.00"))

    def test_amount_mismatch_does_not_bind_card(self):
        self._binding()

        result = apply_verified_card_binding(self._values(amount=Decimal("1.00")))

        self.assertEqual(result["reason"], "amount_mismatch")
        self.assertEqual(SavedCard.objects.count(), 0)
        self.user.refresh_from_db()
        self.assertEqual(self.user.balance, Decimal("0.00"))

    def test_missing_binding_is_rejected(self):
        result = apply_verified_card_binding(self._values())
        self.assertEqual(result["reason"], "binding_not_found")
        self.assertEqual(SavedCard.objects.count(), 0)

    def test_method_not_saved_marks_binding_cancelled(self):
        self._binding()
        result = apply_verified_card_binding(
            self._values(payment_method_saved=False, saved_payment_method_id="")
        )
        self.assertEqual(result["reason"], "method_not_saved")
        self.assertEqual(SavedCard.objects.count(), 0)
        self.user.refresh_from_db()
        self.assertEqual(self.user.balance, Decimal("0.00"))

    def test_webhook_routes_card_binding_service(self):
        self._binding()

        result = apply_verified_notification(self._values())

        self.assertEqual(result["reason"], "succeeded")
        self.assertEqual(SavedCard.objects.count(), 1)

    def test_credit_creates_bonus_transaction(self):
        binding = self._binding()

        result = apply_verified_card_binding(self._values())

        self.assertEqual(result["reason"], "succeeded")
        self.user.refresh_from_db()
        self.assertEqual(self.user.balance, Decimal("10.00"))
        txn = BonusTransaction.objects.get(user=self.user)
        self.assertEqual(txn.type, BonusTransaction.TYPE_ADJUST)
        self.assertEqual(txn.amount, Decimal("10.00"))
        self.assertIn("привязки карты", txn.description)
        binding.refresh_from_db()
        self.assertEqual(binding.refund_status, CardBinding.REFUND_COMPENSATED)

    @override_settings(YOOKASSA_CARD_BINDING_AUTO_REFUND=True)
    def test_auto_refund_sets_pending_and_does_not_credit(self):
        self._binding()

        result = apply_verified_card_binding(self._values())

        self.assertEqual(result["reason"], "succeeded")
        self.user.refresh_from_db()
        self.assertEqual(self.user.balance, Decimal("0.00"))
        self.assertEqual(BonusTransaction.objects.count(), 0)
        binding = CardBinding.objects.get(payment_id="card-binding-payment-1")
        self.assertEqual(binding.refund_status, CardBinding.REFUND_PENDING)

    def test_compensation_fallback_credits_balance(self):
        binding = self._binding()

        result = credit_card_binding_compensation(binding.pk)

        self.assertEqual(result["status"], "compensated")
        self.user.refresh_from_db()
        self.assertEqual(self.user.balance, Decimal("10.00"))
        txn = BonusTransaction.objects.get(user=self.user)
        self.assertEqual(txn.type, BonusTransaction.TYPE_ADJUST)
        self.assertIn("Компенсация проверки привязки карты", txn.description)
        binding.refresh_from_db()
        self.assertEqual(binding.refund_status, CardBinding.REFUND_COMPENSATED)

    def test_compensation_is_idempotent(self):
        binding = self._binding()
        credit_card_binding_compensation(binding.pk)

        result = credit_card_binding_compensation(binding.pk)

        self.assertEqual(result["status"], "already_compensated")
        self.user.refresh_from_db()
        self.assertEqual(self.user.balance, Decimal("10.00"))
        self.assertEqual(BonusTransaction.objects.count(), 1)

    def test_card_limit_blocks_more_than_4_cards(self):
        for i in range(4):
            SavedCard.objects.create(
                user=self.user,
                payment_method_id=f"saved-method-{i}",
                card_last4="4242",
            )

        error = card_binding_limit_error(self.user)

        self.assertIn("не более 4 карт", error)

    def test_repeated_binding_within_30_days_refunds_instead_of_credit(self):
        binding = self._binding()
        BonusTransaction.objects.create(
            user=self.user,
            type=BonusTransaction.TYPE_ADJUST,
            amount=Decimal("10.00"),
            description="Зачисление проверочной суммы привязки карты",
        )

        result = apply_verified_card_binding(self._values())

        self.assertEqual(result["reason"], "succeeded")
        self.user.refresh_from_db()
        self.assertEqual(self.user.balance, Decimal("0.00"))
        binding.refresh_from_db()
        self.assertEqual(binding.refund_status, CardBinding.REFUND_PENDING)
