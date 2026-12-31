from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [
        ("comptes", "0011_reglement_details"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="engagementtresorerie",
            constraint=models.UniqueConstraint(
                fields=("entreprise_id", "source_system", "source_type", "source_id"),
                condition=~Q(source_id=""),
                name="eng_tresorerie_source_unique",
            ),
        ),
    ]
