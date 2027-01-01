from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from .models import (
    Compte,
    EcheanceTresorerie,
    EngagementTresorerie,
    SensFluxTresorerie,
    StatutEcheanceTresorerie,
)


class PrevisionnelTresorerieSelector:
    """Prévisions glissantes sans mélanger les devises ni les mouvements réels."""

    def __init__(self, entreprise_id):
        self.entreprise_id = entreprise_id

    def synthese(self, horizons=(30, 60, 90)):
        today = timezone.localdate()
        comptes = Compte.objects.filter(
            entreprise_id=self.entreprise_id, actif=True
        ).values("devise_id").annotate(total=Sum("solde_actuel"))
        soldes = {
            row["devise_id"]: row["total"] or Decimal("0.00")
            for row in comptes
        }

        echeances = (
            EcheanceTresorerie.objects.filter(
                engagement__entreprise_id=self.entreprise_id,
                statut__in=[
                    StatutEcheanceTresorerie.PREVUE,
                    StatutEcheanceTresorerie.PARTIELLE,
                ],
                engagement__statut__in=["OUVERT", "PARTIEL"],
                date_echeance__gte=today,
            )
            .select_related("engagement", "engagement__categorie", "compte")
            .annotate(paye=Sum("reglements__montant"))
            .order_by("date_echeance", "id")
        )

        flux_par_devise = defaultdict(list)
        for echeance in echeances:
            reste = echeance.montant - (echeance.paye or Decimal("0.00"))
            if reste <= 0:
                continue
            engagement = echeance.engagement
            flux_par_devise[engagement.devise].append({
                "date": max(echeance.date_echeance, today),\n                "date_echeance_initiale": echeance.date_echeance,
                "sens": engagement.sens,
                "montant": reste,
                "engagement_uuid": str(engagement.uuid),
                "echeance_uuid": str(echeance.uuid),
                "libelle": echeance.libelle or engagement.libelle,
                "tiers": engagement.tiers_nom,
                "categorie": engagement.categorie.libelle if engagement.categorie_id else "",
            })

        devises = sorted(set(soldes) | set(flux_par_devise))
        resultats = {}
        alertes = []
        for devise in devises:
            solde_initial = soldes.get(devise, Decimal("0.00"))
            flux = flux_par_devise.get(devise, [])
            courbe = []
            for horizon in horizons:
                cutoff = today + timedelta(days=horizon)
                entrees = sum(
                    (item["montant"] for item in flux
                     if item["sens"] == SensFluxTresorerie.ENTREE and item["date"] <= cutoff),
                    Decimal("0.00"),
                )
                sorties = sum(
                    (item["montant"] for item in flux
                     if item["sens"] == SensFluxTresorerie.SORTIE and item["date"] <= cutoff),
                    Decimal("0.00"),
                )
                solde_projete = solde_initial + entrees - sorties
                courbe.append({
                    "horizon_jours": horizon,
                    "date": cutoff.isoformat(),
                    "solde_initial": str(solde_initial),
                    "entrees_prevues": str(entrees),
                    "sorties_prevues": str(sorties),
                    "solde_projete": str(solde_projete),
                })
                if solde_projete < 0:
                    alertes.append({
                        "niveau": "DANGER",
                        "devise": devise,
                        "horizon_jours": horizon,
                        "date": cutoff.isoformat(),
                        "solde_projete": str(solde_projete),
                        "message": f"Solde prévisionnel négatif à J+{horizon} ({devise}).",
                    })
            resultats[devise] = {
                "solde_reel": str(solde_initial),
                "courbe": courbe,
                "echeances": [
                    {**item, "date": item["date"].isoformat(), "date_echeance_initiale": item["date_echeance_initiale"].isoformat(), "montant": str(item["montant"])}
                    for item in flux
                ],
            }
        return {
            "date_reference": today.isoformat(),
            "horizons": list(horizons),
            "par_devise": resultats,
            "alertes": alertes,
        }
