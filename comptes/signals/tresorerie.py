import django.dispatch

# Événements de domaine publics. Les récepteurs doivent être idempotents.
engagement_cree = django.dispatch.Signal()
engagement_annule = django.dispatch.Signal()
transaction_realisee = django.dispatch.Signal()

# Handler synchrone : une erreur comptable peut annuler le règlement financier.
transaction_realisee_en_cours = django.dispatch.Signal()

# Facture client émise : l'intégration comptable peut constater créance et produit.
facture_client_emise = django.dispatch.Signal()

# Facture fournisseur reçue : constate la dette et ses ventilations comptables.
facture_fournisseur_recue = django.dispatch.Signal()

# Annulation d'une facture fournisseur : contrepassation de la dette source.
facture_fournisseur_annulee = django.dispatch.Signal()

# Avoir fournisseur : réduction de la dette et du prévisionnel, sans effacer les paiements.
facture_fournisseur_avoir_recu = django.dispatch.Signal()
