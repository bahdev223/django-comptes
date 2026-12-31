import uuid
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("comptes", "0009_engagements_tresorerie"),
    ]

    operations = [
        migrations.AddField(
            model_name="reglementtresorerie",
            name="uuid",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
    ]
