import django.dispatch

# Événements de domaine publics. Les récepteurs doivent être idempotents.
engagement_cree = django.dispatch.Signal()
engagement_annule = django.dispatch.Signal()
transaction_realisee = django.dispatch.Signal()

# Handler synchrone : une erreur comptable peut annuler le règlement financier.
transaction_realisee_en_cours = django.dispatch.Signal()
