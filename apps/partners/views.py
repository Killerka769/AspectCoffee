from datetime import datetime, timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .models import (
    ContractAcceptance,
    Partner,
    PartnerCommission,
    PartnerPromoCode,
    ReferralAttribution,
    ReferralClick,
    ReferralLink,
    COMMISSION_APPROVED,
    COMMISSION_PAID,
)
from .services import (
    effective_conditions,
    record_referral_click,
    set_referral_marker,
)


@require_GET
def referral_landing(request, slug):
    """Обрабатывает переход по /r/<slug>/: клик + cookie + редирект в каталог."""
    link = get_object_or_404(
        ReferralLink.objects.select_related("partner"),
        slug=slug, is_active=True, partner__is_active=True,
    )
    if not request.session.session_key:
        request.session.create()

    record_referral_click(request, link)
    response = redirect(_safe_target(link.target_url))

    conditions = effective_conditions(source=link, partner=link.partner)
    set_referral_marker(
        request, response,
        partner=link.partner, link=link,
        source_type="url", cookie_days=conditions.get("cookie_days"),
    )
    return response


def _safe_target(target_url, fallback="/catalog/"):
    target = (target_url or "").strip()
    if not target or not target.startswith("/") or target.startswith("//"):
        return fallback
    return target


@require_GET
def contract_download(request, token):
    from .models import PartnerContract

    contract = get_object_or_404(PartnerContract, public_token=token)
    try:
        fh = contract.file.open("rb")
    except Exception:
        raise Http404("Файл договора недоступен")
    return FileResponse(fh, as_attachment=True, filename=contract.file.name.split("/")[-1])


@require_GET
def contract_public(request, token):
    """Публичная страница договора: скачивание и принятие условий."""
    from .models import PartnerContract

    contract = get_object_or_404(PartnerContract, public_token=token)
    return render(request, "partners/contract_public.html", {
        "contract": contract,
        "accepted_recently": ContractAcceptance.objects.filter(
            contract=contract,
            contract_version=contract.version,
            file_sha256=contract.file_sha256,
        ).exists(),
    })


@require_POST
def contract_accept(request, token):
    from .models import PartnerContract

    contract = get_object_or_404(PartnerContract, public_token=token)
    full_name = (request.POST.get("full_name") or "").strip()
    if not full_name:
        messages.error(request, "Укажите ФИО.")
        return redirect("partners:contract_public", token=token)

    user = request.user if request.user.is_authenticated else None
    if not request.session.session_key:
        request.session.create()

    acceptance = ContractAcceptance.objects.create(
        user=user,
        contract=contract,
        session_key=request.session.session_key,
        full_name=full_name,
        inn=(request.POST.get("inn") or "").strip(),
        phone=(request.POST.get("phone") or "").strip(),
        org_name=(request.POST.get("org_name") or "").strip(),
        signed_scan=request.FILES.get("signed_scan"),
        contract_version=contract.version,
        file_sha256=contract.file_sha256,
        ip_address=(request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR") or "").strip() or None,
        user_agent=(request.META.get("HTTP_USER_AGENT") or "")[:500],
    )
    messages.success(request, "Условия договора приняты и зафиксированы.")
    if user is not None:
        return redirect("users:promo")
    return redirect("partners:contract_public", token=token)


def _mask(value, visible=1, placeholder="*"):
    text = str(value or "")
    if len(text) <= visible:
        return placeholder * len(text) if text else "—"
    return text[:visible] + placeholder * (len(text) - visible)


def _mask_phone(value):
    digits = "".join(ch for ch in (value or "") if ch.isdigit())
    if not digits:
        return "—"
    return "+" + digits[:2] + "***" + digits[-2:]


def _resolve_range(period, date_from, date_to):
    start = None
    end = None
    try:
        if date_from:
            start = timezone.make_aware(datetime.strptime(date_from, "%Y-%m-%d").replace(hour=0, minute=0), timezone.get_current_timezone())
    except ValueError:
        pass
    try:
        if date_to:
            end = timezone.make_aware(datetime.strptime(date_to, "%Y-%m-%d").replace(hour=23, minute=59, second=59), timezone.get_current_timezone())
    except ValueError:
        pass

    if start is None:
        now = timezone.now()
        if period == "week":
            start = now - timedelta(days=7)
        elif period == "month":
            start = now - timedelta(days=30)
        elif period == "year":
            start = now - timedelta(days=365)
        else:
            start = None
    return start, end


@login_required
def partner_cabinet(request):
    # Если договор ранее был принят в этой сессии гостем (по session_key),
    # связываем его с вошедшим пользователем.
    if request.session.session_key:
        ContractAcceptance.objects.filter(
            session_key=request.session.session_key,
            user__isnull=True,
        ).update(user=request.user)

    partner = (
        Partner.objects.filter(user=request.user, is_active=True)
        .select_related("contract", "user")
        .first()
    )
    if partner is None:
        return render(request, "users/promo.html", {
            "section": "promo", "partner": None,
        })

    conditions = effective_conditions(partner=partner)
    links = list(partner.referral_links.filter(is_active=True))
    promos = list(
        PartnerPromoCode.objects.filter(partner=partner, is_active=True)
        .select_related("promo_code")
    )

    period = request.GET.get("period", "all")
    date_from = request.GET.get("date_from", "")
    date_to = request.GET.get("date_to", "")
    filter_link = request.GET.get("filter_link", "")
    filter_promo = request.GET.get("filter_promo", "")
    start, end = _resolve_range(period, date_from, date_to)

    commissions_qs = PartnerCommission.objects.filter(partner=partner)
    if start:
        commissions_qs = commissions_qs.filter(order__created_at__gte=start)
    if end:
        commissions_qs = commissions_qs.filter(order__created_at__lte=end)
    if filter_link:
        commissions_qs = commissions_qs.filter(referral_link_id=filter_link)
    if filter_promo:
        commissions_qs = commissions_qs.filter(promo_code_id=filter_promo)

    clicks_qs = ReferralClick.objects.filter(link__partner=partner, is_unique=True)
    if start:
        clicks_qs = clicks_qs.filter(created_at__gte=start)
    if end:
        clicks_qs = clicks_qs.filter(created_at__lte=end)
    if filter_link:
        clicks_qs = clicks_qs.filter(link_id=filter_link)

    attrib_qs = ReferralAttribution.objects.filter(partner=partner)
    if start:
        attrib_qs = attrib_qs.filter(created_at__gte=start)
    if end:
        attrib_qs = attrib_qs.filter(created_at__lte=end)
    if filter_link:
        attrib_qs = attrib_qs.filter(referral_link_id=filter_link)
    if filter_promo:
        attrib_qs = attrib_qs.filter(promo_code_id=filter_promo)

    commissions = list(
        commissions_qs.select_related("order", "referral_link", "promo_code")
        .prefetch_related("order__items")
        .order_by("-order__created_at")
    )

    clicks_count = clicks_qs.count()
    accounts_count = attrib_qs.count()
    orders_total = len(commissions)
    paid_orders = sum(1 for c in commissions if c.status == COMMISSION_APPROVED)
    conversion = round(paid_orders / clicks_count * 100, 1) if clicks_count else 0

    orders_sum = sum((c.order_amount or Decimal("0")) for c in commissions)
    items_qty = 0
    items_weight_kg = Decimal("0")
    for c in commissions:
        items_qty += sum((i.qty or 0) for i in c.order.items.all())
        items_weight_kg += c.order_weight_kg or Decimal("0")

    pending_sum = sum((c.commission_amount or Decimal("0")) for c in commissions if c.status == "pending")
    approved_sum = sum((c.commission_amount or Decimal("0")) for c in commissions if c.status == COMMISSION_APPROVED)
    paid_sum = sum((c.commission_amount or Decimal("0")) for c in commissions if c.status == COMMISSION_PAID)

    order_rows = []
    for c in commissions:
        order = c.order
        items = []
        for i in order.items.all():
            weight = 0
            if i.variant_id and i.variant and getattr(i.variant, "weight", 0):
                weight = i.variant.weight
            items.append({
                "name": i.product_name or "—",
                "description": i.variant_description or "—",
                "qty": i.qty or 0,
                "weight": weight,
            })
        source = ""
        if c.referral_link_id:
            source = f"/r/{c.referral_link.slug}/"
        elif c.promo_code_id:
            source = c.promo_code.code
        order_rows.append({
            "order_id": order.pk,
            "created_at": order.created_at,
            "payment_status": order.get_payment_status_display(),
            "source": source,
            "items": items,
            "total": order.total_amount,
            "commission": c.commission_amount,
            "status": c.status,
        })

    stats = {
        "clicks": clicks_count,
        "accounts": accounts_count,
        "orders_total": orders_total,
        "paid_orders": paid_orders,
        "conversion": conversion,
        "orders_sum": orders_sum,
        "items_qty": items_qty,
        "items_weight_kg": items_weight_kg,
        "pending_sum": pending_sum,
        "approved_sum": approved_sum,
        "paid_sum": paid_sum,
    }

    return render(request, "users/promo.html", {
        "section": "promo",
        "partner": partner,
        "conditions": conditions,
        "links": links,
        "promos": promos,
        "stats": stats,
        "order_rows": order_rows,
        "need_contract_accept": bool(partner.contract) and not partner.has_accepted_contract(),
        "payouts_blocked": partner.payouts_blocked(),
        "period": period,
        "date_from": date_from,
        "date_to": date_to,
        "filter_link": filter_link,
        "filter_promo": filter_promo,
    })


