"""Contenu de chaque rapport, relevé et facture."""
from decimal import Decimal

from django.utils import timezone
from django.utils.formats import date_format

from . import periodes, stats
from .documents import Document, Section
from .models import MODES_PAIEMENT, Commande
from .templatetags.jestock import montant, qte

ZERO = Decimal('0')
MODES = dict(MODES_PAIEMENT)
NON_PAYE = 'Pas encore payé'


def _jour(date_):
    return date_format(date_, 'd/m/Y')


def _total(lignes, colonne):
    return sum((l[colonne] for l in lignes), ZERO)


def _commandes(commerce, periode):
    return list(stats.dans_periode(
        stats.ventes_valides(commerce), 'date_commande', periode,
    ).prefetch_related('lignes').order_by('date_commande', 'cree_le'))


# --- Facture -------------------------------------------------------------------

def facture(commande):
    paye = commande.statut_paiement == Commande.PAYEE
    lignes = [
        [l.nom_produit, l.quantite, l.prix_unitaire, l.montant] for l in commande.lignes.all()
    ]
    encadre = [commande.nom_client]
    if commande.client and commande.client.telephone:
        encadre.append(f'Tél : {commande.client.telephone}')
    mode = commande.get_mode_paiement_display() or 'à préciser'
    encadre.append(f'Mode de paiement : {mode} · Commande : {commande.reference}')
    encadre.append(
        f'Livrée le {_jour(commande.date_livraison)}' if commande.livree else 'Pas encore livrée'
    )
    if commande.annulee:
        mention = 'ANNULÉE'
    else:
        mention = 'PAYÉE' if paye else 'EN AVOIR — NON PAYÉE'
    resume = [('Total à payer', commande.total), ('Montant payé', commande.total if paye else ZERO)]
    if not paye:
        resume.append(('Reste à payer', commande.total))
    return Document(
        'Facture', f'N° FAC-{commande.reference} · {_jour(commande.date_commande)}',
        f'facture-{commande.reference}',
        encadre=encadre, mention=mention,
        sections=[Section('', ['Désignation', 'Quantité', 'Prix unitaire', 'Total'], lignes,
                          ['Total', '', '', commande.total])],
        resume=resume, resume_apres=True, note='Merci pour votre confiance !',
    )


# --- Relevé d'un client --------------------------------------------------------

def releve(client, periode):
    commandes = list(stats.dans_periode(
        client.commandes.filter(annulee=False), 'date_commande', periode,
    ).prefetch_related('lignes').order_by('date_commande', 'cree_le'))
    payees = [c for c in commandes if c.statut_paiement == Commande.PAYEE]
    total = sum((c.total for c in commandes), ZERO)
    regle = sum((c.total for c in payees), ZERO)

    detail, mois = [], {}
    for c in commandes:
        statut = 'Payée' if c.statut_paiement == Commande.PAYEE else 'En avoir'
        for rang, l in enumerate(c.lignes.all()):
            premier = rang == 0
            detail.append([
                c.reference, _jour(c.date_commande) if premier else '', l.nom_produit, l.quantite,
                l.prix_unitaire, l.montant, c.total if premier else '', statut if premier else '',
            ])
        cumul = mois.setdefault(date_format(c.date_commande, 'F Y').capitalize(), [0, ZERO, ZERO])
        cumul[0] += 1
        cumul[1] += c.total
        cumul[2] += c.total if c.statut_paiement == Commande.PAYEE else ZERO
    paiements = sorted(
        ([c.date_paiement or c.date_commande, c.reference, c.get_mode_paiement_display(), c.total] for c in payees),
        key=lambda p: p[0],
    )
    paiements = [[_jour(p[0])] + p[1:] for p in paiements]

    encadre = [client.nom]
    if client.telephone:
        encadre.append(f'Tél : {client.telephone}')
    sections = [
        Section('Historique détaillé des commandes',
                ['N° cmd', 'Date', 'Désignation', 'Qté', 'Prix unit.', 'Sous-total', 'Total cmd', 'Statut'], detail),
        Section('Historique des paiements', ['Date du paiement', 'Commande', 'Mode de paiement', 'Montant réglé'],
                paiements, ['Total', '', '', regle]),
    ]
    if len(mois) > 1:
        sections.insert(0, Section(
            'Récapitulatif par mois', ['Mois', 'Commandes', 'Montant', 'Réglé', 'Reste à payer'],
            [[nom, n, t, p, t - p] for nom, (n, t, p) in mois.items()],
        ))
    return Document(
        'Relevé client', periode.libelle, f'releve-{client.pk}-{periode.nom_fichier}',
        encadre=encadre,
        mention='CLIENT À JOUR' if total == regle else 'SOLDE À RÉGLER',
        resume=[
            ('Commandes', f'{len(commandes)} ({len(payees)} payées, {len(commandes) - len(payees)} en avoir)'),
            ('Total des commandes', total),
            ('Déjà réglé', regle),
            ('Reste à payer', total - regle),
        ],
        sections=sections,
    )


# --- Rapport de caisse ---------------------------------------------------------

TYPES_CAISSE = {
    'general': 'Rapport général de caisse',
    'categorie': "Rapport par catégorie d'activité",
    'entrees': 'Rapport des entrées de caisse',
    'sorties': 'Rapport des sorties de caisse',
}


def _section_operations(titre, operations, avec_signe=True):
    lignes = [
        [_jour(o['date']), o['libelle'], o['categorie'], MODES.get(o['mode'], ''),
         o['montant'] if o['entree'] or not avec_signe else -o['montant']]
        for o in operations
    ]
    return Section(titre, ['Date', 'Libellé', 'Catégorie', 'Mode', 'Montant'], lignes,
                   ['Total', '', '', '', _total(lignes, 4)])


def _groupes(operations, cle):
    """Entrées, sorties et solde net regroupés selon `cle`."""
    groupes = {}
    for o in operations:
        g = groupes.setdefault(o[cle], [0, ZERO, ZERO])
        g[0] += 1
        g[1 if o['entree'] else 2] += o['montant']
    return [[nom, n, e, s, e - s] for nom, (n, e, s) in sorted(groupes.items(), key=lambda x: -(x[1][1] + x[1][2]))]


def caisse(commerce, periode, type_='general'):
    type_ = type_ if type_ in TYPES_CAISSE else 'general'
    toutes = stats.operations_caisse(commerce)
    avant = [o for o in toutes if periode.debut and o['date'] < periode.debut]
    operations = [o for o in toutes if periode.debut is None or periode.debut <= o['date'] <= periode.fin]
    entrees = [o for o in operations if o['entree']]
    sorties = [o for o in operations if not o['entree']]
    initial = sum(stats.soldes_initiaux(commerce).values(), ZERO)
    initial += sum((o['montant'] if o['entree'] else -o['montant'] for o in avant), ZERO)
    total_entrees = sum((o['montant'] for o in entrees), ZERO)
    total_sorties = sum((o['montant'] for o in sorties), ZERO)
    colonnes = ['Catégorie', 'Opérations', 'Entrées', 'Sorties', 'Solde net']

    resume = [
        ('Solde au début de la période', initial),
        ('Total des entrées', total_entrees),
        ('Total des sorties', total_sorties),
        ('Solde net de la période', total_entrees - total_sorties),
        ('Solde à la fin de la période', initial + total_entrees - total_sorties),
    ]
    par_categorie = Section('Analyse par catégorie', colonnes, _groupes(operations, 'categorie'))
    if type_ == 'entrees':
        resume = [("Nombre d'entrées", len(entrees)), ('Montant total encaissé', total_entrees)]
        sections = [_section_operations('Détail des entrées', entrees)]
    elif type_ == 'sorties':
        resume = [('Nombre de sorties', len(sorties)), ('Montant total dépensé', total_sorties)]
        sections = [_section_operations('Détail des sorties', sorties, avec_signe=False)]
    elif type_ == 'categorie':
        sections = [par_categorie] + [
            _section_operations(ligne[0], [o for o in operations if o['categorie'] == ligne[0]])
            for ligne in par_categorie.lignes
        ]
    else:
        modes = [[MODES.get(l[0], l[0])] + l[1:] for l in _groupes(operations, 'mode')]
        sections = [
            _section_operations('Entrées', entrees),
            _section_operations('Sorties', sorties, avec_signe=False),
            par_categorie,
            Section('Analyse par mode de paiement', ['Mode'] + colonnes[1:], modes),
        ]
    disponibles = [[s['libelle'], s['solde']] for s in stats.soldes(commerce)]
    sections.append(Section(f'Argent disponible au {_jour(timezone.localdate())}', ['Moyen de paiement', 'Solde'],
                            disponibles, ['Total', _total(disponibles, 1)]))
    return Document(
        TYPES_CAISSE[type_], periode.libelle, f'caisse-{type_}-{periode.nom_fichier}',
        resume=resume, sections=sections,
        note="Les commandes « En avoir » non encaissées ne comptent pas dans les entrées.",
    )


# --- Rapports par module -------------------------------------------------------

def stocks(commerce, periode):
    produits = list(commerce.produits.prefetch_related('recette__ingredient').order_by('nom'))
    matieres = list(commerce.ingredients.all())
    lignes_produits = [
        [p.nom, p.code, f'{p.quantite} {p.unite}', p.seuil_alerte, p.statut, p.cout_de_revient() * p.quantite]
        for p in produits
    ]
    colonnes = ['Matière première', 'Stock', 'Seuil', 'État', 'Valeur']

    def ligne_matiere(m):
        return [m.nom, f'{qte(m.quantite)} {m.unite}', f'{qte(m.seuil_alerte)} {m.unite}', m.statut, m.valeur]

    lignes_matieres = [ligne_matiere(m) for m in matieres]
    sections = [
        Section('Produits à vendre', ['Produit', 'Code', 'Stock', 'Seuil', 'État', 'Valeur'], lignes_produits,
                ['Total', '', '', '', '', _total(lignes_produits, 5)]),
        Section('Matières premières', colonnes, lignes_matieres,
                ['Total', '', '', '', _total(lignes_matieres, 4)]),
    ]
    # Un inventaire à part pour chaque produit fabriqué
    for produit in produits:
        siennes = [l.ingredient for l in produit.recette.all()]
        if siennes:
            sections.append(Section(
                f'Matières premières de « {produit.nom} »', colonnes,
                [ligne_matiere(m) for m in sorted(siennes, key=lambda m: m.nom.casefold())],
            ))
    mouvements = [
        [_jour(m['date']), m['article'], m['type'],
         f"{'+' if m['quantite'] > 0 else ''}{qte(m['quantite'])} {m['unite']}"]
        for m in reversed(stats.mouvements(commerce, periode))
    ]
    sections.append(Section('Mouvements de la période', ['Date', 'Article', 'Mouvement', 'Quantité'], mouvements))
    articles = produits + matieres
    aujourdhui = timezone.localdate()
    return Document(
        'Produits et stocks', f'Au {_jour(aujourdhui)} · mouvements : {periode.libelle}',
        f'stocks-{aujourdhui.isoformat()}',
        resume=[
            ('Produits à vendre', len(produits)),
            ('Matières premières', len(matieres)),
            ('Articles sous le seuil', sum(a.statut != 'En stock' for a in articles)),
            ('Ruptures de stock', sum(a.statut == 'Rupture de stock' for a in articles)),
            ('Valeur estimée du stock', _total(lignes_produits, 5) + _total(lignes_matieres, 4)),
        ],
        sections=sections,
    )


def commandes(commerce, periode):
    liste = _commandes(commerce, periode)
    lignes = [
        [c.reference, c.nom_client, _jour(c.date_commande),
         ', '.join(f'{l.quantite} × {l.nom_produit}' for l in c.lignes.all()),
         'Payée' if c.statut_paiement == Commande.PAYEE else 'En avoir',
         c.get_mode_paiement_display(), 'Livrée' if c.livree else 'Non livrée', c.total]
        for c in liste
    ]
    par_mode = [
        [libelle, sum((c.total for c in liste
                       if c.statut_paiement == Commande.PAYEE and c.mode_paiement == mode), ZERO)]
        for mode, libelle in MODES_PAIEMENT
    ]
    vendus = [[p['nom_produit'], f"{p['vendus']} {p['unite']}", p['revenu']]
              for p in stats.ventes_par_produit(commerce, periode)]
    bilan = stats.bilan(commerce, periode)
    return Document(
        'Commandes et ventes', periode.libelle, f'commandes-{periode.nom_fichier}',
        resume=[
            ("Chiffre d'affaires", bilan['ventes']),
            ('Nombre de commandes', len(liste)),
            ('Montant encaissé', bilan['payees']),
            ('Reste à recouvrer (avoirs)', bilan['avoir']),
            ('Commandes non livrées', sum(not c.livree for c in liste)),
        ],
        sections=[
            Section('Liste des commandes',
                    ['N°', 'Client', 'Date', 'Articles', 'Paiement', 'Mode', 'Livraison', 'Montant'], lignes,
                    ['Total', '', '', '', '', '', '', _total(lignes, 7)]),
            Section('Ventes par produit', ['Produit', 'Quantité vendue', 'Montant'], vendus,
                    ['Total', '', _total(vendus, 2)]),
            Section('Encaissements par mode de paiement', ['Mode de paiement', 'Montant'], par_mode,
                    ['Total', _total(par_mode, 1)]),
        ],
    )


def approvisionnements(commerce, periode):
    liste = stats.approvisionnements(commerce, periode)
    lignes = [
        [_jour(a['date']), a['designation'], a['quantite'], a['prix'], a['fournisseur'] or 'Non précisé',
         MODES.get(a['mode'], NON_PAYE), a['montant']]
        for a in liste
    ]
    return Document(
        'Approvisionnements', periode.libelle, f'approvisionnements-{periode.nom_fichier}',
        resume=[
            ('Approvisionnements', len(liste)),
            ('Coût total', _total(lignes, 6)),
            ('Dont pas encore payé', sum((a['montant'] for a in liste if not a['mode']), ZERO)),
        ],
        sections=[Section('Détail', ['Date', 'Article', 'Quantité', 'Prix unitaire', 'Fournisseur', 'Mode', 'Coût'],
                          lignes, ['Total', '', '', '', '', '', _total(lignes, 6)])],
    )


def depenses(commerce, periode):
    liste = stats.dans_periode(commerce.depenses.all(), 'date', periode).order_by('date', 'cree_le')
    lignes = [
        [_jour(d.date), d.reference, d.libelle, d.categorie, MODES.get(d.mode_paiement, ''), d.montant]
        for d in liste
    ]
    categories = {}
    for d in liste:
        categories[d.categorie] = categories.get(d.categorie, ZERO) + d.montant
    par_categorie = sorted(categories.items(), key=lambda c: -c[1])
    return Document(
        'Dépenses', periode.libelle, f'depenses-{periode.nom_fichier}',
        resume=[('Nombre de dépenses', len(lignes)), ('Montant total', _total(lignes, 5))],
        sections=[
            Section('Liste des dépenses', ['Date', 'Référence', 'Libellé', 'Catégorie', 'Mode', 'Montant'], lignes,
                    ['Total', '', '', '', '', _total(lignes, 5)]),
            Section('Répartition par catégorie', ['Catégorie', 'Montant'], [list(c) for c in par_categorie],
                    ['Total', _total(lignes, 5)]),
        ],
    )


def chiffre_affaires(commerce, periode):
    """Mois par mois, sur l'année d'activité de la période demandée."""
    aujourdhui = timezone.localdate()
    annee = periodes.annee_activite(periodes.origine(commerce), min(periode.fin or aujourdhui, aujourdhui))
    lignes = [
        [m['nom'], m['nombre'], m['ventes'], m['depenses'], m['benefice']]
        for m in stats.chiffre_affaires_mensuel(commerce, annee)
    ]
    total = ['Total', sum(l[1] for l in lignes), _total(lignes, 2), _total(lignes, 3), _total(lignes, 4)]
    return Document(
        "Chiffre d'affaires par mois", annee.libelle, f'chiffre-affaires-{annee.debut.isoformat()}',
        sections=[Section(
            'Détail mensuel', ['Mois', 'Ventes', "Chiffre d'affaires", 'Dépenses', 'Bénéfice estimé'],
            lignes, total,
        )],
    )


MODULES = {
    'stocks': stocks, 'commandes': commandes, 'approvisionnements': approvisionnements,
    'depenses': depenses, 'caisse': caisse, 'chiffre-affaires': chiffre_affaires,
}


def general(commerce, periode):
    """Tous les modules à la suite, précédés d'une synthèse."""
    bilan = stats.bilan(commerce, periode)
    produits = list(commerce.produits.all())
    matieres = list(commerce.ingredients.all())
    alertes = sum(a.statut != 'En stock' for a in produits + matieres)
    a_livrer = stats.ventes_valides(commerce).filter(livree=False).count()
    points = []
    if alertes:
        points.append(f'{alertes} article(s) sous le seuil d\'alerte.')
    if bilan['avoir']:
        points.append(f"Avoirs à recouvrer : {montant(bilan['avoir'], commerce.devise)}.")
    if a_livrer:
        points.append(f'{a_livrer} commande(s) en attente de livraison.')

    sections = []
    for module in ('stocks', 'commandes', 'approvisionnements', 'depenses', 'caisse'):
        document = MODULES[module](commerce, periode)
        for rang, section in enumerate(document.sections):
            sections.append(Section(
                f'{document.titre} — {section.titre}', section.colonnes, section.lignes, section.total,
                nouvelle_page=rang == 0,
            ))
    return Document(
        "Rapport général d'activité", periode.libelle, f'general-{periode.nom_fichier}',
        resume=[
            ("Chiffre d'affaires", bilan['ventes']),
            ('Montant encaissé', bilan['payees']),
            ('Total des dépenses', bilan['depenses']),
            ('Bénéfice estimé', bilan['benefice']),
            ('Argent disponible', stats.solde_caisse(commerce)),
        ],
        sections=sections,
        note='Points d\'attention : ' + (' '.join(points) if points else 'aucun.'),
    )
