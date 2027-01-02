import hashlib
import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


REWARD_PERCENT = "percent"
REWARD_FIXED = "fixed"
REWARD_TYPE_CHOICES = [
    (REWARD_PERCENT, "Процент от суммы заказа (%)"),
    (REWARD_FIXED, "Фиксированная сумма (₽)"),
]

SOURCE_URL = "url"
SOURCE_PROMO_CODE = "promo_code"
SOURCE_TYPE_CHOICES = [
    (SOURCE_URL, "Реферальная ссылка"),
    (SOURCE_PROMO_CODE, "Промокод"),
]

PARTNER_ROLE_EMPLOYEE = "employee"
PARTNER_ROLE_BLOGGER = "blogger"
PARTNER_ROLE_B2B = "b2b"
PARTNER_ROLE_CHOICES = [
    (PARTNER_ROLE_EMPLOYEE, "Сотрудник"),
    (PARTNER_ROLE_BLOGGER, "Блогер"),
    (PARTNER_ROLE_B2B, "B2B-партнёр"),
]

PAYOUT_BANK_TRANSFER = "bank_transfer"
PAYOUT_CARD = "card"
PAYOUT_PHONE = "phone"
PAYOUT_METHOD_CHOICES = [
    (PAYOUT_BANK_TRANSFER, "Перевод на расчётный счёт"),
    (PAYOUT_CARD, "Перевод на карту"),
    (PAYOUT_PHONE, "Перевод по номеру телефона"),
]

COMMISSION_PENDING = "pending"
COMMISSION_APPROVED = "approved"
COMMISSION_CANCELLED = "cancelled"
COMMISSION_PAID = "paid"
COMMISSION_STATUS_CHOICES = [
    (COMMISSION_PENDING, "Ожидает оплаты"),
    (COMMISSION_APPROVED, "Оплачен (к выплате)"),
    (COMMISSION_CANCELLED, "Отменён / возвращён"),
    (COMMISSION_PAID, "Выплачено"),
]

PAYOUT_PENDING = "pending"
PAYOUT_PAID = "paid"
PAYOUT_CANCELLED = "cancelled"
PAYOUT_STATUS_CHOICES = [
    (PAYOUT_PENDING, "Ожидает выплаты"),
    (PAYOUT_PAID, "Выплачено"),
    (PAYOUT_CANCELLED, "Отменено"),
]


def validate_contract_file_extension(value):
    ext = (value.name or "").rsplit(".", 1)[-1].lower()
    if ext not in ("pdf", "docx", "doc"):
        raise ValidationError("Допустимые форматы договора: PDF, DOCX, DOC.")


def validate_acceptance_scan_extension(value):
    ext = (value.name or "").rsplit(".", 1)[-1].lower()
    if ext not in ("pdf", "jpg", "jpeg", "png"):
        raise ValidationError("Приложите подписанный скан в формате PDF, JPG, JPEG или PNG.")




def _generate_public_token():
    return secrets.token_urlsafe(27)


class GlobalReferralSettings(models.Model):
    """Общие правила реферальной/партнёрской программы по умолчанию."""

    reward_type = models.CharField(
        "Тип вознаграждения", max_length=10,
        choices=REWARD_TYPE_CHOICES, default=REWARD_PERCENT,
    )
    reward_percent = models.DecimalField(
        "Вознаграждение (%)", max_digits=6, decimal_places=2, default=5,
        help_text="Процент от суммы оплаченного заказа, начисляемый партнёру.",
    )
    reward_fixed = models.DecimalField(
        "Вознаграждение (₽)", max_digits=12, decimal_places=2, default=0,
    )
    buyer_discount_percent = models.PositiveIntegerField(
        "Скидка покупателю (%)", default=5,
        help_text="Автоматически применяется к заказу привлечённого покупателя.",
    )
    cookie_days = models.PositiveIntegerField("Срок жизни cookie (дней)", default=30)
    client_order_limit = models.PositiveIntegerField(
        "Лимит оплаченных заказов на привлечённого клиента", default=0,
        help_text="0 — без лимита.",
    )
    min_order_amount = models.DecimalField(
        "Минимальная сумма заказа (₽)", max_digits=12, decimal_places=2, default=0,
        help_text="0 — без ограничения.",
    )
    min_order_weight_kg = models.DecimalField(
        "Минимальный вес заказа (кг)", max_digits=10, decimal_places=3, default=0,
        help_text="0 — без ограничения.",
    )
    block_payments_without_contract = models.BooleanField(
        "Блокировать выплаты без принятого договора", default=False,
        help_text="Партнёры с неподписанным/устаревшим договором не получают новые начисления.",
    )
    default_contract = models.ForeignKey(
        "PartnerContract", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="default_for_settings",
        verbose_name="Договор по умолчанию",
        help_text="Подставляется новому партнёру автоматически, если не выбран индивидуальный договор.",
    )
    created_at = models.DateTimeField("Создано", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлено", auto_now=True)

    class Meta:
        verbose_name = "Глобальные правила реферальной программы"
        verbose_name_plural = "Глобальные правила реферальной программы"

    def __str__(self):
        return "Глобальные правила реферальной программы"

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class PartnerContract(models.Model):
    """Договор с партнёром: файл, версия и правила пере-акцепта."""

    title = models.CharField("Название", max_length=255)
    number = models.CharField("Номер", max_length=100, blank=True)
    date = models.DateField("Дата", null=True, blank=True)
    version = models.CharField("Версия", max_length=64, default="1")
    file = models.FileField(
        "Файл договора", upload_to="partner_contracts/",
        validators=[validate_contract_file_extension],
    )
    file_sha256 = models.CharField(
        "SHA-256 файла", max_length=64, blank=True, editable=False,
    )
    public_token = models.CharField(
        "Публичный токен", max_length=64, unique=True, blank=True,
    )
    require_reaccept = models.BooleanField(
        "Требовать повторное принятие", default=False,
        help_text="При смене файла/версии или включении флага прежние согласия считаются устаревшими.",
    )
    created_at = models.DateTimeField("Создано", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлено", auto_now=True)

    class Meta:
        verbose_name = "Договор с партнёром"
        verbose_name_plural = "Договоры с партнёрами"
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.title} (v{self.version})"

    def save(self, *args, **kwargs):
        if not self.public_token:
            self.public_token = _generate_public_token()
        try:
            if self.file:
                raw = getattr(self.file, "file", None)
                if raw is not None and hasattr(raw, "seek"):
                    raw.seek(0)
                    self.file_sha256 = hashlib.sha256(raw.read()).hexdigest()
                    raw.seek(0)
                else:
                    self.file.open("rb")
                    try:
                        self.file_sha256 = hashlib.sha256(self.file.read()).hexdigest()
                    finally:
                        self.file.close()
        except Exception:
            pass
        super().save(*args, **kwargs)


class ContractAcceptance(models.Model):
    """Факт принятия условий договора (авторизованным пользователем или гостем)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        null=True, blank=True, related_name="contract_acceptances",
        verbose_name="Пользователь",
    )
    contract = models.ForeignKey(
        PartnerContract, on_delete=models.CASCADE,
        related_name="acceptances", verbose_name="Договор",
    )
    session_key = models.CharField("Ключ сессии", max_length=40, blank=True)
    full_name = models.CharField("ФИО", max_length=255)
    inn = models.CharField("ИНН", max_length=12, blank=True)
    phone = models.CharField("Телефон", max_length=20, blank=True)
    org_name = models.CharField("Название ИП или ООО", max_length=255, blank=True)
    signed_scan = models.FileField(
        "Подписанный скан", upload_to="contract_acceptances/",
        null=True, blank=True, validators=[validate_acceptance_scan_extension],
    )
    contract_version = models.CharField("Версия договора", max_length=64)
    file_sha256 = models.CharField("SHA-256 файла", max_length=64, blank=True)
    accepted_at = models.DateTimeField("Принято", auto_now_add=True)
    ip_address = models.GenericIPAddressField("IP-адрес", null=True, blank=True)
    user_agent = models.CharField("User-Agent", max_length=500, blank=True)

    class Meta:
        verbose_name = "Принятие договора"
        verbose_name_plural = "Принятия договоров"
        ordering = ["-accepted_at"]
        indexes = [
            models.Index(fields=["user", "-accepted_at"]),
            models.Index(fields=["contract", "-accepted_at"]),
        ]

    def __str__(self):
        who = self.user.email if self.user_id else self.session_key or "гость"
        return f"{who} — {self.contract}"


class Partner(models.Model):
    """Партнёр: связь 1:1 с пользователем. Создаётся ТОЛЬКО в админке."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="partner_profile", verbose_name="Пользователь",
    )
    role = models.CharField(
        "Роль", max_length=20, choices=PARTNER_ROLE_CHOICES,
        default=PARTNER_ROLE_EMPLOYEE,
    )
    is_active = models.BooleanField("Активен", default=True)
    contract = models.ForeignKey(
        PartnerContract, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="partners", verbose_name="Договор",
    )
    reward_type = models.CharField(
        "Тип вознаграждения", max_length=10,
        choices=REWARD_TYPE_CHOICES, null=True, blank=True,
    )
    reward_percent = models.DecimalField(
        "Вознаграждение (%)", max_digits=6, decimal_places=2, null=True, blank=True,
    )
    reward_fixed = models.DecimalField(
        "Вознаграждение (₽)", max_digits=12, decimal_places=2, null=True, blank=True,
    )
    buyer_discount_percent = models.PositiveIntegerField(
        "Скидка покупателю (%)", null=True, blank=True,
        help_text="Переопределяет глобальную скидку для покупателей этого партнёра. Пусто — берётся из глобальных правил.",
    )
    client_order_limit = models.PositiveIntegerField(
        "Лимит заказов клиента", null=True, blank=True,
        help_text="Пусто — берётся из глобальных правил.",
    )
    min_order_amount = models.DecimalField(
        "Минимальная сумма заказа (₽)", max_digits=12, decimal_places=2,
        null=True, blank=True,
    )
    min_order_weight_kg = models.DecimalField(
        "Минимальный вес заказа (кг)", max_digits=10, decimal_places=3,
        null=True, blank=True,
    )
    cookie_days = models.PositiveIntegerField("Срок cookie (дней)", null=True, blank=True)

    payout_method = models.CharField(
        "Способ выплаты", max_length=20, choices=PAYOUT_METHOD_CHOICES,
        default=PAYOUT_CARD, blank=True,
    )
    payout_full_name = models.CharField("Получатель (ФИО)", max_length=255, blank=True)
    payout_phone = models.CharField("Телефон получателя", max_length=20, blank=True)
    payout_card_number = models.CharField("Номер карты", max_length=25, blank=True)
    payout_bank_name = models.CharField("Банк", max_length=255, blank=True)
    payout_bik = models.CharField("БИК", max_length=9, blank=True)
    payout_account = models.CharField("Расчётный счёт", max_length=25, blank=True)
    payout_inn = models.CharField("ИНН", max_length=12, blank=True)
    yookassa_payment_method_id = models.CharField(
        "ID способа оплаты ЮKassa", max_length=100, blank=True,
        help_text="Для анти-фарм проверки самовыкупа.",
    )

    created_at = models.DateTimeField("Создан", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлён", auto_now=True)

    class Meta:
        verbose_name = "Партнёр"
        verbose_name_plural = "Партнёры"
        ordering = ["-created_at"]

    def __str__(self):
        return self.user.email

    def accepted_current_contract(self):
        contract = self.contract
        if not contract:
            return True
        if not contract.require_reaccept:
            return True
        return ContractAcceptance.objects.filter(
            user=self.user,
            contract=contract,
            contract_version=contract.version,
            file_sha256=contract.file_sha256,
        ).exists()

    def has_accepted_contract(self):
        """True, если актуальная версия договора принята пользователем.

        В отличие от ``accepted_current_contract`` не пропускает договоры
        с ``require_reaccept=False`` — факт согласия проверяется всегда.
        """
        contract = self.contract
        if not contract:
            return True
        return ContractAcceptance.objects.filter(
            user=self.user,
            contract=contract,
            contract_version=contract.version,
            file_sha256=contract.file_sha256,
        ).exists()

    def needs_contract_reaccept(self):
        contract = self.contract
        if not contract:
            return False
        return contract.require_reaccept and not self.accepted_current_contract()

    def payouts_blocked(self):
        return self.needs_contract_reaccept() and GlobalReferralSettings.load().block_payments_without_contract

    def known_payment_method_ids(self):
        ids = set()
        if self.yookassa_payment_method_id:
            ids.add(self.yookassa_payment_method_id)
        if self.user_id:
            for card in self.user.saved_cards.exclude(payment_method_id=""):
                ids.add(card.payment_method_id)
        return ids


class ReferralLink(models.Model):
    """Реферальная ссылка партнёра. Создаётся ТОЛЬКО в админке."""

    partner = models.ForeignKey(
        Partner, on_delete=models.CASCADE, related_name="referral_links",
        verbose_name="Партнёр",
    )
    name = models.CharField("Название кампании", max_length=255)
    slug = models.SlugField("Slug", max_length=120, unique=True, db_index=True)
    target_url = models.CharField(
        "Целевой URL", max_length=500, default="/catalog/",
        help_text="Внутренний путь, например /catalog/.",
    )
    contract = models.ForeignKey(
        PartnerContract, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="referral_links", verbose_name="Договор",
    )
    is_active = models.BooleanField("Активна", default=True)
    reward_type = models.CharField(
        "Тип вознаграждения", max_length=10,
        choices=REWARD_TYPE_CHOICES, null=True, blank=True,
    )
    reward_percent = models.DecimalField(
        "Вознаграждение (%)", max_digits=6, decimal_places=2, null=True, blank=True,
    )
    reward_fixed = models.DecimalField(
        "Вознаграждение (₽)", max_digits=12, decimal_places=2, null=True, blank=True,
    )
    buyer_discount_percent = models.PositiveIntegerField(
        "Скидка покупателю (%)", null=True, blank=True,
        help_text="Переопределяет скидку покупателя для этой ссылки. Пусто — берётся из правил партнёра или глобальных.",
    )
    client_order_limit = models.PositiveIntegerField(
        "Лимит заказов клиента", null=True, blank=True,
    )
    min_order_amount = models.DecimalField(
        "Минимальная сумма заказа (₽)", max_digits=12, decimal_places=2,
        null=True, blank=True,
    )
    min_order_weight_kg = models.DecimalField(
        "Минимальный вес заказа (кг)", max_digits=10, decimal_places=3,
        null=True, blank=True,
    )
    cookie_days = models.PositiveIntegerField("Срок cookie (дней)", null=True, blank=True)
    created_at = models.DateTimeField("Создана", auto_now_add=True)

    class Meta:
        verbose_name = "Реферальная ссылка"
        verbose_name_plural = "Реферальные ссылки"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} (/r/{self.slug}/)"

    def public_url(self, request=None):
        path = f"/r/{self.slug}/"
        if request is not None:
            return request.build_absolute_uri(path)
        return path


class ReferralClick(models.Model):
    """Учёт кликов по реферальной ссылке (фильтрация повторов по IP/сессии)."""

    link = models.ForeignKey(
        ReferralLink, on_delete=models.CASCADE, related_name="clicks",
        verbose_name="Ссылка",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="referral_clicks", verbose_name="Пользователь",
    )
    ip_address = models.GenericIPAddressField("IP-адрес", null=True, blank=True)
    user_agent = models.CharField("User-Agent", max_length=500, blank=True)
    session_key = models.CharField("Ключ сессии", max_length=40, blank=True)
    referer = models.CharField("Referer", max_length=500, blank=True)
    is_unique = models.BooleanField("Уникальный", default=True)
    created_at = models.DateTimeField("Клик", auto_now_add=True)

    class Meta:
        verbose_name = "Клик по реферальной ссылке"
        verbose_name_plural = "Клики по реферальным ссылкам"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["link", "-created_at"]),
            models.Index(fields=["session_key", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.link.slug} — {self.created_at:%d.%m.%Y %H:%M}"


class PartnerPromoCode(models.Model):
    """Связь промокода с партнёром (ввод кода привязывает клиента без ссылки)."""

    partner = models.ForeignKey(
        Partner, on_delete=models.CASCADE, related_name="partner_promo_codes",
        verbose_name="Партнёр",
    )
    promo_code = models.OneToOneField(
        "orders.PromoCode", on_delete=models.CASCADE,
        related_name="partner_promo", verbose_name="Промокод",
    )
    contract = models.ForeignKey(
        PartnerContract, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="partner_promo_codes", verbose_name="Договор",
    )
    is_active = models.BooleanField("Активен", default=True)
    reward_type = models.CharField(
        "Тип вознаграждения", max_length=10,
        choices=REWARD_TYPE_CHOICES, null=True, blank=True,
    )
    reward_percent = models.DecimalField(
        "Вознаграждение (%)", max_digits=6, decimal_places=2, null=True, blank=True,
    )
    reward_fixed = models.DecimalField(
        "Вознаграждение (₽)", max_digits=12, decimal_places=2, null=True, blank=True,
    )
    client_order_limit = models.PositiveIntegerField(
        "Лимит заказов клиента", null=True, blank=True,
    )
    min_order_amount = models.DecimalField(
        "Минимальная сумма заказа (₽)", max_digits=12, decimal_places=2,
        null=True, blank=True,
    )
    min_order_weight_kg = models.DecimalField(
        "Минимальный вес заказа (кг)", max_digits=10, decimal_places=3,
        null=True, blank=True,
    )
    created_at = models.DateTimeField("Создан", auto_now_add=True)

    class Meta:
        verbose_name = "Промокод партнёра"
        verbose_name_plural = "Промокоды партнёров"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.promo_code.code} → {self.partner.user.email}"


class ReferralAttribution(models.Model):
    """1:1 с привлечённым пользователем: откуда пришёл."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="referral_attribution", verbose_name="Привлечённый пользователь",
    )
    partner = models.ForeignKey(
        Partner, on_delete=models.CASCADE, related_name="attributions",
        verbose_name="Партнёр",
    )
    referral_link = models.ForeignKey(
        ReferralLink, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="attributions", verbose_name="Ссылка",
    )
    promo_code = models.ForeignKey(
        "orders.PromoCode", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="referral_attributions", verbose_name="Промокод",
    )
    source_type = models.CharField(
        "Источник", max_length=20, choices=SOURCE_TYPE_CHOICES, default=SOURCE_URL,
    )
    created_at = models.DateTimeField(
        "Дата регистрации", auto_now_add=True,
        help_text="Точная дата регистрации аккаунта.",
    )

    class Meta:
        verbose_name = "Атрибуция привлечённого пользователя"
        verbose_name_plural = "Атрибуции привлечённых пользователей"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["partner", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.user.email} ← {self.partner.user.email}"

    @property
    def referred_orders(self):
        """Заказы привлечённого пользователя (для раскрываемой секции в админке)."""
        return self.user.orders.all()


class PartnerCommission(models.Model):
    """1:1 с заказом: начисление партнёру (snapshot условий на момент покупки)."""

    order = models.OneToOneField(
        "orders.Order", on_delete=models.CASCADE,
        related_name="partner_commission", verbose_name="Заказ",
    )
    partner = models.ForeignKey(
        Partner, on_delete=models.CASCADE, related_name="commissions",
        verbose_name="Партнёр",
    )
    referral_link = models.ForeignKey(
        ReferralLink, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="commissions", verbose_name="Ссылка",
    )
    promo_code = models.ForeignKey(
        "orders.PromoCode", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="partner_commissions", verbose_name="Промокод",
    )
    source_type = models.CharField(
        "Источник", max_length=20, choices=SOURCE_TYPE_CHOICES, default=SOURCE_URL,
    )
    applied_percent = models.DecimalField(
        "Ставка (%)", max_digits=6, decimal_places=2, default=0,
    )
    applied_fixed = models.DecimalField(
        "Фиксированная ставка (₽)", max_digits=12, decimal_places=2, default=0,
    )
    order_amount = models.DecimalField(
        "Сумма заказа", max_digits=12, decimal_places=2, default=0,
    )
    order_weight_kg = models.DecimalField(
        "Вес заказа (кг)", max_digits=10, decimal_places=3, default=0,
    )
    commission_amount = models.DecimalField(
        "Вознаграждение (₽)", max_digits=12, decimal_places=2, default=0,
    )
    status = models.CharField(
        "Статус", max_length=20, choices=COMMISSION_STATUS_CHOICES,
        default=COMMISSION_PENDING,
    )
    block_reason = models.TextField("Причина блокировки", blank=True)
    created_at = models.DateTimeField("Создано", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлено", auto_now=True)

    class Meta:
        verbose_name = "Начисление партнёру"
        verbose_name_plural = "Начисления партнёрам"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["partner", "status", "-created_at"]),
            models.Index(fields=["status", "-created_at"]),
        ]

    def __str__(self):
        return f"Заказ #{self.order_id} → {self.partner.user.email} ({self.commission_amount} ₽)"


class PartnerPayout(models.Model):
    """Учёт выплат партнёрам."""

    partner = models.ForeignKey(
        Partner, on_delete=models.CASCADE, related_name="payouts",
        verbose_name="Партнёр",
    )
    amount = models.DecimalField("Сумма выплаты", max_digits=14, decimal_places=2)
    status = models.CharField(
        "Статус", max_length=20, choices=PAYOUT_STATUS_CHOICES,
        default=PAYOUT_PENDING,
    )
    period_start = models.DateField("Период с", null=True, blank=True)
    period_end = models.DateField("Период по", null=True, blank=True)
    details = models.TextField("Комментарий", blank=True)
    created_at = models.DateTimeField("Создано", auto_now_add=True)
    paid_at = models.DateTimeField("Выплачено", null=True, blank=True)

    class Meta:
        verbose_name = "Выплата партнёру"
        verbose_name_plural = "Выплаты партнёрам"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.partner.user.email} — {self.amount} ₽ ({self.get_status_display()})"

def _generate_public_token():
    return secrets.token_urlsafe(27)
