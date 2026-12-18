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

CATEGORIES_MATIERE = [
    ('Ingrédients', 'Ingrédients'),
    ('Emballages', 'Emballages'),
    ('Alimentation', 'Alimentation'),
    ('Autres', 'Autres'),
]

UNITES = ['unité', 'kg', 'g', 'L', 'ml', 'paquet']
_FACTEURS = {
    ('g', 'kg'): Decimal('0.001'), ('kg', 'g'): Decimal('1000'),
    ('ml', 'L'): Decimal('0.001'), ('L', 'ml'): Decimal('1000'),
}


def convertir(quantite, de, vers, matiere=None):
    """Convertit une quantité d'une unité à l'autre ; None si les unités sont incompatibles."""
    if not de or de == vers:
        return quantite
    if (de, vers) in _FACTEURS:
        return quantite * _FACTEURS[de, vers]
    # Matière vendue par paquet dont le contenu est connu (ex. 1 paquet = 1 kg)
    if matiere and vers == 'paquet' and matiere.contenu_paquet:
        dans_le_contenu = convertir(quantite, de, matiere.unite_contenu or 'unité')
        if dans_le_contenu is not None:
            return dans_le_contenu / matiere.contenu_paquet
    return None


def statut_stock(quantite, seuil):
    if quantite <= 0:
        return 'Rupture de stock'
    if quantite <= max(Decimal('0.5'), Decimal(seuil) / 2):
        return 'Critique'
    if quantite <= seuil:
        return 'Stock faible'
    return 'En stock'


# Moyens de paiement, communs aux ventes, aux dépenses et aux achats
ESPECES = 'Caisse espèces'
MOBILE_MONEY = 'Mobile Money'
VIREMENT = 'Virement'
MODES_PAIEMENT = [
    (ESPECES, 'Espèces'),
    (MOBILE_MONEY, 'Mobile Money'),
    (VIREMENT, 'Virement bancaire'),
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
    """Ce que le commerce vend. S'il a une recette, il est fabriqué avec des matières premières."""

    commerce = models.ForeignKey(Commerce, on_delete=models.CASCADE, related_name='produits')

    # Généré automatiquement s'il n'est pas saisi
    code = models.CharField(max_length=20, null=True, blank=True)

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
            while not self.code:
                code = f"PRD-{Compteur.suivant(self.commerce_id, 'produit'):05d}"
                if not Produit.objects.filter(commerce_id=self.commerce_id, code=code).exists():
                    self.code = code
            super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.code} - {self.nom}"

    @property
    def statut(self):
        return statut_stock(self.quantite, self.seuil_alerte)

    def cout_de_revient(self):
        """Coût d'une unité : les matières de la recette, sinon le prix d'achat."""
        total = Decimal('0')
        for ligne in self.recette.all():
            total += (ligne.besoin(1) or 0) * ligne.ingredient.prix_unitaire
        return total.quantize(Decimal('0.01')) if total else self.prix_achat


class Ingredient(models.Model):
    """Matière première : ce que le commerce achète pour fabriquer ses produits."""

    commerce = models.ForeignKey(Commerce, on_delete=models.CASCADE, related_name='ingredients')
    code = models.CharField(max_length=20, blank=True)
    nom = models.CharField(max_length=150)
    categorie = models.CharField(
        'catégorie', max_length=100, choices=CATEGORIES_MATIERE, default='Ingrédients',
    )
    unite = models.CharField('unité', max_length=30, default='kg')
    contenu_paquet = models.DecimalField(
        "contenu d'un paquet", max_digits=12, decimal_places=3, null=True, blank=True,
    )
    unite_contenu = models.CharField('unité du contenu', max_length=30, blank=True)
    quantite = models.DecimalField('quantité', max_digits=12, decimal_places=3, default=0)
    seuil_alerte = models.DecimalField("seuil d'alerte", max_digits=12, decimal_places=3, default=0)
    prix_unitaire = models.DecimalField("prix d'une unité", max_digits=14, decimal_places=4, default=0)
    fournisseur = models.ForeignKey(
        Fournisseur, on_delete=models.SET_NULL, null=True, blank=True, related_name='matieres',
    )
    date_creation = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = [Lower('nom')]
        verbose_name = 'Matière première'
        verbose_name_plural = 'Matières premières'

    def save(self, *args, **kwargs):
        with transaction.atomic():
            while not self.code:
                code = f"MP-{Compteur.suivant(self.commerce_id, 'matiere'):05d}"
                if not Ingredient.objects.filter(commerce_id=self.commerce_id, code=code).exists():
                    self.code = code
            super().save(*args, **kwargs)

    def __str__(self):
        return self.nom

    @property
    def statut(self):
        return statut_stock(self.quantite, self.seuil_alerte)

    @property
    def valeur(self):
        return (self.quantite * self.prix_unitaire).quantize(Decimal('0.01'))

    @property
    def unites_compatibles(self):
        """Unités utilisables dans une recette pour cette matière."""
        for famille in (['kg', 'g'], ['L', 'ml']):
            if self.unite in famille:
                return famille
        if self.unite == 'paquet' and self.contenu_paquet:
            contenu = self.unite_contenu or 'unité'
            famille = next((f for f in (['kg', 'g'], ['L', 'ml']) if contenu in f), [contenu])
            return ['paquet'] + famille
        return [self.unite]


class LigneRecette(models.Model):
    """Quantité d'une matière première nécessaire pour UNE unité de produit."""

    produit = models.ForeignKey(Produit, on_delete=models.CASCADE, related_name='recette')
    ingredient = models.ForeignKey(Ingredient, on_delete=models.CASCADE, related_name='recettes')
    quantite = models.DecimalField('quantité', max_digits=14, decimal_places=4)
    unite = models.CharField('unité', max_length=30, blank=True)

    class Meta:
        verbose_name = 'Ligne de recette'
        constraints = [
            models.UniqueConstraint(fields=['produit', 'ingredient'], name='ingredient_unique_par_recette'),
        ]

    def __str__(self):
        return f"{self.quantite} {self.unite} de {self.ingredient.nom}"

    def besoin(self, nombre):
        """Quantité de matière (dans son unité de stock) pour fabriquer `nombre` unités."""
        converti = convertir(self.quantite * nombre, self.unite, self.ingredient.unite, self.ingredient)
        return None if converti is None else converti.quantize(Decimal('0.001'))


class MouvementIngredient(models.Model):
    INITIAL = 'initial'
    ACHAT = 'achat'
    FABRICATION = 'fabrication'
    AJUSTEMENT = 'ajustement'
    TYPES = [
        (INITIAL, 'Stock initial'),
        (ACHAT, 'Approvisionnement matière première'),
        (FABRICATION, 'Fabrication / entrée produit fini'),
        (AJUSTEMENT, "Ajustement d'inventaire"),
    ]

    commerce = models.ForeignKey(Commerce, on_delete=models.CASCADE, related_name='mouvements_ingredients')
    ingredient = models.ForeignKey(
        Ingredient, on_delete=models.SET_NULL, null=True, blank=True, related_name='mouvements',
    )
    nom_ingredient = models.CharField(max_length=150)
    unite = models.CharField(max_length=30)
    type = models.CharField(max_length=20, choices=TYPES)
    quantite = models.DecimalField(max_digits=12, decimal_places=3)  # négative pour une sortie
    stock_apres = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    montant = models.DecimalField(max_digits=14, decimal_places=2, default=0)  # prix total payé
    mode_paiement = models.CharField(max_length=30, choices=MODES_PAIEMENT, blank=True)
    fournisseur = models.ForeignKey(
        Fournisseur, on_delete=models.SET_NULL, null=True, blank=True, related_name='achats_matieres',
    )
    date = models.DateField(default=timezone.localdate)
    observation = models.TextField(blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-cree_le']
        verbose_name = 'Mouvement de matière première'
        verbose_name_plural = 'Mouvements de matières premières'

    def __str__(self):
        return f"{self.get_type_display()} · {self.nom_ingredient}"


class MouvementStock(models.Model):
    INITIAL = 'initial'
    APPROVISIONNEMENT = 'appro'
    FABRICATION = 'fabrication'
    VENTE = 'vente'
    RETOUR = 'retour'
    AJUSTEMENT = 'ajustement'
    TYPES = [
        (INITIAL, 'Stock initial'),
        (APPROVISIONNEMENT, 'Approvisionnement produit'),
        (FABRICATION, 'Fabrication / entrée produit fini'),
        (VENTE, 'Vente produit fini'),
        (RETOUR, 'Retour en stock'),
        (AJUSTEMENT, "Ajustement d'inventaire"),
    ]

    commerce = models.ForeignKey(Commerce, on_delete=models.CASCADE, related_name='mouvements')
    produit = models.ForeignKey(Produit, on_delete=models.SET_NULL, null=True, blank=True, related_name='mouvements')
    # Copies conservées pour que l'historique survive à la suppression du produit
    nom_produit = models.CharField(max_length=150)
    unite = models.CharField(max_length=30, default='unité')
    type = models.CharField(max_length=20, choices=TYPES)
    quantite = models.IntegerField()  # négative pour une sortie
    stock_apres = models.IntegerField(null=True, blank=True)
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
    # Pour un avoir : le moyen prévu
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

    class Meta:
        verbose_name = 'Ligne de commande'
        verbose_name_plural = 'Lignes de commande'

    def __str__(self):
        return f"{self.quantite} × {self.nom_produit}"

    @property
    def montant(self):
        return self.quantite * self.prix_unitaire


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
