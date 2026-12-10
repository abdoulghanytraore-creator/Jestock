"""Ingrédients et recettes, moyens de paiement, clients, reçus et rapports."""
from datetime import date, timedelta
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from . import periodes, stats
from .models import (
    ESPECES, MOBILE_MONEY, VIREMENT, Client, Commande, Commerce, Ingredient, LigneRecette,
    MouvementIngredient, MouvementStock, Produit,
)
from .templatetags.jestock import qte
from .tests import Base, creer_commerce, creer_produit


def creer_ingredient(commerce, nom='Farine', quantite='10', prix='600', **champs):
    return Ingredient.objects.create(
        commerce=commerce, nom=nom, unite=champs.pop('unite', 'kg'),
        quantite=Decimal(quantite), prix_unitaire=Decimal(prix), **champs,
    )


class RecettesTests(Base):
    def setUp(self):
        super().setUp()
        self.gnomi = creer_produit(
            self.commerce, nom='Gnomi', fabrique=True, quantite=0, seuil_alerte=0,
            prix_achat=0, prix_vente=200, rendement_recette=10,
        )
        self.gahou = creer_produit(
            self.commerce, nom='Gahou', fabrique=True, quantite=0, seuil_alerte=0, prix_achat=0, prix_vente=300,
        )
        self.mil = creer_ingredient(self.commerce, 'Mil', '5', '500', produit=self.gnomi)
        self.huile = creer_ingredient(self.commerce, 'Huile', '2', '1000', unite='L')
        # 10 gnomi : 2 kg de mil et 0,5 L d'huile ; 1 gahou : 0,1 L d'huile
        LigneRecette.objects.create(produit=self.gnomi, ingredient=self.mil, quantite=2)
        LigneRecette.objects.create(produit=self.gnomi, ingredient=self.huile, quantite=Decimal('0.5'))
        LigneRecette.objects.create(produit=self.gahou, ingredient=self.huile, quantite=Decimal('0.1'))

    def stocks(self):
        self.mil.refresh_from_db()
        self.huile.refresh_from_db()
        return self.mil.quantite, self.huile.quantite

    def test_la_commande_retire_les_ingredients(self):
        self.commander([(self.gnomi, 15), (self.gahou, 3)])
        self.assertEqual(self.stocks(), (Decimal('2'), Decimal('0.95')))
        commande = Commande.objects.get()
        self.assertEqual(commande.total, 3900)
        # Coût d'un gnomi : (2 × 500 + 0,5 × 1000) / 10 = 150
        self.assertEqual(commande.lignes.get(nom_produit='Gnomi').cout_unitaire, 150)
        self.assertEqual(stats.bilan(self.commerce, periodes.creer('today'))['cout'], 15 * 150 + 3 * 100)

    def test_annulation_rend_les_ingredients_une_seule_fois(self):
        self.commander([(self.gnomi, 15), (self.gahou, 3)])
        url = reverse('commande_annuler', args=[Commande.objects.get().pk])
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(self.stocks(), (Decimal('5'), Decimal('2')))

    def test_ingredient_insuffisant_refuse_toute_la_commande(self):
        # Chaque produit passe seul, mais pas les deux ensemble (1,5 + 0,6 L d'huile)
        reponse = self.commander([(self.gnomi, 25), (self.gahou, 8)])
        erreur = reponse.context['etat_formulaire']['erreurs'][0]
        self.assertIn('Huile', erreur)
        self.assertFalse(Commande.objects.exists())
        self.assertFalse(Client.objects.exists())
        self.assertEqual(self.stocks(), (Decimal('5'), Decimal('2')))

    def test_ajouter_un_produit_fabrique_sans_stock(self):
        reponse = self.client.post(reverse('produit_ajouter'), {
            'nom': 'Beignet', 'categorie': 'Alimentation', 'type_produit': 'fabrique', 'prix_vente': '100',
        })
        beignet = Produit.objects.get(nom='Beignet')
        self.assertRedirects(reponse, reverse('recette', args=[beignet.pk]))
        self.assertTrue(beignet.fabrique)
        self.assertFalse(MouvementStock.objects.exists())

    def test_vente_sans_recette_previent(self):
        vide = creer_produit(self.commerce, nom='Jus', fabrique=True, quantite=0, prix_vente=500)
        reponse = self.commander([(vide, 2)])
        self.assertTrue(any('recette est vide' in m for m in self.messages(reponse)))

    def test_un_produit_fabrique_n_est_pas_en_rupture(self):
        reponse = self.client.get(reverse('page'))
        self.assertEqual(reponse.context['nb_stock_faible'], 0)
        self.client.post(reverse('produit_approvisionner'), {
            'produit': self.gnomi.pk, 'quantite': '5', 'prix_achat': '1', 'fournisseur_nom': 'X',
            'date': self.aujourdhui,
        })
        self.assertFalse(MouvementStock.objects.exists())

    def test_page_recette(self):
        url = reverse('recette', args=[self.gnomi.pk])
        self.assertContains(self.client.get(url), 'Mil')
        sucre = creer_ingredient(self.commerce, 'Sucre', produit=self.gnomi)
        self.client.post(url, {'ingredient': sucre.pk, 'quantite': '1'})
        self.client.post(url, {'ingredient': sucre.pk, 'quantite': '3'})
        self.assertEqual(self.gnomi.recette.get(ingredient=sucre).quantite, 3)
        self.client.post(url, {'rendement_recette': '20'})
        self.gnomi.refresh_from_db()
        self.assertEqual(self.gnomi.rendement_recette, 20)
        ligne = self.gnomi.recette.get(ingredient=sucre)
        self.client.post(reverse('recette_retirer', args=[self.gnomi.pk, ligne.pk]))
        self.assertEqual(self.gnomi.recette.count(), 2)

    def test_un_ingredient_reserve_a_un_autre_produit_est_refuse(self):
        self.client.post(reverse('recette', args=[self.gahou.pk]), {'ingredient': self.mil.pk, 'quantite': '1'})
        self.assertEqual(self.gahou.recette.count(), 1)


class IngredientsTests(Base):
    def setUp(self):
        super().setUp()
        self.gnomi = creer_produit(self.commerce, nom='Gnomi', fabrique=True, quantite=0)
        self.gahou = creer_produit(self.commerce, nom='Gahou', fabrique=True, quantite=0)

    def ajouter(self, **champs):
        donnees = {'nom': 'Farine', 'unite': 'kg', 'quantite': '4', 'seuil_alerte': '1', 'prix_unitaire': '600'}
        donnees.update(champs)
        return self.client.post(reverse('ingredient_ajouter'), donnees)

    def test_inventaires_separes_par_produit(self):
        self.ajouter(produit=self.gnomi.pk)
        self.ajouter(produit=self.gahou.pk, nom='Farine', quantite='9')
        self.ajouter(nom='Sel')
        self.ajouter(produit=self.gnomi.pk)  # doublon dans le même inventaire
        self.assertEqual(Ingredient.objects.count(), 3)
        groupes = self.client.get(reverse('ingredients')).context['groupes']
        self.assertEqual([g['nom'] for g in groupes], ['Gahou', 'Gnomi', 'Communs'])
        seul = self.client.get(reverse('ingredients'), {'inventaire': self.gnomi.pk}).context['groupes']
        self.assertEqual([g['nom'] for g in seul], ['Gnomi'])
        fiche = self.client.get(reverse('ingredient_fiche', args=['csv']), {'inventaire': self.gnomi.pk})
        texte = fiche.content.decode('utf-8-sig')
        self.assertIn('Ingrédients pour Gnomi', texte)
        self.assertNotIn('Ingrédients pour Gahou', texte)

    def test_achat(self):
        farine = creer_ingredient(self.commerce, quantite='1', prix='0')
        self.client.post(reverse('ingredient_acheter'), {
            'ingredient': farine.pk, 'quantite': '2.5', 'montant_total': '2000',
            'mode_paiement': MOBILE_MONEY, 'date': self.aujourdhui,
        })
        farine.refresh_from_db()
        self.assertEqual((farine.quantite, farine.prix_unitaire), (Decimal('3.5'), Decimal('800')))
        soldes = {s['mode']: s['solde'] for s in stats.soldes(self.commerce)}
        self.assertEqual(soldes, {ESPECES: 0, MOBILE_MONEY: -2000, VIREMENT: 0})

    def test_correction_et_suppression(self):
        farine = creer_ingredient(self.commerce, quantite='5')
        url = reverse('ingredient_modifier', args=[farine.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        Ingredient.objects.filter(pk=farine.pk).update(quantite=3)  # consommation entre-temps
        self.client.post(url, {
            'nom': 'Farine', 'unite': 'kg', 'quantite': '6', 'seuil_alerte': '1',
            'prix_unitaire': '600', 'quantite_affichee': '5.000',
        })
        farine.refresh_from_db()
        self.assertEqual(farine.quantite, 4)
        self.assertEqual(MouvementIngredient.objects.get().quantite, 1)
        self.client.post(reverse('ingredient_supprimer', args=[farine.pk]))
        self.assertFalse(Ingredient.objects.exists())

    def test_affichage_des_quantites(self):
        for valeur, attendu in [('2.000', '2'), ('0.250', '0,25'), ('10', '10'), ('0', '0')]:
            self.assertEqual(qte(Decimal(valeur)), attendu)


class PaiementsTests(Base):
    def setUp(self):
        super().setUp()
        self.produit = creer_produit(self.commerce, quantite=100, prix_vente=1000)

    def soldes(self):
        self.commerce.refresh_from_db()
        return [s['solde'] for s in stats.soldes(self.commerce)]

    def test_un_solde_par_moyen_de_paiement(self):
        self.commerce.fond_de_caisse = 500
        self.commerce.solde_initial_virement = 200
        self.commerce.save()
        self.commander([(self.produit, 1)], mode_paiement=ESPECES)
        self.commander([(self.produit, 2)], mode_paiement=MOBILE_MONEY)
        self.commander([(self.produit, 3)], mode_paiement=VIREMENT)
        self.commander([(self.produit, 4)], statut_paiement='avoir', mode_paiement=VIREMENT)
        self.assertEqual(self.soldes(), [1500, 2000, 3200])
        self.assertEqual(Commande.objects.get(statut_paiement='avoir').mode_paiement, '')
        recus = stats.encaissements(self.commerce, periodes.creer('today'))
        self.assertEqual([e['montant'] for e in recus], [1000, 2000, 3000])

    def test_encaisser_un_avoir(self):
        self.commander([(self.produit, 4)], statut_paiement='avoir')
        url = reverse('commande_payer', args=[Commande.objects.get().pk])
        self.client.post(url)
        self.client.post(url, {'mode_paiement': 'Chèque'})
        self.assertEqual(self.soldes(), [0, 0, 0])
        self.client.post(url, {'mode_paiement': MOBILE_MONEY})
        self.assertEqual(self.soldes(), [0, 4000, 0])


class ClientsTests(Base):
    def setUp(self):
        super().setUp()
        self.produit = creer_produit(self.commerce, quantite=100, prix_vente=1000)
        self.ancien = (timezone.localdate() - timedelta(days=45)).isoformat()

    def test_fiche_creee_et_reutilisee(self):
        self.commander([(self.produit, 1)], nom_client='Awa', telephone_client='0701')
        self.commander([(self.produit, 2)], nom_client=' awa ', statut_paiement='avoir')
        client = Client.objects.get()
        self.assertEqual((client.nom, client.telephone, client.commandes.count()), ('Awa', '0701', 2))
        liste = self.client.get(reverse('clients')).context['clients']
        self.assertEqual((liste[0].nb_commandes, liste[0].total, liste[0].reste_du), (2, 3000, 2000))

    def test_bilan_par_periode(self):
        self.commander([(self.produit, 1)], nom_client='Awa')
        self.commander([(self.produit, 5)], nom_client='Awa', date_commande=self.ancien, statut_paiement='avoir')
        self.commander([(self.produit, 9)], nom_client='Awa')
        self.client.post(reverse('commande_annuler', args=[Commande.objects.order_by('pk').last().pk]))
        url = reverse('client_detail', args=[Client.objects.get().pk])
        tout = self.client.get(url).context
        self.assertEqual(tout['totaux'], {'nombre': 2, 'total': 6000, 'paye': 1000, 'du': 5000})
        self.assertEqual(len(tout['groupes']), 2)
        for periode in ['today', 'week', 'month']:
            with self.subTest(periode=periode):
                self.assertEqual(self.client.get(url, {'periode': periode}).context['totaux']['total'], 1000)
        avant = self.client.get(url, {'periode': 'month', 'date': self.ancien}).context
        self.assertEqual(avant['totaux']['total'], 5000)
        semaines = self.client.get(url, {'par': 'week'}).context['groupes']
        self.assertTrue(semaines[0]['periode'].libelle.startswith('Semaine du'))

    def test_renommer(self):
        self.commander([(self.produit, 1)], nom_client='Awa')
        self.commander([(self.produit, 1)], nom_client='Moussa')
        awa = Client.objects.get(nom='Awa')
        url = reverse('client_modifier', args=[awa.pk])
        self.assertContains(self.client.post(url, {'nom': 'moussa'}), 'porte déjà ce nom')
        self.client.post(url, {'nom': 'Awa Koné', 'telephone': '05'})
        self.assertEqual(awa.commandes.get().nom_client, 'Awa Koné')


class DocumentsTests(Base):
    def setUp(self):
        super().setUp()
        # Des caractères qui pourraient casser un PDF ou un tableur
        self.produit = creer_produit(self.commerce, nom='Gnomi <b> & "sucré"', quantite=100)
        self.commander([(self.produit, 3)], nom_client='=SOMME(A1) <i>', mode_paiement=MOBILE_MONEY)
        self.commande = Commande.objects.get()
        self.client.post(reverse('depense_ajouter'), {
            'libelle': 'Transport marché', 'categorie': 'Transport', 'montant': '500',
            'date': self.aujourdhui, 'mode_paiement': ESPECES,
        })
        farine = creer_ingredient(self.commerce)
        self.client.post(reverse('ingredient_acheter'), {
            'ingredient': farine.pk, 'quantite': '2', 'montant_total': '1300', 'date': self.aujourdhui,
        })

    def assertFichier(self, reponse, format_fichier):
        self.assertEqual(reponse.status_code, 200)
        self.assertIn(f'.{format_fichier}"', reponse['Content-Disposition'])
        if format_fichier == 'pdf':
            self.assertTrue(reponse.content.startswith(b'%PDF'))
        return reponse.content

    def test_recu(self):
        self.assertFichier(self.client.get(reverse('commande_recu', args=[self.commande.pk])), 'pdf')
        self.client.post(reverse('commande_annuler', args=[self.commande.pk]))
        self.assertFichier(self.client.get(reverse('commande_recu', args=[self.commande.pk])), 'pdf')

    def test_tous_les_rapports(self):
        for nom in ['ventes', 'depenses', 'bilan', 'chiffre-affaires']:
            for format_fichier in ['pdf', 'csv']:
                for periode in ['today', 'week', 'month', 'year']:
                    with self.subTest(nom=nom, format=format_fichier, periode=periode):
                        url = reverse('rapport', args=[nom, format_fichier])
                        self.assertFichier(self.client.get(url, {'periode': periode}), format_fichier)

    def test_rapport_vide(self):
        url = reverse('rapport', args=['ventes', 'pdf'])
        self.assertFichier(self.client.get(url, {'periode': 'month', 'date': '2020-01-01'}), 'pdf')

    def test_contenu_des_tableaux(self):
        def lire(nom):
            return self.client.get(reverse('rapport', args=[nom, 'csv'])).content.decode('utf-8-sig')

        ventes = lire('ventes')
        self.assertIn("'=SOMME(A1)", ventes)  # neutralisé pour Excel
        self.assertIn('4500', ventes)
        depenses = lire('depenses')
        self.assertIn('Transport marché', depenses)
        self.assertIn('Farine', depenses)
        self.assertIn('Total des sorties;1800', depenses)
        annee = timezone.localdate().year
        self.assertIn(f'Année {annee}', lire('chiffre-affaires'))

    def test_chiffre_affaires_par_mois(self):
        mois = stats.chiffre_affaires_mensuel(self.commerce, timezone.localdate().year)
        courant = mois[timezone.localdate().month - 1]
        self.assertEqual((courant['ventes'], courant['nombre'], courant['depenses']), (4500, 1, 500))
        self.assertEqual(sum(m['ventes'] for m in mois), 4500)

    def test_fiche_client(self):
        for format_fichier in ['pdf', 'csv']:
            url = reverse('client_fiche', args=[self.commande.client_id, format_fichier])
            self.assertFichier(self.client.get(url), format_fichier)

    def test_adresses_fantaisistes(self):
        self.assertEqual(self.client.get(reverse('rapport', args=['secret', 'pdf'])).status_code, 404)
        self.assertEqual(self.client.get(reverse('rapport', args=['ventes', 'exe'])).status_code, 404)
        for parametres in [{'date': 'abc'}, {'date': '9999-12-31', 'periode': 'week'}, {'periode': 'all'}]:
            with self.subTest(parametres=parametres):
                self.assertEqual(self.client.get(reverse('historique'), parametres).status_code, 200)


class PeriodesTests(Base):
    def test_bornes(self):
        jour = date(2026, 2, 18)
        attendus = {
            'week': (date(2026, 2, 16), date(2026, 2, 22)),
            'month': (date(2026, 2, 1), date(2026, 2, 28)),
            'year': (date(2026, 1, 1), date(2026, 12, 31)),
        }
        for type_, bornes in attendus.items():
            periode = periodes.creer(type_, jour)
            self.assertEqual((periode.debut, periode.fin), bornes)
        self.assertEqual(periodes.creer('month', jour).libelle, 'Février 2026')


class CloisonnementNouveautesTests(Base):
    def test_objets_d_un_autre_commerce(self):
        autre = creer_commerce('b@test.ci', 'Boutique B')
        produit = creer_produit(autre, nom='Secret', fabrique=True)
        ingredient = creer_ingredient(autre, 'Ingrédient secret')
        ligne = LigneRecette.objects.create(produit=produit, ingredient=ingredient, quantite=1)
        client = Client.objects.create(commerce=autre, nom='Client secret')
        commande = Commande.objects.create(
            commerce=autre, client=client, reference='CMD-0001', nom_client=client.nom, total=1,
        )
        adresses = [
            reverse('recette', args=[produit.pk]),
            reverse('ingredient_modifier', args=[ingredient.pk]),
            reverse('client_detail', args=[client.pk]),
            reverse('client_modifier', args=[client.pk]),
            reverse('client_fiche', args=[client.pk, 'pdf']),
            reverse('commande_recu', args=[commande.pk]),
        ]
        for adresse in adresses:
            with self.subTest(adresse=adresse):
                self.assertEqual(self.client.get(adresse).status_code, 404)
        for adresse in [
            reverse('ingredient_supprimer', args=[ingredient.pk]),
            reverse('recette_retirer', args=[produit.pk, ligne.pk]),
        ]:
            with self.subTest(adresse=adresse):
                self.assertEqual(self.client.post(adresse).status_code, 404)
        self.client.post(reverse('ingredient_acheter'), {
            'ingredient': ingredient.pk, 'quantite': '5', 'montant_total': '1', 'date': self.aujourdhui,
        })
        ingredient.refresh_from_db()
        self.assertEqual(ingredient.quantite, 10)
        for page in ['ingredients', 'clients']:
            self.assertNotContains(self.client.get(reverse(page)), 'ecret')
        rapport = self.client.get(reverse('rapport', args=['ventes', 'csv'])).content.decode('utf-8-sig')
        self.assertNotIn('ecret', rapport)


class RepriseClientsEtPaiementsTests(TransactionTestCase):
    """Les commandes déjà enregistrées reçoivent une fiche client et un moyen de paiement."""

    def migrer(self, cible):
        executeur = MigrationExecutor(connection)
        executeur.migrate([('App', cible)])
        executeur.loader.build_graph()
        return executeur.loader.project_state([('App', cible)]).apps

    def tearDown(self):
        executeur = MigrationExecutor(connection)
        executeur.migrate(executeur.loader.graph.leaf_nodes())

    def test_migration(self):
        apps = self.migrer('0007_fournisseur_relation')
        user = apps.get_model('auth', 'User').objects.create(username='ancien')
        commerce = apps.get_model('App', 'Commerce').objects.create(proprietaire_id=user.pk, nom='A', contact='x')
        AncienneCommande = apps.get_model('App', 'Commande')
        for numero, (nom, statut) in enumerate([('Awa', 'payee'), ('awa', 'avoir'), ('Moussa', 'payee')]):
            AncienneCommande.objects.create(
                commerce=commerce, reference=f'CMD-{numero}', nom_client=nom, statut_paiement=statut, total=100,
            )
        AncienMouvement = apps.get_model('App', 'MouvementStock')
        for paye in [True, False]:
            AncienMouvement.objects.create(
                commerce=commerce, nom_produit='Riz', type='appro', quantite=1, prix_unitaire=40, paye_en_caisse=paye,
            )

        self.migrer('0010_retrait_paye_en_caisse')

        self.assertEqual(Client.objects.count(), 2)
        self.assertEqual(Client.objects.get(nom='Awa').commandes.count(), 2)
        self.assertEqual(Commande.objects.filter(mode_paiement=ESPECES).count(), 2)
        self.assertEqual(Commande.objects.get(statut_paiement='avoir').mode_paiement, '')
        # 200 encaissés − 40 d'achat réglé en caisse
        self.assertEqual(stats.solde_caisse(Commerce.objects.get()), 160)
