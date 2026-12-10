from django.db import migrations

ESPECES = 'Caisse espèces'


def reprendre_donnees(apps, schema_editor):
    Commande = apps.get_model('App', 'Commande')
    Client = apps.get_model('App', 'Client')
    MouvementStock = apps.get_model('App', 'MouvementStock')

    # Jusqu'ici, tout encaissement et tout achat réglé passaient par la caisse en espèces
    Commande.objects.filter(statut_paiement='payee').update(mode_paiement=ESPECES)
    MouvementStock.objects.filter(paye_en_caisse=True).update(mode_paiement=ESPECES)

    # Une fiche client par nom déjà saisi sur les commandes
    clients = {}
    for commande in Commande.objects.order_by('pk'):
        nom = commande.nom_client.strip()
        if not nom:
            continue
        cle = (commande.commerce_id, nom.casefold())
        if cle not in clients:
            clients[cle] = Client.objects.create(commerce_id=commande.commerce_id, nom=nom)
        commande.client = clients[cle]
        commande.save(update_fields=['client'])


def restaurer(apps, schema_editor):
    MouvementStock = apps.get_model('App', 'MouvementStock')
    MouvementStock.objects.filter(mode_paiement=ESPECES).update(paye_en_caisse=True)


class Migration(migrations.Migration):

    dependencies = [
        ('App', '0008_clients_ingredients_paiements'),
    ]

    operations = [
        migrations.RunPython(reprendre_donnees, restaurer),
    ]
