from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline
from import_export import resources
from import_export.admin import ImportExportModelAdmin

from .models import (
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
                    "block_payments_without_contract", "updated_at")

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
    fields = ["name", "slug", "target_url", "is_active"]
    show_change_link = True


class PartnerCommissionInline(TabularInline):
    model = PartnerCommission
    fk_name = "order"
    extra = 0
    fields = ["partner", "source_type", "commission_amount", "status", "block_reason"]
    readonly_fields = ["partner", "source_type", "commission_amount", "status", "block_reason"]
    can_delete = False


class PartnerCommissionPartnerInline(TabularInline):
    model = PartnerCommission
    fk_name = "partner"
    extra = 0
    fields = ["order", "source_type", "commission_amount", "status", "created_at"]
    readonly_fields = ["order", "source_type", "commission_amount", "status", "created_at"]
    can_delete = False


class PartnerPayoutPartnerInline(TabularInline):
    model = PartnerPayout
    fk_name = "partner"
    extra = 0
    fields = ["amount", "status", "period_start", "period_end", "paid_at"]
    readonly_fields = ["amount", "status", "period_start", "period_end", "paid_at"]
    can_delete = False


@admin.register(Partner)
class PartnerAdmin(ModelAdmin):
    list_display = ["user", "role", "is_active", "contract", "reward_type",
                    "reward_percent", "reward_fixed", "created_at"]
    list_filter = ["role", "is_active", "created_at"]
    search_fields = ["user__email", "user__first_name", "user__last_name"]
    autocomplete_fields = ["user", "contract"]
    readonly_fields = ["created_at", "updated_at"]
    inlines = [ReferralLinkInline, PartnerCommissionPartnerInline, PartnerPayoutPartnerInline]
    fieldsets = (
        ("Партнёр", {"fields": ("user", "role", "is_active", "contract")}),
        ("Переопределение условий", {
            "fields": ("reward_type", "reward_percent", "reward_fixed",
                       "buyer_discount_percent", "client_order_limit",
                       "min_order_amount", "min_order_weight_kg", "cookie_days"),
        }),
        ("Реквизиты для выплат", {
            "fields": ("payout_method", "payout_full_name", "payout_phone",
                       "payout_card_number", "payout_bank_name", "payout_bik",
                       "payout_account", "payout_inn", "yookassa_payment_method_id"),
        }),
        ("Даты", {"fields": ("created_at", "updated_at")}),
    )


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


@admin.register(ReferralAttribution)
class ReferralAttributionAdmin(ModelAdmin):
    list_display = ["user", "partner", "source_type", "referral_link", "promo_code", "created_at"]
    list_filter = ["source_type", "created_at"]
    search_fields = ["user__email", "partner__user__email"]
    autocomplete_fields = ["user", "partner", "referral_link", "promo_code"]
    readonly_fields = ["created_at"]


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

