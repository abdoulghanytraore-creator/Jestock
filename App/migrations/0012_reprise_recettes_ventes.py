"""Reprend les données existantes : codes des matières, recettes à l'unité, ventes dans l'historique."""
from django.db import migrations


def reprendre(apps, schema_editor):
    Ingredient = apps.get_model('App', 'Ingredient')
    Compteur = apps.get_model('App', 'Compteur')
    LigneRecette = apps.get_model('App', 'LigneRecette')
    LigneCommande = apps.get_model('App', 'LigneCommande')
    MouvementStock = apps.get_model('App', 'MouvementStock')

    for ingredient in Ingredient.objects.filter(code='').order_by('pk'):
        compteur, _ = Compteur.objects.get_or_create(commerce_id=ingredient.commerce_id, nom='matiere')
        compteur.valeur += 1
        compteur.save(update_fields=['valeur'])
        ingredient.code = f'MP-{compteur.valeur:05d}'
        ingredient.save(update_fields=['code'])

    # La recette indiquait la quantité pour `rendement` unités : elle est désormais pour une seule
    for ligne in LigneRecette.objects.select_related('produit', 'ingredient'):
        ligne.quantite = ligne.quantite / max(ligne.produit.rendement_recette, 1)
        ligne.unite = ligne.ingredient.unite
        ligne.save(update_fields=['quantite', 'unite'])

    lignes = LigneCommande.objects.filter(commande__annulee=False).select_related('commande')
    for ligne in lignes:
        MouvementStock.objects.create(
            commerce_id=ligne.commande.commerce_id, produit_id=ligne.produit_id,
            nom_produit=ligne.nom_produit, unite=ligne.unite, type='vente', quantite=-ligne.quantite,
            prix_unitaire=ligne.prix_unitaire, date=ligne.commande.date_commande,
            observation=f'Commande {ligne.commande.reference}',
        )


def annuler(apps, schema_editor):
    apps.get_model('App', 'MouvementStock').objects.filter(type='vente').delete()


class Migration(migrations.Migration):

    dependencies = [('App', '0011_maquettes_ajouts')]

    operations = [migrations.RunPython(reprendre, annuler)]
