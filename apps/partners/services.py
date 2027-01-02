import logging
import re
from datetime import timedelta
from decimal import Decimal

from django.core.signing import dumps, loads
from django.utils import timezone

from .models import (
    GlobalReferralSettings,
    Partner,
    PartnerCommission,
    PartnerPromoCode,
    ReferralAttribution,
    ReferralClick,
    ReferralLink,
    REWARD_PERCENT,
    SOURCE_URL,
    SOURCE_PROMO_CODE,
    COMMISSION_PENDING,
    COMMISSION_APPROVED,
    COMMISSION_CANCELLED,
    COMMISSION_PAID,
)

logger = logging.getLogger(__name__)

SESSION_KEY = "partners_referral"
COOKIE_NAME = "aspect_ref"
SIGNING_SALT = "partners.referral"


def _now():
    return timezone.now()


def _digits(value):
    return "".join(ch for ch in (value or "") if ch.isdigit())


def _default_cookie_days():
    return GlobalReferralSettings.load().cookie_days or 30


def set_referral_marker(request, response, *, partner, link=None, promo_code=None,
                        source_type=SOURCE_URL, cookie_days=None):
    """Сохраняет реферальную метку в сессию и подписанную cookie."""
    payload = {
        "partner_id": partner.pk,
        "slug": link.slug if link else None,
        "promo_code": promo_code.code if promo_code else None,
        "source_type": source_type,
        "ts": _now().isoformat(),
    }
    request.session[SESSION_KEY] = payload
    days = int(cookie_days or _default_cookie_days())
    signed = dumps(payload, salt=SIGNING_SALT)
    response.set_cookie(
        COOKIE_NAME, signed, max_age=days * 86400,
        httponly=True, samesite="Lax",
    )
    return payload


def get_referral_marker(request):
    """Метка из сессии или подписанной cookie (если сессии ещё нет)."""
    marker = request.session.get(SESSION_KEY)
    if marker:
        return marker
    raw = request.COOKIES.get(COOKIE_NAME)
    if raw:
        try:
            return loads(raw, salt=SIGNING_SALT)
        except Exception:
            return None
    return None


def _marker_partner(marker):
    partner_id = (marker or {}).get("partner_id")
    if not partner_id:
        return None
    return Partner.objects.filter(pk=partner_id, is_active=True).first()


def record_referral_click(request, link):
    """Фиксирует клик, помечая повторы по той же сессии/IP как неуникальные."""
    ip = (request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR") or "").strip() or None
    session_key = request.session.session_key or ""
    user = request.user if request.user.is_authenticated else None

    recent = ReferralClick.objects.filter(
        link=link,
        session_key=session_key,
        ip_address=ip,
    ).order_by("-created_at").first()

    is_unique = True
    if recent and recent.created_at is not None:
        if (_now() - recent.created_at) < timedelta(seconds=60):
            is_unique = False

    ReferralClick.objects.create(
        link=link,
        user=user,
        ip_address=ip,
        user_agent=(request.META.get("HTTP_USER_AGENT") or "")[:500],
        session_key=session_key,
        referer=(request.META.get("HTTP_REFERER") or "")[:500],
        is_unique=is_unique,
    )


def _resolve_marker_source(marker):
    """Из метки возвращает (partner, link, promo_code, source_type)."""
    partner = _marker_partner(marker)
    if not partner:
        return None, None, None, None
    source_type = (marker or {}).get("source_type") or SOURCE_URL
    link = None
    promo_code = None
    slug = (marker or {}).get("slug")
    if slug:
        link = ReferralLink.objects.filter(slug=slug, partner=partner).first()
    code = (marker or {}).get("promo_code")
    if code:
        from apps.orders.models import PromoCode
        promo_code = PromoCode.objects.filter(code=code).first()
        if promo_code and not link:
            source_type = SOURCE_PROMO_CODE
    return partner, link, promo_code, source_type


def attribute_user(user, request=None, *, partner=None, link=None, promo_code=None,
                   source_type=None):
    """Закрепляет нового пользователя за партнёром при регистрации."""
    if not user or not user.pk:
        return None
    if ReferralAttribution.objects.filter(user=user).exists():
        return None

    if partner is None and request is not None:
        marker = get_referral_marker(request)
        partner, link, promo_code, src = _resolve_marker_source(marker)
        if source_type is None:
            source_type = src

    if partner is None:
        return None

    if not getattr(partner, "is_active", False):
        return None

    if source_type is None:
        source_type = SOURCE_PROMO_CODE if promo_code else SOURCE_URL

    try:
        return ReferralAttribution.objects.create(
            user=user,
            partner=partner,
            referral_link=link,
            promo_code=promo_code,
            source_type=source_type,
        )
    except Exception:
        logger.exception("Could not attribute user %s to partner %s", user.pk, partner.pk)
        return None


def bind_promocode_partner(request, response=None, promo_code=None):
    """При вводе партнёрского промокода в корзину привязываем его в сессию/cookie."""
    if not promo_code:
        return None
    ppc = PartnerPromoCode.objects.filter(
        promo_code=promo_code, is_active=True, partner__is_active=True,
    ).select_related("partner").first()
    if not ppc:
        return None
    if response is None:
        return ppc
    set_referral_marker(
        request, response, partner=ppc.partner, promo_code=promo_code,
        source_type=SOURCE_PROMO_CODE,
    )
    return ppc


_OVERRIDE_FIELDS = (
    "reward_type",
    "reward_percent",
    "reward_fixed",
    "client_order_limit",
    "min_order_amount",
    "min_order_weight_kg",
    "cookie_days",
)


def effective_conditions(source=None, partner=None):
    """Итоговые условия: source (ссылка/купон) -> partner -> глобальные правила."""
    g = GlobalReferralSettings.load()
    conditions = {
        "reward_type": g.reward_type,
        "reward_percent": g.reward_percent or Decimal("0"),
        "reward_fixed": g.reward_fixed or Decimal("0"),
        "buyer_discount_percent": g.buyer_discount_percent or 0,
        "client_order_limit": g.client_order_limit or 0,
        "min_order_amount": g.min_order_amount or Decimal("0"),
        "min_order_weight_kg": g.min_order_weight_kg or Decimal("0"),
        "cookie_days": g.cookie_days or 30,
    }

    layers = []
    if source is not None:
        layers.append(source)
    if partner is not None:
        layers.append(partner)

    extra = ("buyer_discount_percent",)
    for layer in layers:
        for field in _OVERRIDE_FIELDS + extra:
            value = getattr(layer, field, None)
            if value is None:
                continue
            if field in ("reward_percent", "reward_fixed", "min_order_amount", "min_order_weight_kg"):
                conditions[field] = Decimal(str(value))
            elif field in ("client_order_limit", "cookie_days", "buyer_discount_percent"):
                conditions[field] = int(value)
            else:
                conditions[field] = value
    return conditions


def order_weight_kg(order):
    total_grams = 0
    for item in order.items.all():
        weight = 0
        if item.variant_id and item.variant and getattr(item.variant, "weight", 0):
            weight = item.variant.weight
        total_grams += int(weight or 0) * int(item.qty or 0)
    return Decimal(str(total_grams)) / Decimal("1000")


def _normalize_phone(value):
    return _digits(value)


def anti_fraud_reasons(order, partner):
    """Проверки самовыкупа на основании данных пользователя/контактов."""
    reasons = []
    if order.user_id and partner.user_id and order.user_id == partner.user_id:
        reasons.append("Запрещён самовыкуп: заказ оформлен на аккаунт самого партнёра")

    partner_user = partner.user if partner.user_id else None
    if partner_user:
        order_email = (order.contact_email or "").strip().lower()
        partner_email = (partner_user.email or "").strip().lower()
        if order_email and partner_email and order_email == partner_email:
            reasons.append("Запрещён самовыкуп: email получателя совпадает с email партнёра")

        order_phone = _normalize_phone(order.contact_phone)
        partner_phone = _normalize_phone(getattr(partner_user, "phone", "") or "")
        if order_phone and partner_phone and order_phone == partner_phone:
            reasons.append("Запрещён самовыкуп: телефон получателя совпадает с телефоном партнёра")
    return reasons


def _commission_for_order(order):
    try:
        return PartnerCommission.objects.select_related(
            "partner", "referral_link", "promo_code",
        ).get(order=order)
    except PartnerCommission.DoesNotExist:
        return None


def resolve_partner_for_order(order, request=None):
    """Определяет партнёра/источник для заказа (промокод -> атрибуция -> cookie)."""
    if order.promo_code_id:
        ppc = PartnerPromoCode.objects.filter(
            promo_code_id=order.promo_code_id, is_active=True, partner__is_active=True,
        ).select_related("partner").first()
        if ppc:
            return ppc.partner, None, order.promo_code, SOURCE_PROMO_CODE

    if order.user_id:
        attr = ReferralAttribution.objects.filter(
            user_id=order.user_id,
        ).select_related("partner", "referral_link", "promo_code").first()
        if attr and attr.partner and attr.partner.is_active:
            source_type = attr.source_type or SOURCE_URL
            return attr.partner, attr.referral_link, attr.promo_code, source_type

    if request is not None:
        marker = get_referral_marker(request)
        partner, link, promo_code, source_type = _resolve_marker_source(marker)
        if partner:
            return partner, link, promo_code, source_type or SOURCE_URL

    return None, None, None, None


def pending_orders_for_client(partner, user_id):
    if not user_id:
        return 0
    return PartnerCommission.objects.filter(
        partner=partner,
        order__user_id=user_id,
        status__in=[COMMISSION_PENDING, COMMISSION_APPROVED],
    ).count()


def calculate_commission(order, conditions):
    if conditions["reward_type"] == "percent":
        return (order.total_amount * conditions["reward_percent"] / Decimal("100")).quantize(Decimal("0.01"))
    return min(conditions["reward_fixed"], order.total_amount)


def partner_promo_for(order, promo_code):
    if not promo_code and order and order.promo_code_id:
        from apps.orders.models import PromoCode
        promo_code = PromoCode.objects.filter(pk=order.promo_code_id).first()
    if not promo_code:
        return None
    try:
        return promo_code.partner_promo
    except Exception:
        return None


def create_order_commission(order, request=None):
    """Создаёт начисление по заказу или фиксирует причину блокировки (анти-фарм)."""
    if not getattr(order, "pk", None):
        return None
    if _commission_for_order(order):
        return None

    partner, link, promo_code, source_type = resolve_partner_for_order(order, request)
    if partner is None:
        return None

    source = link or partner_promo_for(order, promo_code)
    conditions = effective_conditions(source=source, partner=partner)
    amount = calculate_commission(order, conditions)
    weight = order_weight_kg(order)

    status = COMMISSION_PENDING
    block_reason = ""

    if partner.payouts_blocked():
        status = COMMISSION_CANCELLED
        block_reason = "Не принят актуальный договор"
    else:
        fraud = anti_fraud_reasons(order, partner)
        if fraud:
            status = COMMISSION_CANCELLED
            block_reason = "; ".join(fraud)
        elif conditions["min_order_amount"] and order.total_amount < conditions["min_order_amount"]:
            status = COMMISSION_CANCELLED
            block_reason = "Сумма заказа ниже минимальной"
        elif conditions["min_order_weight_kg"] and weight < conditions["min_order_weight_kg"]:
            status = COMMISSION_CANCELLED
            block_reason = "Вес заказа ниже минимального"
        elif conditions["client_order_limit"]:
            if pending_orders_for_client(partner, order.user_id) >= conditions["client_order_limit"]:
                status = COMMISSION_CANCELLED
                block_reason = "Превышен лимит оплаченных заказов клиента"

    return PartnerCommission.objects.create(
        order=order,
        partner=partner,
        referral_link=link,
        promo_code=promo_code,
        source_type=source_type or SOURCE_URL,
        applied_percent=conditions["reward_percent"] if conditions["reward_type"] == "percent" else Decimal("0"),
        applied_fixed=conditions["reward_fixed"] if conditions["reward_type"] == "fixed" else Decimal("0"),
        order_amount=order.total_amount,
        order_weight_kg=weight,
        commission_amount=amount,
        status=status,
        block_reason=block_reason,
    )


def on_order_paid(order, saved_payment_method_id=""):
    """При подтверждённой оплате переводит начисление в approved (или отменяет)."""
    commission = _commission_for_order(order)
    if commission is None:
        return None
    if commission.status != COMMISSION_PENDING:
        return commission

    reasons = []
    if saved_payment_method_id:
        known = commission.partner.known_payment_method_ids()
        if known and saved_payment_method_id in known:
            reasons.append("Способ оплаты совпадает с платёжным методом партнёра")

    source = commission.referral_link or partner_promo_for(order, commission.promo_code)
    conditions = effective_conditions(source=source, partner=commission.partner)
    if conditions["client_order_limit"]:
        already = PartnerCommission.objects.filter(
            partner=commission.partner,
            order__user_id=order.user_id,
            status=COMMISSION_APPROVED,
        ).exclude(pk=commission.pk).count()
        if already >= conditions["client_order_limit"]:
            reasons.append("Превышен лимит оплаченных заказов клиента")

    if reasons:
        commission.status = COMMISSION_CANCELLED
        commission.block_reason = "; ".join(reasons)
        commission.save(update_fields=["status", "block_reason", "updated_at"])
        return commission

    commission.status = COMMISSION_APPROVED
    commission.block_reason = ""
    commission.save(update_fields=["status", "block_reason", "updated_at"])
    return commission


def on_order_refunded(order):
    commission = _commission_for_order(order)
    if commission is None:
        return None
    if commission.status in (COMMISSION_CANCELLED, COMMISSION_PAID):
        return commission
    commission.status = COMMISSION_CANCELLED
    commission.block_reason = "Возврат заказа"
    commission.save(update_fields=["status", "block_reason", "updated_at"])
    return commission



