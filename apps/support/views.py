import difflib
import re

from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from apps.orders.tracking import find_order, get_order_tracking_info
from apps.support.models import FaqBotItem, SupportRequest


class FaqThrottle(AnonRateThrottle):
    scope = "support_faq"
    rate = "30/minute"


class TicketThrottle(AnonRateThrottle):
    scope = "support_ticket"
    rate = "5/minute"


FUZZY_THRESHOLD = 0.78

_SUFFIXES = [
    "ость", "ами", "ями", "ах", "ях", "ой", "ей", "ый", "ий", "ая", "яя",
    "ое", "ее", "ые", "ие", "ов", "ев", "ин", "а", "я", "о", "е", "ы", "и",
    "у", "ю", "ом", "ем", "ть", "ти",
]


def _stem(word):
    w = word.lower()
    for s in _SUFFIXES:
        if w.endswith(s) and len(w) - len(s) >= 3:
            return w[: len(w) - len(s)]
    return w


def _normalize(text):
    t = (text or "").lower()
    t = t.replace("ё", "е")
    return re.sub(r"[^\w\s]", " ", t)


def _words(text, min_len=2):
    return [w for w in _normalize(text).split() if len(w) >= min_len]


def _fuzzy_ratio(q_words, text_words):
    """Лучшая попарная похожесть слов (difflib)."""
    best = 0.0
    for qw in q_words:
        for tw in text_words:
            r = difflib.SequenceMatcher(None, qw, tw).ratio()
            if r > best:
                best = r
    return best


def _exact_match(q_words, text, text_words):
    for qw in q_words:
        if qw in text:
            continue
        stem = _stem(qw)
        if any(tw.startswith(stem) for tw in text_words):
            continue
        return False
    return True


def _search_faq(query, items):
    """Возвращает (exact_matches, fuzzy_matches)."""
    q_words = _words(query)
    if not q_words:
        return [], []
    exact_matches = []
    fuzzy_matches = []
    for item in items:
        text = _normalize(f"{item.question} {item.keywords} {item.answer}")
        text_words = _words(text, min_len=3)
        if _exact_match(q_words, text, text_words):
            exact_matches.append(item)
            continue
        ratio = _fuzzy_ratio(q_words, text_words)
        if ratio >= FUZZY_THRESHOLD:
            fuzzy_matches.append((ratio, item))
    fuzzy_matches.sort(key=lambda x: -x[0])
    return exact_matches, [item for _, item in fuzzy_matches]


def _nearest(query, items, n=3):
    q_words = _words(query)
    scored = []
    for item in items:
        text = _normalize(f"{item.question} {item.keywords}")
        text_words = _words(text, min_len=3)
        scored.append((_fuzzy_ratio(q_words, text_words), item))
    scored.sort(key=lambda x: -x[0])
    return [item for _, item in scored[:n]]


def _serialize_faq(item):
    return {
        "id": item.pk,
        "question": item.question,
        "answer": item.answer,
        "button_text": item.button_text,
        "button_url": item.button_url,
        "action": item.action or "",
    }


class FaqView(APIView):
    permission_classes = []
    throttle_classes = [FaqThrottle]

    def get(self, request):
        q = (request.GET.get("q") or "").strip()
        items = list(FaqBotItem.objects.filter(is_active=True).order_by("order", "id"))
        if q:
            exact, fuzzy = _search_faq(q, items)
            results = [_serialize_faq(i) for i in (exact + fuzzy)][:10]
            if results:
                return Response({"query": q, "results": results})
            suggestions = [_serialize_faq(i) for i in _nearest(q, items, 3)]
            return Response({
                "query": q,
                "results": [],
                "fallback": True,
                "message": "Не нашёл точный ответ, но вот похожие вопросы:",
                "suggestions": suggestions,
            })
        featured = [_serialize_faq(i) for i in items if i.is_featured][:6]
        return Response({"featured": featured})


class TicketView(APIView):
    permission_classes = []
    throttle_classes = [TicketThrottle]

    def post(self, request):
        # honeypot-поле
        if request.data.get("website"):
            return Response({"ok": True})

        name = (request.data.get("name") or "").strip()[:120]
        contact = (request.data.get("contact") or "").strip()[:200]
        message = (request.data.get("message") or "").strip()[:2000]
        order_number = (request.data.get("order_number") or "").strip()[:50]

        if not name or not contact or not message:
            return Response({"detail": "Заполните имя, контакт и сообщение."}, status=400)

        ticket = SupportRequest.objects.create(
            name=name, contact=contact, order_number=order_number, message=message,
        )
        from apps.support.tasks import notify_manager

        try:
            notify_manager.delay(ticket.pk)
        except Exception:
            pass
        return Response({"ok": True, "id": ticket.pk}, status=201)


class TrackView(APIView):
    permission_classes = []
    throttle_classes = [FaqThrottle]

    def get(self, request):
        order = find_order(
            tracking_number=request.GET.get("tracking_number", ""),
            order_number=request.GET.get("order_number", ""),
            contact=request.GET.get("contact", ""),
        )
        if not order:
            return Response({"detail": "Заказ не найден. Проверьте данные."}, status=404)
        return Response(get_order_tracking_info(order))
