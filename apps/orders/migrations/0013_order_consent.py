from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("orders", "0012_order_tracking_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="order",
            name="consent_given_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="Согласие на обработку ПДн (дата/время)"),
        ),
        migrations.AddField(
            model_name="order",
            name="consent_ip",
            field=models.GenericIPAddressField(blank=True, null=True, verbose_name="IP-адрес при согласии"),
        ),
        migrations.AddField(
            model_name="order",
            name="consent_version",
            field=models.CharField(blank=True, max_length=64, verbose_name="Версия текста согласия"),
        ),
    ]
