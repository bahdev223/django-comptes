import django.db.models.deletion
from decimal import Decimal
from django.core.validators import MinValueValidator
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [
        ("comptes", "0012_engagement_source_idempotence"),
    ]

    operations = [
        migrations.AlterField(
            model_name="engagementtresorerie",
            name="montant_total",
            field=models.DecimalField(
                decimal_places=2,
                max_digits=15,
                validators=[MinValueValidator(Decimal("0.00"))],
            ),
        ),
        migrations.RemoveConstraint(
            model_name="engagementtresorerie",
            name="eng_tresorerie_montant_positif",
        ),
        migrations.AddConstraint(
            model_name="engagementtresorerie",
            constraint=models.CheckConstraint(
                condition=Q(montant_total__gte=0),
                name="eng_tresorerie_montant_nonnegatif",
            ),
        ),
        migrations.CreateModel(
            name="AvoirFournisseurRecu",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("entreprise_id", models.CharField(db_index=True, max_length=255)),
                ("source_system", models.CharField(default="django-achats", max_length=80)),
                ("source_id", models.CharField(max_length=120)),
                ("montant", models.DecimalField(decimal_places=2, max_digits=15)),
                ("devise", models.CharField(default="XOF", max_length=10)),
                ("reference", models.CharField(blank=True, default="", max_length=120)),
                ("date_avoir", models.DateField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("engagement", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="avoirs_fournisseurs",
                    to="comptes.engagementtresorerie",
                )),
            ],
        ),
        migrations.AddConstraint(
            model_name="avoirfournisseurrecu",
            constraint=models.UniqueConstraint(
                fields=("entreprise_id", "source_system", "source_id"),
                name="avoir_fournisseur_source_unique",
            ),
        ),
        migrations.AddConstraint(
            model_name="avoirfournisseurrecu",
            constraint=models.CheckConstraint(
                condition=Q(montant__gt=0),
                name="avoir_fournisseur_montant_positif",
            ),
        ),
    ]
