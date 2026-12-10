from django.contrib import admin

from .models import (
    Client, Commande, Commerce, Depense, Fournisseur, Ingredient, LigneCommande, LigneRecette,
    MouvementIngredient, MouvementStock, Produit,
)


@admin.register(Commerce)
class CommerceAdmin(admin.ModelAdmin):
    list_display = ('nom', 'proprietaire', 'type_commerce', 'telephone', 'date_creation')
    search_fields = ('nom', 'contact')


class LigneRecetteInline(admin.TabularInline):
    model = LigneRecette
    extra = 0


@admin.register(Produit)
class ProduitAdmin(admin.ModelAdmin):
    list_display = ('code', 'nom', 'categorie', 'commerce', 'fabrique', 'quantite', 'prix_achat', 'prix_vente')
    search_fields = ('code', 'nom')
    list_filter = ('fabrique', 'categorie', 'commerce')
    readonly_fields = ('code', 'date_creation')
    inlines = [LigneRecetteInline]


@admin.register(Ingredient)
class IngredientAdmin(admin.ModelAdmin):
    list_display = ('nom', 'produit', 'quantite', 'unite', 'commerce')
    search_fields = ('nom',)
    list_filter = ('commerce',)


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ('nom', 'telephone', 'commerce')
    search_fields = ('nom', 'telephone')
    list_filter = ('commerce',)


@admin.register(MouvementIngredient)
class MouvementIngredientAdmin(admin.ModelAdmin):
    """Consultation seulement, comme les mouvements de stock."""

    list_display = ('date', 'type', 'nom_ingredient', 'quantite', 'montant', 'commerce')
    list_filter = ('type', 'commerce')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Fournisseur)
class FournisseurAdmin(admin.ModelAdmin):
    list_display = ('nom', 'commerce', 'telephone', 'ville')
    search_fields = ('nom', 'ville')
    list_filter = ('commerce',)


@admin.register(MouvementStock)
class MouvementStockAdmin(admin.ModelAdmin):
    """Consultation seulement : créer un mouvement ici ne changerait pas la quantité en stock."""

    list_display = ('date', 'type', 'nom_produit', 'quantite', 'commerce')
    list_filter = ('type', 'commerce')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class LigneCommandeInline(admin.TabularInline):
    model = LigneCommande
    extra = 0
    can_delete = False
    readonly_fields = ('produit', 'nom_produit', 'categorie', 'unite', 'quantite', 'prix_unitaire', 'cout_unitaire')

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Commande)
class CommandeAdmin(admin.ModelAdmin):
    """Consultation seulement : modifier ici ne mettrait pas le stock à jour."""

    list_display = (
        'reference', 'nom_client', 'date_commande', 'total', 'statut_paiement', 'mode_paiement',
        'livree', 'annulee', 'commerce',
    )
    list_filter = ('statut_paiement', 'mode_paiement', 'livree', 'annulee', 'commerce')
    search_fields = ('reference', 'nom_client')
    inlines = [LigneCommandeInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Depense)
class DepenseAdmin(admin.ModelAdmin):
    list_display = ('reference', 'date', 'libelle', 'categorie', 'montant', 'mode_paiement', 'commerce')
    list_filter = ('categorie', 'mode_paiement', 'commerce')
    search_fields = ('reference', 'libelle')
