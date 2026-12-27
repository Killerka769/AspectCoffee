from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("support", "0002_seed_faq"),
    ]

    operations = [
        migrations.AddField(
            model_name="faqbotitem",
            name="action",
            field=models.CharField(
                blank=True,
                choices=[("", "Без действия"), ("open_ticket", "Открыть форму обращения"), ("open_track", "Открыть проверку заказа")],
                default="",
                max_length=20,
                verbose_name="Действие",
            ),
        ),
    ]
