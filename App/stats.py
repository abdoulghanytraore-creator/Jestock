"""Calculs affichés sur les pages et dans les rapports."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.utils import timezone
from django.utils.formats import date_format

from . import periodes
from .models import (
    ESPECES, MOBILE_MONEY, MODES_PAIEMENT, VIREMENT, Commande, LigneCommande,
    MouvementIngredient, MouvementStock,
)
from .templatetags.jestock import montant, qte

ZERO = Decimal('0')
LIBELLES_MODE = dict(MODES_PAIEMENT)


def _decimal(expression):
    return ExpressionWrapper(expression, output_field=DecimalField(max_digits=20, decimal_places=2))


def _somme(queryset, expression):
    return queryset.aggregate(total=Sum(expression))['total'] or ZERO


def dans_periode(queryset, champ, periode):
    if periode is None or periode.debut is None:
        return queryset
    return queryset.filter(**{f'{champ}__gte': periode.debut, f'{champ}__lte': periode.fin})


def ventes_valides(commerce):
    return commerce.commandes.filter(annulee=False)


# --- Argent disponible ---------------------------------------------------------

def soldes_initiaux(commerce):
    return {
        ESPECES: commerce.fond_de_caisse,
        MOBILE_MONEY: commerce.solde_initial_mobile,
        VIREMENT: commerce.solde_initial_virement,
    }


def soldes(commerce):
    """Argent disponible par moyen de paiement : initial + encaissements − sorties."""
    initiaux = soldes_initiaux(commerce)
    resultat = []
    for mode, libelle in MODES_PAIEMENT:
        entrees = _somme(
            ventes_valides(commerce).filter(statut_paiement=Commande.PAYEE, mode_paiement=mode), 'total',
        )
        depenses = _somme(commerce.depenses.filter(mode_paiement=mode), 'montant')
        produits = _somme(
            commerce.mouvements.filter(type=MouvementStock.APPROVISIONNEMENT, mode_paiement=mode),
            _decimal(F('quantite') * F('prix_unitaire')),
        )
        matieres = _somme(
            commerce.mouvements_ingredients.filter(type=MouvementIngredient.ACHAT, mode_paiement=mode),
            'montant',
        )
        sorties = depenses + produits + matieres
        resultat.append({
            'mode': mode, 'libelle': libelle, 'initial': initiaux[mode],
            'entrees': entrees, 'sorties': sorties,
            'solde': initiaux[mode] + entrees - sorties,
        })
    return resultat


def solde_caisse(commerce):
    """Total disponible, tous moyens de paiement confondus."""
    return sum((s['solde'] for s in soldes(commerce)), ZERO)


def approvisionnements(commerce, periode=None):
    """Achats de produits et de matières premières, payés ou non."""
    resultat = []
    produits = dans_periode(
        commerce.mouvements.filter(type=MouvementStock.APPROVISIONNEMENT).select_related('fournisseur'),
        'date', periode,
    )
    for m in produits:
        resultat.append({
            'date': m.date, 'cree_le': m.cree_le, 'designation': m.nom_produit,
            'quantite': f'{m.quantite} {m.unite}', 'prix': m.prix_unitaire, 'montant': m.montant,
            'fournisseur': m.fournisseur.nom if m.fournisseur else '', 'mode': m.mode_paiement,
        })
    matieres = dans_periode(
        commerce.mouvements_ingredients.filter(type=MouvementIngredient.ACHAT).select_related('fournisseur'),
        'date', periode,
    )
    for m in matieres:
        resultat.append({
            'date': m.date, 'cree_le': m.cree_le, 'designation': m.nom_ingredient,
            'quantite': f'{qte(m.quantite)} {m.unite}',
            'prix': (m.montant / m.quantite).quantize(Decimal('0.01')) if m.quantite else ZERO,
            'montant': m.montant, 'fournisseur': m.fournisseur.nom if m.fournisseur else '',
            'mode': m.mode_paiement,
        })
    resultat.sort(key=lambda a: (a['date'], a['cree_le']))
    return resultat


def operations_caisse(commerce):
    """Toutes les entrées et sorties d'argent, de la plus ancienne à la plus récente."""
    operations = []
    for c in ventes_valides(commerce).filter(statut_paiement=Commande.PAYEE):
        operations.append({
            'date': c.date_paiement or c.date_commande, 'cree_le': c.cree_le, 'entree': True,
            'libelle': f'Encaissement commande {c.reference} ({c.nom_client})',
            'categorie': 'Ventes / Commandes', 'mode': c.mode_paiement, 'montant': c.total,
        })
    for d in commerce.depenses.all():
        operations.append({
            'date': d.date, 'cree_le': d.cree_le, 'entree': False,
            'libelle': f'{d.reference} · {d.libelle}', 'categorie': d.categorie,
            'mode': d.mode_paiement, 'montant': d.montant,
        })
    for a in approvisionnements(commerce):
        # Un achat pas encore payé ne sort pas d'argent
        if a['mode'] and a['montant']:
            fournisseur = f" — {a['fournisseur']}" if a['fournisseur'] else ''
            operations.append({
                'date': a['date'], 'cree_le': a['cree_le'], 'entree': False,
                'libelle': f"Approvisionnement {a['designation']}{fournisseur}",
                'categorie': 'Approvisionnements', 'mode': a['mode'], 'montant': a['montant'],
            })
    operations.sort(key=lambda o: (o['date'], o['cree_le']))
    return operations


# --- Bilans --------------------------------------------------------------------

def bilan(commerce, periode):
    """Ventes, dépenses et résultat d'une période."""
    commandes = dans_periode(ventes_valides(commerce), 'date_commande', periode)
    resume = commandes.aggregate(
        somme=Sum('total'), nombre=Count('pk'),
        avoir=Sum('total', filter=Q(statut_paiement=Commande.AVOIR)),
    )
    depenses = dans_periode(commerce.depenses.all(), 'date', periode)
    total_depenses = _somme(depenses, 'montant')
    cout = _somme(
        LigneCommande.objects.filter(commande__in=commandes),
        _decimal(F('quantite') * F('cout_unitaire')),
    )
    ventes = resume['somme'] or ZERO
    avoir = resume['avoir'] or ZERO
    return {
        'ventes': ventes,
        'nombre_ventes': resume['nombre'],
        'payees': ventes - avoir,
        'avoir': avoir,
        'depenses': total_depenses,
        'nombre_depenses': depenses.count(),
        'net': ventes - total_depenses,
        'cout': cout,
        'benefice': ventes - cout - total_depenses,
    }


def chiffre_affaires_mensuel(commerce, annee):
    """Ventes, dépenses et bénéfice de chaque mois d'une année d'activité (une période).

    Seuls les mois déjà commencés sont listés. Le premier et le dernier mois sont
    partiels quand l'inscription n'a pas eu lieu un premier du mois.
    """
    ecoule = periodes.creer('custom', annee.debut, min(annee.fin, timezone.localdate()))
    mois = {}
    jour = annee.debut.replace(day=1)
    while jour <= ecoule.fin:
        suivant = (jour + timedelta(days=32)).replace(day=1)
        nom = date_format(jour, 'F Y').capitalize()
        if jour < annee.debut:
            nom += f' (à partir du {annee.debut.day})'
        if suivant - timedelta(days=1) > annee.fin:
            nom += f" (jusqu'au {annee.fin.day})"
        mois[jour.year, jour.month] = {
            'nom': nom, 'ventes': ZERO, 'nombre': 0, 'cout': ZERO, 'depenses': ZERO,
        }
        jour = suivant

    commandes = dans_periode(ventes_valides(commerce), 'date_commande', ecoule)
    for date_, total in commandes.values_list('date_commande', 'total'):
        mois[date_.year, date_.month]['ventes'] += total
        mois[date_.year, date_.month]['nombre'] += 1
    lignes = LigneCommande.objects.filter(commande__in=commandes)
    for date_, quantite, cout in lignes.values_list('commande__date_commande', 'quantite', 'cout_unitaire'):
        mois[date_.year, date_.month]['cout'] += quantite * cout
    for date_, somme in dans_periode(commerce.depenses.all(), 'date', ecoule).values_list('date', 'montant'):
        mois[date_.year, date_.month]['depenses'] += somme
    for m in mois.values():
        m['benefice'] = m['ventes'] - m['cout'] - m['depenses']
    return list(mois.values())


def ventes_par_produit(commerce, periode, limite=None):
    lignes = LigneCommande.objects.filter(commande__commerce=commerce, commande__annulee=False)
    groupes = dans_periode(lignes, 'commande__date_commande', periode).values('nom_produit', 'unite').annotate(
        vendus=Sum('quantite'),
        revenu=Sum(_decimal(F('quantite') * F('prix_unitaire'))),
    ).order_by('-vendus', '-revenu')
    return list(groupes[:limite] if limite else groupes)


def matieres_utilisees(commerce, periode, limite=None):
    """Matières premières les plus utilisées dans les fabrications."""
    usages = dans_periode(
        commerce.mouvements_ingredients.filter(type=MouvementIngredient.FABRICATION), 'date', periode,
    ).values('nom_ingredient', 'unite').annotate(fois=Count('pk'), sorti=Sum('quantite')).order_by('-fois', 'sorti')
    ensemble = sum(u['fois'] for u in usages)
    resultat = [
        {
            'nom': u['nom_ingredient'], 'fois': u['fois'], 'quantite': f"{qte(-u['sorti'])} {u['unite']}",
            'pourcentage': round(u['fois'] * 100 / ensemble),
        }
        for u in usages
    ]
    return resultat[:limite] if limite else resultat


# --- Historiques ----------------------------------------------------------------

def mouvements(commerce, periode=None):
    """Historique des entrées et sorties de stock, produits et matières, du plus récent au plus ancien."""
    resultat = []
    for m in dans_periode(commerce.mouvements.all(), 'date', periode):
        resultat.append({
            'date': m.date, 'cree_le': m.cree_le, 'article': m.nom_produit, 'genre': 'Produit à vendre',
            'type': m.get_type_display(), 'quantite': m.quantite, 'unite': m.unite,
            'restant': m.stock_apres, 'motif': m.observation,
        })
    for m in dans_periode(commerce.mouvements_ingredients.all(), 'date', periode):
        resultat.append({
            'date': m.date, 'cree_le': m.cree_le, 'article': m.nom_ingredient, 'genre': 'Matière première',
            'type': m.get_type_display(), 'quantite': m.quantite, 'unite': m.unite,
            'restant': m.stock_apres, 'motif': m.observation,
        })
    resultat.sort(key=lambda m: (m['date'], m['cree_le']), reverse=True)
    return resultat


def journal(commerce, periode=None, limite=None):
    """Journal unique des ventes, entrées de stock et dépenses."""
    devise = commerce.devise
    operations = []

    commandes = dans_periode(ventes_valides(commerce), 'date_commande', periode)
    for c in commandes:
        operations.append({
            'date': c.date_commande, 'cree_le': c.cree_le, 'type': 'Vente', 'ton': 'success',
            'description': f"Commande {c.reference} · {c.nom_client}"
                           + (' (en avoir)' if c.statut_paiement == Commande.AVOIR else ''),
            'impact': f"+{montant(c.total, devise)}",
        })

    # Les ventes et retours figurent déjà avec leur commande
    for m in mouvements(commerce, periode):
        if m['type'] in ('Vente produit fini', 'Retour en stock'):
            continue
        signe = '+' if m['quantite'] > 0 else ''
        operations.append({
            'date': m['date'], 'cree_le': m['cree_le'], 'type': 'Stock', 'ton': 'neutre',
            'description': f"{m['type']} : {m['article']}",
            'impact': f"{signe}{qte(m['quantite'])} {m['unite']}",
        })

    for d in dans_periode(commerce.depenses.all(), 'date', periode):
        operations.append({
            'date': d.date, 'cree_le': d.cree_le, 'type': 'Dépense', 'ton': 'danger',
            'description': d.libelle, 'impact': f"-{montant(d.montant, devise)}",
        })

    operations.sort(key=lambda o: (o['date'], o['cree_le']), reverse=True)
    for operation in operations:
        operation['date_affichee'] = date_format(operation['date'], 'd/m/Y')
    return operations[:limite] if limite else operations
