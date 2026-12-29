from django.db import models
from django.utils.translation import gettext_lazy as _


class FaqBotItem(models.Model):
    ACTION_NONE = ""
    ACTION_OPEN_TICKET = "open_ticket"
    ACTION_OPEN_TRACK = "open_track"
    ACTION_CHOICES = [
        (ACTION_NONE, _("Без действия")),
        (ACTION_OPEN_TICKET, _("Открыть форму обращения")),
        (ACTION_OPEN_TRACK, _("Открыть проверку заказа")),
    ]

    question = models.CharField(_("Вопрос"), max_length=255)
    keywords = models.CharField(
        _("Ключевые слова"), max_length=500, blank=True,
        help_text=_("Синонимы через запятую — для умного поиска."),
    )
    answer = models.TextField(_("Ответ"))
    button_text = models.CharField(_("Текст кнопки"), max_length=120, blank=True)
    button_url = models.CharField(_("Ссылка кнопки"), max_length=500, blank=True)
    action = models.CharField(
        _("Действие"), max_length=20, choices=ACTION_CHOICES,
        default=ACTION_NONE, blank=True,
        help_text=_("Автодействие виджета после ответа."),
    )
    is_featured = models.BooleanField(_("В быстрых кнопках"), default=False, db_index=True)
    order = models.PositiveIntegerField(_("Порядок"), default=0)
    is_active = models.BooleanField(_("Активен"), default=True, db_index=True)

    class Meta:
        verbose_name = _("Вопрос FAQ-бота")
        verbose_name_plural = _("Вопросы FAQ-бота")
        ordering = ["order", "id"]

    def __str__(self):
        return self.question


class SupportRequest(models.Model):
    STATUS_NEW = "new"
    STATUS_IN_PROGRESS = "in_progress"
    STATUS_CLOSED = "closed"
    STATUS_CHOICES = [
        (STATUS_NEW, _("Новое")),
        (STATUS_IN_PROGRESS, _("В работе")),
        (STATUS_CLOSED, _("Закрыто")),
    ]

    name = models.CharField(_("Имя"), max_length=120)
    contact = models.CharField(_("Контакт (телефон/email/Telegram)"), max_length=200)
    order_number = models.CharField(_("Номер заказа"), max_length=50, blank=True)
    message = models.TextField(_("Сообщение"))
    status = models.CharField(
        _("Статус"), max_length=20, choices=STATUS_CHOICES, default=STATUS_NEW, db_index=True,
    )
    consent_given_at = models.DateTimeField(_("Согласие на обработку ПДн (дата/время)"), null=True, blank=True)
    consent_ip = models.GenericIPAddressField(_("IP-адрес при согласии"), null=True, blank=True)
    consent_version = models.CharField(_("Версия текста согласия"), max_length=64, blank=True)
    created_at = models.DateTimeField(_("Создано"), auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = _("Обращение в поддержку")
        verbose_name_plural = _("Обращения в поддержку")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name}: {self.message[:50]}"
