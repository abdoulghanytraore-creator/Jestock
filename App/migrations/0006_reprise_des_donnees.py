import re

from django.db import migrations


def reprendre_donnees(apps, schema_editor):
    Commerce = apps.get_model('App', 'Commerce')
    Produit = apps.get_model('App', 'Produit')
    Fournisseur = apps.get_model('App', 'Fournisseur')
    Compteur = apps.get_model('App', 'Compteur')

    for commerce in Commerce.objects.all():
        # Le contact d'inscription sert de téléphone par défaut si ce n'est pas un e-mail
        if commerce.contact and '@' not in commerce.contact:
            commerce.telephone = commerce.contact[:40]
            commerce.save(update_fields=['telephone'])

        fournisseurs = {}
        dernier_numero = 0
        for produit in Produit.objects.filter(commerce=commerce).order_by('pk'):
            numero = re.search(r'(\d+)$', produit.code or '')
            if numero:
                dernier_numero = max(dernier_numero, int(numero.group(1)))

            nom = (produit.fournisseur or '').strip()
            if nom:
                cle = nom.lower()
                if cle not in fournisseurs:
                    fournisseurs[cle] = Fournisseur.objects.create(commerce=commerce, nom=nom)
                produit.fournisseur_lien = fournisseurs[cle]
                produit.save(update_fields=['fournisseur_lien'])

        # La numérotation reprend après le dernier code existant
        if dernier_numero:
            Compteur.objects.update_or_create(
                commerce=commerce, nom='produit', defaults={'valeur': dernier_numero},
            )


def restaurer_texte(apps, schema_editor):
    Produit = apps.get_model('App', 'Produit')
    for produit in Produit.objects.exclude(fournisseur_lien=None):
        produit.fournisseur = produit.fournisseur_lien.nom
        produit.save(update_fields=['fournisseur'])


class Migration(migrations.Migration):

    dependencies = [
        ('App', '0005_gestion_complete'),
    ]

    operations = [
        migrations.RunPython(reprendre_donnees, restaurer_texte),
    ]
