from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("orders", "0011_order_balance_paid"),
    ]

    operations = [
        migrations.AddField(
            model_name="order",
            name="tracking_number",
            field=models.CharField(blank=True, max_length=200, verbose_name="Трек-номер"),
        ),
        migrations.AddField(
            model_name="order",
            name="carrier",
            field=models.CharField(
                blank=True,
                choices=[
                    ("", "Не указана"),
                    ("cdek", "СДЭК"),
                    ("pochta", "Почта России"),
                    ("courier", "Курьер"),
                    ("pickup", "Самовывоз"),
                ],
                default="",
                max_length=32,
                verbose_name="Служба доставки",
            ),
        ),
    ]
