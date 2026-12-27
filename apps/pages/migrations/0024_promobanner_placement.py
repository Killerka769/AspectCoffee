from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pages", "0023_promobanner"),
    ]

    operations = [
        migrations.AddField(
            model_name="promobanner",
            name="placement",
            field=models.CharField(
                choices=[
                    ("home", "Главная"),
                    ("catalog", "Каталог"),
                    ("blog", "Журнал"),
                    ("all", "Все страницы"),
                ],
                db_index=True,
                default="home",
                max_length=16,
                verbose_name="Показывать на",
            ),
        ),
    ]
