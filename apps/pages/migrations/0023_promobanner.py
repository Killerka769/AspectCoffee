from datetime import datetime, timezone as dt_timezone

from django.core.validators import FileExtensionValidator
from django.db import migrations, models


def seed_promo_banner(apps, schema_editor):
    PromoBanner = apps.get_model("pages", "PromoBanner")
    if PromoBanner.objects.exists():
        return
    PromoBanner.objects.create(
        title="Новогодний розыгрыш 3 сэмпл-боксов Aspect",
        subtitle=(
            "Подпишитесь на @aspect_coffee_roasters, отметьте друга в комментариях "
            "и сделайте репост в Stories. Итоги подведём 30 декабря в 12:00!"
        ),
        button_text="Участвовать в Instagram →",
        button_url="https://www.instagram.com/p/DhLk_lBymEm/",
        is_active=True,
        ends_at=datetime(2026, 12, 30, 9, 0, tzinfo=dt_timezone.utc),  # 12:00 МСК
        order=0,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("pages", "0022_communitypost_requires_moderation"),
    ]

    operations = [
        migrations.CreateModel(
            name="PromoBanner",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=255, verbose_name="Заголовок")),
                ("subtitle", models.TextField(blank=True, verbose_name="Подзаголовок / условия")),
                ("button_text", models.CharField(blank=True, default="Участвовать", max_length=120, verbose_name="Текст кнопки")),
                ("button_url", models.URLField(blank=True, verbose_name="Ссылка кнопки")),
                ("image", models.ImageField(blank=True, null=True, upload_to="promo_banners/", validators=[FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png", "webp"])], verbose_name="Изображение")),
                ("is_active", models.BooleanField(db_index=True, default=True, verbose_name="Активен")),
                ("ends_at", models.DateTimeField(blank=True, help_text="Баннер автоматически скроется после этой даты.", null=True, verbose_name="Скрыть после")),
                ("order", models.PositiveIntegerField(default=0, verbose_name="Порядок")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Создан")),
            ],
            options={
                "verbose_name": "Промо-баннер",
                "verbose_name_plural": "Промо-баннеры",
                "ordering": ["order", "-created_at"],
            },
        ),
        migrations.RunPython(seed_promo_banner, migrations.RunPython.noop),
    ]
