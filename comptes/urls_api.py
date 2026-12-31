from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .api.views import (
    CompteViewSet, DeviseViewSet, FinancialProviderViewSet, ModePaiementViewSet, MouvementCompteViewSet, TransfertCompteViewSet,
    JournalCompteViewSet, RapprochementBancaireViewSet, ClotureCompteViewSet,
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
router.register(r"clotures", ClotureCompteViewSet)\nrouter.register(r"categories-tresorerie", CategorieTresorerieViewSet)\nrouter.register(r"engagements", EngagementTresorerieViewSet)\nrouter.register(r"echeances", EcheanceTresorerieViewSet)

urlpatterns = [
    path("", include(router.urls)),
]
