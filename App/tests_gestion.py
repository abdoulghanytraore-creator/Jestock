"""Matières premières, fabrication, inventaire, caisse, rapports et reprise des données."""
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from . import periodes, rapports, stats
from .models import (
    ESPECES, MOBILE_MONEY, VIREMENT, Client, Commande, Commerce, Ingredient, LigneRecette,
    MouvementIngredient, MouvementStock, Produit, convertir,
)
from .templatetags.jestock import montant, qte
from .tests import Base, creer_produit


def creer_matiere(commerce, nom='Riz', quantite='20', prix='600', **champs):
    return Ingredient.objects.create(
        commerce=commerce, nom=nom, unite=champs.pop('unite', 'kg'),
        quantite=Decimal(quantite), prix_unitaire=Decimal(prix), **champs,
    )


class Atelier(Base):
    """Un produit fabriqué (gnomi) avec sa recette, comme dans la maquette."""

    def setUp(self):
        super().setUp()
        self.gnomi = creer_produit(self.commerce, nom='Gnomi', quantite=0, prix_achat=0, prix_vente=1000)
        self.riz = creer_matiere(self.commerce, 'Riz', '20', '600')
        self.huile = creer_matiere(self.commerce, 'Huile', '4', '1200', unite='L')
        LigneRecette.objects.create(produit=self.gnomi, ingredient=self.riz, quantite=500, unite='g')
        LigneRecette.objects.create(produit=self.gnomi, ingredient=self.huile, quantite=50, unite='ml')

    def fabriquer(self, quantite, **champs):
        donnees = {'type_stock': 'produit', 'produit': self.gnomi.pk, 'quantite': quantite, 'date': self.aujourdhui}
        donnees.update(champs)
        return self.client.post(reverse('produit_approvisionner'), donnees, follow=True)

    def stocks(self):
        for article in (self.gnomi, self.riz, self.huile):
            article.refresh_from_db()
        return self.gnomi.quantite, self.riz.quantite, self.huile.quantite


class FabricationTests(Atelier):
    def test_fabriquer_retire_les_matieres_premieres(self):
        self.fabriquer(10)
        self.assertEqual(self.stocks(), (10, Decimal('15'), Decimal('3.5')))
        sorties = MouvementIngredient.objects.filter(type=MouvementIngredient.FABRICATION)
        self.assertEqual({m.quantite for m in sorties}, {Decimal('-5'), Decimal('-0.5')})
        self.assertEqual(MouvementStock.objects.get().stock_apres, 10)
        # 0,5 kg × 600 + 0,05 L × 1200
        self.assertEqual(self.gnomi.cout_de_revient(), Decimal('360'))

    def test_matiere_insuffisante_annule_tout(self):
        reponse = self.fabriquer(41)
        erreur = reponse.context['etat_formulaire']['erreurs'][0]
        self.assertIn('Riz (manque 0,5 kg)', erreur)
        self.assertEqual(self.stocks(), (0, Decimal('20'), Decimal('4')))
        self.assertFalse(MouvementIngredient.objects.exists())

    def test_vendre_ne_retire_que_le_produit_fini(self):
        self.fabriquer(10)
        self.commander([(self.gnomi, 3)])
        self.assertEqual(self.stocks(), (7, Decimal('15'), Decimal('3.5')))
        self.assertEqual(Commande.objects.get().lignes.get().cout_unitaire, Decimal('360'))

    def test_matieres_les_plus_utilisees(self):
        self.fabriquer(2)
        self.fabriquer(4)
        utilisees = stats.matieres_utilisees(self.commerce, periodes.creer('month'))
        self.assertEqual([(u['nom'], u['fois'], u['pourcentage']) for u in utilisees][0], ('Riz', 2, 50))
        self.assertContains(self.client.get(reverse('historique')), '2 utilisations (50 %)')

    def test_conversions(self):
        self.assertEqual(convertir(Decimal('250'), 'g', 'kg'), Decimal('0.25'))
        self.assertIsNone(convertir(Decimal('1'), 'kg', 'L'))
        paquet = Ingredient(unite='paquet', contenu_paquet=Decimal('2'), unite_contenu='kg')
        self.assertEqual(convertir(Decimal('500'), 'g', 'paquet', paquet), Decimal('0.25'))
        self.assertEqual(paquet.unites_compatibles, ['paquet', 'kg', 'g'])
        self.assertEqual(qte(Decimal('0.250')), '0,25')


class ArticlesTests(Atelier):
    def article(self, **champs):
        donnees = {
            'type_stock': 'produit', 'nom': 'Gahou', 'categorie': 'Alimentation', 'unite': 'unité',
            'prix_achat': '0', 'prix_vente': '500', 'quantite': '0', 'seuil_alerte': '5',
            'matiere_id': [str(self.riz.pk)], 'matiere_qte': ['0.2'], 'matiere_unite': ['kg'],
        }
        donnees.update(champs)
        return self.client.post(reverse('article_enregistrer'), donnees, follow=True)

    def matiere(self, **champs):
        donnees = {
            'type_stock': 'matiere', 'nom': 'Sucre', 'categorie': 'Ingrédients', 'unite': 'kg',
            'prix_unitaire': '800', 'quantite': '8', 'seuil_alerte': '3', 'fournisseur_nom': 'Grands Moulins',
        }
        donnees.update(champs)
        return self.client.post(reverse('article_enregistrer'), donnees, follow=True)

    def test_produit_avec_recette(self):
        self.article()
        gahou = Produit.objects.get(nom='Gahou')
        self.assertEqual([(l.ingredient.nom, l.quantite, l.unite) for l in gahou.recette.all()],
                         [('Riz', Decimal('0.2'), 'kg')])
        # La modification remplace la recette
        self.article(id=gahou.pk, quantite_affichee='0', matiere_id=[str(self.huile.pk)], matiere_qte=['10'],
                     matiere_unite=['ml'])
        self.assertEqual([l.ingredient.nom for l in gahou.recette.all()], ['Huile'])

    def test_recette_refusee_garde_la_saisie(self):
        for champs in [
            {'matiere_unite': ['L']}, {'matiere_qte': ['0']}, {'matiere_qte': ['abc']}, {'matiere_id': ['999999']},
            {'matiere_id': [str(self.riz.pk)] * 2, 'matiere_qte': ['1', '1'], 'matiere_unite': ['kg', 'kg']},
        ]:
            with self.subTest(champs=champs):
                reponse = self.article(**champs)
                self.assertEqual(reponse.context['etat_formulaire']['modale'], 'modal-article')
        self.assertFalse(Produit.objects.filter(nom='Gahou').exists())

    def test_matiere_premiere(self):
        self.matiere()
        sucre = Ingredient.objects.get(nom='Sucre')
        self.assertEqual((sucre.code, sucre.quantite, sucre.fournisseur.nom),
                         ('MP-00003', Decimal('8'), 'Grands Moulins'))
        self.matiere(id=sucre.pk, quantite='6', quantite_affichee='8')
        sucre.refresh_from_db()
        self.assertEqual(sucre.quantite, Decimal('6'))
        self.matiere(nom='SUCRE')
        self.assertEqual(Ingredient.objects.filter(nom__iexact='sucre').count(), 1)

    def test_code_saisi_et_doublon(self):
        self.article(code='GAH-1')
        reponse = self.article(nom='Autre', code='gah-1')
        self.assertIn('existe déjà', reponse.context['etat_formulaire']['erreurs'][0])
        # Le numéro automatique saute un code déjà pris à la main
        self.article(nom='Trois', code='PRD-00002')
        self.article(nom='Quatre', code='')
        self.assertEqual(Produit.objects.get(nom='Quatre').code, 'PRD-00003')

    def test_statuts(self):
        for quantite, attendu in [(0, 'Rupture de stock'), (5, 'Critique'), (10, 'Stock faible'), (11, 'En stock')]:
            with self.subTest(quantite=quantite):
                self.assertEqual(Produit(quantite=quantite, seuil_alerte=10).statut, attendu)

    def test_achat_de_matiere_premiere(self):
        self.commerce.solde_initial_mobile = 5000
        self.commerce.save()
        self.client.post(reverse('produit_approvisionner'), {
            'type_stock': 'matiere', 'matiere': self.riz.pk, 'quantite': '2.5', 'prix_unitaire': '700',
            'fournisseur_nom': 'Sodim', 'date': self.aujourdhui, 'mode_paiement': MOBILE_MONEY,
        })
        self.riz.refresh_from_db()
        self.assertEqual((self.riz.quantite, self.riz.prix_unitaire), (Decimal('22.5'), Decimal('700')))
        self.assertEqual(stats.solde_caisse(self.commerce), Decimal('3250'))
        achat = stats.approvisionnements(self.commerce)[0]
        self.assertEqual((achat['montant'], achat['prix'], achat['fournisseur']), (1750, 700, 'Sodim'))
        self.assertContains(self.client.get(reverse('fournisseur')), 'Riz')

    def test_page_de_gestion(self):
        reponse = self.client.get(reverse('produit') + '?onglet=matieres')
        self.assertEqual(reponse.context['onglet'], 'matieres')
        for texte in ['Produits à vendre', 'Matières premières', 'Inventaire des stocks',
                      'Historique des mouvements', '2 ingrédients', 'Pour Gnomi', 'MP-00001']:
            with self.subTest(texte=texte):
                self.assertContains(reponse, texte)


class InventaireTests(Atelier):
    def valider(self, **champs):
        donnees = {
            f'affiche-produit-{self.gnomi.pk}': '0', f'compte-produit-{self.gnomi.pk}': '0',
            f'affiche-matiere-{self.riz.pk}': '20.000', f'compte-matiere-{self.riz.pk}': '20.000',
        }
        donnees.update({k.replace('P', str(self.gnomi.pk)).replace('R', str(self.riz.pk)): v for k, v in champs.items()})
        return self.client.post(reverse('inventaire_valider'), donnees, follow=True)

    def test_ecarts_enregistres(self):
        self.valider(**{'compte-produit-P': '3', 'compte-matiere-R': '18.5'})
        self.assertEqual(self.stocks()[:2], (3, Decimal('18.5')))
        self.assertEqual(MouvementStock.objects.get().type, MouvementStock.AJUSTEMENT)
        self.assertEqual(MouvementIngredient.objects.get().quantite, Decimal('-1.5'))
        historique = stats.mouvements(self.commerce)
        self.assertEqual({m['type'] for m in historique}, {"Ajustement d'inventaire"})

    def test_sans_ecart_rien_ne_change(self):
        reponse = self.valider()
        self.assertIn('aucun écart', self.messages(reponse)[0])
        self.assertFalse(MouvementStock.objects.exists())

    def test_saisies_invalides(self):
        for valeur in ['-1', 'abc', '', 'NaN', 'Infinity', '1.5']:
            with self.subTest(valeur=valeur):
                self.valider(**{'compte-produit-P': valeur, 'compte-matiere-R': '1'})
                self.assertEqual(self.stocks()[:2], (0, Decimal('20')))

    def test_comptage_applique_comme_un_ecart(self):
        # Une fabrication arrive pendant le comptage : elle n'est pas effacée
        self.fabriquer(2)
        self.valider(**{'compte-matiere-R': '19'})
        self.assertEqual(self.stocks()[1], Decimal('18'))


class CaisseEtDocumentsTests(Atelier):
    def setUp(self):
        super().setUp()
        self.commerce.fond_de_caisse = 1000
        self.commerce.save()
        self.fabriquer(10)
        self.commander([(self.gnomi, 2)], nom_client='Awa', telephone_client='0700', mode_paiement=ESPECES)
        self.commander([(self.gnomi, 1)], nom_client='Awa', mode_paiement=VIREMENT)
        self.commander([(self.gnomi, 4)], nom_client='Awa', statut_paiement='avoir', mode_paiement=MOBILE_MONEY)
        self.client.post(reverse('depense_ajouter'), {
            'libelle': '=Taxi', 'categorie': 'Transport', 'montant': '500',
            'date': self.aujourdhui, 'mode_paiement': ESPECES,
        })
        self.awa = Client.objects.get()

    def lire(self, nom, format_='html', **parametres):
        reponse = self.client.get(reverse('rapport', args=[nom, format_]), parametres)
        self.assertEqual(reponse.status_code, 200)
        return reponse

    def test_un_solde_par_moyen_de_paiement(self):
        soldes = {s['mode']: s['solde'] for s in stats.soldes(self.commerce)}
        self.assertEqual(soldes, {ESPECES: 2500, MOBILE_MONEY: 0, VIREMENT: 1000})
        reponse = self.client.get(reverse('caisse'))
        self.assertContains(reponse, montant(3500))
        self.assertContains(reponse, '+' + montant(3000))

    def test_tous_les_rapports_dans_tous_les_formats(self):
        noms = ['stocks', 'commandes', 'approvisionnements', 'depenses', 'caisse', 'chiffre-affaires', 'general']
        for nom in noms:
            for periode in ['today', 'week', 'month', 'quarter', 'year', 'custom', 'inconnue']:
                with self.subTest(nom=nom, periode=periode):
                    self.lire(nom, periode=periode)
            with self.subTest(nom=nom, format='pdf'):
                self.assertTrue(self.lire(nom, 'pdf').content.startswith(b'%PDF'))
            with self.subTest(nom=nom, format='csv'):
                self.assertTrue(self.lire(nom, 'csv').content.startswith(b'\xef\xbb\xbf'))
        self.assertEqual(self.client.get('/rapports/inconnu/html/').status_code, 404)
        self.assertEqual(self.client.get('/rapports/stocks/exe/').status_code, 404)

    def test_formules_neutralisees_dans_excel(self):
        texte = self.lire('depenses', 'csv').content.decode('utf-8-sig')
        self.assertIn('=Taxi', texte)
        self.assertNotIn(';=Taxi', texte)

    def test_facture(self):
        commande = Commande.objects.get(statut_paiement=Commande.AVOIR)
        reponse = self.lire('facture', commande=commande.pk)
        for texte in [f'FAC-{commande.reference}', 'Awa', 'EN AVOIR', 'Reste à payer', montant(4000), 'Mobile Money']:
            with self.subTest(texte=texte):
                self.assertContains(reponse, texte)
        pdf = self.lire('facture', 'pdf', commande=commande.pk)
        self.assertIn(f'facture-{commande.reference}.pdf', pdf['Content-Disposition'])
        self.assertEqual(self.client.get('/rapports/facture/html/', {'commande': 'x'}).status_code, 404)

    def test_releve_client(self):
        document = rapports.releve(self.awa, periodes.creer('all'))
        resume = dict(document.resume)
        self.assertEqual(
            (resume['Total des commandes'], resume['Déjà réglé'], resume['Reste à payer']), (7000, 3000, 4000),
        )
        self.assertEqual(document.mention, 'SOLDE À RÉGLER')
        self.assertIn('Tél : 0700', document.encadre)
        self.assertContains(self.lire('releve', client=self.awa.pk, periode='week'), 'CMD-0001')
        passe = self.lire('releve', client=self.awa.pk, periode='custom', debut='2020-01-01', fin='2020-02-01')
        self.assertNotContains(passe, 'CMD-0001')
        self.assertContains(passe, 'CLIENT À JOUR')

    def test_rapports_de_caisse(self):
        document = rapports.caisse(self.commerce, periodes.creer('today'))
        resume = dict(document.resume)
        self.assertEqual(resume['Solde au début de la période'], 1000)
        self.assertEqual((resume['Total des entrées'], resume['Total des sorties']), (3000, 500))
        self.assertEqual(resume['Solde à la fin de la période'], 3500)
        demain = periodes.creer('today', timezone.localdate() + timedelta(days=1))
        self.assertEqual(dict(rapports.caisse(self.commerce, demain).resume)['Solde au début de la période'], 3500)
        for type_, texte in [('entrees', 'Détail des entrées'), ('sorties', 'Détail des sorties'),
                             ('categorie', 'Analyse par catégorie'), ('general', 'Analyse par mode de paiement'),
                             ('farfelu', 'Analyse par mode de paiement')]:
            with self.subTest(type=type_):
                self.assertContains(self.lire('caisse', type=type_), texte)

    def test_stocks_separes_par_produit_fabrique(self):
        titres = [s.titre for s in rapports.stocks(self.commerce, periodes.creer('month')).sections]
        self.assertIn('Matières premières de « Gnomi »', titres)

    def test_pages(self):
        self.assertContains(self.client.get(reverse('commande')), 'Relevé client')
        historique = self.client.get(reverse('historique'))
        for texte in ['Total des ventes', montant(7000), 'Journal des opérations', "Chiffre d'affaires par mois"]:
            with self.subTest(texte=texte):
                self.assertContains(historique, texte)
        types = {o['type'] for o in historique.context['operations']}
        self.assertEqual(types, {'Vente', 'Stock', 'Dépense'})
        self.assertNotIn('Vente produit fini', ' '.join(o['description'] for o in historique.context['operations']))


class PeriodesTests(Base):
    def test_bornes(self):
        jour = date(2026, 12, 13)
        for type_, debut, fin in [
            ('week', date(2026, 12, 7), date(2026, 12, 13)), ('month', date(2026, 12, 1), date(2026, 12, 31)),
            ('quarter', date(2026, 10, 1), date(2026, 12, 31)), ('year', date(2026, 1, 1), date(2026, 12, 31)),
        ]:
            with self.subTest(type=type_):
                periode = periodes.creer(type_, jour)
                self.assertEqual((periode.debut, periode.fin), (debut, fin))
        inverse = periodes.creer('custom', date(2026, 3, 9), date(2026, 3, 1))
        self.assertEqual((inverse.debut, inverse.fin), (date(2026, 3, 1), date(2026, 3, 9)))

    def test_l_annee_commence_a_l_inscription(self):
        depart = date(2026, 12, 4)
        for jour, debut, fin in [
            (date(2026, 12, 4), date(2026, 12, 4), date(2027, 12, 3)),
            (date(2027, 12, 3), date(2026, 12, 4), date(2027, 12, 3)),
            (date(2027, 12, 4), date(2027, 12, 4), date(2028, 12, 3)),
            (date(2026, 12, 3), date(2025, 12, 4), date(2026, 12, 3)),
        ]:
            with self.subTest(jour=jour):
                annee = periodes.creer('year', jour, depart=depart)
                self.assertEqual((annee.debut, annee.fin), (debut, fin))
        bissextile = periodes.annee_activite(date(2028, 2, 29), date(2029, 6, 1))
        self.assertEqual((bissextile.debut, bissextile.fin), (date(2029, 2, 28), date(2030, 2, 27)))

    def test_chiffre_d_affaires_de_l_annee_d_activite(self):
        aujourdhui = timezone.localdate()
        inscription = timezone.now() - timedelta(days=40)
        User.objects.filter(pk=self.commerce.proprietaire.pk).update(date_joined=inscription)
        depart = timezone.localdate(inscription)
        for jour, total in [(depart, 100), (aujourdhui, 200), (depart - timedelta(days=1), 5000)]:
            Commande.objects.create(
                commerce=self.commerce, reference=f'CMD-{total}', nom_client='Awa',
                date_commande=jour, total=total,
            )
        reponse = self.client.get(reverse('historique'))
        self.assertEqual(reponse.context['annee'].debut, depart)
        # Un mois par mois commencé depuis l'inscription, aucun mois à venir
        ecart = (aujourdhui.year - depart.year) * 12 + aujourdhui.month - depart.month
        self.assertEqual(len(reponse.context['mois']), ecart + 1)
        # La vente d'avant l'inscription appartient à l'année précédente
        self.assertEqual(reponse.context['total_annee'], 300)
        if depart.day > 1:
            self.assertIn('à partir du', reponse.context['mois'][0]['nom'])
        document = rapports.chiffre_affaires(Commerce.objects.get(pk=self.commerce.pk), periodes.creer('month'))
        self.assertEqual(document.sections[0].total[2], 300)
        releve = self.client.get(reverse('rapport', args=['commandes', 'csv']), {'periode': 'year'})
        self.assertNotIn('CMD-5000', releve.content.decode('utf-8-sig'))


class RepriseDesRecettesTests(TransactionTestCase):
    """Les recettes, ingrédients et ventes saisis avant cette version sont conservés."""

    def migrer(self, cible):
        executeur = MigrationExecutor(connection)
        executeur.migrate([('App', cible)])
        executeur.loader.build_graph()
        return executeur.loader.project_state([('App', cible)]).apps

    def tearDown(self):
        executeur = MigrationExecutor(connection)
        executeur.migrate(executeur.loader.graph.leaf_nodes())

    def test_reprise(self):
        apps = self.migrer('0010_retrait_paye_en_caisse')
        user = apps.get_model('auth', 'User').objects.create(username='ancien')
        commerce = apps.get_model('App', 'Commerce').objects.create(proprietaire_id=user.pk, nom='A', contact='0700')
        produit = apps.get_model('App', 'Produit').objects.create(
            commerce=commerce, code='PRD-00001', nom='Gnomi', categorie='Alimentation',
            fabrique=True, rendement_recette=10,
        )
        mil = apps.get_model('App', 'Ingredient').objects.create(commerce=commerce, produit=produit, nom='Mil', unite='kg', quantite=5)
        apps.get_model('App', 'LigneRecette').objects.create(produit=produit, ingredient=mil, quantite=2)
        commande = apps.get_model('App', 'Commande').objects.create(
            commerce=commerce, reference='CMD-0001', nom_client='Awa', total=400,
        )
        apps.get_model('App', 'LigneCommande').objects.create(
            commande=commande, produit=produit, nom_produit='Gnomi', categorie='Alimentation',
            quantite=2, prix_unitaire=200,
        )

        self.migrer('0014_libelles')

        ligne = LigneRecette.objects.get()
        self.assertEqual((ligne.quantite, ligne.unite), (Decimal('0.2'), 'kg'))
        self.assertEqual(Ingredient.objects.get().code, 'MP-00001')
        vente = MouvementStock.objects.get()
        self.assertEqual((vente.type, vente.quantite), ('vente', -2))
        self.assertEqual(Commerce.objects.get().commandes.get().total, 400)
