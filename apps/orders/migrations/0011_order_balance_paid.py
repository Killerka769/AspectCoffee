from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("orders", "0010_alter_banner_created_at_alter_cart_created_at_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="order",
            name="balance_paid",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10, verbose_name="Оплачено с баланса"),
        ),
    ]
