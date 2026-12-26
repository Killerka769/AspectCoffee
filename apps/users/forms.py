from django.contrib.auth.forms import PasswordResetForm
from django.template.loader import render_to_string
from django.core.mail import send_mail

class AspectCoffeePasswordResetForm(PasswordResetForm):
    # Явные пути, чтобы не пересекаться с англоязычными шаблонами
    # django.contrib.admin (тот же «registration/password_reset_email.html»).
    subject_template_name = "users/password_reset_subject.txt"
    email_template_name = "users/password_reset_email.txt"

    def save(self, domain_override=None, request=None, **kwargs):
        # Домен берём из Host-заголовка, а протокол — из фактического запроса.
        # За nginx Django видит HTTP, но X-Forwarded-Proto уже учтён через
        # SECURE_PROXY_SSL_HEADER, поэтому request.is_secure() вернёт True.
        self._reset_request = request
        if not domain_override and request is not None:
            domain_override = request.get_host()
        return super().save(domain_override=domain_override, request=request, **kwargs)

    def send_mail(self, subject_template_name, email_template_name,
                  context, from_email, to_email, html_email_template_name=None):
        # Django, когда задан domain_override, принудительно ставит protocol=http.
        # Восстанавливаем корректный протокол (https за reverse-proxy) и домен.
        request = getattr(self, "_reset_request", None)
        if request is not None:
            context["domain"] = request.get_host()
            context["protocol"] = "https" if request.is_secure() else "http"
        subject = render_to_string(subject_template_name, context).strip()
        text_body = render_to_string(email_template_name, context)
        html_body = render_to_string("emails/password_reset_email.html", context)
        send_mail(
            subject=subject,
            message=text_body,
            from_email=from_email,
            recipient_list=[to_email],
            html_message=html_body,
            fail_silently=False,
        )
