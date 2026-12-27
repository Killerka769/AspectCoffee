from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0019_saved_card_card_binding"),
    ]

    operations = [
        migrations.AlterField(
            model_name="bonustransaction",
            name="amount",
            field=models.DecimalField(
                decimal_places=2,
                max_digits=12,
                verbose_name="Сумма",
            ),
        ),
    ]
