
import json
import logging
import hmac
import hashlib
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.utils.decorators import method_decorator
from django.views import View
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions
from rest_framework.throttling import AnonRateThrottle

from apps.orders.models import Order
from apps.payments.models import Payment
from apps.payments.services import (
    apply_verified_payment,
    fetch_yookassa_payment,
    verified_payment_values,
)

logger = logging.getLogger(__name__)


class PaymentWebhookThrottle(AnonRateThrottle):
    rate = "60/minute"


@method_decorator(csrf_exempt, name="dispatch")
class PaymentWebhookView(APIView):
    """
    YooKassa webhook for orders and balance top-ups.
    The notification body is never trusted: status, amount and currency are
    read from GET /v3/payments/{id}. Access is granted only there.
    """
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [PaymentWebhookThrottle]

    def post(self, request):
        from apps.payments.gateway import credentials_configured, webhook_ip_allowed
        from apps.payments.services import apply_verified_notification

        if not webhook_ip_allowed(request):
            logger.warning("YooKassa webhook rejected: source IP is not in the official list")
            return Response({"ok": True})

        data = request.data
        if not isinstance(data, dict):
            data = {}
        if not data and request.body:
            try:
                data = json.loads(request.body)
            except (json.JSONDecodeError, UnicodeDecodeError):
                return Response({"ok": True})
        if not isinstance(data, dict):
            return Response({"ok": True})

        event = data.get("event", "")
        obj = data.get("object") or {}
        payment_id = obj.get("id", "") if isinstance(obj, dict) else ""
        if not payment_id:
            return Response({"ok": True})
        if event and not str(event).startswith("payment."):
            return Response({"ok": True})

        if not credentials_configured():
            logger.error("YooKassa webhook: payment credentials not configured")
            return Response({"detail": "unavailable"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        try:
            verified = fetch_yookassa_payment(payment_id)
        except Exception as exc:
            # Transient API/network error: ask YooKassa to retry. Do not mutate state.
            logger.warning("YooKassa webhook: cannot verify payment %s via API: %s", payment_id, exc)
            return Response({"detail": "verification unavailable"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        values = verified_payment_values(verified)
        logger.info(
            "YooKassa webhook: event=%s payment_id=%s api_status=%s order_id=%s service=%s",
            event,
            payment_id,
            values["status"],
            values["order_id"],
            values["service"],
        )
        try:
            apply_verified_notification(values)
        except Exception:
            logger.exception("YooKassa webhook processing error for %s", payment_id)
            return Response({"detail": "processing error"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"ok": True})

class CreatePaymentView(APIView):
    """Create a YooKassa payment for an order."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        order_id = request.data.get("order_id")
        order = get_object_or_404(Order, id=order_id, user=request.user)

        if order.payment_status == Order.PAYMENT_STATUS_PAID:
            return Response(
                {"detail": "Заказ уже оплачен"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from apps.payments.gateway import YooKassaError, create_order_redirect_payment, credentials_configured

        if not credentials_configured():
            return Response(
                {"detail": "Платёжная система временно недоступна"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        recurring_plan = getattr(order, "recurring_plan", None)
        save_method = bool(recurring_plan and recurring_plan.status == recurring_plan.STATUS_PENDING)
        try:
            payment = create_order_redirect_payment(
                order,
                request.build_absolute_uri(reverse("orders:order_success", args=[order.id])),
                save_payment_method=save_method,
            )
        except YooKassaError:
            logger.exception("YooKassa create payment error for order #%s", order_id)
            return Response(
                {"detail": "Ошибка при создании платежа. Попробуйте позже."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        except Exception:
            logger.exception("YooKassa create payment error for order #%s", order_id)
            return Response(
                {"detail": "Ошибка при создании платежа. Попробуйте позже."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return Response({
            "payment_id": payment.yookassa_id,
            "confirmation_url": payment.confirmation_url,
        })


class InitiateRefundView(APIView):
    """Initiate YooKassa refund for an order (staff only)."""
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, order_id):
        order = get_object_or_404(Order, id=order_id)

        if not hasattr(order, "payment") or order.payment.status != Payment.STATUS_SUCCEEDED:
            return Response(
                {"detail": "Нет успешного платежа для возврата"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from apps.payments.tasks import process_refund
        process_refund.delay(order.id)

        return Response({"detail": "Запрос на возврат принят в обработку"})
