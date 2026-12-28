from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0020_alter_bonustransaction_amount"),
    ]

    operations = [
        migrations.AddField(
            model_name="cardbinding",
            name="refund_status",
            field=models.CharField(
                blank=True,
                choices=[
                    ("none", "Не требуется"),
                    ("pending", "Ожидает возврата"),
                    ("refunded", "Возвращена на карту"),
                    ("compensated", "Зачислена на баланс"),
                    ("failed", "Ошибка возврата"),
                ],
                db_index=True,
                default="none",
                max_length=20,
                verbose_name="Статус возврата проверочной суммы",
            ),
        ),
        migrations.AddField(
            model_name="cardbinding",
            name="yookassa_refund_id",
            field=models.CharField(
                blank=True,
                max_length=100,
                verbose_name="ID возврата ЮKassa",
            ),
        ),
    ]
