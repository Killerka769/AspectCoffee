from django.db.models import Q
from django.shortcuts import render

from apps.orders.models import Order
from apps.orders.tracking import get_order_tracking_info


def _phone_digits(value):
    return "".join(ch for ch in (value or "") if ch.isdigit())


def track_order(request):
    result = None
    error = None

    tracking_number = (request.GET.get("tracking_number") or "").strip()
    order_number = (request.GET.get("order_number") or "").strip()
    contact = (request.GET.get("contact") or "").strip()

    if tracking_number:
        order = Order.objects.filter(
            Q(tracking_number=tracking_number) | Q(cdek_track_number=tracking_number)
        ).first()
        if order:
            result = get_order_tracking_info(order)
        else:
            error = "Заказ по этому трек-номеру не найден."
    elif order_number and contact:
        try:
            pk = int(order_number)
        except (TypeError, ValueError):
            pk = None
        order = None
        if pk:
            qs = Order.objects.filter(pk=pk)
            if "@" in contact:
                order = qs.filter(contact_email__iexact=contact).first()
            else:
                digits = _phone_digits(contact)
                if digits:
                    for o in qs:
                        if _phone_digits(o.contact_phone).endswith(digits[-10:]):
                            order = o
                            break
        if order:
            result = get_order_tracking_info(order)
        else:
            error = "Заказ не найден. Проверьте номер заказа и телефон или email."
    elif order_number and not contact:
        error = "Укажите телефон или email для поиска по номеру заказа."
    elif contact and not order_number:
        error = "Укажите номер заказа."

    return render(request, "orders/track.html", {"result": result, "error": error})
