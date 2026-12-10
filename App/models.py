from decimal import Decimal

from django.contrib.auth.models import User
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import F
from django.db.models.functions import Lower
from django.utils import timezone

CATEGORIES_PRODUIT = [
    ('Alimentation', 'Alimentation'),
    ('Boissons', 'Boissons'),
    ('Hygiène & Entretien', 'Hygiène & Entretien'),
    ('Vêtements', 'Vêtements'),
    ('Chaussures', 'Chaussures'),
    ('Autres', 'Autres'),
]

# Moyens de paiement, communs aux ventes, aux dépenses et aux achats
ESPECES = 'Caisse espèces'
MOBILE_MONEY = 'Mobile Money'
VIREMENT = 'Virement'
MODES_PAIEMENT = [
    (ESPECES, 'Espèces'),
    (MOBILE_MONEY, 'Mobile Money'),
    (VIREMENT, 'Virement'),
]


class Commerce(models.Model):
    TYPES_COMMERCE = [
        ('superette', 'Supérette / Alimentation'),
        ('vetements', 'Boutique de vêtements'),
        ('chaussures', 'Magasin de chaussures'),
        ('alimentaire', 'Commerce de produits alimentaires'),
        ('autre', 'Autre commerce'),
    ]
    DEVISES = [('FCFA', 'FCFA'), ('EUR', 'EUR')]

    proprietaire = models.OneToOneField(User, on_delete=models.CASCADE, related_name='commerce')
    nom = models.CharField('nom de la boutique', max_length=150)
    type_commerce = models.CharField(max_length=50, choices=TYPES_COMMERCE, default='autre')
    contact = models.CharField(max_length=150)  # E-mail ou téléphone utilisé à l'inscription
    date_creation = models.DateTimeField(auto_now_add=True)

    # Paramètres de la boutique
    telephone = models.CharField('téléphone', max_length=40, blank=True)
    adresse = models.CharField(max_length=200, blank=True)
    seuil_alerte_defaut = models.PositiveIntegerField("seuil d'alerte par défaut", default=5)
    devise = models.CharField('devise affichée', max_length=10, choices=DEVISES, default='FCFA')
    alertes_stock = models.BooleanField('alertes de stock faible', default=True)
    fond_de_caisse = models.DecimalField(
        'solde initial en espèces', max_digits=12, decimal_places=2, default=0,
        validators=[MinValueValidator(0)],
    )
    solde_initial_mobile = models.DecimalField(
        'solde initial Mobile Money', max_digits=12, decimal_places=2, default=0,
        validators=[MinValueValidator(0)],
    )
    solde_initial_virement = models.DecimalField(
        'solde initial en banque', max_digits=12, decimal_places=2, default=0,
        validators=[MinValueValidator(0)],
    )

    def __str__(self):
        return f"{self.nom} ({self.proprietaire.first_name})"


class Compteur(models.Model):
    """Numérotation propre à chaque commerce (produits, commandes, dépenses)."""

    commerce = models.ForeignKey(Commerce, on_delete=models.CASCADE, related_name='compteurs')
    nom = models.CharField(max_length=20)
    valeur = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['commerce', 'nom'], name='compteur_unique_par_commerce'),
        ]

    @classmethod
    def suivant(cls, commerce_id, nom):
        with transaction.atomic():
            compteur, _ = cls.objects.get_or_create(commerce_id=commerce_id, nom=nom)
            cls.objects.filter(pk=compteur.pk).update(valeur=F('valeur') + 1)
            return cls.objects.values_list('valeur', flat=True).get(pk=compteur.pk)


class Fournisseur(models.Model):
    commerce = models.ForeignKey(Commerce, on_delete=models.CASCADE, related_name='fournisseurs')
    nom = models.CharField(max_length=150)
    telephone = models.CharField('téléphone', max_length=40, blank=True)
    ville = models.CharField(max_length=100, blank=True)
    date_creation = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = [Lower('nom')]
        constraints = [
            models.UniqueConstraint(Lower('nom'), 'commerce', name='fournisseur_unique_par_commerce'),
        ]

    def __str__(self):
        return self.nom


class Client(models.Model):
    commerce = models.ForeignKey(Commerce, on_delete=models.CASCADE, related_name='clients')
    nom = models.CharField(max_length=150)
    telephone = models.CharField('téléphone', max_length=40, blank=True)
    date_creation = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = [Lower('nom')]

    def __str__(self):
        return self.nom


class Produit(models.Model):
    """Ce que le commerce vend : soit revendu tel quel, soit fabriqué avec des ingrédients."""

    commerce = models.ForeignKey(Commerce, on_delete=models.CASCADE, related_name='produits')

    # Code généré automatiquement, numéroté par commerce
    code = models.CharField(max_length=20, null=True, blank=True, editable=False)

    nom = models.CharField(max_length=150)
    categorie = models.CharField('catégorie', max_length=100, choices=CATEGORIES_PRODUIT)
    prix_achat = models.DecimalField("prix d'achat", max_digits=12, decimal_places=2, default=0)
    prix_vente = models.DecimalField('prix de vente', max_digits=12, decimal_places=2, default=0)
    quantite = models.PositiveIntegerField('quantité', default=0)
    seuil_alerte = models.PositiveIntegerField("seuil d'alerte", default=5)
    unite = models.CharField('unité', max_length=30, default='unité')
    fournisseur = models.ForeignKey(
        Fournisseur, on_delete=models.SET_NULL, null=True, blank=True, related_name='produits',
    )
    # Produit fabriqué : pas de stock propre, ce sont les ingrédients qui diminuent
    fabrique = models.BooleanField('fabriqué avec des ingrédients', default=False)
    rendement_recette = models.PositiveIntegerField(
        'unités obtenues avec la recette', default=1, validators=[MinValueValidator(1)],
    )
    date_creation = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date_creation']
        verbose_name = 'Produit'
        verbose_name_plural = 'Produits'
        constraints = [
            models.UniqueConstraint(fields=['commerce', 'code'], name='produit_code_unique_par_commerce'),
        ]

    def save(self, *args, **kwargs):
        with transaction.atomic():
            if not self.code:
                numero = Compteur.suivant(self.commerce_id, 'produit')
                self.code = f"PRD-{numero:05d}"
            super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.code} - {self.nom}"

    @property
    def statut(self):
        if self.fabrique:
            return 'Fabriqué'
        if self.quantite == 0 or self.quantite * 2 <= self.seuil_alerte:
            return 'Critique'
        if self.quantite <= self.seuil_alerte:
            return 'Stock faible'
        return 'En stock'

    def cout_de_revient(self):
        """Coût d'une unité : prix d'achat, ou somme des ingrédients de la recette."""
        if not self.fabrique:
            return self.prix_achat
        total = sum(
            (l.quantite * l.ingredient.prix_unitaire for l in self.recette.all()), Decimal('0'),
        )
        return (total / self.rendement_recette).quantize(Decimal('0.01'))


class Ingredient(models.Model):
    """Ce que le commerce achète pour fabriquer ses produits."""

    commerce = models.ForeignKey(Commerce, on_delete=models.CASCADE, related_name='ingredients')
    # Inventaire auquel il appartient ; vide = commun à plusieurs produits
    produit = models.ForeignKey(
        Produit, on_delete=models.SET_NULL, null=True, blank=True, related_name='ingredients',
        verbose_name='réservé au produit',
    )
    nom = models.CharField(max_length=150)
    unite = models.CharField('unité', max_length=30, default='kg')
    quantite = models.DecimalField('quantité', max_digits=12, decimal_places=3, default=0)
    seuil_alerte = models.DecimalField("seuil d'alerte", max_digits=12, decimal_places=3, default=0)
    prix_unitaire = models.DecimalField("prix d'une unité", max_digits=14, decimal_places=4, default=0)
    date_creation = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = [Lower('nom')]
        verbose_name = 'Ingrédient'

    def __str__(self):
        return self.nom

    @property
    def statut(self):
        if self.quantite <= 0:
            return 'Critique'
        if self.quantite <= self.seuil_alerte:
            return 'Stock faible'
        return 'En stock'

    @property
    def valeur(self):
        return (self.quantite * self.prix_unitaire).quantize(Decimal('0.01'))


class LigneRecette(models.Model):
    produit = models.ForeignKey(Produit, on_delete=models.CASCADE, related_name='recette')
    ingredient = models.ForeignKey(Ingredient, on_delete=models.CASCADE, related_name='recettes')
    quantite = models.DecimalField('quantité', max_digits=12, decimal_places=3)

    class Meta:
        verbose_name = 'Ligne de recette'
        constraints = [
            models.UniqueConstraint(fields=['produit', 'ingredient'], name='ingredient_unique_par_recette'),
        ]

    def __str__(self):
        return f"{self.quantite} {self.ingredient.unite} de {self.ingredient.nom}"


class MouvementIngredient(models.Model):
    INITIAL = 'initial'
    ACHAT = 'achat'
    AJUSTEMENT = 'ajustement'
    TYPES = [
        (INITIAL, 'Stock initial'),
        (ACHAT, "Achat d'ingrédient"),
        (AJUSTEMENT, "Correction d'inventaire"),
    ]

    commerce = models.ForeignKey(Commerce, on_delete=models.CASCADE, related_name='mouvements_ingredients')
    ingredient = models.ForeignKey(
        Ingredient, on_delete=models.SET_NULL, null=True, blank=True, related_name='mouvements',
    )
    nom_ingredient = models.CharField(max_length=150)
    unite = models.CharField(max_length=30)
    type = models.CharField(max_length=20, choices=TYPES)
    quantite = models.DecimalField(max_digits=12, decimal_places=3)
    montant = models.DecimalField(max_digits=14, decimal_places=2, default=0)  # prix total payé
    mode_paiement = models.CharField(max_length=30, choices=MODES_PAIEMENT, blank=True)
    date = models.DateField(default=timezone.localdate)
    observation = models.TextField(blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-cree_le']
        verbose_name = "Mouvement d'ingrédient"
        verbose_name_plural = "Mouvements d'ingrédients"

    def __str__(self):
        return f"{self.get_type_display()} · {self.nom_ingredient}"


class MouvementStock(models.Model):
    INITIAL = 'initial'
    APPROVISIONNEMENT = 'appro'
    AJUSTEMENT = 'ajustement'
    TYPES = [
        (INITIAL, 'Stock initial'),
        (APPROVISIONNEMENT, 'Approvisionnement'),
        (AJUSTEMENT, "Correction d'inventaire"),
    ]

    commerce = models.ForeignKey(Commerce, on_delete=models.CASCADE, related_name='mouvements')
    produit = models.ForeignKey(Produit, on_delete=models.SET_NULL, null=True, blank=True, related_name='mouvements')
    # Copies conservées pour que l'historique survive à la suppression du produit
    nom_produit = models.CharField(max_length=150)
    unite = models.CharField(max_length=30, default='unité')
    type = models.CharField(max_length=20, choices=TYPES)
    quantite = models.IntegerField()  # négative pour une correction à la baisse
    prix_unitaire = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    fournisseur = models.ForeignKey(
        Fournisseur, on_delete=models.SET_NULL, null=True, blank=True, related_name='mouvements',
    )
    date = models.DateField(default=timezone.localdate)
    observation = models.TextField(blank=True)
    # Vide = pas encore payé
    mode_paiement = models.CharField(max_length=30, choices=MODES_PAIEMENT, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-cree_le']
        verbose_name = 'Mouvement de stock'
        verbose_name_plural = 'Mouvements de stock'

    def __str__(self):
        return f"{self.get_type_display()} · {self.nom_produit} ({self.quantite:+d})"

    @property
    def montant(self):
        return self.quantite * self.prix_unitaire


class Commande(models.Model):
    PAYEE = 'payee'
    AVOIR = 'avoir'
    STATUTS_PAIEMENT = [(PAYEE, 'Payée'), (AVOIR, 'En avoir')]

    commerce = models.ForeignKey(Commerce, on_delete=models.CASCADE, related_name='commandes')
    reference = models.CharField(max_length=20, editable=False)
    client = models.ForeignKey(Client, on_delete=models.SET_NULL, null=True, blank=True, related_name='commandes')
    nom_client = models.CharField('nom du client', max_length=150)
    date_commande = models.DateField('date de la commande', default=timezone.localdate)
    statut_paiement = models.CharField(max_length=10, choices=STATUTS_PAIEMENT, default=PAYEE)
    # Renseigné quand la commande est payée
    mode_paiement = models.CharField('moyen de paiement', max_length=30, choices=MODES_PAIEMENT, blank=True)
    date_paiement = models.DateField(null=True, blank=True)
    livree = models.BooleanField('livrée', default=False)
    date_livraison = models.DateField(null=True, blank=True)
    annulee = models.BooleanField('annulée', default=False)
    total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date_commande', '-cree_le']
        constraints = [
            models.UniqueConstraint(fields=['commerce', 'reference'], name='commande_reference_unique'),
        ]

    def __str__(self):
        return f"{self.reference} - {self.nom_client}"


class LigneCommande(models.Model):
    commande = models.ForeignKey(Commande, on_delete=models.CASCADE, related_name='lignes')
    produit = models.ForeignKey(Produit, on_delete=models.SET_NULL, null=True, blank=True, related_name='lignes')
    # Copies figées au moment de la vente
    nom_produit = models.CharField(max_length=150)
    categorie = models.CharField(max_length=100)
    unite = models.CharField(max_length=30, default='unité')
    quantite = models.PositiveIntegerField()
    prix_unitaire = models.DecimalField(max_digits=12, decimal_places=2)
    cout_unitaire = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    fabrique = models.BooleanField(default=False)

    class Meta:
        verbose_name = 'Ligne de commande'
        verbose_name_plural = 'Lignes de commande'

    def __str__(self):
        return f"{self.quantite} × {self.nom_produit}"

    @property
    def montant(self):
        return self.quantite * self.prix_unitaire


class Consommation(models.Model):
    """Ingrédients retirés du stock par une ligne de commande (rendus en cas d'annulation)."""

    ligne = models.ForeignKey(LigneCommande, on_delete=models.CASCADE, related_name='consommations')
    ingredient = models.ForeignKey(
        Ingredient, on_delete=models.SET_NULL, null=True, blank=True, related_name='consommations',
    )
    nom_ingredient = models.CharField(max_length=150)
    unite = models.CharField(max_length=30)
    quantite = models.DecimalField(max_digits=12, decimal_places=3)

    class Meta:
        verbose_name = 'Ingrédient consommé'
        verbose_name_plural = 'Ingrédients consommés'

    def __str__(self):
        return f"{self.quantite} {self.unite} de {self.nom_ingredient}"


class Depense(models.Model):
    CATEGORIES = [
        ('Transport', 'Transport'),
        ('Achat de matières premières', 'Achat de matières premières'),
        ('Électricité', 'Électricité'),
        ('Eau', 'Eau'),
        ('Loyer', 'Loyer'),
        ('Autres', 'Autres'),
    ]

    commerce = models.ForeignKey(Commerce, on_delete=models.CASCADE, related_name='depenses')
    reference = models.CharField(max_length=20, editable=False)
    libelle = models.CharField('libellé', max_length=200)
    categorie = models.CharField('catégorie', max_length=60, choices=CATEGORIES)
    montant = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(1)])
    date = models.DateField(default=timezone.localdate)
    mode_paiement = models.CharField('mode de paiement', max_length=30, choices=MODES_PAIEMENT, default=ESPECES)
    observation = models.TextField(blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-cree_le']
        verbose_name = 'Dépense'
        constraints = [
            models.UniqueConstraint(fields=['commerce', 'reference'], name='depense_reference_unique'),
        ]

    def save(self, *args, **kwargs):
        with transaction.atomic():
            if not self.reference:
                self.reference = f"DEP-{Compteur.suivant(self.commerce_id, 'depense'):04d}"
            super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference} - {self.libelle}"
