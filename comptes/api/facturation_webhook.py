import hashlib
import hmac
import json
from datetime import date
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import IntegrityError, transaction
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.crypto import constant_time_compare
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ..models import AvoirFournisseurRecu, Compte, EcheanceTresorerie, EngagementTresorerie, MouvementCompte
from ..services import EngagementTresorerieService


class FacturationTreasuryWebhook(APIView):
    """HMAC-authenticated inbound events from the standalone billing service."""

    authentication_classes = []
    permission_classes = []

    def post(self, request):
        config = getattr(settings, "TREASURY_INTEGRATION_CONFIG", {}) or {}
        secret = str(config.get("SECRET", ""))
        supplied = request.headers.get("X-SahelDigital-Signature", "")
        if not secret or not supplied.startswith("sha256="):
            return Response({"detail": "Signature absente ou intégration non configurée."}, status=401)
        expected = "sha256=" + hmac.new(
            secret.encode("utf-8"), request.body, hashlib.sha256
        ).hexdigest()
        if not constant_time_compare(expected, supplied):
            return Response({"detail": "Signature invalide."}, status=401)

        try:
            payload = json.loads(request.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return Response({"detail": "JSON invalide."}, status=400)
        event_type = payload.get("event_type")
        data = payload.get("data") or {}
        billing_org_id = str(payload.get("entreprise_id") or "")
        org_config = (config.get("ORGANIZATIONS", {}) or {}).get(billing_org_id)
        if not org_config:
            return Response({"detail": "Entreprise de facturation non associée à une entreprise de trésorerie."}, status=403)
        entreprise_id = str(org_config.get("ENTREPRISE_ID") or "")
        if not entreprise_id:
            return Response({"detail": "Mapping entreprise incomplet."}, status=500)

        try:
            if event_type == "engagement.facture_emise":
                result = self._invoice_issued(entreprise_id, data, payload)
                return Response({"accepted": True, "engagement_uuid": str(result.uuid)}, status=200)
            if event_type == "transaction.realisee":
                result = self._payment_recorded(entreprise_id, org_config, data)
                return Response({"accepted": True, "mouvement_id": result.pk}, status=200)
            if event_type == "supplier_invoice.received":
                result = self._supplier_invoice_received(entreprise_id, data, payload)
                return Response({"accepted": True, "engagement_uuid": str(result.uuid)}, status=200)
            if event_type == "supplier_invoice.cancelled":
                result = self._supplier_invoice_cancelled(entreprise_id, data, payload)
                return Response({"accepted": True, "engagement_uuid": str(result.uuid), "cancelled": True}, status=200)
            if event_type == "supplier_credit_note.received":
                result = self._supplier_credit_note_received(entreprise_id, data, payload)
                return Response({"accepted": True, "engagement_uuid": str(result.uuid), "credit_note_applied": True}, status=200)
            return Response({"detail": "Type d'événement non pris en charge."}, status=400)
        except (ValueError, TypeError, KeyError, InvalidOperation, DjangoValidationError) as exc:
            return Response({"detail": str(exc)}, status=422)

    @staticmethod
    @transaction.atomic
    def _invoice_issued(entreprise_id, data, payload):
        source_system = data.get("source_system", "saheldigital-facturation")
        source_type = data.get("source_type", "invoice")
        source_id = str(data.get("source_id") or "")
        if not source_id:
            raise ValueError("source_id obligatoire.")
        existing = EngagementTresorerie.objects.filter(
            entreprise_id=entreprise_id,
            source_system=source_system,
            source_type=source_type,
            source_id=source_id,
        ).first()
        from ..signals.tresorerie import facture_client_emise
        if existing:
            facture_client_emise.send(
                sender=FacturationTreasuryWebhook, payload=payload, engagement=existing
            )
            return existing
        tiers = data.get("tiers") or {}
        try:
            # The unique source constraint is the final concurrency guard.
            # A nested savepoint lets a racing duplicate recover the winner.
            with transaction.atomic():
                engagement = EngagementTresorerieService.creer_engagement(
                    entreprise_id=entreprise_id,
                    sens="ENTREE",
                    libelle=data.get("libelle") or "Facture client {}".format(data.get("source_reference", "")),
                    montant_total=data["montant_total"],
                    devise=data.get("devise", "XOF"),
                    date_echeance=date.fromisoformat(data["date_echeance"]) if data.get("date_echeance") else None,
                    tiers_type=tiers.get("type", "CLIENT"),
                    tiers_id=str(tiers.get("code_tiers", "")),
                    tiers_nom=tiers.get("nom", ""),
                    source_system=source_system,
                    source_type=source_type,
                    source_id=source_id,
                    source_reference=data.get("source_reference", ""),
                    facture_emise=True,
                    notes="Synchronisé depuis Sɔngɔsɛbɛn.",
                )
        except IntegrityError:
            engagement = EngagementTresorerie.objects.filter(
                entreprise_id=entreprise_id,
                source_system=source_system,
                source_type=source_type,
                source_id=source_id,
            ).first()
            if engagement is None:
                raise
        facture_client_emise.send(
            sender=FacturationTreasuryWebhook, payload=payload, engagement=engagement
        )
        return engagement

    @staticmethod
    @transaction.atomic
    def _supplier_invoice_received(entreprise_id, data, payload):
        """Create one outgoing commitment with the supplier's contractual schedule."""
        source_id = str(data.get("invoice_id") or "")
        if not source_id:
            raise ValueError("invoice_id obligatoire pour une facture fournisseur.")
        source_system = "django-achats"
        source_type = "supplier_invoice"
        source_filter = {
            "entreprise_id": entreprise_id,
            "source_system": source_system,
            "source_type": source_type,
            "source_id": source_id,
        }
        existing = EngagementTresorerie.objects.filter(**source_filter).first()
        if existing:
            from ..signals.tresorerie import facture_fournisseur_recue
            facture_fournisseur_recue.send(
                sender=FacturationTreasuryWebhook, payload=payload, engagement=existing
            )
            return existing

        due_dates = data.get("due_dates") or []
        if not due_dates:
            raise ValueError("La facture fournisseur doit comporter au moins une échéance.")
        amount = Decimal(str(data.get("total_amount", "0")))
        due_total = sum((Decimal(str(item["amount"])) for item in due_dates), Decimal("0"))
        if amount <= 0 or due_total != amount:
            raise ValueError("Le total des échéances doit correspondre au montant TTC.")

        source_reference = str(data.get("invoice_number") or source_id)
        try:
            # The unique source constraint is the concurrency guard. The nested
            # savepoint allows a concurrent duplicate to recover the winner.
            with transaction.atomic():
                engagement = EngagementTresorerieService.creer_engagement(
                    entreprise_id=entreprise_id,
                    sens="SORTIE",
                    libelle="Facture fournisseur {}".format(source_reference),
                    montant_total=amount,
                    devise=data.get("currency", "XOF"),
                    tiers_type="FOURNISSEUR",
                    tiers_id=str(data.get("supplier_id") or ""),
                    tiers_nom=str(data.get("supplier_name") or ""),
                    source_system=source_system,
                    source_type=source_type,
                    source_id=source_id,
                    source_reference=source_reference,
                    facture_emise=True,
                    notes="Synchronisé depuis django-achats.",
                )
                for item in sorted(
                    due_dates,
                    key=lambda row: (row["due_date"], row.get("sequence", 0)),
                ):
                    EngagementTresorerieService.ajouter_echeance(
                        engagement=engagement,
                        montant=Decimal(str(item["amount"])),
                        date_echeance=date.fromisoformat(item["due_date"]),
                        libelle=item.get("label") or (
                            "Échéance facture fournisseur {}".format(source_reference)
                        ),
                    )
        except IntegrityError:
            engagement = EngagementTresorerie.objects.filter(**source_filter).first()
            if engagement is None:
                raise
        from ..signals.tresorerie import facture_fournisseur_recue
        facture_fournisseur_recue.send(
            sender=FacturationTreasuryWebhook, payload=payload, engagement=engagement
        )
        return engagement

    @staticmethod
    @transaction.atomic
    def _supplier_invoice_cancelled(entreprise_id, data, payload):
        """Annule l'engagement fournisseur sans effacer les règlements ni l'écriture source."""
        source_id = str(data.get("invoice_id") or "")
        if not source_id:
            raise ValueError("invoice_id obligatoire pour annuler une facture fournisseur.")
        engagement = EngagementTresorerie.objects.select_for_update().filter(
            entreprise_id=entreprise_id,
            source_system="django-achats",
            source_type="supplier_invoice",
            source_id=source_id,
        ).first()
        if engagement is None:
            raise ValueError(
                "Engagement fournisseur introuvable ; l'événement de réception doit être traité avant l'annulation."
            )
        operation_date = date.fromisoformat(data.get("cancelled_at") or date.today().isoformat())
        reason = str(data.get("reason") or "").strip()
        if not reason:
            raise ValueError("Le motif d'annulation de la facture fournisseur est obligatoire.")

        # annuler_engagement refuse toute annulation si un règlement existe :
        # un avoir ou l'annulation préalable des paiements est alors nécessaire.
        EngagementTresorerieService.annuler_engagement(
            engagement=engagement, user=None, raison=reason
        )
        from ..signals.tresorerie import facture_fournisseur_annulee
        facture_fournisseur_annulee.send(
            sender=FacturationTreasuryWebhook,
            payload=payload,
            engagement=engagement,
            date_annulation=operation_date,
            raison=reason,
        )
        return engagement

    @staticmethod
    @transaction.atomic
    def _supplier_credit_note_received(entreprise_id, data, payload):
        invoice_id = str(data.get("invoice_id") or "")
        credit_note_id = str(data.get("credit_note_id") or "")
        amount = Decimal(str(data.get("total_amount") or "0"))
        if not invoice_id or not credit_note_id or amount <= 0:
            raise ValueError("Facture source, avoir et montant TTC positif sont obligatoires.")
        engagement = EngagementTresorerie.objects.select_for_update().filter(
            entreprise_id=entreprise_id,
            source_system="django-achats",
            source_type="supplier_invoice",
            source_id=invoice_id,
        ).first()
        if engagement is None:
            raise ValueError("Engagement fournisseur source introuvable.")
        date_avoir = date.fromisoformat(data["issued_at"])
        devise = str(data.get("currency") or engagement.devise)
        if devise != engagement.devise:
            raise ValueError("La devise de l'avoir ne correspond pas à celle de la facture fournisseur.")
        reference = str(data.get("credit_note_number") or credit_note_id)
        existing = AvoirFournisseurRecu.objects.filter(
            entreprise_id=entreprise_id, source_system="django-achats", source_id=credit_note_id
        ).first()
        if existing:
            if (
                existing.engagement_id != engagement.pk
                or existing.montant != amount
                or existing.devise != devise
            ):
                raise ValueError("Cet identifiant d'avoir est déjà associé à un autre montant ou engagement.")
            return engagement
        try:
            with transaction.atomic():
                receipt = AvoirFournisseurRecu.objects.create(
                    entreprise_id=entreprise_id, source_system="django-achats",
                    source_id=credit_note_id, engagement=engagement, montant=amount,
                    devise=devise,
                    reference=reference, date_avoir=date_avoir,
                )
                EngagementTresorerieService.appliquer_avoir_fournisseur(
                    engagement=engagement, montant=amount, user=None
                )
        except IntegrityError:
            receipt = AvoirFournisseurRecu.objects.filter(
                entreprise_id=entreprise_id, source_system="django-achats", source_id=credit_note_id
            ).first()
            if receipt is None or receipt.engagement_id != engagement.pk or receipt.montant != amount:
                raise
            return engagement
        from ..signals.tresorerie import facture_fournisseur_avoir_recu
        facture_fournisseur_avoir_recu.send(
            sender=FacturationTreasuryWebhook,
            payload=payload,
            engagement=engagement,
            credit_note_id=credit_note_id,
            date_avoir=date_avoir,
        )
        return engagement

    @staticmethod
    @transaction.atomic
    def _payment_recorded(entreprise_id, org_config, data):
        engagement_data = data.get("engagement") or {}
        source_id = str(engagement_data.get("source_id") or data.get("source_id") or "")
        source_system = engagement_data.get("source_system", "saheldigital-facturation")
        source_type = engagement_data.get("source_type", "invoice")
        engagement = EngagementTresorerie.objects.select_for_update().filter(
            entreprise_id=entreprise_id,
            source_system=source_system,
            source_type=source_type,
            source_id=source_id,
        ).first()
        if engagement is None:
            raise ValueError("Facture source introuvable dans la trésorerie ; événement à rejouer.")
        payment_method = str(data.get("mode_paiement") or "")
        account_map = org_config.get("COMPTES_PAR_MODE_PAIEMENT", {}) or {}
        account_id = account_map.get(payment_method)
        if not account_id:
            raise ValueError("Aucun compte de trésorerie configuré pour le mode {}.".format(payment_method))
        compte = Compte.objects.filter(pk=account_id, entreprise_id=entreprise_id).first()
        if compte is None:
            raise ValueError("Le compte configuré pour le mode de paiement est introuvable.")
        amount = Decimal(str(data["montant"]))
        idempotency_key = data.get("transaction_uuid")

        # Un webhook peut être rejoué après un paiement qui a soldé
        # entièrement son échéance. Retrouver d'abord le mouvement déjà créé
        # évite de fabriquer une nouvelle échéance pour le même paiement.
        if idempotency_key:
            existing_movement = MouvementCompte.objects.select_related(
                "reglement_tresorerie__echeance"
            ).filter(
                entreprise_id=entreprise_id,
                idempotency_key=idempotency_key,
            ).first()
            if existing_movement is not None:
                existing_reglement = getattr(
                    existing_movement, "reglement_tresorerie", None
                )
                if existing_reglement is None:
                    raise ValueError(
                        "La clé de paiement existe déjà sans règlement de trésorerie associé."
                    )
                if (
                    existing_movement.compte_id != compte.pk
                    or existing_movement.montant != amount
                    or existing_reglement.echeance.engagement_id != engagement.pk
                ):
                    raise ValueError(
                        "Cette clé de paiement est déjà associée à un règlement différent."
                    )
                return existing_movement

        echeance = engagement.echeances.filter(
            statut__in=["PREVUE", "PARTIELLE"]
        ).order_by("date_echeance", "pk").first()
        if echeance is None:
            echeance = EngagementTresorerieService.ajouter_echeance(
                engagement=engagement,
                montant=amount,
                date_echeance=date.fromisoformat(data.get("date_valeur") or date.today().isoformat()),
                compte=compte,
                libelle=data.get("libelle", engagement.libelle),
            )
        elif echeance.compte_id is None:
            echeance = EngagementTresorerieService.modifier_echeance(
                echeance=echeance, compte=compte
            )
        return EngagementTresorerieService.regler_echeance(
            echeance=echeance,
            compte=compte,
            montant=amount,
            user=None,
            idempotency_key=idempotency_key,
            reference=data.get("reference", ""),
            mode_paiement=payment_method,
            piece_reference=data.get("reference", ""),
            date_valeur=date.fromisoformat(data.get("date_valeur") or date.today().isoformat()),
        )
