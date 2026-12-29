from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("support", "0004_seed_faq_full"),
    ]

    operations = [
        migrations.AddField(
            model_name="supportrequest",
            name="consent_given_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="Согласие на обработку ПДн (дата/время)"),
        ),
        migrations.AddField(
            model_name="supportrequest",
            name="consent_ip",
            field=models.GenericIPAddressField(blank=True, null=True, verbose_name="IP-адрес при согласии"),
        ),
        migrations.AddField(
            model_name="supportrequest",
            name="consent_version",
            field=models.CharField(blank=True, max_length=64, verbose_name="Версия текста согласия"),
        ),
    ]
