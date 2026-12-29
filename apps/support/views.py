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
SHORT_WORD_THRESHOLD = 0.85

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


def _ratio_threshold(word):
    """Порог нечёткого сравнения по длине слова."""
    if len(word) <= 2:
        return 1.0  # 1–2 буквы — только точное совпадение
    if len(word) <= 6:
        return SHORT_WORD_THRESHOLD
    return FUZZY_THRESHOLD


def _fuzzy_ratio_gated(q_words, text_words):
    """Средняя похожесть слов запроса на слова текста.

    Каждое слово должно пройти свой порог по длине, иначе его вклад = 0.
    Возвращает 0.0, если ни одно слово запроса не совпало.
    """
    if not q_words:
        return 0.0
    total = 0.0
    matched = 0
    for qw in q_words:
        threshold = _ratio_threshold(qw)
        r = 0.0
        if threshold >= 1.0:
            if qw in text_words:
                r = 1.0
        else:
            for tw in text_words:
                ratio = difflib.SequenceMatcher(None, qw, tw).ratio()
                if ratio > r:
                    r = ratio
            if r < threshold:
                r = 0.0
        if r > 0:
            matched += 1
            total += r
    if matched == 0:
        return 0.0
    return total / len(q_words)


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
    """Возвращает (exact, fuzzy, weak, has_strong).

    exact/fuzzy — совпадения по question+keywords; weak — слабый вторичный
    вес по answer (учитывается только для запросов из 2+ слов).
    """
    q_words = _words(query)
    if not q_words:
        return [], [], [], False
    single_word = len(q_words) == 1
    exact, fuzzy, weak = [], [], []
    for item in items:
        primary = _normalize(f"{item.question} {item.keywords}")
        primary_words = _words(primary, min_len=3)
        if _exact_match(q_words, primary, primary_words):
            exact.append(item)
            continue
        ratio = _fuzzy_ratio_gated(q_words, primary_words)
        if ratio > 0:
            fuzzy.append((ratio, item))
            continue
        if not single_word:
            answer_words = _words(_normalize(item.answer), min_len=3)
            a_ratio = _fuzzy_ratio_gated(q_words, answer_words)
            if a_ratio > 0:
                weak.append((a_ratio, item))
    fuzzy.sort(key=lambda x: -x[0])
    weak.sort(key=lambda x: -x[0])
    has_strong = bool(exact or fuzzy)
    return exact, [i for _, i in fuzzy], [i for _, i in weak], has_strong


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
            exact, fuzzy, weak, has_strong = _search_faq(q, items)
            candidates = exact + fuzzy
            if not has_strong:
                candidates += weak
            results = candidates[:10]
            if results and has_strong:
                # Не смешиваем интенты: оставляем карточки только с тем же
                # действием, что и у самого релевантного ответа.
                best_action = results[0].action or ""
                results = [results[0]] + [i for i in results[1:] if (i.action or "") == best_action]
            if results:
                return Response({"query": q, "results": [_serialize_faq(i) for i in results]})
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

        if not request.data.get("consent"):
            return Response(
                {"detail": "Необходимо согласие на обработку персональных данных."},
                status=400,
            )

        name = (request.data.get("name") or "").strip()[:120]
        contact = (request.data.get("contact") or "").strip()[:200]
        message = (request.data.get("message") or "").strip()[:2000]
        order_number = (request.data.get("order_number") or "").strip()[:50]

        if not name or not contact or not message:
            return Response({"detail": "Заполните имя, контакт и сообщение."}, status=400)

        from django.conf import settings
        from django.utils import timezone

        ticket = SupportRequest.objects.create(
            name=name,
            contact=contact,
            order_number=order_number,
            message=message,
            consent_given_at=timezone.now(),
            consent_ip=(request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR") or "").strip() or None,
            consent_version=settings.PD_CONSENT_VERSION,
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
