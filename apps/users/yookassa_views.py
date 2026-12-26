import json
import logging
import uuid
import hashlib
import hmac
from decimal import Decimal, InvalidOperation
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.views import View
from yookassa import Configuration, Payment
from apps.users.models import PaymentTransaction, User

logger = logging.getLogger(__name__)


class YookassaPaymentView(View):
    """View to initialize Yookassa payment for balance top-up."""
    def post(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Authentication required"}, status=401)

        try:
            data = json.loads(request.body)
            amount = data.get("amount")
            if not amount:
                return JsonResponse({"error": "Amount is required"}, status=400)

            try:
                amount = Decimal(str(amount))
            except (InvalidOperation, ValueError):
                return JsonResponse({"error": "Invalid amount"}, status=400)

            if amount < 100:
                return JsonResponse({"error": "Minimum top-up amount is 100 RUB"}, status=400)
            if amount > 100000:
                return JsonResponse({"error": "Maximum top-up amount is 100,000 RUB"}, status=400)

            from apps.payments.gateway import create_balance_payment, credentials_configured

            if not credentials_configured():
                return JsonResponse({"error": "Payment system is unavailable"}, status=503)
            confirmation_url = create_balance_payment(
                request.user,
                amount,
                request.build_absolute_uri("/account/balance/"),
            )
            return JsonResponse({"confirmation_url": confirmation_url})

        except Exception:
            logger.exception("Yookassa init error")
            return JsonResponse({"error": "Payment system error"}, status=500)


@csrf_exempt
@require_http_methods(["POST"])
def yookassa_webhook(request):
    """Compatibility alias. Credits happen only in the shared verified handler."""
    from apps.payments.views import PaymentWebhookView

    return PaymentWebhookView.as_view()(request)
