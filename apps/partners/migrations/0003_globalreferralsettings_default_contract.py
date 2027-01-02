import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("partners", "0002_alter_buyer_discount_help_texts"),
    ]

    operations = [
        migrations.AddField(
            model_name="globalreferralsettings",
            name="default_contract",
            field=models.ForeignKey(
                blank=True,
                help_text="Подставляется новому партнёру автоматически, если не выбран индивидуальный договор.",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="default_for_settings",
                to="partners.partnercontract",
                verbose_name="Договор по умолчанию",
            ),
        ),
    ]
