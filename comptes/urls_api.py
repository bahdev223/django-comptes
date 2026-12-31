from django.urls import include, path\nfrom .api.facturation_webhook import FacturationTreasuryWebhook
from rest_framework.routers import DefaultRouter

from .api.views import (
    ClotureCompteViewSet,
    CompteViewSet,
    DeviseViewSet,
    FinancialProviderViewSet,
    JournalCompteViewSet,
    ModePaiementViewSet,
    MouvementCompteViewSet,
    RapprochementBancaireViewSet,
    TransfertCompteViewSet,
)
from .api.treasury import (
    CategorieTresorerieViewSet,
    EcheanceTresorerieViewSet,
    EngagementTresorerieViewSet,
    PrevisionnelTresorerieAPIView,
)

router = DefaultRouter()
router.register(r"providers", FinancialProviderViewSet)
router.register(r"comptes", CompteViewSet)
router.register(r"devises", DeviseViewSet)
router.register(r"modes-paiement", ModePaiementViewSet)
router.register(r"mouvements", MouvementCompteViewSet)
router.register(r"transferts", TransfertCompteViewSet)
router.register(r"journaux", JournalCompteViewSet)
router.register(r"rapprochements", RapprochementBancaireViewSet)
router.register(r"clotures", ClotureCompteViewSet)
router.register(r"categories-tresorerie", CategorieTresorerieViewSet)
router.register(r"engagements", EngagementTresorerieViewSet)
router.register(r"echeances", EcheanceTresorerieViewSet)

urlpatterns = [\n    path("integrations/facturation/events/", FacturationTreasuryWebhook.as_view(), name="facturation-treasury-events"),
    path("previsionnel/", PrevisionnelTresorerieAPIView.as_view(), name="previsionnel-tresorerie"),
    path("", include(router.urls)),
]
