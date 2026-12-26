from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0018_user_ban"),
    ]

    operations = [
        migrations.CreateModel(
            name="SavedCard",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("payment_method_id", models.CharField(db_index=True, max_length=100, unique=True, verbose_name="ID способа оплаты (ЮKassa)")),
                ("card_last4", models.CharField(blank=True, max_length=4, verbose_name="Последние 4 цифры карты")),
                ("card_type", models.CharField(blank=True, max_length=32, verbose_name="Тип карты")),
                ("first6", models.CharField(blank=True, max_length=6, verbose_name="Первые 6 цифр карты")),
                ("expiry_month", models.CharField(blank=True, max_length=2, verbose_name="Месяц окончания")),
                ("expiry_year", models.CharField(blank=True, max_length=4, verbose_name="Год окончания")),
                ("is_default", models.BooleanField(default=False, verbose_name="По умолчанию")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Создана")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Обновлена")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="saved_cards", to="users.user", verbose_name="Пользователь")),
            ],
            options={
                "verbose_name": "Привязанная карта",
                "verbose_name_plural": "Привязанные карты",
                "ordering": ["-is_default", "-created_at"],
            },
        ),
        migrations.CreateModel(
            name="CardBinding",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("payment_id", models.CharField(db_index=True, max_length=100, unique=True, verbose_name="ID платежа")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12, verbose_name="Сумма")),
                ("status", models.CharField(choices=[("pending", "Ожидание"), ("succeeded", "Привязана"), ("cancelled", "Отменена")], db_index=True, default="pending", max_length=20, verbose_name="Статус")),
                ("error_message", models.TextField(blank=True, verbose_name="Ошибка")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Создано")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Обновлено")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="card_bindings", to="users.user", verbose_name="Пользователь")),
            ],
            options={
                "verbose_name": "Проверочный платёж привязки карты",
                "verbose_name_plural": "Проверочные платежи привязки карт",
                "ordering": ["-created_at"],
            },
        ),
    ]
