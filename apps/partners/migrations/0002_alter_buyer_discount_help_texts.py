from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("partners", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="globalreferralsettings",
            name="buyer_discount_percent",
            field=models.PositiveIntegerField(
                default=5,
                help_text="Автоматически применяется к заказу привлечённого покупателя.",
                verbose_name="Скидка покупателю (%)",
            ),
        ),
        migrations.AlterField(
            model_name="partner",
            name="buyer_discount_percent",
            field=models.PositiveIntegerField(
                blank=True,
                help_text="Переопределяет глобальную скидку для покупателей этого партнёра. Пусто — берётся из глобальных правил.",
                null=True,
                verbose_name="Скидка покупателю (%)",
            ),
        ),
        migrations.AlterField(
            model_name="referrallink",
            name="buyer_discount_percent",
            field=models.PositiveIntegerField(
                blank=True,
                help_text="Переопределяет скидку покупателя для этой ссылки. Пусто — берётся из правил партнёра или глобальных.",
                null=True,
                verbose_name="Скидка покупателю (%)",
            ),
        ),
    ]
