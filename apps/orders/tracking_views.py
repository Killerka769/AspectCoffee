from django.shortcuts import render

from apps.orders.tracking import find_order, get_order_tracking_info


def track_order(request):
    result = None
    error = None

    tracking_number = (request.GET.get("tracking_number") or "").strip()
    order_number = (request.GET.get("order_number") or "").strip()
    contact = (request.GET.get("contact") or "").strip()

    if tracking_number:
        order = find_order(tracking_number=tracking_number)
        if order:
            result = get_order_tracking_info(order)
        else:
            error = "Заказ по этому трек-номеру не найден."
    elif order_number and contact:
        order = find_order(order_number=order_number, contact=contact)
        if order:
            result = get_order_tracking_info(order)
        else:
            error = "Заказ не найден. Проверьте номер заказа и телефон или email."
    elif order_number and not contact:
        error = "Укажите телефон или email для поиска по номеру заказа."
    elif contact and not order_number:
        error = "Укажите номер заказа."

    return render(request, "orders/track.html", {"result": result, "error": error})
