from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("orders", "0013_order_consent"),
    ]

    operations = [
        migrations.AddField(
            model_name="order",
            name="referral_discount_amount",
            field=models.DecimalField(
                decimal_places=2, default=0, max_digits=10,
                verbose_name="Реферальная скидка (₽)",
            ),
        ),
        migrations.AddField(
            model_name="order",
            name="referral_discount_percent",
            field=models.PositiveIntegerField(
                default=0, verbose_name="Реферальная скидка (%)",
            ),
        ),
    ]
