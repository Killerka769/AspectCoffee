"""YooKassa API v3 helpers. Credentials come only from environment settings."""

import ipaddress
import logging
import uuid
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

MONEY_QUANT = Decimal("0.01")
SERVICE_ORDER = "order"
SERVICE_BALANCE = "balance_topup"
SERVICE_RECURRING = "recurring_order"
SERVICE_CARD_BINDING = "card_binding"

# Лимиты привязки карт (защита от накрутки транзакций/комиссий ЮKassa).
MAX_SAVED_CARDS = 4
CARD_BINDING_ATTEMPTS_24H = 2
CARD_BINDING_ATTEMPTS_30D = 5
CARD_BINDING_CREDIT_WINDOW_DAYS = 30

# Official notification sources: https://yookassa.ru/developers/using-api/webhooks
YOOKASSA_NETWORKS = tuple(
    ipaddress.ip_network(item)
    for item in (
        "185.71.76.0/27",
        "185.71.77.0/27",
        "77.75.153.0/25",
        "77.75.156.11/32",
        "77.75.156.35/32",
        "77.75.154.128/25",
        "2a02:5180::/32",
    )
)


class YooKassaError(RuntimeError):
    """Payment creation failed. Do not expose the message to buyers."""


def credentials_configured():
    return bool(getattr(settings, "YOOKASSA_SHOP_ID", "") and getattr(settings, "YOOKASSA_SECRET_KEY", ""))


def configure_client():
    shop_id = getattr(settings, "YOOKASSA_SHOP_ID", "")
    secret_key = getattr(settings, "YOOKASSA_SECRET_KEY", "")
    if not shop_id or not secret_key:
        raise YooKassaError("YooKassa credentials are not configured")
    import yookassa

    yookassa.Configuration.account_id = shop_id
    yookassa.Configuration.secret_key = secret_key
    return yookassa


def format_money(value):
    """YooKassa requires a string with exactly two decimal places, e.g. '100.00'."""
    try:
        amount = Decimal(str(value)).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise YooKassaError("Invalid payment amount") from exc
    if amount <= 0:
        raise YooKassaError("Payment amount must be positive")
    return f"{amount:.2f}"

def _customer(email, phone):
    customer = {}
    clean_email = (email or "").strip()
    clean_phone = normalize_receipt_phone(phone)
    if clean_email:
        customer["email"] = clean_email
    if clean_phone:
        customer["phone"] = clean_phone
    return customer


def _receipt_item(description, quantity, amount, vat_code, subject, mode):
    return {
        "description": (description or "Товар")[:128],
        "quantity": f"{Decimal(quantity):.2f}",
        "amount": {"value": format_money(amount), "currency": "RUB"},
        "vat_code": int(vat_code),
        "payment_subject": subject,
        "payment_mode": mode,
    }


def receipts_enabled():
    return bool(getattr(settings, "YOOKASSA_SEND_RECEIPT", True))


def _tax_system_code():
    try:
        return int(getattr(settings, "YOOKASSA_TAX_SYSTEM_CODE", 0) or 0)
    except (TypeError, ValueError):
        return 0


def _vat_code():
    try:
        code = int(getattr(settings, "YOOKASSA_VAT_CODE", 1) or 1)
    except (TypeError, ValueError):
        code = 1
    return code if 1 <= code <= 12 else 1


def normalize_receipt_phone(value):
    digits = "".join(ch for ch in (value or "") if ch.isdigit())
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits
    if len(digits) == 11 and digits.startswith("7"):
        return digits
    return ""


def build_receipt(email, phone, items, fallback_description, fallback_amount, subject, mode):
    """Build a 54-FZ receipt whose item totals exactly match the payment amount."""
    if not receipts_enabled():
        return None
    customer = _customer(email, phone)
    if not customer:
        logger.warning("YooKassa receipt skipped: buyer email and phone are both empty")
        return None
    expected = Decimal(format_money(fallback_amount))
    vat = _vat_code()
    receipt_items = []
    for item in items:
        amount = Decimal(str(item["amount"]))
        if amount <= 0:
            continue
        receipt_items.append(_receipt_item(
            item["description"],
            item.get("quantity") or 1,
            amount,
            vat,
            item.get("subject") or subject,
            item.get("mode") or mode,
        ))
    current = sum((Decimal(item["amount"]["value"]) for item in receipt_items), Decimal("0"))
    if not receipt_items or current != expected:
        receipt_items = [_receipt_item(fallback_description, 1, expected, vat, subject, mode)]
    receipt = {"customer": customer, "items": receipt_items}
    tax_system = _tax_system_code()
    if tax_system:
        receipt["tax_system_code"] = tax_system
    return receipt


def build_order_receipt(order):
    goods = []
    for item in order.items.all():
        line = (item.price_at_order or Decimal("0")) * Decimal(item.qty or 0)
        if line <= 0 or not item.qty:
            continue
        description = item.product_name or "Товар"
        if item.variant_description:
            description = f"{description}, {item.variant_description}"
        goods.append({
            "description": description,
            "quantity": item.qty,
            "line": line.quantize(MONEY_QUANT),
        })
    discount = order.discount_amount or Decimal("0")
    balance_paid = order.balance_paid or Decimal("0")
    if discount < 0:
        discount = Decimal("0")
    if balance_paid < 0:
        balance_paid = Decimal("0")
    reduction = discount + balance_paid  # скидка + оплаченное с баланса
    goods_total = sum((item["line"] for item in goods), Decimal("0"))
    if reduction > goods_total:
        reduction = goods_total
    remaining = reduction
    receipt_lines = []
    for index, good in enumerate(goods):
        if index == len(goods) - 1:
            cut = remaining
        elif goods_total:
            cut = (reduction * good["line"] / goods_total).quantize(MONEY_QUANT)
            remaining -= cut
        else:
            cut = Decimal("0")
        amount = (good["line"] - cut).quantize(MONEY_QUANT)
        if amount > 0:
            receipt_lines.append({
                "description": good["description"],
                "quantity": good["quantity"],
                "amount": amount,
                "subject": "commodity",
                "mode": "full_payment",
            })
    delivery = order.delivery_cost or Decimal("0")
    if delivery > 0 and getattr(order, "delivery_included_in_total", False):
        receipt_lines.append({
            "description": "Доставка",
            "quantity": 1,
            "amount": delivery.quantize(MONEY_QUANT),
            "subject": "service",
            "mode": "full_payment",
        })
    return build_receipt(
        order.contact_email,
        order.contact_phone,
        receipt_lines,
        f"Заказ #{order.pk} — Aspect Coffee",
        order.total_amount - balance_paid,
        "commodity",
        "full_payment",
    )


def build_topup_receipt(user, amount):
    return build_receipt(
        getattr(user, "email", ""),
        getattr(user, "phone", ""),
        [{
            "description": "Пополнение внутреннего счёта Aspect Coffee",
            "quantity": 1,
            "amount": amount,
            "subject": "payment",
            "mode": "advance",
        }],
        "Пополнение внутреннего счёта Aspect Coffee",
        amount,
        "payment",
        "advance",
    )

def metadata_for_order(order, service=SERVICE_ORDER, extra=None):
    payload = {
        "userId": str(order.user_id or ""),
        "user_id": str(order.user_id or ""),
        "orderId": str(order.pk),
        "order_id": str(order.pk),
        "service": service,
    }
    if extra:
        payload.update({key: str(value) for key, value in extra.items()})
    return payload


def metadata_for_topup(user):
    return {
        "userId": str(user.pk),
        "user_id": str(user.pk),
        "orderId": "",
        "order_id": "",
        "service": SERVICE_BALANCE,
    }


def amount_payload(value):
    return {"value": format_money(value), "currency": "RUB"}


def reusable_order_payment(order):
    """Return a still-open redirect payment instead of creating a second charge."""
    from apps.payments.models import Payment
    from apps.payments.services import payment_expires_at

    try:
        payment = order.payment
    except Payment.DoesNotExist:
        return None
    if payment.status != Payment.STATUS_PENDING or not payment.confirmation_url or not payment.yookassa_id:
        return None
    if payment.amount != order.total_amount:
        return None
    if payment_expires_at(payment) <= timezone.now():
        return None
    return payment


def _schedule_timeout(payment):
    from apps.catalog.models import SiteSettings
    from apps.payments.tasks import check_payment_timeout

    timeout_minutes = SiteSettings.load().payment_timeout_minutes or 10
    check_payment_timeout.apply_async(args=[payment.id], countdown=timeout_minutes * 60)


def _store_order_payment(order, remote, confirmation_url):
    from apps.payments.models import Payment

    payment, _created = Payment.objects.get_or_create(
        order=order,
        defaults={
            "yookassa_id": remote.id,
            "amount": order.total_amount,
            "status": Payment.STATUS_PENDING,
            "confirmation_url": confirmation_url,
        },
    )
    updates = []
    if payment.yookassa_id != remote.id:
        payment.yookassa_id = remote.id
        updates.append("yookassa_id")
    if payment.confirmation_url != confirmation_url:
        payment.confirmation_url = confirmation_url
        updates.append("confirmation_url")
    if payment.amount != order.total_amount:
        payment.amount = order.total_amount
        updates.append("amount")
    if payment.status != Payment.STATUS_PENDING:
        payment.status = Payment.STATUS_PENDING
        updates.append("status")
    if updates:
        payment.save(update_fields=[*updates, "updated_at"])
    if order.payment_id != remote.id:
        order.payment_id = remote.id
        order.save(update_fields=["payment_id"])
    return payment


def _confirmation_url(remote):
    confirmation = getattr(remote, "confirmation", None)
    return getattr(confirmation, "confirmation_url", "") if confirmation else ""


def create_order_redirect_payment(order, return_url, save_payment_method=False):
    """Create a redirect payment and persist it as pending. Does not grant access."""
    existing = reusable_order_payment(order)
    if existing is not None:
        return existing

    yookassa = configure_client()
    payload = {
        "amount": amount_payload(order.total_amount - (order.balance_paid or Decimal("0"))),
        "confirmation": {"type": "redirect", "return_url": return_url},
        "capture": True,
        "description": f"Заказ #{order.pk} — Aspect Coffee"[:128],
        "metadata": metadata_for_order(order),
    }
    receipt = build_order_receipt(order)
    if receipt:
        payload["receipt"] = receipt
    if save_payment_method and order.user_id:
        payload["save_payment_method"] = True
        payload["merchant_customer_id"] = str(order.user_id)
    remote = yookassa.Payment.create(payload, str(uuid.uuid4()))
    confirmation_url = _confirmation_url(remote)
    if not confirmation_url:
        raise YooKassaError("YooKassa did not return a confirmation URL")
    payment = _store_order_payment(order, remote, confirmation_url)
    _schedule_timeout(payment)
    return payment


def create_saved_card_payment(order, payment_method_id, return_url):
    """Создать платёж по сохранённой карте (payment_method_id) с чеком 54-ФЗ.

    Возвращает (payment, remote). Если ЮKassa подтвердила платёж сразу —
    remote.status == "succeeded"; если нужен 3-D Secure — есть confirmation_url.
    """
    yookassa = configure_client()
    payload = {
        "amount": amount_payload(order.total_amount - (order.balance_paid or Decimal("0"))),
        "payment_method_id": payment_method_id,
        "capture": True,
        "confirmation": {"type": "redirect", "return_url": return_url},
        "description": f"Заказ #{order.pk} — Aspect Coffee"[:128],
        "metadata": metadata_for_order(order),
    }
    receipt = build_order_receipt(order)
    if receipt:
        payload["receipt"] = receipt
    remote = yookassa.Payment.create(payload, str(uuid.uuid4()))
    confirmation_url = _confirmation_url(remote)
    payment = _store_order_payment(order, remote, confirmation_url)
    return payment, remote


def create_balance_payment(user, amount, return_url):
    from apps.users.models import PaymentTransaction

    yookassa = configure_client()
    payload = {
        "amount": amount_payload(amount),
        "confirmation": {"type": "redirect", "return_url": return_url},
        "capture": True,
        "description": f"Пополнение баланса: {user.email}"[:128],
        "metadata": metadata_for_topup(user),
    }
    receipt = build_topup_receipt(user, amount)
    if receipt:
        payload["receipt"] = receipt
    remote = yookassa.Payment.create(payload, str(uuid.uuid4()))
    confirmation_url = _confirmation_url(remote)
    if not confirmation_url:
        raise YooKassaError("YooKassa did not return a confirmation URL")
    PaymentTransaction.objects.create(
        user=user,
        payment_id=remote.id,
        amount=Decimal(format_money(amount)),
        status="pending",
        provider="yookassa",
    )
    return confirmation_url


def create_recurring_payment(order, payment_method_id, idempotency_key, extra_metadata=None):
    yookassa = configure_client()
    payload = {
        "amount": amount_payload(order.total_amount),
        "payment_method_id": payment_method_id,
        "capture": True,
        "description": f"Автоповтор заказа #{order.pk} — Aspect Coffee"[:128],
        "metadata": metadata_for_order(order, service=SERVICE_RECURRING, extra=extra_metadata),
    }
    receipt = build_order_receipt(order)
    if receipt:
        payload["receipt"] = receipt
    return yookassa.Payment.create(payload, str(idempotency_key))


def refund_payload(payment):
    payload = {
        "amount": amount_payload(payment.amount),
        "payment_id": payment.yookassa_id,
    }
    order = getattr(payment, "order", None)
    if order is not None:
        receipt = build_order_receipt(order)
        if receipt:
            payload["receipt"] = receipt
    return payload


def webhook_client_ip(request):
    real_ip = (request.META.get("HTTP_X_REAL_IP") or "").strip()
    if real_ip:
        return real_ip.split(",")[0].strip()
    return (request.META.get("REMOTE_ADDR") or "").strip()


def webhook_ip_allowed(request):
    """Allow official YooKassa ranges. Private peers are the local proxy or tests."""
    raw = webhook_client_ip(request)
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return False
    if ip.is_loopback or ip.is_private or ip.is_reserved:
        return True
    return any(ip in network for network in YOOKASSA_NETWORKS)


def card_binding_amount():
    """Проверочная сумма, списываемая при привязке карты (зачисляется на баланс)."""
    raw = getattr(settings, "YOOKASSA_CARD_BINDING_AMOUNT", "10.00")
    try:
        amount = Decimal(str(raw)).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise YooKassaError("Invalid card binding amount") from exc
    if amount <= 0:
        raise YooKassaError("Card binding amount must be positive")
    return amount


def metadata_for_card_binding(user):
    return {
        "userId": str(user.pk),
        "user_id": str(user.pk),
        "orderId": "",
        "order_id": "",
        "service": SERVICE_CARD_BINDING,
    }


def build_card_binding_receipt(user, amount):
    return build_receipt(
        getattr(user, "email", ""),
        getattr(user, "phone", ""),
        [{
            "description": "Привязка банковской карты Aspect Coffee",
            "quantity": 1,
            "amount": amount,
            "subject": "service",
            "mode": "full_payment",
        }],
        "Привязка банковской карты Aspect Coffee",
        amount,
        "service",
        "full_payment",
    )


def create_card_binding_payment(user, return_url):
    """Создать проверочный платёж с сохранением способа оплаты и вернуть confirmation_url."""
    from apps.users.models import CardBinding

    yookassa = configure_client()
    amount = card_binding_amount()
    payload = {
        "amount": amount_payload(amount),
        "confirmation": {"type": "redirect", "return_url": return_url},
        "capture": True,
        "save_payment_method": True,
        "merchant_customer_id": str(user.pk),
        "description": "Привязка банковской карты — Aspect Coffee"[:128],
        "metadata": metadata_for_card_binding(user),
    }
    receipt = build_card_binding_receipt(user, amount)
    if receipt:
        payload["receipt"] = receipt
    remote = yookassa.Payment.create(payload, str(uuid.uuid4()))
    confirmation_url = _confirmation_url(remote)
    if not confirmation_url:
        raise YooKassaError("YooKassa did not return a confirmation URL")
    CardBinding.objects.create(
        user=user,
        payment_id=remote.id,
        amount=amount,
        status="pending",
    )
    return confirmation_url


def card_binding_auto_refund():
    """Возвращать ли проверочную сумму на карту (Refund.create) вместо зачисления на баланс."""
    return bool(getattr(settings, "YOOKASSA_CARD_BINDING_AUTO_REFUND", False))


def card_binding_refund_payload(binding):
    """Payload для полного возврата проверочного платежа привязки карты."""
    return {
        "amount": amount_payload(binding.amount),
        "payment_id": binding.payment_id,
    }


def card_binding_limit_error(user):
    """Возвращает сообщение об ошибке при превышении лимитов привязки карт, иначе None."""
    from datetime import timedelta

    from django.utils import timezone

    from apps.users.models import CardBinding, SavedCard

    if SavedCard.objects.filter(user=user).count() >= MAX_SAVED_CARDS:
        return "Можно привязать не более 4 карт. Удалите неиспользуемую карту, чтобы добавить новую."
    now = timezone.now()
    if CardBinding.objects.filter(user=user, created_at__gte=now - timedelta(hours=24)).count() >= CARD_BINDING_ATTEMPTS_24H:
        return "Слишком много попыток привязки карты. Попробуйте позже."
    if CardBinding.objects.filter(user=user, created_at__gte=now - timedelta(days=30)).count() >= CARD_BINDING_ATTEMPTS_30D:
        return "Слишком много попыток привязки карты за последний месяц. Попробуйте позже."
    return None

