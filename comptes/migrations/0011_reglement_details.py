import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("comptes", "0010_reglement_tresorerie_uuid"),
    ]

    operations = [
        migrations.AddField(
            model_name="reglementtresorerie",
            name="date_valeur",
            field=models.DateField(default=django.utils.timezone.localdate),
        ),
        migrations.AddField(
            model_name="reglementtresorerie",
            name="mode_paiement",
            field=models.CharField(blank=True, default="", max_length=40),
        ),
        migrations.AddField(
            model_name="reglementtresorerie",
            name="piece_reference",
            field=models.CharField(blank=True, default="", max_length=120),
        ),
    ]
