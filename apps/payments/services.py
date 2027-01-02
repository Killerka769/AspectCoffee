import logging
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.orders.models import Order

from .models import Payment


logger = logging.getLogger(__name__)


def payment_expires_at(payment):
    """Return the local deadline for completing a redirect payment."""
    from apps.catalog.models import SiteSettings

    timeout_minutes = SiteSettings.load().payment_timeout_minutes or 10
    return payment.created_at + timedelta(minutes=timeout_minutes)


def order_payment_context(order):
    """Build one authoritative payment-resume state for all order screens."""
    context = {
        "payment": None,
        "payment_unpaid": False,
        "payment_pending": False,
        "payment_failed": False,
        "payment_expired": False,
        "payment_can_resume": False,
        "payment_expires_at": None,
        "payment_remaining_seconds": 0,
    }
    if order.payment_method not in (Order.PAYMENT_CARD, Order.PAYMENT_SBP):
        return context
    context["payment_unpaid"] = order.payment_status != Order.PAYMENT_STATUS_PAID

    try:
        payment = order.payment
    except Payment.DoesNotExist:
        return context

    expires_at = payment_expires_at(payment)
    remaining_seconds = max(0, int((expires_at - timezone.now()).total_seconds()))
    pending = (
        order.payment_status == Order.PAYMENT_STATUS_PENDING
        and payment.status == Payment.STATUS_PENDING
    )
    unpaid = order.payment_status != Order.PAYMENT_STATUS_PAID
    context.update({
        "payment": payment,
        "payment_unpaid": unpaid,
        "payment_pending": pending,
        "payment_failed": unpaid and payment.status == Payment.STATUS_CANCELLED,
        "payment_expired": unpaid and (
            payment.status == Payment.STATUS_CANCELLED or remaining_seconds <= 0
        ),
        "payment_can_resume": (
            pending
            and remaining_seconds > 0
            and bool(payment.confirmation_url)
        ),
        "payment_expires_at": expires_at,
        "payment_remaining_seconds": remaining_seconds,
    })
    return context


def fetch_yookassa_payment(payment_id):
    """Return the authoritative payment object from YooKassa."""
    shop_id = getattr(settings, "YOOKASSA_SHOP_ID", "")
    secret_key = getattr(settings, "YOOKASSA_SECRET_KEY", "")
    if not shop_id or not secret_key:
        raise RuntimeError("YooKassa credentials are not configured")

    from yookassa import Configuration, Payment as YooPayment

    Configuration.account_id = shop_id
    Configuration.secret_key = secret_key
    return YooPayment.find_one(payment_id)


def verified_payment_values(verified):
    metadata = getattr(verified, "metadata", None) or {}
    order_id = metadata.get("order_id")
    try:
        order_id = int(order_id) if order_id else None
    except (TypeError, ValueError):
        order_id = None
    try:
        amount = Decimal(str(verified.amount.value))
    except (AttributeError, InvalidOperation, TypeError):
        amount = None
    currency = getattr(getattr(verified, "amount", None), "currency", "") or ""
    user_id = metadata.get("user_id") or metadata.get("userId") or ""
    service = str(metadata.get("service") or "")
    payment_method = getattr(verified, "payment_method", None)
    method_id = getattr(payment_method, "id", "") or ""
    method_saved = bool(getattr(payment_method, "saved", False))
    method_type = getattr(payment_method, "type", "") or ""
    card = getattr(payment_method, "card", None)
    card_last4 = getattr(card, "last4", "") or ""
    card_type = getattr(card, "card_type", "") or ""
    first6 = getattr(card, "first6", "") or ""
    expiry_month = str(getattr(card, "expiry_month", "") or "")
    expiry_year = str(getattr(card, "expiry_year", "") or "")
    return {
        "payment_id": getattr(verified, "id", "") or "",
        "status": getattr(verified, "status", "") or "",
        "order_id": order_id,
        "amount": amount,
        "currency": str(currency),
        "user_id": str(user_id),
        "service": service,
        "saved_payment_method_id": method_id if method_saved else "",
        "payment_method_saved": method_saved,
        "payment_method_type": method_type,
        "card_last4": card_last4,
        "card_type": card_type,
        "first6": first6,
        "expiry_month": expiry_month,
        "expiry_year": expiry_year,
    }


def apply_verified_payment(
    payment_id,
    verified_status,
    order_id,
    verified_amount,
    saved_payment_method_id="",
    payment_method_saved=False,
    payment_method_type="",
    card_last4="",
    currency="RUB",
):
    """Apply a status obtained directly from YooKassa, idempotently."""
    result = {
        "payment_id": payment_id,
        "verified_status": verified_status,
        "order_id": order_id,
        "updated": False,
        "order_status_changed": False,
        "reason": "",
    }

    if not payment_id:
        result["reason"] = "missing_payment_id"
        return result

    notify_status = None
    create_waybill = False

    with transaction.atomic():
        payment = Payment.objects.select_for_update().filter(yookassa_id=payment_id).first()
        if payment is None and order_id:
            payment = Payment.objects.select_for_update().filter(order_id=order_id).first()
            if payment is not None:
                if payment.yookassa_id and payment.yookassa_id != payment_id:
                    result["reason"] = "payment_id_mismatch"
                    return result
                payment.yookassa_id = payment_id
                payment.save(update_fields=["yookassa_id", "updated_at"])
        if payment is None:
            if not order_id:
                result["reason"] = "missing_order_id"
                return result
            payment = Payment.objects.create(
                order_id=order_id,
                yookassa_id=payment_id,
                amount=verified_amount or Decimal("0"),
                status=Payment.STATUS_PENDING,
            )

        if order_id and payment.order_id and payment.order_id != order_id:
            result["reason"] = "order_id_mismatch"
            return result
        if not payment.order_id and order_id:
            payment.order_id = order_id
            payment.save(update_fields=["order_id", "updated_at"])

        order = Order.objects.select_for_update().filter(pk=payment.order_id).first()
        if order is None:
            result["reason"] = "order_not_found"
            return result

        if currency != "RUB":
            logger.error(
                "YooKassa currency mismatch for payment %s / order #%s: %s",
                payment_id,
                order.pk,
                currency,
            )
            result["reason"] = "currency_mismatch"
            return result

        if verified_amount is None or verified_amount != order.total_amount:
            logger.error(
                "YooKassa amount mismatch for payment %s / order #%s: %s != %s",
                payment_id,
                order.pk,
                verified_amount,
                order.total_amount,
            )
            result["reason"] = "amount_mismatch"
            return result

        result["order_id"] = order.pk
        if verified_status == "succeeded":
            payment_fields = []
            payment_changed = payment.status != Payment.STATUS_SUCCEEDED
            if payment_changed:
                payment.status = Payment.STATUS_SUCCEEDED
                payment.amount = verified_amount
                payment_fields.extend(["status", "amount"])
            payment_updates = {
                "saved_payment_method_id": saved_payment_method_id if payment_method_saved else "",
                "payment_method_saved": bool(payment_method_saved),
                "payment_method_type": payment_method_type,
                "card_last4": card_last4,
            }
            for field, value in payment_updates.items():
                if getattr(payment, field) != value:
                    setattr(payment, field, value)
                    payment_fields.append(field)
            if payment_fields:
                payment.save(update_fields=[*payment_fields, "updated_at"])

            order_fields = []
            was_paid = order.payment_status == Order.PAYMENT_STATUS_PAID
            if not was_paid:
                order.payment_status = Order.PAYMENT_STATUS_PAID
                order_fields.append("payment_status")
            if order.payment_id != payment_id:
                order.payment_id = payment_id
                order_fields.append("payment_id")
            if order.status in (Order.STATUS_NEW, Order.STATUS_CANCELLED) and not was_paid:
                order.status = Order.STATUS_PAID
                order_fields.append("status")
                result["order_status_changed"] = True
                notify_status = Order.STATUS_PAID
                create_waybill = order.delivery_type in (
                    Order.DELIVERY_CDEK_PVZ,
                    Order.DELIVERY_CDEK_DOOR,
                )
            if order_fields:
                order.save(update_fields=order_fields)

            from apps.partners.services import on_order_paid
            try:
                on_order_paid(order, saved_payment_method_id)
            except Exception:
                logger.exception("Partner commission approval failed for order #%s", order.pk)

            from datetime import timedelta
            from apps.orders.models import RecurringCharge, RecurringOrder

            recurring_plan = RecurringOrder.objects.select_for_update().filter(
                source_order=order,
                status=RecurringOrder.STATUS_PENDING,
            ).first()
            if recurring_plan:
                if payment_method_saved and saved_payment_method_id:
                    recurring_plan.saved_payment_method_id = saved_payment_method_id
                    recurring_plan.status = RecurringOrder.STATUS_ACTIVE
                    recurring_plan.next_charge_at = timezone.now() + timedelta(
                        weeks=recurring_plan.interval_weeks
                    )
                    recurring_plan.last_error = ""
                    recurring_plan.save(update_fields=[
                        "saved_payment_method_id", "status", "next_charge_at",
                        "last_error", "updated_at",
                    ])
                else:
                    recurring_plan.status = RecurringOrder.STATUS_PAUSED
                    recurring_plan.last_error = (
                        "ЮKassa не подтвердила сохранение способа оплаты. "
                        "Автоповтор не активирован."
                    )
                    recurring_plan.save(update_fields=["status", "last_error", "updated_at"])

            recurring_charge = RecurringCharge.objects.select_for_update().filter(order=order).first()
            if recurring_charge and recurring_charge.status != RecurringCharge.STATUS_SUCCEEDED:
                recurring_charge.status = RecurringCharge.STATUS_SUCCEEDED
                recurring_charge.error_message = ""
                recurring_charge.save(update_fields=["status", "error_message", "updated_at"])
                recurring_charge.recurring_order.last_charge_at = timezone.now()
                recurring_charge.recurring_order.last_error = ""
                recurring_charge.recurring_order.save(
                    update_fields=["last_charge_at", "last_error", "updated_at"]
                )

            result["updated"] = bool(payment_fields) or bool(order_fields)
            result["reason"] = "succeeded"

        elif verified_status == "canceled":
            payment_changed = payment.status != Payment.STATUS_CANCELLED
            if payment_changed:
                payment.status = Payment.STATUS_CANCELLED
                payment.save(update_fields=["status", "updated_at"])
            if (
                order.status == Order.STATUS_NEW
                and order.payment_status == Order.PAYMENT_STATUS_PENDING
            ):
                order.status = Order.STATUS_CANCELLED
                order.save(update_fields=["status"])
                result["order_status_changed"] = True
                notify_status = Order.STATUS_CANCELLED
            from apps.orders.models import RecurringCharge, RecurringOrder

            recurring_plan = RecurringOrder.objects.select_for_update().filter(
                source_order=order,
                status=RecurringOrder.STATUS_PENDING,
            ).first()
            if recurring_plan:
                recurring_plan.status = RecurringOrder.STATUS_PAUSED
                recurring_plan.last_error = "Первый платёж отменён; автоповтор не активирован."
                recurring_plan.save(update_fields=["status", "last_error", "updated_at"])

            recurring_charge = RecurringCharge.objects.select_for_update().filter(order=order).first()
            if recurring_charge:
                recurring_charge.status = RecurringCharge.STATUS_FAILED
                recurring_charge.error_message = "ЮKassa отменила автоплатёж."
                recurring_charge.save(update_fields=["status", "error_message", "updated_at"])
                recurring_charge.recurring_order.status = RecurringOrder.STATUS_PAUSED
                recurring_charge.recurring_order.last_error = recurring_charge.error_message
                recurring_charge.recurring_order.save(
                    update_fields=["status", "last_error", "updated_at"]
                )
            result["updated"] = payment_changed or result["order_status_changed"]
            result["reason"] = "canceled"
        else:
            result["reason"] = verified_status or "unknown_status"

    if notify_status:
        from apps.orders.tasks import send_order_status_email

        try:
            send_order_status_email.delay(result["order_id"], notify_status)
        except Exception:
            logger.exception("Could not queue order status notification")

    if create_waybill:
        from apps.orders.tasks import create_cdek_waybill

        try:
            create_cdek_waybill.delay(result["order_id"])
        except Exception:
            logger.exception("Could not queue CDEK waybill creation")

    return result


def sync_payment_from_yookassa(payment):
    """Fetch and apply the current status for a local Payment instance."""
    verified = fetch_yookassa_payment(payment.yookassa_id)
    values = verified_payment_values(verified)
    return apply_verified_payment(
        values["payment_id"],
        values["status"],
        values["order_id"] or payment.order_id,
        values["amount"],
        values["saved_payment_method_id"],
        values["payment_method_saved"],
        values["payment_method_type"],
        values["card_last4"],
        values["currency"] or "RUB",
    )
def apply_verified_balance_topup(payment_id, verified_status, verified_amount, currency="RUB", metadata_user_id=""):
    """Credit a balance top-up once, only after a verified succeeded payment."""
    from apps.users.models import PaymentTransaction, User

    result = {
        "payment_id": payment_id,
        "verified_status": verified_status,
        "updated": False,
        "reason": "",
    }
    if not payment_id:
        result["reason"] = "missing_payment_id"
        return result
    if currency != "RUB":
        logger.error("YooKassa balance currency mismatch for %s: %s", payment_id, currency)
        result["reason"] = "currency_mismatch"
        return result

    with transaction.atomic():
        tx = PaymentTransaction.objects.select_for_update().filter(payment_id=payment_id).first()
        if tx is None:
            result["reason"] = "transaction_not_found"
            return result
        if metadata_user_id and str(metadata_user_id) != str(tx.user_id):
            logger.error(
                "YooKassa balance user mismatch for %s: metadata=%s tx=%s",
                payment_id,
                metadata_user_id,
                tx.user_id,
            )
            result["reason"] = "user_mismatch"
            return result
        if verified_status == "succeeded":
            if verified_amount is None or verified_amount != tx.amount:
                logger.error(
                    "YooKassa balance amount mismatch for %s: %s != %s",
                    payment_id,
                    verified_amount,
                    tx.amount,
                )
                result["reason"] = "amount_mismatch"
                return result
            if tx.status == "completed":
                result["reason"] = "already_completed"
                return result
            user = User.objects.select_for_update().get(pk=tx.user_id)
            user.balance += tx.amount
            user.save(update_fields=["balance"])
            tx.status = "completed"
            tx.completed_at = timezone.now()
            tx.save(update_fields=["status", "completed_at", "updated_at"])
            result["updated"] = True
            result["reason"] = "succeeded"
            return result
        if verified_status == "canceled":
            if tx.status == "completed":
                result["reason"] = "already_completed"
                return result
            if tx.status != "canceled":
                tx.status = "canceled"
                tx.save(update_fields=["status", "updated_at"])
                result["updated"] = True
            result["reason"] = "canceled"
            return result
        result["reason"] = verified_status or "pending"
        return result


def sync_balance_transaction(tx):
    verified = fetch_yookassa_payment(tx.payment_id)
    values = verified_payment_values(verified)
    return apply_verified_balance_topup(
        values["payment_id"] or tx.payment_id,
        values["status"],
        values["amount"],
        values["currency"] or "",
        values["user_id"],
    )


def _credit_card_binding_balance(binding, user, description):
    """Зачислить проверочную сумму на внутренний баланс и зафиксировать операцию."""
    from apps.users.models import BonusTransaction, CardBinding

    user.balance = (user.balance or Decimal("0")) + binding.amount
    user.save(update_fields=["balance"])
    BonusTransaction.objects.create(
        user=user,
        type=BonusTransaction.TYPE_ADJUST,
        amount=binding.amount,
        description=description,
    )
    binding.refund_status = CardBinding.REFUND_COMPENSATED


def credit_card_binding_compensation(binding_id, description="Компенсация проверки привязки карты"):
    """Зачислить проверочную сумму на баланс после неудачного возврата (fallback)."""
    from apps.users.models import CardBinding, User

    with transaction.atomic():
        binding = CardBinding.objects.select_for_update().filter(pk=binding_id).first()
        if binding is None:
            return {"status": "not_found"}
        if binding.refund_status == CardBinding.REFUND_COMPENSATED:
            return {"status": "already_compensated"}
        user = User.objects.select_for_update().filter(pk=binding.user_id).first()
        if user is None:
            return {"status": "user_not_found"}
        _credit_card_binding_balance(binding, user, description)
        binding.save(update_fields=["refund_status", "updated_at"])
        return {"status": "compensated"}


def _has_recent_card_binding_credit(user):
    """Было ли начисление за привязку карты за последние 30 дней."""
    from datetime import timedelta

    from django.utils import timezone

    from apps.payments.gateway import CARD_BINDING_CREDIT_WINDOW_DAYS
    from apps.users.models import BonusTransaction

    return BonusTransaction.objects.filter(
        user=user,
        type=BonusTransaction.TYPE_ADJUST,
        description__icontains="привязки карты",
        created_at__gte=timezone.now() - timedelta(days=CARD_BINDING_CREDIT_WINDOW_DAYS),
    ).exists()


def apply_verified_card_binding(values):
    """Связать сохранённую карту с пользователем после подтверждённого платежа."""
    from apps.payments.gateway import card_binding_amount
    from apps.users.models import CardBinding, SavedCard, User

    payment_id = values.get("payment_id") or ""
    verified_status = values.get("status") or ""
    verified_amount = values.get("amount")
    currency = values.get("currency") or ""
    user_id = values.get("user_id") or ""
    saved_payment_method_id = values.get("saved_payment_method_id") or ""
    payment_method_saved = bool(values.get("payment_method_saved"))
    card_last4 = values.get("card_last4") or ""
    card_type = values.get("card_type") or ""
    first6 = values.get("first6") or ""
    expiry_month = values.get("expiry_month") or ""
    expiry_year = values.get("expiry_year") or ""

    result = {
        "payment_id": payment_id,
        "verified_status": verified_status,
        "updated": False,
        "reason": "",
    }

    if not payment_id:
        result["reason"] = "missing_payment_id"
        return result
    if currency != "RUB":
        logger.error("YooKassa card binding currency mismatch for %s: %s", payment_id, currency)
        result["reason"] = "currency_mismatch"
        return result
    expected = card_binding_amount()
    if verified_amount is None or verified_amount != expected:
        logger.error(
            "YooKassa card binding amount mismatch for %s: %s != %s",
            payment_id,
            verified_amount,
            expected,
        )
        result["reason"] = "amount_mismatch"
        return result

    with transaction.atomic():
        binding = CardBinding.objects.select_for_update().filter(payment_id=payment_id).first()
        if binding is None:
            result["reason"] = "binding_not_found"
            return result
        if str(user_id) and str(user_id) != str(binding.user_id):
            logger.error(
                "YooKassa card binding user mismatch for %s: metadata=%s binding=%s",
                payment_id,
                user_id,
                binding.user_id,
            )
            result["reason"] = "user_mismatch"
            return result

        if verified_status == "succeeded":
            if binding.status == CardBinding.STATUS_SUCCEEDED:
                result["reason"] = "already_succeeded"
                return result
            if not (payment_method_saved and saved_payment_method_id):
                binding.status = CardBinding.STATUS_CANCELLED
                binding.error_message = "ЮKassa не подтвердила сохранение способа оплаты."
                binding.save(update_fields=["status", "error_message", "updated_at"])
                result["updated"] = True
                result["reason"] = "method_not_saved"
                return result

            user = User.objects.select_for_update().filter(pk=binding.user_id).first()
            if user is None:
                result["reason"] = "user_not_found"
                return result

            card, created = SavedCard.objects.update_or_create(
                user=user,
                payment_method_id=saved_payment_method_id,
                defaults={
                    "card_last4": card_last4,
                    "card_type": card_type,
                    "first6": first6,
                    "expiry_month": expiry_month,
                    "expiry_year": expiry_year,
                },
            )
            if created and not SavedCard.objects.filter(user=user, is_default=True).exists():
                card.is_default = True
                card.save(update_fields=["is_default", "updated_at"])

            from apps.payments.gateway import card_binding_auto_refund

            # Проверочные 10 ₽ зачисляем на баланс только если за последние 30 дней
            # у пользователя не было начислений за привязку карты. Иначе — автовозврат.
            should_refund = card_binding_auto_refund() or _has_recent_card_binding_credit(user)

            if should_refund:
                binding.refund_status = CardBinding.REFUND_PENDING
            else:
                _credit_card_binding_balance(binding, user, "Зачисление проверочной суммы привязки карты")

            binding.status = CardBinding.STATUS_SUCCEEDED
            binding.error_message = ""
            binding.save(update_fields=["status", "error_message", "refund_status", "updated_at"])
            result["updated"] = True
            result["reason"] = "succeeded"

            if should_refund:
                from apps.payments.tasks import refund_card_binding

                transaction.on_commit(lambda: refund_card_binding.delay(binding.pk))
            return result

        if verified_status == "canceled":
            if binding.status == CardBinding.STATUS_SUCCEEDED:
                result["reason"] = "already_succeeded"
                return result
            changed = binding.status != CardBinding.STATUS_CANCELLED
            if changed:
                binding.status = CardBinding.STATUS_CANCELLED
                binding.save(update_fields=["status", "updated_at"])
            result["updated"] = changed
            result["reason"] = "canceled"
            return result

        result["reason"] = verified_status or "pending"
        return result


def apply_verified_notification(values):
    """Route a payment fetched from YooKassa to an order or a balance top-up."""
    from apps.payments.gateway import SERVICE_BALANCE, SERVICE_CARD_BINDING
    from apps.users.models import PaymentTransaction

    payment_id = values.get("payment_id") or ""
    if values.get("service") == SERVICE_CARD_BINDING:
        return apply_verified_card_binding(values)
    is_topup = values.get("service") == SERVICE_BALANCE or PaymentTransaction.objects.filter(payment_id=payment_id).exists()
    if is_topup:
        return apply_verified_balance_topup(
            payment_id,
            values.get("status"),
            values.get("amount"),
            values.get("currency") or "",
            values.get("user_id") or "",
        )
    return apply_verified_payment(
        payment_id,
        values.get("status"),
        values.get("order_id"),
        values.get("amount"),
        values.get("saved_payment_method_id") or "",
        values.get("payment_method_saved") or False,
        values.get("payment_method_type") or "",
        values.get("card_last4") or "",
        values.get("currency") or "",
    )

