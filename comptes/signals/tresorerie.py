import django.dispatch

# Événements de domaine publics. Les récepteurs doivent être idempotents.
engagement_cree = django.dispatch.Signal()
engagement_annule = django.dispatch.Signal()
transaction_realisee = django.dispatch.Signal()
