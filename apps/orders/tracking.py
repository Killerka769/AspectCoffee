"""Сервисный слой отслеживания заказов и посылок."""
from django.core.cache import cache
from django.db.models import Q

from apps.orders.models import Order

CACHE_TIMEOUT = 15 * 60  # 15 минут

CARRIER_CDEK = "cdek"
CARRIER_POCHTA = "pochta"
CARRIER_COURIER = "courier"
CARRIER_PICKUP = "pickup"

CARRIER_LABELS = {
    CARRIER_CDEK: "СДЭК",
    CARRIER_POCHTA: "Почта России",
    CARRIER_COURIER: "Курьер",
    CARRIER_PICKUP: "Самовывоз",
}

STAGE_KEYS = ["created", "processing", "shipped", "in_transit", "delivered"]
STAGE_LABELS = {
    "created": "Оформлен",
    "processing": "В работе / обжарке",
    "shipped": "Передан в доставку",
    "in_transit": "В пути",
    "delivered": "Готов к выдаче / Доставлен",
}


def resolve_carrier(order):
    """Код службы доставки: явный ``carrier`` или вывод из типа доставки."""
    if order.carrier:
        return order.carrier
    if order.delivery_type in (Order.DELIVERY_CDEK_PVZ, Order.DELIVERY_CDEK_DOOR):
        return CARRIER_CDEK
    if order.delivery_type == Order.DELIVERY_COURIER:
        return CARRIER_COURIER
    if order.delivery_type == Order.DELIVERY_PICKUP:
        return CARRIER_PICKUP
    return ""


def get_tracking_number(order):
    return (order.tracking_number or order.cdek_track_number or "").strip()


def get_tracking_url(carrier, tracking_number):
    """Прямая ссылка на проверку груза на сайте перевозчика."""
    if not tracking_number:
        return ""
    if carrier == CARRIER_CDEK:
        return f"https://www.cdek.ru/ru/tracking?order_id={tracking_number}"
    if carrier == CARRIER_POCHTA:
        return f"https://www.pochta.ru/tracking#{tracking_number}"
    return ""


def find_order(tracking_number="", order_number="", contact=""):
    """Найти заказ по трек-номеру или по номеру заказа + контакту."""
    tracking_number = (tracking_number or "").strip()
    order_number = (order_number or "").strip()
    contact = (contact or "").strip()

    if tracking_number:
        return Order.objects.filter(
            Q(tracking_number=tracking_number) | Q(cdek_track_number=tracking_number)
        ).first()

    if order_number and contact:
        try:
            pk = int(order_number)
        except (TypeError, ValueError):
            return None
        qs = Order.objects.filter(pk=pk)
        if "@" in contact:
            return qs.filter(contact_email__iexact=contact).first()
        digits = "".join(ch for ch in contact if ch.isdigit())
        if digits:
            for o in qs:
                phone = "".join(ch for ch in (o.contact_phone or "") if ch.isdigit())
                if phone.endswith(digits[-10:]):
                    return o
    return None


def _order_stage_level(order):
    if order.status == Order.STATUS_CANCELLED:
        return -1
    if order.status == Order.STATUS_NEW:
        return 0
    if order.status in (Order.STATUS_PAID, Order.STATUS_ASSEMBLING):
        return 1
    if order.status == Order.STATUS_SHIPPED:
        return 2
    if order.status in (Order.STATUS_DELIVERED, Order.STATUS_COMPLETED):
        return 4
    return 0


def _cdek_stage_level(statuses):
    level = 0
    for s in statuses:
        name = (s.get("name") or s.get("code") or "").lower()
        if "создан" in name:
            level = max(level, 0)
        elif "принят" in name or "выдан" in name or "отправ" in name:
            level = max(level, 1)
        elif "в пути" in name or "транзит" in name:
            level = max(level, 3)
        elif "поступил" in name or "прибыл" in name:
            level = max(level, 3)
        elif "готов к выдаче" in name:
            level = max(level, 4)
        elif "вручен" in name or "доставлен" in name:
            level = max(level, 4)
    return level


def _build_stages(level):
    return [
        {"key": key, "label": STAGE_LABELS[key], "done": i <= level}
        for i, key in enumerate(STAGE_KEYS)
    ]


def _fetch_cdek(order):
    """Безопасно получить статусы СДЭК (None при любой ошибке/таймауте)."""
    try:
        from apps.delivery.cdek import CDEKClient
        uuid = str(order.cdek_order_uuid) if order.cdek_order_uuid else ""
        if not uuid:
            return None
        info = CDEKClient().get_order(uuid)
        if not info:
            return None
        entity = info.get("entity") or {}
        return {
            "statuses": entity.get("statuses") or [],
            "cdek_number": entity.get("cdek_number") or "",
        }
    except Exception:
        return None


def _format_history(statuses):
    history = []
    for s in reversed(statuses):
        history.append({
            "date": s.get("date_time", ""),
            "location": s.get("city", ""),
            "label": s.get("name") or s.get("code") or "",
        })
    return history


def _build_tracking_info(order):
    carrier = resolve_carrier(order)
    tracking_number = get_tracking_number(order)
    tracking_url = get_tracking_url(carrier, tracking_number)

    level = _order_stage_level(order)
    status_history = []

    if carrier == CARRIER_CDEK and (order.cdek_order_uuid or tracking_number):
        cdek = _fetch_cdek(order)
        if cdek:
            status_history = _format_history(cdek["statuses"])
            level = max(level, _cdek_stage_level(cdek["statuses"]))
            if cdek["cdek_number"] and not tracking_number:
                tracking_number = cdek["cdek_number"]
                tracking_url = get_tracking_url(carrier, tracking_number)

    if level < 0:
        stages = [{"key": "cancelled", "label": "Заказ отменён", "done": True}]
        current_stage = "cancelled"
    else:
        stages = _build_stages(level)
        current_stage = STAGE_KEYS[level] if level < len(STAGE_KEYS) else STAGE_KEYS[-1]

    return {
        "carrier_code": carrier,
        "carrier_label": CARRIER_LABELS.get(carrier, ""),
        "tracking_number": tracking_number,
        "tracking_url": tracking_url,
        "stages": stages,
        "current_stage": current_stage,
        "status_history": status_history,
    }


def get_order_tracking_info(order):
    """Данные отслеживания с кэшированием на 15 минут."""
    cache_key = f"order_tracking:{order.pk}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    info = _build_tracking_info(order)
    cache.set(cache_key, info, CACHE_TIMEOUT)
    return info
