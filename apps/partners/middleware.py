from .services import SESSION_KEY, COOKIE_NAME, SIGNING_SALT, loads


class ReferralPersistenceMiddleware:
    """Переносит подписанную cookie в сессию, если сессия ещё пустая.

    Нужен, например, когда покупатель перешёл по ссылке в одном браузерном
    табе, а оформление/регистрация происходят в свежей сессии без обращения
    к ``/r/<slug>/``.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            if SESSION_KEY not in request.session:
                raw = request.COOKIES.get(COOKIE_NAME)
                if raw:
                    marker = loads(raw, salt=SIGNING_SALT)
                    request.session[SESSION_KEY] = marker
        except Exception:
            pass
        return self.get_response(request)
