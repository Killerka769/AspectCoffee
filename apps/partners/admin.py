from django.contrib import admin
from django.db.models import Count, Q
from django.utils.html import mark_safe
from unfold.admin import ModelAdmin, TabularInline
from unfold.contrib.inlines.admin import NonrelatedTabularInline
from unfold.sections import TableSection
from import_export import resources
from import_export.admin import ImportExportModelAdmin

from .models import (
    COMMISSION_APPROVED,
    PAYOUT_PAID,
    REWARD_FIXED,
    REWARD_PERCENT,
    ContractAcceptance,
    GlobalReferralSettings,
    Partner,
    PartnerCommission,
    PartnerContract,
    PartnerPayout,
    PartnerPromoCode,
    ReferralAttribution,
    ReferralClick,
    ReferralLink,
)


class CommissionResource(resources.ModelResource):
    class Meta:
        model = PartnerCommission
        fields = ("id", "order", "partner", "source_type", "applied_percent",
                  "applied_fixed", "order_amount", "order_weight_kg",
                  "commission_amount", "status", "block_reason", "created_at")
        export_order = fields


class PayoutResource(resources.ModelResource):
    class Meta:
        model = PartnerPayout
        fields = ("id", "partner", "amount", "status", "period_start",
                  "period_end", "details", "created_at", "paid_at")
        export_order = fields


@admin.register(GlobalReferralSettings)
class GlobalReferralSettingsAdmin(ModelAdmin):
    list_display = ("reward_type", "reward_percent", "reward_fixed",
                    "buyer_discount_percent", "cookie_days", "client_order_limit",
                    "min_order_amount", "min_order_weight_kg",
                    "default_contract", "block_payments_without_contract", "updated_at")
    autocomplete_fields = ["default_contract"]

    def has_add_permission(self, request):
        return not GlobalReferralSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PartnerContract)
class PartnerContractAdmin(ModelAdmin):
    list_display = ["title", "version", "number", "date", "require_reaccept", "updated_at"]
    list_filter = ["require_reaccept", "date"]
    search_fields = ["title", "number", "version", "public_token"]
    readonly_fields = ["public_token", "file_sha256", "created_at", "updated_at"]


class ContractAcceptanceInline(TabularInline):
    model = ContractAcceptance
    fk_name = "user"
    extra = 0
    fields = ["contract", "contract_version", "full_name", "accepted_at"]
    readonly_fields = ["contract", "contract_version", "full_name", "accepted_at"]
    can_delete = False


@admin.register(ContractAcceptance)
class ContractAcceptanceAdmin(ModelAdmin):
    list_display = ["user", "contract", "contract_version", "full_name", "phone", "accepted_at", "ip_address"]
    list_filter = ["accepted_at"]
    search_fields = ["user__email", "full_name", "inn", "phone", "org_name", "session_key"]
    readonly_fields = ["contract_version", "file_sha256", "accepted_at", "ip_address", "user_agent"]


class PartnerProfileInline(TabularInline):
    model = Partner
    fk_name = "user"
    extra = 0
    fields = ["is_active", "role", "contract", "reward_type", "reward_percent", "reward_fixed"]
    show_change_link = True


class ReferralLinkInline(TabularInline):
    model = ReferralLink
    fk_name = "partner"
    extra = 0
    tab = True
    fields = [
        "name", "slug", "target_url", "contract", "is_active",
        "reward_type", "reward_percent", "reward_fixed",
        "buyer_discount_percent", "client_order_limit",
        "min_order_amount", "min_order_weight_kg", "cookie_days",
    ]
    autocomplete_fields = ["contract"]
    show_change_link = True
    verbose_name = "Ссылка"
    verbose_name_plural = "Реферальные ссылки"


class PartnerPromoCodeInline(TabularInline):
    model = PartnerPromoCode
    fk_name = "partner"
    extra = 0
    tab = True
    fields = [
        "promo_code", "contract", "is_active",
        "reward_type", "reward_percent", "reward_fixed",
        "client_order_limit", "min_order_amount", "min_order_weight_kg",
    ]
    autocomplete_fields = ["promo_code", "contract"]
    show_change_link = True
    verbose_name = "Промокод"
    verbose_name_plural = "Промокоды"


class PartnerCommissionInline(TabularInline):
    model = PartnerCommission
    fk_name = "order"
    extra = 0
    fields = ["partner", "source_type", "commission_amount", "status", "block_reason"]
    readonly_fields = ["partner", "source_type", "commission_amount", "status", "block_reason"]
    can_delete = False


class ReferralAttributionPartnerInline(TabularInline):
    model = ReferralAttribution
    fk_name = "partner"
    extra = 0
    tab = True
    fields = ["user", "source_type", "referral_link", "promo_code", "created_at"]
    autocomplete_fields = ["user", "referral_link", "promo_code"]
    readonly_fields = ["created_at"]
    can_delete = False
    show_change_link = True
    verbose_name = "Привлечённый пользователь"
    verbose_name_plural = "Привлечённые пользователи"


class PartnerCommissionPartnerInline(TabularInline):
    model = PartnerCommission
    fk_name = "partner"
    extra = 0
    tab = True
    fields = ["order", "order_composition", "order_amount", "commission_amount", "status", "created_at"]
    readonly_fields = ["order", "order_composition", "order_amount", "commission_amount", "status", "created_at"]
    can_delete = False
    show_change_link = True
    verbose_name = "Начисление"
    verbose_name_plural = "Начисления"

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Состав заказа")
    def order_composition(self, obj):
        if not getattr(obj, "order_id", None):
            return "—"
        lines = [
            f"{item.product_name or '—'} ({item.variant_description or ''}) × {item.qty}"
            for item in obj.order.items.all()
        ]
        return mark_safe("<br>".join(lines)) if lines else "—"


class ContractAcceptancePartnerInline(NonrelatedTabularInline):
    model = ContractAcceptance
    extra = 0
    tab = True
    fields = ["contract", "contract_version", "full_name", "phone", "accepted_at", "ip_address", "file_sha256"]
    readonly_fields = ["contract", "contract_version", "full_name", "phone", "accepted_at", "ip_address", "file_sha256"]
    can_delete = False
    verbose_name = "Принятие"
    verbose_name_plural = "Принятия договоров"

    def has_add_permission(self, request, obj=None):
        return False

    def get_form_queryset(self, obj):
        if obj is None or not getattr(obj, "user_id", None):
            return ContractAcceptance.objects.none()
        return ContractAcceptance.objects.filter(user_id=obj.user_id).select_related("contract")

    def save_new_instance(self, instance, obj):
        instance.user_id = obj.user_id


class PartnerPayoutPartnerInline(TabularInline):
    model = PartnerPayout
    fk_name = "partner"
    extra = 0
    tab = True
    fields = ["amount", "status", "period_start", "period_end", "paid_at"]
    readonly_fields = ["amount", "status", "period_start", "period_end", "paid_at"]
    can_delete = False
    show_change_link = True
    verbose_name = "Выплата"
    verbose_name_plural = "Выплаты"


class PartnerReferralSection(TableSection):
    verbose_name = "Привлечённые пользователи"
    related_name = "attributions"
    height = 320
    fields = ["email", "phone", "registered", "source", "orders", "order_sum", "commission_sum"]

    def email(self, instance):
        return instance.user.email if instance.user_id else "—"

    def phone(self, instance):
        return instance.user.phone if instance.user_id and instance.user.phone else "—"

    def registered(self, instance):
        return instance.created_at.strftime("%d.%m.%Y") if instance.created_at else "—"

    def source(self, instance):
        if instance.referral_link_id:
            return f"/r/{instance.referral_link.slug}/"
        if instance.promo_code_id:
            return instance.promo_code.code
        return instance.get_source_type_display()

    def orders(self, instance):
        return len(self._commission_rows(instance))

    def order_sum(self, instance):
        total = sum((c.order_amount or 0) for c in self._commission_rows(instance))
        return f"{total:.2f} ₽"

    def commission_sum(self, instance):
        total = sum((c.commission_amount or 0) for c in self._commission_rows(instance))
        return f"{total:.2f} ₽"

    def _commission_rows(self, instance):
        cache = getattr(self, "_by_user", None)
        if cache is None:
            cache = {}
            for c in self.instance.commissions.all():
                uid = c.order.user_id if c.order_id else None
                cache.setdefault(uid, []).append(c)
            self._by_user = cache
        return cache.get(instance.user_id, [])


@admin.register(Partner)
class PartnerAdmin(ModelAdmin):
    list_display = [
        "user", "role", "is_active", "conditions_source", "contract_status",
        "clicks_count", "registrations_count", "orders_count", "balance",
        "contract", "created_at",
    ]
    list_filter = ["role", "is_active", "created_at"]
    search_fields = ["user__email", "user__first_name", "user__last_name"]
    autocomplete_fields = ["user", "contract"]
    readonly_fields = ["created_at", "updated_at"]
    list_per_page = 20
    list_sections = [PartnerReferralSection]
    inlines = [
        ReferralLinkInline,
        PartnerPromoCodeInline,
        ReferralAttributionPartnerInline,
        PartnerCommissionPartnerInline,
        ContractAcceptancePartnerInline,
        PartnerPayoutPartnerInline,
    ]
    fieldsets = (
        ("Основные данные и индивидуальные переопределения", {
            "classes": ["tab"],
            "fields": (
                "user", "role", "is_active", "contract",
                "reward_type", "reward_percent", "reward_fixed",
                "buyer_discount_percent", "client_order_limit",
                "min_order_amount", "min_order_weight_kg", "cookie_days",
            ),
        }),
        ("Реквизиты для выплат", {
            "fields": (
                "payout_method", "payout_full_name", "payout_phone",
                "payout_card_number", "payout_bank_name", "payout_bik",
                "payout_account", "payout_inn", "yookassa_payment_method_id",
                "created_at", "updated_at",
            ),
        }),
    )


    def get_fieldsets(self, request, obj=None):
        fieldsets = list(super().get_fieldsets(request, obj))
        g = GlobalReferralSettings.load()
        reward = (
            f"{g.reward_percent}% от суммы"
            if g.reward_type == REWARD_PERCENT
            else f"{g.reward_fixed} ₽ за заказ"
        )
        hint = (
            f"Общие правила по умолчанию: {reward}; "
            f"скидка покупателю {g.buyer_discount_percent}%; "
            f"лимит заказов клиента: {g.client_order_limit or 'без лимита'}; "
            f"мин. сумма {g.min_order_amount} ₽; мин. вес {g.min_order_weight_kg} кг; "
            f"cookie {g.cookie_days} дн. Пустые поля наследуют эти значения."
        )
        for i, (name, opts) in enumerate(fieldsets):
            if name == "Основные данные и индивидуальные переопределения":
                opts = dict(opts)
                opts["description"] = hint
                fieldsets[i] = (name, opts)
        return tuple(fieldsets)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return (
            qs.select_related("user", "contract")
            .prefetch_related(
                "attributions__user",
                "attributions__referral_link",
                "attributions__promo_code",
                "commissions__order",
                "contract__acceptances",
                "referral_links__clicks",
                "payouts",
            )
            .annotate(
                _clicks_count=Count(
                    "referral_links__clicks",
                    filter=Q(referral_links__clicks__is_unique=True),
                    distinct=True,
                ),
                _registrations_count=Count("attributions", distinct=True),
                _orders_count=Count("commissions", distinct=True),
            )
        )

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        g = GlobalReferralSettings.load()
        if g.default_contract_id:
            initial.setdefault("contract", g.default_contract_id)
        return initial

    def save_model(self, request, obj, form, change):
        if not obj.contract_id:
            obj.contract = GlobalReferralSettings.load().default_contract
        super().save_model(request, obj, form, change)

    @admin.display(description="Условия")
    def conditions_source(self, obj):
        g = GlobalReferralSettings.load()
        override_fields = (
            "reward_type", "reward_percent", "reward_fixed",
            "buyer_discount_percent", "client_order_limit",
            "min_order_amount", "min_order_weight_kg", "cookie_days",
        )
        individual = any(getattr(obj, f, None) is not None for f in override_fields)
        reward_type = obj.reward_type or g.reward_type
        if reward_type == REWARD_FIXED:
            value = obj.reward_fixed if obj.reward_fixed is not None else g.reward_fixed
            reward = f"{value} ₽ за заказ"
        else:
            value = obj.reward_percent if obj.reward_percent is not None else g.reward_percent
            reward = f"{value}% от суммы"
        return f"{'Индивидуальные' if individual else 'Общие'}: {reward}"

    @admin.display(description="Договор")
    def contract_status(self, obj):
        contract = obj.contract
        if not contract:
            return "—"
        accepted = any(
            a.user_id == obj.user_id
            and a.contract_version == contract.version
            and a.file_sha256 == contract.file_sha256
            for a in contract.acceptances.all()
        )
        if accepted:
            return f"Принят v{contract.version}"
        if contract.require_reaccept:
            return "Требует обновления"
        return "Ожидает принятия"

    @admin.display(description="Переходы", ordering="_clicks_count")
    def clicks_count(self, obj):
        return getattr(obj, "_clicks_count", 0) or 0

    @admin.display(description="Регистрации", ordering="_registrations_count")
    def registrations_count(self, obj):
        return getattr(obj, "_registrations_count", 0) or 0

    @admin.display(description="Заказы", ordering="_orders_count")
    def orders_count(self, obj):
        return getattr(obj, "_orders_count", 0) or 0

    @admin.display(description="Баланс")
    def balance(self, obj):
        approved = sum(
            (c.commission_amount or 0)
            for c in obj.commissions.all()
            if c.status == COMMISSION_APPROVED
        )
        paid = sum(
            (p.amount or 0)
            for p in obj.payouts.all()
            if p.status == PAYOUT_PAID
        )
        return f"{approved - paid:.2f} ₽"



@admin.register(ReferralLink)
class ReferralLinkAdmin(ModelAdmin):
    list_display = ["name", "slug", "partner", "target_url", "is_active", "created_at"]
    list_filter = ["is_active", "created_at"]
    search_fields = ["name", "slug", "partner__user__email"]
    autocomplete_fields = ["partner", "contract"]
    readonly_fields = ["created_at"]
    fieldsets = (
        ("Ссылка", {"fields": ("partner", "name", "slug", "target_url", "contract", "is_active")}),
        ("Переопределение условий", {
            "fields": ("reward_type", "reward_percent", "reward_fixed",
                       "buyer_discount_percent", "client_order_limit",
                       "min_order_amount", "min_order_weight_kg", "cookie_days"),
        }),
    )


@admin.register(ReferralClick)
class ReferralClickAdmin(ModelAdmin):
    list_display = ["link", "user", "ip_address", "session_key", "is_unique", "created_at"]
    list_filter = ["is_unique", "created_at"]
    search_fields = ["link__slug", "ip_address", "session_key", "user__email"]
    readonly_fields = ["link", "user", "ip_address", "user_agent", "session_key", "referer", "is_unique", "created_at"]

    def has_add_permission(self, request):
        return False


@admin.register(PartnerPromoCode)
class PartnerPromoCodeAdmin(ModelAdmin):
    list_display = ["promo_code", "partner", "is_active", "created_at"]
    list_filter = ["is_active", "created_at"]
    search_fields = ["promo_code__code", "partner__user__email"]
    autocomplete_fields = ["partner", "promo_code", "contract"]
    readonly_fields = ["created_at"]


class AttributionOrdersSection(TableSection):
    verbose_name = "Заказы привлечённого пользователя"
    related_name = "referred_orders"
    height = 320
    fields = ["order_id", "created", "payment", "items", "total", "commission", "status"]

    def order_id(self, instance):
        return f"#{instance.pk}"

    def created(self, instance):
        return instance.created_at.strftime("%d.%m.%Y %H:%M") if instance.created_at else "—"

    def payment(self, instance):
        return instance.get_payment_status_display()

    def items(self, instance):
        lines = [
            f"{item.product_name or '—'} ({item.variant_description or ''}) × {item.qty}"
            for item in instance.items.all()
        ]
        return mark_safe("<br>".join(lines)) if lines else "—"

    def total(self, instance):
        return f"{instance.total_amount:.2f} ₽"

    def commission(self, instance):
        c = getattr(instance, "partner_commission", None)
        return f"{c.commission_amount:.2f} ₽" if c else "—"

    def status(self, instance):
        c = getattr(instance, "partner_commission", None)
        return c.get_status_display() if c else "—"


@admin.register(ReferralAttribution)
class ReferralAttributionAdmin(ModelAdmin):
    list_display = ["user", "partner", "source_type", "referral_link", "promo_code", "created_at"]
    list_filter = ["source_type", "created_at"]
    search_fields = ["user__email", "partner__user__email"]
    autocomplete_fields = ["user", "partner", "referral_link", "promo_code"]
    readonly_fields = ["created_at"]
    list_per_page = 20
    list_sections = [AttributionOrdersSection]

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("user", "partner", "referral_link", "promo_code")
            .prefetch_related(
                "user__orders__items",
                "user__orders__partner_commission",
            )
        )


@admin.register(PartnerCommission)
class PartnerCommissionAdmin(ImportExportModelAdmin, ModelAdmin):
    resource_classes = [CommissionResource]
    list_display = ["order", "partner", "source_type", "order_amount",
                    "commission_amount", "status", "created_at"]
    list_filter = ["status", "source_type", "created_at"]
    search_fields = ["order__pk", "partner__user__email", "order__contact_phone",
                     "order__contact_email", "block_reason"]
    autocomplete_fields = ["order", "partner", "referral_link", "promo_code"]
    readonly_fields = ["created_at", "updated_at"]


@admin.register(PartnerPayout)
class PartnerPayoutAdmin(ImportExportModelAdmin, ModelAdmin):
    resource_classes = [PayoutResource]
    list_display = ["partner", "amount", "status", "period_start", "period_end", "created_at", "paid_at"]
    list_filter = ["status", "created_at"]
    search_fields = ["partner__user__email", "details"]
    autocomplete_fields = ["partner"]
    readonly_fields = ["created_at"]

