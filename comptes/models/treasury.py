import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q, Sum
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class SensFluxTresorerie(models.TextChoices):
    ENTREE = "ENTREE", _("Entrée")
    SORTIE = "SORTIE", _("Sortie")


class StatutEngagementTresorerie(models.TextChoices):
    OUVERT = "OUVERT", _("Ouvert")
    PARTIEL = "PARTIEL", _("Partiellement réalisé")
    SOLDE = "SOLDE", _("Soldé")
    ANNULE = "ANNULE", _("Annulé")


class StatutEcheanceTresorerie(models.TextChoices):
    PREVUE = "PREVUE", _("Prévue")
    PARTIELLE = "PARTIELLE", _("Partiellement réalisée")
    REALISEE = "REALISEE", _("Réalisée")
    ANNULEE = "ANNULEE", _("Annulée")


class NatureCategorieTresorerie(models.TextChoices):
    ORDINAIRE = "ORDINAIRE", _("Ordinaire")
    EXCEPTIONNELLE = "EXCEPTIONNELLE", _("Exceptionnelle")


class CategorieTresorerie(models.Model):
    entreprise_id = models.CharField(max_length=255, db_index=True)
    code = models.CharField(max_length=40)
    libelle = models.CharField(max_length=160)
    sens = models.CharField(max_length=10, choices=SensFluxTresorerie.choices)
    nature = models.CharField(
        max_length=20, choices=NatureCategorieTresorerie.choices,
        default=NatureCategorieTresorerie.ORDINAIRE,
    )
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sens", "libelle"]
        constraints = [
            models.UniqueConstraint(
                fields=["entreprise_id", "code"],
                name="cat_tresorerie_code_unique_tenant",
            )
        ]

    def __str__(self):
        return f"{self.code} - {self.libelle}"


class EngagementTresorerie(models.Model):
    """Engagement ou flux attendu, indépendant d'un mouvement de trésorerie réel."""

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    entreprise_id = models.CharField(max_length=255, db_index=True)
    sens = models.CharField(max_length=10, choices=SensFluxTresorerie.choices)
    libelle = models.CharField(max_length=255)
    montant_total = models.DecimalField(
        max_digits=15, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))]
    )
    devise = models.CharField(max_length=10, default="XOF")
    categorie = models.ForeignKey(
        CategorieTresorerie, on_delete=models.PROTECT, related_name="engagements",
        null=True, blank=True,
    )
    tiers_type = models.CharField(max_length=40, blank=True, default="")
    tiers_id = models.CharField(max_length=120, blank=True, default="")
    tiers_nom = models.CharField(max_length=200, blank=True, default="")
    source_system = models.CharField(max_length=80, blank=True, default="")
    source_type = models.CharField(max_length=80, blank=True, default="")
    source_id = models.CharField(max_length=120, blank=True, default="")
    source_reference = models.CharField(max_length=120, blank=True, default="")
    facture_emise = models.BooleanField(default=False)
    statut = models.CharField(
        max_length=12, choices=StatutEngagementTresorerie.choices,
        default=StatutEngagementTresorerie.OUVERT,
    )
    notes = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="engagements_tresorerie_crees",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["entreprise_id", "statut"], name="eng_tenant_status_idx"),
            models.Index(fields=["source_system", "source_type", "source_id"], name="eng_source_ref_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(montant_total__gte=0), name="eng_tresorerie_montant_nonnegatif"
            ),
            models.UniqueConstraint(
                fields=["entreprise_id", "source_system", "source_type", "source_id"],
                condition=~Q(source_id=""),
                name="eng_tresorerie_source_unique",
            ),
        ]

    @property
    def montant_regle(self):
        return self.echeances.aggregate(
            total=Sum("reglements__montant")
        )["total"] or Decimal("0.00")

    @property
    def reste_a_payer(self):
        return max(Decimal("0.00"), self.montant_total - self.montant_regle)

    def actualiser_statut(self):
        if self.statut == StatutEngagementTresorerie.ANNULE:
            return self.statut
        paye = self.montant_regle
        if self.montant_total == 0:
            statut = StatutEngagementTresorerie.SOLDE
        elif paye <= 0:
            statut = StatutEngagementTresorerie.OUVERT
        elif paye < self.montant_total:
            statut = StatutEngagementTresorerie.PARTIEL
        else:
            statut = StatutEngagementTresorerie.SOLDE
        if statut != self.statut:
            type(self).objects.filter(pk=self.pk).update(statut=statut, updated_at=timezone.now())
            self.statut = statut
        return statut

    def __str__(self):
        return f"{self.libelle} — {self.montant_total} {self.devise}"


class EcheanceTresorerie(models.Model):
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    engagement = models.ForeignKey(
        EngagementTresorerie, on_delete=models.PROTECT, related_name="echeances"
    )
    compte = models.ForeignKey(
        "comptes.Compte", on_delete=models.PROTECT, related_name="echeances_tresorerie",
        null=True, blank=True,
    )
    date_echeance = models.DateField(db_index=True)
    montant = models.DecimalField(
        max_digits=15, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    statut = models.CharField(
        max_length=12, choices=StatutEcheanceTresorerie.choices,
        default=StatutEcheanceTresorerie.PREVUE,
    )
    libelle = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["date_echeance", "id"]
        indexes = [models.Index(fields=["date_echeance", "statut"], name="ech_due_status_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(montant__gt=0), name="ech_tresorerie_montant_positif"
            )
        ]

    @property
    def montant_regle(self):
        return self.reglements.aggregate(total=Sum("montant"))["total"] or Decimal("0.00")

    @property
    def reste_a_payer(self):
        return max(Decimal("0.00"), self.montant - self.montant_regle)

    def actualiser_statut(self):
        if self.statut == StatutEcheanceTresorerie.ANNULEE:
            return self.statut
        paye = self.montant_regle
        if paye <= 0:
            statut = StatutEcheanceTresorerie.PREVUE
        elif paye < self.montant:
            statut = StatutEcheanceTresorerie.PARTIELLE
        else:
            statut = StatutEcheanceTresorerie.REALISEE
        if statut != self.statut:
            type(self).objects.filter(pk=self.pk).update(statut=statut, updated_at=timezone.now())
            self.statut = statut
        self.engagement.actualiser_statut()
        return statut

    def __str__(self):
        return f"{self.engagement.libelle} — {self.date_echeance} — {self.montant}"


class ReglementTresorerie(models.Model):
    """Lien immuable entre un mouvement réel et une échéance prévisionnelle."""

    echeance = models.ForeignKey(
        EcheanceTresorerie, on_delete=models.PROTECT, related_name="reglements"
    )
    mouvement = models.OneToOneField(
        "comptes.MouvementCompte", on_delete=models.PROTECT, related_name="reglement_tresorerie"
    )
    montant = models.DecimalField(max_digits=15, decimal_places=2)
    date_valeur = models.DateField(default=timezone.localdate)
    mode_paiement = models.CharField(max_length=40, blank=True, default="")
    piece_reference = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(montant__gt=0), name="reglement_tresorerie_montant_positif"
            )
        ]

    def __str__(self):
        return f"{self.echeance_id} — {self.montant}"


class AvoirFournisseurRecu(models.Model):
    """Registre idempotent des avoirs fournisseurs reçus depuis django-achats."""

    entreprise_id = models.CharField(max_length=255, db_index=True)
    source_system = models.CharField(max_length=80, default="django-achats")
    source_id = models.CharField(max_length=120)
    engagement = models.ForeignKey(
        EngagementTresorerie, on_delete=models.PROTECT, related_name="avoirs_fournisseurs"
    )
    montant = models.DecimalField(max_digits=15, decimal_places=2)
    devise = models.CharField(max_length=10, default="XOF")
    reference = models.CharField(max_length=120, blank=True, default="")
    date_avoir = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["entreprise_id", "source_system", "source_id"],
                name="avoir_fournisseur_source_unique",
            ),
            models.CheckConstraint(
                condition=Q(montant__gt=0),
                name="avoir_fournisseur_montant_positif",
            ),
        ]
