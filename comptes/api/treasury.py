from decimal import Decimal

from django.shortcuts import get_object_or_404
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from ..models import (
    CategorieTresorerie,
    Compte,
    EcheanceTresorerie,
    EngagementTresorerie,
    ReglementTresorerie,
    StatutEngagementTresorerie,
)
from ..permissions import ComptesPermission
from ..scoping import EntrepriseScopedViewSetMixin, resolve_entreprise_id, scoping_enabled
from ..services import EngagementTresorerieService
from ..treasury_selectors import PrevisionnelTresorerieSelector


class CategorieTresorerieSerializer(serializers.ModelSerializer):
    class Meta:
        model = CategorieTresorerie
        fields = "__all__"
        read_only_fields = ["entreprise_id", "created_at", "updated_at"]


class CategorieTresorerieViewSet(EntrepriseScopedViewSetMixin, viewsets.ModelViewSet):
    queryset = CategorieTresorerie.objects.all()
    serializer_class = CategorieTresorerieSerializer
    permission_classes = [ComptesPermission]
    entreprise_scope_field = "entreprise_id"
    filterset_fields = ["sens", "nature", "active"]
    search_fields = ["code", "libelle"]

    def get_queryset(self):
        qs = super().get_queryset()
        if scoping_enabled():
            qs = qs.filter(entreprise_id=self.get_entreprise_id())
        return qs

    def perform_create(self, serializer):
        entreprise_id = self.get_entreprise_id() if scoping_enabled() else self.request.data.get("entreprise_id", "")
        serializer.save(entreprise_id=entreprise_id)


class EcheanceTresorerieSerializer(serializers.ModelSerializer):
    montant_regle = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    reste_a_payer = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)

    class Meta:
        model = EcheanceTresorerie
        fields = [
            "id", "uuid", "engagement", "compte", "date_echeance", "montant",
            "statut", "libelle", "montant_regle", "reste_a_payer", "created_at",
        ]
        read_only_fields = fields


class EngagementTresorerieSerializer(serializers.ModelSerializer):
    montant_regle = serializers.SerializerMethodField()
    reste_a_payer = serializers.SerializerMethodField()
    echeances = EcheanceTresorerieSerializer(many=True, read_only=True)

    class Meta:
        model = EngagementTresorerie
        fields = [
            "id", "uuid", "entreprise_id", "sens", "libelle", "montant_total",
            "devise", "categorie", "tiers_type", "tiers_id", "tiers_nom",
            "source_system", "source_type", "source_id", "source_reference",
            "facture_emise", "statut", "notes", "montant_regle", "reste_a_payer",
            "echeances", "created_at", "updated_at",
        ]
        read_only_fields = fields

    def get_montant_regle(self, obj):
        return obj.montant_regle

    def get_reste_a_payer(self, obj):
        return obj.reste_a_payer


class EngagementCreateSerializer(serializers.Serializer):
    sens = serializers.ChoiceField(choices=["ENTREE", "SORTIE"])
    libelle = serializers.CharField(max_length=255)
    montant_total = serializers.DecimalField(max_digits=15, decimal_places=2)
    devise = serializers.CharField(max_length=10, default="XOF")
    date_echeance = serializers.DateField(required=False)
    categorie_id = serializers.IntegerField(required=False, allow_null=True)
    compte_id = serializers.IntegerField(required=False, allow_null=True)
    tiers_type = serializers.CharField(required=False, allow_blank=True, default="")
    tiers_id = serializers.CharField(required=False, allow_blank=True, default="")
    tiers_nom = serializers.CharField(required=False, allow_blank=True, default="")
    source_system = serializers.CharField(required=False, allow_blank=True, default="")
    source_type = serializers.CharField(required=False, allow_blank=True, default="")
    source_id = serializers.CharField(required=False, allow_blank=True, default="")
    source_reference = serializers.CharField(required=False, allow_blank=True, default="")
    facture_emise = serializers.BooleanField(required=False, default=False)
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class EcheanceCreateSerializer(serializers.Serializer):
    montant = serializers.DecimalField(max_digits=15, decimal_places=2)
    date_echeance = serializers.DateField()
    compte_id = serializers.IntegerField(required=False, allow_null=True)
    libelle = serializers.CharField(required=False, allow_blank=True, default="")


class EcheanceUpdateSerializer(serializers.Serializer):
    montant = serializers.DecimalField(max_digits=15, decimal_places=2, required=False)
    date_echeance = serializers.DateField(required=False)
    compte_id = serializers.IntegerField(required=False, allow_null=True)
    libelle = serializers.CharField(required=False, allow_blank=True)


class ReglementCreateSerializer(serializers.Serializer):
    compte_id = serializers.IntegerField()
    montant = serializers.DecimalField(max_digits=15, decimal_places=2)
    idempotency_key = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    reference = serializers.CharField(required=False, allow_blank=True, default="")
    mode_paiement = serializers.CharField(required=False, allow_blank=True, default="")
    piece_reference = serializers.CharField(required=False, allow_blank=True, default="")
    date_valeur = serializers.DateField(required=False)


class EngagementTresorerieViewSet(EntrepriseScopedViewSetMixin, viewsets.ReadOnlyModelViewSet):
    queryset = EngagementTresorerie.objects.prefetch_related("echeances")
    serializer_class = EngagementTresorerieSerializer
    permission_classes = [ComptesPermission]
    entreprise_scope_field = "entreprise_id"
    filterset_fields = ["sens", "statut", "devise", "categorie"]
    search_fields = ["libelle", "tiers_nom", "source_reference"]

    def get_queryset(self):
        qs = super().get_queryset()
        if scoping_enabled():
            qs = qs.filter(entreprise_id=self.get_entreprise_id())
        return qs

    @action(detail=False, methods=["post"])
    def creer(self, request):
        serializer = EngagementCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        entreprise_id = self.get_entreprise_id() if scoping_enabled() else request.data.get("entreprise_id", "")
        categorie = None
        if data.get("categorie_id"):
            categorie = get_object_or_404(
                CategorieTresorerie, pk=data["categorie_id"], entreprise_id=entreprise_id
            )
        compte = None
        if data.get("compte_id"):
            compte = get_object_or_404(Compte, pk=data["compte_id"], entreprise_id=entreprise_id)
        engagement = EngagementTresorerieService.creer_engagement(
            entreprise_id=entreprise_id,
            sens=data["sens"],
            libelle=data["libelle"],
            montant_total=data["montant_total"],
            devise=data["devise"],
            date_echeance=data.get("date_echeance"),
            categorie=categorie,
            compte=compte,
            tiers_type=data.get("tiers_type", ""),
            tiers_id=data.get("tiers_id", ""),
            tiers_nom=data.get("tiers_nom", ""),
            source_system=data.get("source_system", ""),
            source_type=data.get("source_type", ""),
            source_id=data.get("source_id", ""),
            source_reference=data.get("source_reference", ""),
            facture_emise=data.get("facture_emise", False),
            notes=data.get("notes", ""),
            user=request.user,
        )
        return Response(
            EngagementTresorerieSerializer(engagement).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"], url_path="echeances")
    def ajouter_echeance(self, request, pk=None):
        engagement = self.get_object()
        serializer = EcheanceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        compte = None
        if data.get("compte_id"):
            compte = get_object_or_404(
                Compte, pk=data["compte_id"], entreprise_id=engagement.entreprise_id
            )
        echeance = EngagementTresorerieService.ajouter_echeance(
            engagement=engagement,
            montant=data["montant"],
            date_echeance=data["date_echeance"],
            compte=compte,
            libelle=data.get("libelle", ""),
        )
        return Response(EcheanceTresorerieSerializer(echeance).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def annuler(self, request, pk=None):
        engagement = EngagementTresorerieService.annuler_engagement(
            engagement=self.get_object(), user=request.user,
            raison=request.data.get("raison", ""),
        )
        return Response(EngagementTresorerieSerializer(engagement).data)


class EcheanceTresorerieViewSet(EntrepriseScopedViewSetMixin, viewsets.ReadOnlyModelViewSet):
    queryset = EcheanceTresorerie.objects.select_related("engagement", "compte")
    serializer_class = EcheanceTresorerieSerializer
    permission_classes = [ComptesPermission]
    entreprise_scope_field = "engagement__entreprise_id"
    filterset_fields = ["statut", "date_echeance", "engagement"]

    def get_queryset(self):
        qs = super().get_queryset()
        if scoping_enabled():
            qs = qs.filter(engagement__entreprise_id=self.get_entreprise_id())
        return qs

    @action(detail=True, methods=["patch"])
    def modifier(self, request, pk=None):
        echeance = self.get_object()
        serializer = EcheanceUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        compte = None
        if "compte_id" in data and data["compte_id"] is not None:
            compte = get_object_or_404(
                Compte, pk=data["compte_id"], entreprise_id=echeance.engagement.entreprise_id
            )
        echeance = EngagementTresorerieService.modifier_echeance(
            echeance=echeance,
            montant=data.get("montant"),
            date_echeance=data.get("date_echeance"),
            compte=compte if "compte_id" in data else None,
            libelle=data.get("libelle"),
        )
        return Response(EcheanceTresorerieSerializer(echeance).data)

    @action(detail=True, methods=["post"])
    def annuler(self, request, pk=None):
        echeance = EngagementTresorerieService.annuler_echeance(
            echeance=self.get_object()
        )
        return Response(EcheanceTresorerieSerializer(echeance).data)

    @action(detail=True, methods=["post"])
    def regler(self, request, pk=None):
        echeance = self.get_object()
        serializer = ReglementCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        compte = get_object_or_404(
            Compte, pk=data["compte_id"], entreprise_id=echeance.engagement.entreprise_id
        )
        mouvement = EngagementTresorerieService.regler_echeance(
            echeance=echeance,
            compte=compte,
            montant=data["montant"],
            user=request.user,
            idempotency_key=data.get("idempotency_key"),
            reference=data.get("reference", ""),
            mode_paiement=data.get("mode_paiement", ""),
            piece_reference=data.get("piece_reference", ""),
            date_valeur=data.get("date_valeur"),
        )
        return Response({
            "mouvement_id": mouvement.pk,
            "montant": str(mouvement.montant),
            "statut": mouvement.statut,
        }, status=status.HTTP_201_CREATED)


class PrevisionnelTresorerieAPIView(APIView):
    permission_classes = [ComptesPermission]

    def get(self, request):
        entreprise_id = (
            resolve_entreprise_id(request) if scoping_enabled()
            else request.query_params.get("entreprise_id", "")
        )
        if not entreprise_id:
            return Response(
                {"detail": "Entreprise active requise."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(PrevisionnelTresorerieSelector(entreprise_id).synthese())
