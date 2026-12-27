from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="FaqBotItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("question", models.CharField(max_length=255, verbose_name="Вопрос")),
                ("keywords", models.CharField(blank=True, help_text="Синонимы через запятую — для умного поиска.", max_length=500, verbose_name="Ключевые слова")),
                ("answer", models.TextField(verbose_name="Ответ")),
                ("button_text", models.CharField(blank=True, max_length=120, verbose_name="Текст кнопки")),
                ("button_url", models.CharField(blank=True, max_length=500, verbose_name="Ссылка кнопки")),
                ("is_featured", models.BooleanField(db_index=True, default=False, verbose_name="В быстрых кнопках")),
                ("order", models.PositiveIntegerField(default=0, verbose_name="Порядок")),
                ("is_active", models.BooleanField(db_index=True, default=True, verbose_name="Активен")),
            ],
            options={
                "verbose_name": "Вопрос FAQ-бота",
                "verbose_name_plural": "Вопросы FAQ-бота",
                "ordering": ["order", "id"],
            },
        ),
        migrations.CreateModel(
            name="SupportRequest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120, verbose_name="Имя")),
                ("contact", models.CharField(max_length=200, verbose_name="Контакт (телефон/email/Telegram)")),
                ("order_number", models.CharField(blank=True, max_length=50, verbose_name="Номер заказа")),
                ("message", models.TextField(verbose_name="Сообщение")),
                ("status", models.CharField(choices=[("new", "Новое"), ("in_progress", "В работе"), ("closed", "Закрыто")], db_index=True, default="new", max_length=20, verbose_name="Статус")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="Создано")),
            ],
            options={
                "verbose_name": "Обращение в поддержку",
                "verbose_name_plural": "Обращения в поддержку",
                "ordering": ["-created_at"],
            },
        ),
    ]
