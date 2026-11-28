from django.db import models
from django.contrib.auth.models import User

class Commerce(models.Model):
    TYPES_COMMERCE = [
        ('superette', 'Supérette / Alimentation'),
        ('vetements', 'Boutique de vêtements'),
        ('chaussures', 'Magasin de chaussures'),
        ('alimentaire', 'Commerce de produits alimentaires'),
        ('autre', 'Autre commerce'),
    ]

    proprietaire = models.OneToOneField(User, on_delete=models.CASCADE, related_name='commerce')
    nom = models.CharField(max_length=150)
    type_commerce = models.CharField(max_length=50, choices=TYPES_COMMERCE, default='autre')
    contact = models.CharField(max_length=150) # E-mail ou téléphone utilisé à l'inscription
    date_creation = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.nom} ({self.proprietaire.first_name})"



from django.db import models


class Produit(models.Model):

    commerce = models.ForeignKey(
        'Commerce',
        on_delete=models.CASCADE,
        related_name='produits'
    )

    # Code généré automatiquement par Django
    code = models.CharField(
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        editable=False
    )

    nom = models.CharField(max_length=150)

    categorie = models.CharField(max_length=100)

    prix_achat = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0
    )

    prix_vente = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0
    )

    quantite = models.PositiveIntegerField(default=0)

    seuil_alerte = models.PositiveIntegerField(default=5)

    unite = models.CharField(max_length=30, default='unité')

    fournisseur = models.CharField(
        max_length=150,
        blank=True,
        null=True
    )

    date_creation = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        # Première sauvegarde pour obtenir l'identifiant
        if not self.pk:
            super().save(*args, **kwargs)

        # Génération du code à partir de l'identifiant
        if not self.code:
            self.code = f"PRD-{self.pk:05d}"
            super().save(update_fields=['code'])
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.code} - {self.nom}"

    class Meta:
        ordering = ['-date_creation']
        verbose_name = 'Produit'
        verbose_name_plural = 'Produits'

