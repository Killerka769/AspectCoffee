from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import FaqBotItem, SupportRequest


@admin.register(FaqBotItem)
class FaqBotItemAdmin(ModelAdmin):
    list_display = ("question", "action", "is_featured", "is_active", "order")
    list_editable = ("action", "is_featured", "is_active", "order")
    list_filter = ("action", "is_featured", "is_active")
    search_fields = ("question", "keywords", "answer")
    fieldsets = (
        ("Содержимое", {"fields": ("question", "keywords", "answer")}),
        ("Кнопка (опционально)", {"fields": ("button_text", "button_url")}),
        ("Действие", {"fields": ("action",)}),
        ("Показ", {"fields": ("is_featured", "is_active", "order")}),
    )


@admin.register(SupportRequest)
class SupportRequestAdmin(ModelAdmin):
    list_display = ("created_at", "name", "contact", "order_number", "status", "message_preview")
    list_filter = ("status", "created_at")
    list_editable = ("status",)
    search_fields = ("name", "contact", "order_number", "message")
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"

    @admin.display(description="Сообщение")
    def message_preview(self, obj):
        return obj.message[:60]
