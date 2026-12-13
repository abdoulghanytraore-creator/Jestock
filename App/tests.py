from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from . import periodes, stats
from .models import (
    ESPECES, MOBILE_MONEY, Client, Commande, Commerce, Depense, Fournisseur, Ingredient, MouvementStock,
    Produit,
)
from .templatetags.jestock import montant

MOT_DE_PASSE = 'Cheval-Pile-Agrafe-42'
PAGES = [
    'page', 'produit', 'commande', 'caisse', 'fournisseur', 'historique', 'parametre', 'mot_de_passe',
]


def creer_commerce(identifiant='a@test.ci', nom='Boutique A'):
    user = User.objects.create_user(identifiant, password=MOT_DE_PASSE, first_name='Awa Koné')
    return Commerce.objects.create(proprietaire=user, nom=nom, contact=identifiant)


def creer_produit(commerce, **champs):
    valeurs = dict(nom='Riz', categorie='Alimentation', prix_achat=1000, prix_vente=1500, quantite=10, seuil_alerte=3)
    valeurs.update(champs)
    return Produit.objects.create(commerce=commerce, **valeurs)


class Base(TestCase):
    def setUp(self):
        self.commerce = creer_commerce()
        self.client.force_login(self.commerce.proprietaire)
        self.aujourdhui = timezone.localdate().isoformat()

    def produit_valide(self, **champs):
        donnees = {
            'type_stock': 'produit', 'nom': 'Huile', 'categorie': 'Alimentation', 'unite': 'bouteille', 'prix_achat': '900',
            'prix_vente': '1200', 'quantite': '8', 'seuil_alerte': '2', 'fournisseur_nom': 'Grossiste Élan',
        }
        donnees.update(champs)
        return donnees

    def commander(self, lignes, **champs):
        donnees = {
            'nom_client': 'Client', 'date_commande': self.aujourdhui, 'statut_paiement': 'payee',
            'mode_paiement': ESPECES, 'produit_id': [str(p.pk) for p, _ in lignes],
            'quantite': [str(q) for _, q in lignes], 'prix': ['' for _ in lignes],
        }
        donnees.update(champs)
        return self.client.post(reverse('commande_enregistrer'), donnees, follow=True)

    def messages(self, reponse):
        return [str(m) for m in reponse.context['messages']]


class ComptesTests(TestCase):
    def inscrire(self, **champs):
        donnees = {
            'nom_complet': 'Awa Koné', 'nom_commerce': 'Chez Awa', 'type_commerce': 'superette',
            'identifiant': '0700000000', 'password': MOT_DE_PASSE,
        }
        donnees.update(champs)
        return self.client.post(reverse('Ins'), donnees)

    def test_inscription_reussie(self):
        reponse = self.inscrire()
        self.assertRedirects(reponse, reverse('page'))
        commerce = Commerce.objects.get()
        self.assertEqual(commerce.telephone, '0700000000')
        self.assertContains(self.client.get(reverse('page')), 'Chez Awa')

    def test_mots_de_passe_faibles_refuses(self):
        for faible in ['12345678', 'password', 'court', '0700000000']:
            with self.subTest(faible=faible):
                self.assertEqual(self.inscrire(password=faible).status_code, 200)
        self.assertFalse(User.objects.exists())

    def test_type_de_commerce_invente_refuse(self):
        self.inscrire(type_commerce='nimporte')
        self.assertFalse(Commerce.objects.exists())

    def test_identifiant_deja_utilise(self):
        self.inscrire(identifiant='awa@test.ci')
        self.client.post(reverse('Deconn'))
        reponse = self.inscrire(identifiant='AWA@test.ci')
        self.assertContains(reponse, 'Un compte existe déjà')
        self.assertEqual(User.objects.count(), 1)

    def test_deconnexion_uniquement_en_post(self):
        self.client.force_login(creer_commerce().proprietaire)
        self.assertEqual(self.client.get(reverse('Deconn')).status_code, 405)
        self.assertRedirects(self.client.post(reverse('Deconn')), reverse('Conn'))

    def test_se_souvenir_de_moi(self):
        creer_commerce()
        identifiants = {'identifiant': 'a@test.ci', 'password': MOT_DE_PASSE}
        self.assertContains(self.client.get(reverse('Conn')), 'name="remember_me"')
        self.client.post(reverse('Conn'), identifiants)
        self.assertTrue(self.client.session.get_expire_at_browser_close())
        self.client.post(reverse('Deconn'))
        self.client.post(reverse('Conn'), {**identifiants, 'remember_me': 'on'})
        self.assertFalse(self.client.session.get_expire_at_browser_close())
        self.assertEqual(self.client.session.get_expiry_age(), 1209600)

    def test_pages_protegees(self):
        for page in PAGES:
            with self.subTest(page=page):
                reponse = self.client.get(reverse(page))
                self.assertEqual(reponse.status_code, 302)
                self.assertTrue(reponse.url.startswith(reverse('Conn')))

    def test_compte_sans_commerce(self):
        self.client.force_login(User.objects.create_superuser('root', 'r@test.ci', MOT_DE_PASSE))
        for page in PAGES:
            with self.subTest(page=page):
                self.assertRedirects(self.client.get(reverse(page)), reverse('commerce_creer'))
        reponse = self.client.post(reverse('commerce_creer'), {'nom': 'Nouveau', 'type_commerce': 'autre'})
        self.assertRedirects(reponse, reverse('page'))


class PagesTests(Base):
    def test_pages_vides(self):
        for page in PAGES:
            with self.subTest(page=page):
                self.assertEqual(self.client.get(reverse(page)).status_code, 200)

    def test_pages_avec_donnees(self):
        produit = creer_produit(self.commerce, quantite=5, seuil_alerte=5)
        self.client.post(reverse('article_enregistrer'), self.produit_valide())
        self.commander([(produit, 2)], statut_paiement='avoir', nom_client='Moussa')
        self.client.post(reverse('depense_ajouter'), {
            'libelle': 'Taxi', 'categorie': 'Transport', 'montant': '500',
            'date': self.aujourdhui, 'mode_paiement': ESPECES,
        })
        attendus = {
            'page': ['Riz', 'Moussa', 'Taxi'], 'produit': ['PRD-00001', 'Huile', 'Grossiste Élan'],
            'commande': ['CMD-0001', 'Moussa'], 'caisse': ['DEP-0001', 'Taxi'],
            'fournisseur': ['Grossiste Élan', 'Huile'], 'historique': ['CMD-0001', 'Taxi', 'Huile'],
        }
        for page, textes in attendus.items():
            reponse = self.client.get(reverse(page))
            for texte in textes:
                with self.subTest(page=page, texte=texte):
                    self.assertContains(reponse, texte)

    def test_donnees_transmises_au_javascript(self):
        creer_produit(self.commerce, prix_vente=Decimal('1500.50'), quantite=1500)
        for page in ['page', 'produit', 'commande']:
            with self.subTest(page=page):
                reponse = self.client.get(reverse(page))
                produit = reponse.context['donnees_produits'][0]
                self.assertEqual((produit['prix_vente'], produit['quantite']), (1500.5, 1500))
                self.assertContains(reponse, 'id="donnees-produits"')


class StockTests(Base):
    def test_ajout_produit(self):
        reponse = self.client.post(reverse('article_enregistrer'), self.produit_valide(), follow=True)
        produit = Produit.objects.get()
        self.assertEqual(produit.code, 'PRD-00001')
        self.assertEqual(produit.fournisseur.nom, 'Grossiste Élan')
        self.assertEqual(MouvementStock.objects.get().type, MouvementStock.INITIAL)
        self.assertContains(reponse, 'Huile')

    def test_numerotation_propre_a_chaque_commerce(self):
        autre = creer_commerce('b@test.ci', 'Boutique B')
        self.assertEqual(creer_produit(self.commerce).code, 'PRD-00001')
        self.assertEqual(creer_produit(autre).code, 'PRD-00001')
        self.assertEqual(creer_produit(self.commerce).code, 'PRD-00002')

    def test_saisie_refusee_reaffichee_une_seule_fois(self):
        reponse = self.client.post(
            reverse('article_enregistrer'),
            {**self.produit_valide(prix_vente='-4'), 'next': reverse('page')}, follow=True,
        )
        self.assertEqual(reponse.redirect_chain[-1][0], reverse('page'))
        etat = reponse.context['etat_formulaire']
        self.assertEqual(etat['modale'], 'modal-article')
        self.assertEqual(etat['donnees']['nom'], ['Huile'])
        self.assertTrue(etat['erreurs'])
        self.assertFalse(Produit.objects.exists())
        self.assertIsNone(self.client.get(reverse('page')).context['etat_formulaire'])

    def test_redirection_externe_ignoree(self):
        reponse = self.client.post(
            reverse('article_enregistrer'), {**self.produit_valide(), 'next': 'https://exemple.com/piege'},
        )
        self.assertEqual(reponse.url, reverse('produit'))

    def test_modification_applique_un_ecart_de_stock(self):
        produit = creer_produit(self.commerce, quantite=10)
        # Une vente de 4 arrive pendant que le formulaire est ouvert
        Produit.objects.filter(pk=produit.pk).update(quantite=6)
        reponse = self.client.post(reverse('article_enregistrer'), self.produit_valide(
            id=produit.pk, nom='Riz parfumé', quantite='12', quantite_affichee='10',
        ))
        self.assertRedirects(reponse, reverse('produit'))
        produit.refresh_from_db()
        self.assertEqual((produit.nom, produit.quantite, produit.code), ('Riz parfumé', 8, 'PRD-00001'))
        self.assertEqual(MouvementStock.objects.get().quantite, 2)

    def test_suppression_conserve_les_ventes(self):
        produit = creer_produit(self.commerce)
        self.commander([(produit, 1)])
        self.client.post(reverse('produit_supprimer', args=[produit.pk]))
        self.assertFalse(Produit.objects.exists())
        commandes = self.client.get(reverse('commande')).context['donnees_commandes']
        self.assertEqual((commandes[0]['lignes'][0]['nom'], commandes[0]['lignes'][0]['quantite']), ('Riz', 1))

    def test_entree_d_un_produit_sans_recette(self):
        produit = creer_produit(self.commerce, quantite=2)
        self.commerce.fond_de_caisse = 10000
        self.commerce.save()
        donnees = {
            'type_stock': 'produit', 'produit': produit.pk, 'quantite': '5', 'prix_achat': '1100',
            'fournisseur_nom': 'Sodim', 'date': self.aujourdhui, 'observation': '', 'mode_paiement': ESPECES,
        }
        self.client.post(reverse('produit_approvisionner'), donnees)
        produit.refresh_from_db()
        self.assertEqual((produit.quantite, produit.prix_achat, produit.fournisseur.nom), (7, 1100, 'Sodim'))
        self.assertEqual(stats.solde_caisse(self.commerce), Decimal('4500'))
        # Pas encore payé : le stock augmente mais la caisse ne bouge pas
        donnees['mode_paiement'] = ''
        self.client.post(reverse('produit_approvisionner'), donnees)
        self.assertEqual(stats.solde_caisse(self.commerce), Decimal('4500'))
        self.assertEqual(Fournisseur.objects.count(), 1)


class CloisonnementTests(Base):
    """Un commerçant ne doit jamais voir ni modifier les données d'un autre."""

    def setUp(self):
        super().setUp()
        self.autre = creer_commerce('b@test.ci', 'Boutique B')
        self.produit = creer_produit(self.autre, nom='Secret')
        self.fournisseur = Fournisseur.objects.create(commerce=self.autre, nom='Fournisseur secret')
        self.commande_autre = Commande.objects.create(
            commerce=self.autre, reference='CMD-0001', nom_client='Client secret', total=100,
        )
        self.depense = Depense.objects.create(commerce=self.autre, libelle='Secret', categorie='Eau', montant=100)

    def test_listes(self):
        for page in ['page', 'produit', 'commande', 'caisse', 'fournisseur', 'historique']:
            with self.subTest(page=page):
                self.assertNotContains(self.client.get(reverse(page)), 'ecret')

    def test_actions_sur_les_objets_d_un_autre(self):
        matiere = Ingredient.objects.create(commerce=self.autre, nom='Matière secrète')
        for nom, objet in [
            ('produit_supprimer', self.produit), ('matiere_supprimer', matiere),
            ('fournisseur_modifier', self.fournisseur), ('fournisseur_supprimer', self.fournisseur),
            ('commande_livraison', self.commande_autre), ('commande_annuler', self.commande_autre),
            ('depense_supprimer', self.depense),
        ]:
            with self.subTest(action=nom):
                self.assertEqual(self.client.post(reverse(nom, args=[objet.pk])).status_code, 404)
        for type_, objet in [('produit', self.produit), ('matiere', matiere)]:
            with self.subTest(modification=type_):
                reponse = self.client.post(reverse('article_enregistrer'), {'type_stock': type_, 'id': objet.pk})
                self.assertEqual(reponse.status_code, 404)
        reponse = self.client.post(reverse('commande_enregistrer'), {'id': self.commande_autre.pk})
        self.assertEqual(reponse.status_code, 404)

    def test_documents_d_un_autre(self):
        client = Client.objects.create(commerce=self.autre, nom='Client secret')
        for nom, parametres in [('facture', {'commande': self.commande_autre.pk}), ('releve', {'client': client.pk})]:
            for format_ in ['html', 'pdf', 'csv']:
                with self.subTest(nom=nom, format=format_):
                    reponse = self.client.get(reverse('rapport', args=[nom, format_]), parametres)
                    self.assertEqual(reponse.status_code, 404)
        for nom in ['stocks', 'commandes', 'depenses', 'caisse', 'general', 'approvisionnements']:
            with self.subTest(nom=nom):
                self.assertNotContains(self.client.get(reverse('rapport', args=[nom, 'html'])), 'ecret')

    def test_commande_et_approvisionnement_avec_un_produit_d_un_autre(self):
        self.commander([(self.produit, 1)])
        self.client.post(reverse('produit_approvisionner'), {
            'type_stock': 'produit', 'produit': self.produit.pk, 'quantite': '5', 'date': self.aujourdhui,
        })
        self.produit.refresh_from_db()
        self.assertEqual(self.produit.quantite, 10)
        self.assertFalse(self.commerce.commandes.exists())


class CommandeTests(Base):
    def setUp(self):
        super().setUp()
        self.riz = creer_produit(self.commerce, nom='Riz', quantite=10)
        self.sucre = creer_produit(self.commerce, nom='Sucre', quantite=2, prix_achat=400, prix_vente=600)

    def stocks(self):
        self.riz.refresh_from_db()
        self.sucre.refresh_from_db()
        return self.riz.quantite, self.sucre.quantite

    def test_creation(self):
        self.commander([(self.riz, 2), (self.sucre, 1), (self.riz, 1)])
        commande = Commande.objects.get()
        self.assertEqual(commande.reference, 'CMD-0001')
        self.assertEqual(commande.total, Decimal('5100'))
        self.assertEqual(commande.lignes.count(), 2)
        self.assertEqual(commande.date_paiement, timezone.localdate())
        self.assertEqual(self.stocks(), (7, 1))

    def test_stock_insuffisant_annule_tout(self):
        reponse = self.commander([(self.riz, 2), (self.sucre, 3)])
        self.assertIn('Stock insuffisant pour Sucre', reponse.context['etat_formulaire']['erreurs'][0])
        self.assertFalse(Commande.objects.exists())
        self.assertEqual(self.stocks(), (10, 2))
        self.commander([(self.riz, 1)])
        self.assertEqual(Commande.objects.get().reference, 'CMD-0001')

    def test_lignes_invalides(self):
        riz = str(self.riz.pk)
        for ids, quantites, prix in [
            ([], [], []), (['abc'], ['1'], ['']), ([riz], ['0'], ['']), (['999999'], ['1'], ['']),
            ([riz], ['1'], ['-5']), ([riz], ['1'], ['NaN']), ([riz], ['1'], []),
        ]:
            with self.subTest(ids=ids, quantites=quantites, prix=prix):
                self.commander([], produit_id=ids, quantite=quantites, prix=prix)
        self.assertFalse(Commande.objects.exists())

    def test_prix_unitaire_modifiable(self):
        self.commander([(self.riz, 2)], prix=['1400'])
        self.assertEqual(Commande.objects.get().total, 2800)

    def test_le_mode_de_paiement_est_obligatoire(self):
        self.commander([(self.riz, 1)], mode_paiement='')
        self.assertFalse(Commande.objects.exists())

    def test_modification_ajuste_stock_et_paiement(self):
        self.commander([(self.riz, 4)], statut_paiement='avoir', mode_paiement=MOBILE_MONEY)
        commande = Commande.objects.get()
        self.assertEqual((commande.mode_paiement, commande.date_paiement), (MOBILE_MONEY, None))
        self.assertEqual(stats.solde_caisse(self.commerce), 0)
        self.commander([(self.riz, 1), (self.sucre, 2)], id=commande.pk, mode_paiement=MOBILE_MONEY)
        commande.refresh_from_db()
        self.assertEqual(self.stocks(), (9, 0))
        self.assertEqual((commande.total, commande.date_paiement), (2700, timezone.localdate()))
        self.assertEqual(Commande.objects.count(), 1)
        self.assertEqual(stats.solde_caisse(self.commerce), Decimal('2700'))

    def test_modification_refusee_si_stock_insuffisant(self):
        self.commander([(self.sucre, 1)])
        commande = Commande.objects.get()
        self.commander([(self.sucre, 5)], id=commande.pk)
        commande.refresh_from_db()
        self.assertEqual((commande.total, commande.lignes.get().quantite), (600, 1))
        self.assertEqual(self.stocks(), (10, 1))

    def test_modification_garde_les_articles_d_un_produit_supprime(self):
        self.commander([(self.riz, 1), (self.sucre, 1)])
        commande = Commande.objects.get()
        self.client.post(reverse('produit_supprimer', args=[self.sucre.pk]))
        self.commander([(self.riz, 2)], id=commande.pk)
        commande.refresh_from_db()
        self.assertEqual((commande.lignes.count(), commande.total), (2, 3600))

    def test_livraison_et_suppression(self):
        self.commander([(self.riz, 4)])
        commande = Commande.objects.get()
        url = reverse('commande_livraison', args=[commande.pk])
        demain = (timezone.localdate() + timedelta(days=1)).isoformat()
        self.client.post(url, {'statut': 'livree', 'date_livraison': demain})
        commande.refresh_from_db()
        self.assertFalse(commande.livree)
        self.client.post(url, {'statut': 'livree', 'date_livraison': self.aujourdhui})
        commande.refresh_from_db()
        self.assertEqual((commande.livree, commande.date_livraison), (True, timezone.localdate()))
        self.client.post(url, {'statut': 'non-livree'})
        commande.refresh_from_db()
        self.assertEqual((commande.livree, commande.date_livraison), (False, None))
        for _ in range(2):  # la seconde suppression ne doit pas remettre le stock deux fois
            self.client.post(reverse('commande_annuler', args=[commande.pk]))
        self.assertEqual(self.stocks(), (10, 2))
        self.assertEqual(stats.solde_caisse(self.commerce), 0)
        self.assertEqual(stats.bilan(self.commerce, periodes.creer('today'))['ventes'], 0)
        self.assertNotContains(self.client.get(reverse('commande')), 'CMD-0001 ?')

    def test_actions_en_post_seulement(self):
        self.commander([(self.riz, 1)])
        url = reverse('commande_annuler', args=[Commande.objects.get().pk])
        self.assertEqual(self.client.get(url).status_code, 405)


class CaisseEtRapportsTests(Base):
    def depenser(self, montant_, mode=ESPECES, date=None, **champs):
        donnees = {
            'libelle': 'Dépense', 'categorie': 'Transport', 'montant': montant_,
            'date': date or self.aujourdhui, 'mode_paiement': mode,
        }
        donnees.update(champs)
        return self.client.post(reverse('depense_ajouter'), donnees)

    def test_solde_et_benefice(self):
        produit = creer_produit(self.commerce)
        self.commander([(produit, 4)])                     # +6000, coût 4000
        self.commander([(produit, 2)], statut_paiement='avoir')  # 3000 non encaissés
        self.depenser('500')
        self.depenser('700', mode='Mobile Money')
        self.assertEqual(stats.solde_caisse(self.commerce), Decimal('4800'))
        jour = stats.bilan(self.commerce, periodes.creer('today'))
        self.assertEqual((jour['ventes'], jour['cout'], jour['depenses']), (9000, 6000, 1200))
        self.assertEqual(jour['benefice'], 1800)
        reponse = self.client.get(reverse('page'))
        self.assertContains(reponse, montant(4800))
        meilleurs = self.client.get(reverse('historique')).context['meilleurs_produits']
        self.assertEqual(meilleurs[0]['vendus'], 6)

    def test_depenses_invalides(self):
        demain = (timezone.localdate() + timedelta(days=1)).isoformat()
        self.depenser('0')
        self.depenser('-5')
        self.depenser('100', date=demain)
        self.depenser('100', categorie='Inventée')
        self.assertFalse(Depense.objects.exists())

    def test_suppression_depense(self):
        self.depenser('500')
        self.client.post(reverse('depense_supprimer', args=[Depense.objects.get().pk]))
        self.assertFalse(Depense.objects.exists())

    def test_periodes(self):
        ancien = (timezone.localdate() - timedelta(days=40)).isoformat()
        self.depenser('100')
        self.depenser('900', date=ancien)
        for periode in ['today', 'week', 'month', 'inconnue']:
            with self.subTest(periode=periode):
                reponse = self.client.get(reverse('historique'), {'periode': periode})
                self.assertEqual(reponse.context['bilan']['depenses'], 100)

    def test_format_des_montants(self):
        self.assertEqual(montant(Decimal('12500.00')), '12 500 FCFA')
        self.assertEqual(montant(Decimal('-3.5'), 'EUR'), '-3,50 EUR')
        self.assertEqual(montant(None), '0 FCFA')


class FournisseursEtParametresTests(Base):
    def test_fournisseurs(self):
        url = reverse('fournisseur_ajouter')
        self.client.post(url, {'nom': 'Électro', 'ville': 'Bouaké'})
        self.client.post(url, {'nom': 'électro'})
        fournisseur = Fournisseur.objects.get()
        self.client.post(reverse('fournisseur_modifier', args=[fournisseur.pk]), {'nom': 'Électro Plus'})
        fournisseur.refresh_from_db()
        self.assertEqual(fournisseur.nom, 'Électro Plus')
        produit = creer_produit(self.commerce, fournisseur=fournisseur)
        self.client.post(reverse('fournisseur_supprimer', args=[fournisseur.pk]))
        produit.refresh_from_db()
        self.assertIsNone(produit.fournisseur)

    def parametres(self, **champs):
        donnees = {
            'nom': 'Nouveau nom', 'telephone': '0102', 'adresse': 'Abidjan', 'seuil_alerte_defaut': '7',
            'devise': 'EUR', 'fond_de_caisse': '2500', 'solde_initial_mobile': '0', 'solde_initial_virement': '0',
        }
        donnees.update(champs)
        return self.client.post(reverse('parametre'), donnees)

    def test_parametres_enregistres_en_base(self):
        creer_produit(self.commerce)
        self.assertRedirects(self.parametres(), reverse('parametre'))
        self.commerce.refresh_from_db()
        self.assertEqual((self.commerce.nom, self.commerce.devise, self.commerce.alertes_stock), ('Nouveau nom', 'EUR', False))
        self.assertContains(self.client.get(reverse('produit')), 'EUR')
        self.assertContains(self.client.get(reverse('produit')), 'data-seuil="7"')
        self.assertNotContains(self.client.get(reverse('page')), 'Produits et matières premières sous le seuil')
        self.assertEqual(creer_produit(self.commerce).code, 'PRD-00002')

    def test_parametres_invalides(self):
        self.parametres(seuil_alerte_defaut='0')
        self.parametres(devise='XXX')
        self.parametres(fond_de_caisse='-1')
        self.commerce.refresh_from_db()
        self.assertEqual(self.commerce.nom, 'Boutique A')

    def test_changement_de_mot_de_passe(self):
        nouveau = 'Girafe-Violette-Matin-7'
        reponse = self.client.post(reverse('mot_de_passe'), {
            'old_password': MOT_DE_PASSE, 'new_password1': nouveau, 'new_password2': nouveau,
        })
        self.assertRedirects(reponse, reverse('parametre'))
        self.assertTrue(User.objects.get(pk=self.commerce.proprietaire.pk).check_password(nouveau))


class RepriseDesDonneesTests(TransactionTestCase):
    """Les produits créés avant cette version gardent leur fournisseur et leur numérotation."""

    def migrer(self, cible):
        executeur = MigrationExecutor(connection)
        executeur.migrate([('App', cible)])
        executeur.loader.build_graph()
        return executeur.loader.project_state([('App', cible)]).apps

    def tearDown(self):
        executeur = MigrationExecutor(connection)
        executeur.migrate(executeur.loader.graph.leaf_nodes())

    def test_migration_des_fournisseurs(self):
        apps = self.migrer('0004_produit')
        user = apps.get_model('auth', 'User').objects.create(username='ancien')
        commerce = apps.get_model('App', 'Commerce').objects.create(proprietaire_id=user.pk, nom='A', contact='0700')
        AncienProduit = apps.get_model('App', 'Produit')
        for code, fournisseur in [('PRD-00003', 'Sodim'), ('PRD-00009', ' sodim '), ('PRD-00010', '')]:
            AncienProduit.objects.create(
                commerce=commerce, code=code, nom=code, categorie='Alimentation', fournisseur=fournisseur,
            )

        self.migrer('0014_libelles')

        self.assertEqual(Fournisseur.objects.get().nom, 'Sodim')
        self.assertEqual(Produit.objects.filter(fournisseur__nom='Sodim').count(), 2)
        self.assertEqual(Commerce.objects.get().telephone, '0700')
        nouveau = creer_produit(Commerce.objects.get())
        self.assertEqual(nouveau.code, 'PRD-00011')
