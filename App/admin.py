from django.contrib import admin
from .models import *

admin.site.register(Commerce)




@admin.register(Produit)
class ProduitAdmin(admin.ModelAdmin):
    list_display = (
        'code',
        'nom',
        'categorie',
        'commerce',
        'quantite',
        'prix_achat',
        'prix_vente',
    )

    search_fields = ('code', 'nom')

    list_filter = ('categorie', 'commerce')

    readonly_fields = ('code', 'date_creation')