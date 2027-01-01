import uuid
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from ..models import (
    EcheanceTresorerie,
    EngagementTresorerie,
    NatureMouvement,
    ReglementTresorerie,
    SensFluxTresorerie,
    StatutEcheanceTresorerie,
    StatutEngagementTresorerie,
)
from ..signals.tresorerie import (
    engagement_annule, engagement_cree, transaction_realisee,
    transaction_realisee_en_cours,
)
from .mouvement_service import MouvementCompteService


class EngagementTresorerieService:
    """Services métier des engagements, échéances et règlements réels."""

    @staticmethod
    @transaction.atomic
    def creer_engagement(
        *, entreprise_id, sens, libelle, montant_total, devise="XOF",
        date_echeance=None, categorie=None, tiers_type="", tiers_id="",
        tiers_nom="", source_system="", source_type="", source_id="",
        source_reference="", facture_emise=False, compte=None, user=None,
        notes="",
    ):
        montant_total = Decimal(str(montant_total))
        if montant_total <= 0:
            raise ValueError("Le montant de l'engagement doit être positif.")
        if categorie and categorie.entreprise_id != entreprise_id:
            raise ValueError("La catégorie appartient à une autre entreprise.")
        if categorie and categorie.sens != sens:
            raise ValueError("Le sens de la catégorie ne correspond pas à celui de l'engagement.")
        if compte and compte.entreprise_id != entreprise_id:
            raise ValueError("Le compte appartient à une autre entreprise.")
        if compte and compte.devise_id != devise:
            raise ValueError("La devise du compte ne correspond pas à celle de l'engagement.")
        engagement = EngagementTresorerie.objects.create(
            entreprise_id=entreprise_id,
            sens=sens,
            libelle=libelle,
            montant_total=montant_total,
            devise=devise,
            categorie=categorie,
            tiers_type=tiers_type,
            tiers_id=tiers_id,
            tiers_nom=tiers_nom,
            source_system=source_system,
            source_type=source_type,
            source_id=source_id,
            source_reference=source_reference,
            facture_emise=facture_emise,
            created_by=user,
            notes=notes,
        )
        if date_echeance:
            EcheanceTresorerie.objects.create(
                engagement=engagement,
                compte=compte,
                date_echeance=date_echeance,
                montant=montant_total,
                libelle=libelle,
            )
        transaction.on_commit(lambda: engagement_cree.send(
            sender=EngagementTresorerieService, instance=engagement
        ))
        return engagement

    @staticmethod
    @transaction.atomic
    def ajouter_echeance(*, engagement, montant, date_echeance, compte=None, libelle=""):
        engagement = EngagementTresorerie.objects.select_for_update().get(pk=engagement.pk)
        if engagement.statut == StatutEngagementTresorerie.ANNULE:
            raise ValueError("Impossible d'ajouter une échéance à un engagement annulé.")
        montant = Decimal(str(montant))
        if montant <= 0:
            raise ValueError("Le montant de l'échéance doit être positif.")
        total_echeances = sum(
            engagement.echeances.values_list("montant", flat=True), Decimal("0.00")
        )
        if total_echeances + montant > engagement.montant_total:
            raise ValueError("Le total des échéances dépasse le montant de l'engagement.")
        if compte and compte.entreprise_id != engagement.entreprise_id:
            raise ValueError("Le compte appartient à une autre entreprise.")
        if compte and compte.devise_id != engagement.devise:
            raise ValueError("La devise du compte ne correspond pas à celle de l'engagement.")
        return EcheanceTresorerie.objects.create(
            engagement=engagement, montant=montant, date_echeance=date_echeance,
            compte=compte, libelle=libelle or engagement.libelle,
        )

    @staticmethod
    @transaction.atomic
    def modifier_echeance(*, echeance, montant=None, date_echeance=None, compte=None, libelle=None):
        echeance = EcheanceTresorerie.objects.select_for_update().select_related(
            "engagement"
        ).get(pk=echeance.pk)
        if echeance.statut == StatutEcheanceTresorerie.ANNULEE:
            raise ValueError("Une échéance annulée ne peut pas être modifiée.")
        engagement = EngagementTresorerie.objects.select_for_update().get(
            pk=echeance.engagement_id
        )
        nouveau_montant = Decimal(str(montant)) if montant is not None else echeance.montant
        if nouveau_montant <= 0 or nouveau_montant < echeance.montant_regle:
            raise ValueError("Le montant ne peut pas être inférieur aux règlements déjà réalisés.")
        autres = engagement.echeances.exclude(pk=echeance.pk).aggregate(
            total=Sum("montant")
        )["total"] or Decimal("0.00")
        if autres + nouveau_montant > engagement.montant_total:
            raise ValueError("Le total des échéances dépasse le montant de l'engagement.")
        if compte and compte.entreprise_id != engagement.entreprise_id:
            raise ValueError("Le compte appartient à une autre entreprise.")
        if compte and compte.devise_id != engagement.devise:
            raise ValueError("La devise du compte ne correspond pas à celle de l'engagement.")
        if montant is not None:
            echeance.montant = nouveau_montant
        if date_echeance is not None:
            echeance.date_echeance = date_echeance
        if compte is not None:
            echeance.compte = compte
        if libelle is not None:
            echeance.libelle = libelle
        echeance.save()
        return echeance

    @staticmethod
    @transaction.atomic
    def annuler_echeance(*, echeance):
        echeance = EcheanceTresorerie.objects.select_for_update().get(pk=echeance.pk)
        if echeance.reglements.exists():
            raise ValueError("Une échéance déjà réglée ne peut pas être annulée.")
        echeance.statut = StatutEcheanceTresorerie.ANNULEE
        echeance.save(update_fields=["statut", "updated_at"])
        echeance.engagement.actualiser_statut()
        return echeance

    @staticmethod
    @transaction.atomic
    def regler_echeance(
        *, echeance, compte, montant, user, idempotency_key=None,
        reference="", mode_paiement="", piece_reference="", date_valeur=None,
    ):
        echeance = (
            EcheanceTresorerie.objects.select_for_update()
            .select_related("engagement", "engagement__categorie")
            .get(pk=echeance.pk)
        )
        engagement = EngagementTresorerie.objects.select_for_update().get(
            pk=echeance.engagement_id
        )
        montant = Decimal(str(montant))
        if montant <= 0:
            raise ValueError("Le règlement doit être strictement positif.")
        if echeance.statut == StatutEcheanceTresorerie.ANNULEE:
            raise ValueError("Cette échéance est annulée.")
        if compte.entreprise_id != engagement.entreprise_id:
            raise ValueError("Le compte appartient à une autre entreprise.")
        if compte.devise_id != engagement.devise:
            raise ValueError("La devise du compte ne correspond pas à celle de l'engagement.")
        if montant > echeance.reste_a_payer:
            raise ValueError("Le règlement dépasse le reliquat de l'échéance.")

        source_kwargs = {
            "source_system": engagement.source_system or "django-comptes",
            "source_type": "engagement_tresorerie",
            "source_id": str(engagement.uuid),
            "source_reference": engagement.source_reference or str(engagement.uuid),
        }
        mouvement_args = dict(
            compte=compte, montant=montant, libelle=echeance.libelle or engagement.libelle,
            user=user, reference=reference or piece_reference,
            idempotency_key=idempotency_key, **source_kwargs,
        )
        if engagement.sens == SensFluxTresorerie.ENTREE:
            mouvement = MouvementCompteService.encaisser(**mouvement_args)
        else:
            mouvement = MouvementCompteService.decaisser(**mouvement_args)

        reglement, created = ReglementTresorerie.objects.get_or_create(
            mouvement=mouvement,
            defaults={
                "echeance": echeance,
                "montant": montant,
                "date_valeur": date_valeur or timezone.localdate(),
                "mode_paiement": mode_paiement or "",
                "piece_reference": piece_reference or reference or "",
            },
        )
        if not created and (
            reglement.echeance_id != echeance.pk or reglement.montant != montant
        ):
            raise ValueError("Cette clé d'idempotence est déjà associée à un autre règlement.")

        echeance.actualiser_statut()
        engagement.refresh_from_db()
        engagement.actualiser_statut()

        payload = {
            "event_id": str(uuid.uuid4()),
            "event_type": "transaction.realisee",
            "timestamp": timezone.now().isoformat(),
            "entreprise_id": engagement.entreprise_id,
            "data": {
                "transaction_uuid": str(reglement.uuid),
                "engagement_uuid": str(engagement.uuid),
                "echeance_uuid": str(echeance.uuid),
                "type_flux": "ENCAISSEMENT" if engagement.sens == SensFluxTresorerie.ENTREE else "DECAISSEMENT",
                "statut": "REALISE",
                "nature_reglement": (
                    "ACOMPTE" if not engagement.facture_emise
                    else ("SOLDE" if engagement.reste_a_payer == 0 else "REGLEMENT")
                ),
                "libelle": mouvement.libelle,
                "montant": format(montant, "f"),
                "devise": engagement.devise,
                "date_echeance": echeance.date_echeance.isoformat(),
                "date_valeur": reglement.date_valeur.isoformat(),
                "mode_paiement": reglement.mode_paiement,
                "compte_tresorerie": {
                    "code_interne": compte.code, "nom": compte.nom,
                },
                "categorie": (
                    {"code_interne": engagement.categorie.code, "nom": engagement.categorie.libelle}
                    if engagement.categorie_id else None
                ),
                "tiers": {
                    "type": engagement.tiers_type,
                    "code_tiers": engagement.tiers_id,
                    "nom": engagement.tiers_nom,
                },
                "piece_justificative": {"numero_piece": piece_reference or reference},
                "engagement": {
                    "engagement_uuid": str(engagement.uuid),
                    "reference_piece": engagement.source_reference,
                    "montant_total_engagement": format(engagement.montant_total, "f"),
                    "cumul_paye": format(engagement.montant_regle, "f"),
                    "reste_a_payer": format(engagement.reste_a_payer, "f"),
                    "facture_emise": engagement.facture_emise,
                    "source_system": engagement.source_system,
                    "source_type": engagement.source_type,
                    "source_id": engagement.source_id,
                },
            },
        }
        transaction_realisee_en_cours.send(
            sender=EngagementTresorerieService, payload=payload,
            mouvement=mouvement, engagement=engagement, echeance=echeance,
        )
        transaction.on_commit(lambda: transaction_realisee.send(
            sender=EngagementTresorerieService, payload=payload,
            mouvement=mouvement, engagement=engagement, echeance=echeance,
        ))
        return mouvement

    @staticmethod
    @transaction.atomic
    def annuler_engagement(*, engagement, user=None, raison=""):
        engagement = EngagementTresorerie.objects.select_for_update().get(pk=engagement.pk)
        if ReglementTresorerie.objects.filter(echeance__engagement=engagement).exists():
            raise ValueError(
                "Un engagement déjà réglé ne peut pas être annulé directement. "
                "Annulez d'abord les mouvements de règlement."
            )
        engagement.statut = StatutEngagementTresorerie.ANNULE
        engagement.save(update_fields=["statut", "updated_at"])
        engagement.echeances.exclude(
            statut=StatutEcheanceTresorerie.ANNULEE
        ).update(statut=StatutEcheanceTresorerie.ANNULEE, updated_at=timezone.now())
        transaction.on_commit(lambda: engagement_annule.send(
            sender=EngagementTresorerieService, instance=engagement, user=user, raison=raison
        ))
        return engagement

    @staticmethod
    @transaction.atomic
    def appliquer_avoir_fournisseur(*, engagement, montant, user=None):
        """Réduit une dette fournisseur par avoir sans modifier les règlements historiques."""
        engagement = EngagementTresorerie.objects.select_for_update().get(pk=engagement.pk)
        amount = Decimal(str(montant))
        if engagement.source_system != "django-achats" or engagement.source_type != "supplier_invoice":
            raise ValueError("L'avoir doit cibler un engagement issu d'une facture fournisseur.")
        if engagement.statut == StatutEngagementTresorerie.ANNULE:
            raise ValueError("Impossible d'imputer un avoir à un engagement annulé.")
        if amount <= 0:
            raise ValueError("Le montant de l'avoir doit être strictement positif.")
        if amount > engagement.reste_a_payer:
            raise ValueError(
                "L'avoir dépasse le solde fournisseur restant. Le reliquat créditeur doit être "
                "traité comme un crédit fournisseur ou un remboursement, pas comme une réduction de dette."
            )

        remaining = amount
        due_dates = list(
            engagement.echeances.select_for_update()
            .exclude(statut=StatutEcheanceTresorerie.ANNULEE)
            .order_by("-date_echeance", "-pk")
        )
        for due in due_dates:
            if remaining <= 0:
                break
            paid = due.montant_regle
            available = due.montant - paid
            if available <= 0:
                continue
            reduction = min(available, remaining)
            new_amount = due.montant - reduction
            remaining -= reduction
            if new_amount == 0 and paid == 0:
                due.statut = StatutEcheanceTresorerie.ANNULEE
                due.save(update_fields=["statut", "updated_at"])
            else:
                due.montant = new_amount
                due.save(update_fields=["montant", "updated_at"])
                due.actualiser_statut()

        if remaining != 0:
            raise ValueError("Impossible de répartir intégralement l'avoir sur les échéances ouvertes.")
        engagement.montant_total -= amount
        engagement.save(update_fields=["montant_total", "updated_at"])
        engagement.actualiser_statut()
        return engagement
