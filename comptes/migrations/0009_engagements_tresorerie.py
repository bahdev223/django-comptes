import uuid
import django.core.validators
import django.db.models.deletion
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("comptes", "0008_harden_tenant_integrity"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CategorieTresorerie",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("entreprise_id", models.CharField(db_index=True, max_length=255)),
                ("code", models.CharField(max_length=40)),
                ("libelle", models.CharField(max_length=160)),
                ("sens", models.CharField(choices=[("ENTREE", "Entrée"), ("SORTIE", "Sortie")], max_length=10)),
                ("nature", models.CharField(choices=[("ORDINAIRE", "Ordinaire"), ("EXCEPTIONNELLE", "Exceptionnelle")], default="ORDINAIRE", max_length=20)),
                ("active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["sens", "libelle"]},
        ),
        migrations.CreateModel(
            name="EngagementTresorerie",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("uuid", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("entreprise_id", models.CharField(db_index=True, max_length=255)),
                ("sens", models.CharField(choices=[("ENTREE", "Entrée"), ("SORTIE", "Sortie")], max_length=10)),
                ("libelle", models.CharField(max_length=255)),
                ("montant_total", models.DecimalField(decimal_places=2, max_digits=15, validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("devise", models.CharField(default="XOF", max_length=10)),
                ("tiers_type", models.CharField(blank=True, default="", max_length=40)),
                ("tiers_id", models.CharField(blank=True, default="", max_length=120)),
                ("tiers_nom", models.CharField(blank=True, default="", max_length=200)),
                ("source_system", models.CharField(blank=True, default="", max_length=80)),
                ("source_type", models.CharField(blank=True, default="", max_length=80)),
                ("source_id", models.CharField(blank=True, default="", max_length=120)),
                ("source_reference", models.CharField(blank=True, default="", max_length=120)),
                ("facture_emise", models.BooleanField(default=False)),
                ("statut", models.CharField(choices=[("OUVERT", "Ouvert"), ("PARTIEL", "Partiellement réalisé"), ("SOLDE", "Soldé"), ("ANNULE", "Annulé")], default="OUVERT", max_length=12)),
                ("notes", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("categorie", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="engagements", to="comptes.categorietresorerie")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="engagements_tresorerie_crees", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="EcheanceTresorerie",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("uuid", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("date_echeance", models.DateField(db_index=True)),
                ("montant", models.DecimalField(decimal_places=2, max_digits=15, validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("statut", models.CharField(choices=[("PREVUE", "Prévue"), ("PARTIELLE", "Partiellement réalisée"), ("REALISEE", "Réalisée"), ("ANNULEE", "Annulée")], default="PREVUE", max_length=12)),
                ("libelle", models.CharField(blank=True, default="", max_length=255)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("compte", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="echeances_tresorerie", to="comptes.compte")),
                ("engagement", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="echeances", to="comptes.engagementtresorerie")),
            ],
            options={"ordering": ["date_echeance", "id"]},
        ),
        migrations.CreateModel(
            name="ReglementTresorerie",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("montant", models.DecimalField(decimal_places=2, max_digits=15)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("echeance", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="reglements", to="comptes.echeancetresorerie")),
                ("mouvement", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="reglement_tresorerie", to="comptes.mouvementcompte")),
            ],
            options={"ordering": ["created_at"]},
        ),
        migrations.AddConstraint(
            model_name="categorietresorerie",
            constraint=models.UniqueConstraint(fields=("entreprise_id", "code"), name="cat_tresorerie_code_unique_tenant"),
        ),
        migrations.AddConstraint(
            model_name="engagementtresorerie",
            constraint=models.CheckConstraint(condition=models.Q(("montant_total__gt", 0)), name="eng_tresorerie_montant_positif"),
        ),
        migrations.AddConstraint(
            model_name="echeancetresorerie",
            constraint=models.CheckConstraint(condition=models.Q(("montant__gt", 0)), name="ech_tresorerie_montant_positif"),
        ),
        migrations.AddIndex(
            model_name="engagementtresorerie",
            index=models.Index(fields=["entreprise_id", "statut"], name="comptes_eng_entrepri_3e4d1b_idx"),
        ),
        migrations.AddIndex(
            model_name="engagementtresorerie",
            index=models.Index(fields=["source_system", "source_type", "source_id"], name="comptes_eng_source__9a1c3f_idx"),
        ),
        migrations.AddIndex(
            model_name="echeancetresorerie",
            index=models.Index(fields=["date_echeance", "statut"], name="comptes_ech_date_e_1d3b0f_idx"),
        ),
        migrations.AddConstraint(
            model_name="reglementtresorerie",
            constraint=models.CheckConstraint(condition=models.Q(("montant__gt", 0)), name="reglement_tresorerie_montant_positif"),
        ),
    ]
