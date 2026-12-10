"""Contenu de chaque fiche téléchargeable."""
from decimal import Decimal

from django.utils import timezone
from django.utils.formats import date_format

from . import stats
from .documents import Document, Section
from .models import MODES_PAIEMENT, Commande
from .templatetags.jestock import qte

ZERO = Decimal('0')


def _jour(date_):
    return date_format(date_, 'd/m/Y')


def _paiement(commande):
    if commande.statut_paiement == Commande.AVOIR:
        return 'En avoir'
    return commande.get_mode_paiement_display()


def _total(lignes, colonne):
    return sum((l[colonne] for l in lignes), ZERO)


def _section_commandes(commandes, avec_client=True):
    lignes = []
    for c in commandes:
        articles = ', '.join(f'{l.quantite} × {l.nom_produit}' for l in c.lignes.all())
        ligne = [_jour(c.date_commande), c.reference, c.nom_client, articles, _paiement(c), c.total]
        if not avec_client:
            del ligne[2]
        lignes.append(ligne)
    colonnes = ['Date', 'N°', 'Client', 'Articles', 'Paiement', 'Montant']
    if not avec_client:
        del colonnes[2]
    total = ['Total'] + [''] * (len(colonnes) - 2) + [_total(lignes, -1)]
    return Section('Liste des commandes', colonnes, lignes, total)


def _section_produits(commerce, periode):
    lignes = [
        [p['nom_produit'], f"{p['vendus']} {p['unite']}", p['revenu']]
        for p in stats.ventes_par_produit(commerce, periode)
    ]
    return Section('Ventes par produit', ['Produit', 'Quantité vendue', 'Montant'], lignes,
                   ['Total', '', _total(lignes, 2)])


def _section_encaissements(commerce, periode):
    lignes = [[e['libelle'], e['montant']] for e in stats.encaissements(commerce, periode)]
    return Section('Argent reçu par moyen de paiement', ['Moyen de paiement', 'Montant'], lignes,
                   ['Total', _total(lignes, 1)])


def _section_categories_depense(commerce, periode):
    lignes = [[d['categorie'], d['total']] for d in stats.depenses_par_categorie(commerce, periode)]
    return Section('Dépenses par catégorie', ['Catégorie', 'Montant'], lignes, ['Total', _total(lignes, 1)])


def ventes(commerce, periode):
    commandes = stats.dans_periode(
        stats.ventes_valides(commerce), 'date_commande', periode,
    ).prefetch_related('lignes').order_by('date_commande', 'cree_le')
    bilan = stats.bilan(commerce, periode)
    return Document(
        'Rapport des ventes', periode.libelle, f'ventes-{periode.nom_fichier}',
        resume=[
            ("Chiffre d'affaires", bilan['ventes']),
            ('Nombre de ventes', bilan['nombre_ventes']),
            ('Dont déjà payé', bilan['payees']),
            ('Dont en avoir (à encaisser)', bilan['avoir']),
        ],
        sections=[
            _section_commandes(commandes),
            _section_produits(commerce, periode),
            _section_encaissements(commerce, periode),
        ],
    )


def depenses(commerce, periode):
    libelles = dict(MODES_PAIEMENT)
    liste = stats.dans_periode(commerce.depenses.all(), 'date', periode).order_by('date', 'cree_le')
    lignes = [
        [_jour(d.date), d.reference, d.libelle, d.categorie, libelles.get(d.mode_paiement, ''), d.montant]
        for d in liste
    ]
    achats = [
        [_jour(a['date']), a['designation'], a['quantite'], a['mode'], a['montant']]
        for a in stats.achats(commerce, periode)
    ]
    total_depenses, total_achats = _total(lignes, -1), _total(achats, -1)
    return Document(
        'Rapport des dépenses', periode.libelle, f'depenses-{periode.nom_fichier}',
        resume=[
            ('Dépenses', total_depenses),
            ('Achats de stock et d\'ingrédients', total_achats),
            ('Total des sorties', total_depenses + total_achats),
        ],
        sections=[
            Section('Dépenses', ['Date', 'Référence', 'Libellé', 'Catégorie', 'Moyen', 'Montant'], lignes,
                    ['Total', '', '', '', '', total_depenses]),
            _section_categories_depense(commerce, periode),
            Section('Achats de stock et d\'ingrédients', ['Date', 'Désignation', 'Quantité', 'Moyen', 'Montant'],
                    achats, ['Total', '', '', '', total_achats]),
        ],
    )


def bilan(commerce, periode):
    b = stats.bilan(commerce, periode)
    soldes = [[s['libelle'], s['solde']] for s in stats.soldes(commerce)]
    return Document(
        'Bilan', periode.libelle, f'bilan-{periode.nom_fichier}',
        resume=[
            ("Chiffre d'affaires", b['ventes']),
            ('Coût des articles vendus', b['cout']),
            ('Dépenses', b['depenses']),
            ('Bénéfice estimé', b['benefice']),
            ('Ventes en avoir (à encaisser)', b['avoir']),
        ],
        sections=[
            _section_encaissements(commerce, periode),
            _section_produits(commerce, periode),
            _section_categories_depense(commerce, periode),
            Section(f'Argent disponible au {_jour(timezone.localdate())}', ['Moyen de paiement', 'Solde'],
                    soldes, ['Total', _total(soldes, 1)]),
        ],
    )


def chiffre_affaires(commerce, annee):
    lignes = [
        [m['nom'], m['nombre'], m['ventes'], m['depenses'], m['benefice']]
        for m in stats.chiffre_affaires_mensuel(commerce, annee)
    ]
    total = ['Total', sum(l[1] for l in lignes), _total(lignes, 2), _total(lignes, 3), _total(lignes, 4)]
    return Document(
        "Chiffre d'affaires par mois", f'Année {annee}', f'chiffre-affaires-{annee}',
        sections=[Section(
            'Détail mensuel', ['Mois', 'Ventes', "Chiffre d'affaires", 'Dépenses', 'Bénéfice estimé'],
            lignes, total,
        )],
    )


def fiche_client(client, periode):
    commandes = list(stats.dans_periode(
        client.commandes.filter(annulee=False), 'date_commande', periode,
    ).prefetch_related('lignes').order_by('date_commande', 'cree_le'))
    totaux = stats.totaux_commandes(commandes)
    par_mois = [
        [g['periode'].libelle, g['nombre'], g['total'], g['paye'], g['du']]
        for g in stats.regrouper_commandes(commandes, 'month')
    ]
    sous_titre = periode.libelle
    if client.telephone:
        sous_titre += f' · Tél. {client.telephone}'
    return Document(
        f'Fiche client : {client.nom}', sous_titre, f'client-{client.pk}-{periode.nom_fichier}',
        resume=[
            ('Nombre de commandes', totaux['nombre']),
            ('Montant total', totaux['total']),
            ('Déjà payé', totaux['paye']),
            ('Reste à payer', totaux['du']),
        ],
        sections=[
            Section('Par mois', ['Mois', 'Commandes', 'Montant', 'Payé', 'Reste à payer'], par_mois,
                    ['Total', totaux['nombre'], totaux['total'], totaux['paye'], totaux['du']]),
            _section_commandes(commandes, avec_client=False),
        ],
    )


def inventaire(commerce, groupes):
    """Fiche d'inventaire des ingrédients, un tableau par produit."""
    sections = []
    for groupe in groupes:
        lignes = [
            [i.nom, f'{qte(i.quantite)} {i.unite}', f'{qte(i.seuil_alerte)} {i.unite}', i.statut, i.valeur]
            for i in groupe['ingredients']
        ]
        sections.append(Section(
            groupe['titre'], ['Ingrédient', 'En stock', "Seuil d'alerte", 'État', 'Valeur'], lignes,
            ['Total', '', '', '', _total(lignes, 4)],
        ))
    aujourdhui = timezone.localdate()
    return Document(
        'Inventaire des ingrédients', f'Au {_jour(aujourdhui)}', f'inventaire-{aujourdhui.isoformat()}',
        sections=sections,
    )
