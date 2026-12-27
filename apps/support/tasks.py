import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def notify_manager(self, ticket_id):
    """Отправить менеджеру уведомление о новом обращении."""
    from django.conf import settings

    from apps.catalog.models import SiteSettings
    from apps.support.models import SupportRequest
    from apps.users.notifications import send_logged_email

    try:
        ticket = SupportRequest.objects.get(pk=ticket_id)
    except SupportRequest.DoesNotExist:
        return

    subject = f"[Aspect Coffee] Новое обращение #{ticket.pk}"
    body = (
        f"Имя: {ticket.name}\n"
        f"Контакт: {ticket.contact}\n"
        f"Заказ: {ticket.order_number or '—'}\n\n"
        f"{ticket.message}"
    )
    try:
        recipient = (
            SiteSettings.load().contact_email
            or getattr(settings, "CONTACT_EMAIL", "")
            or settings.DEFAULT_FROM_EMAIL
        )
    except Exception:
        recipient = getattr(settings, "CONTACT_EMAIL", "") or settings.DEFAULT_FROM_EMAIL

    log = send_logged_email(recipient=recipient, subject=subject, body=body)
    if not log.success:
        raise self.retry(exc=RuntimeError(log.error_message or "SMTP не принял письмо"))
