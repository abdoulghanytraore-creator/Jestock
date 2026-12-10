"""Calculs affichés sur l'accueil, la caisse, les bilans et les fiches clients."""
from datetime import date
from decimal import Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Q, Sum
from django.db.models.functions import Lower
from django.utils.formats import date_format

from . import periodes
from .models import (
    ESPECES, MOBILE_MONEY, MODES_PAIEMENT, VIREMENT, Commande, LigneCommande,
    MouvementIngredient, MouvementStock,
)
from .templatetags.jestock import montant, qte

ZERO = Decimal('0')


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


# --- Argent disponible ------------------------------------------------------

def soldes(commerce):
    """Argent disponible par moyen de paiement : initial + encaissements − sorties."""
    initiaux = {
        ESPECES: commerce.fond_de_caisse,
        MOBILE_MONEY: commerce.solde_initial_mobile,
        VIREMENT: commerce.solde_initial_virement,
    }
    resultat = []
    for mode, libelle in MODES_PAIEMENT:
        entrees = _somme(
            ventes_valides(commerce).filter(statut_paiement=Commande.PAYEE, mode_paiement=mode), 'total',
        )
        depenses = _somme(commerce.depenses.filter(mode_paiement=mode), 'montant')
        stock = _somme(
            commerce.mouvements.filter(type=MouvementStock.APPROVISIONNEMENT, mode_paiement=mode),
            _decimal(F('quantite') * F('prix_unitaire')),
        )
        ingredients = _somme(
            commerce.mouvements_ingredients.filter(type=MouvementIngredient.ACHAT, mode_paiement=mode),
            'montant',
        )
        sorties = depenses + stock + ingredients
        resultat.append({
            'mode': mode, 'libelle': libelle, 'initial': initiaux[mode],
            'entrees': entrees, 'sorties': sorties,
            'solde': initiaux[mode] + entrees - sorties,
        })
    return resultat


def solde_caisse(commerce):
    """Total disponible, tous moyens de paiement confondus."""
    return sum((s['solde'] for s in soldes(commerce)), ZERO)


def encaissements(commerce, periode):
    """Argent reçu des clients pendant la période, par moyen de paiement."""
    payees = dans_periode(
        ventes_valides(commerce).filter(statut_paiement=Commande.PAYEE), 'date_paiement', periode,
    )
    totaux = dict(payees.values_list('mode_paiement').annotate(total=Sum('total')).order_by())
    return [
        {'mode': mode, 'libelle': libelle, 'montant': totaux.get(mode) or ZERO}
        for mode, libelle in MODES_PAIEMENT
    ]


# --- Bilans -----------------------------------------------------------------

def bilan(commerce, periode):
    """Chiffre d'affaires, dépenses et bénéfice estimé d'une période."""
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
        'cout': cout,
        'benefice': ventes - cout - total_depenses,
    }


def chiffre_affaires_mensuel(commerce, annee):
    """Ventes, dépenses et bénéfice de chacun des 12 mois d'une année."""
    mois = [
        {'numero': n, 'ventes': ZERO, 'nombre': 0, 'cout': ZERO, 'depenses': ZERO}
        for n in range(1, 13)
    ]
    commandes = ventes_valides(commerce).filter(date_commande__year=annee)
    for date_, total in commandes.values_list('date_commande', 'total'):
        mois[date_.month - 1]['ventes'] += total
        mois[date_.month - 1]['nombre'] += 1
    lignes = LigneCommande.objects.filter(commande__in=commandes)
    for date_, quantite, cout in lignes.values_list('commande__date_commande', 'quantite', 'cout_unitaire'):
        mois[date_.month - 1]['cout'] += quantite * cout
    for date_, somme in commerce.depenses.filter(date__year=annee).values_list('date', 'montant'):
        mois[date_.month - 1]['depenses'] += somme
    for m in mois:
        m['benefice'] = m['ventes'] - m['cout'] - m['depenses']
        m['nom'] = date_format(date(annee, m['numero'], 1), 'F').capitalize()
    return mois


def _lignes_vendues(commerce, periode):
    lignes = LigneCommande.objects.filter(commande__commerce=commerce, commande__annulee=False)
    return dans_periode(lignes, 'commande__date_commande', periode)


def ventes_par_categorie(commerce, periode):
    groupes = _lignes_vendues(commerce, periode).values('categorie').annotate(
        total=Sum(_decimal(F('quantite') * F('prix_unitaire'))),
    ).order_by('-total')
    ensemble = sum((g['total'] for g in groupes), ZERO)
    return [
        {
            'nom': g['categorie'],
            'montant': g['total'],
            'pourcentage': int(round(g['total'] * 100 / ensemble)) if ensemble else 0,
        }
        for g in groupes
    ]


def ventes_par_produit(commerce, periode, limite=None):
    groupes = _lignes_vendues(commerce, periode).values('nom_produit', 'unite').annotate(
        vendus=Sum('quantite'),
        revenu=Sum(_decimal(F('quantite') * F('prix_unitaire'))),
    ).order_by('-vendus', '-revenu')
    return list(groupes[:limite] if limite else groupes)


def depenses_par_categorie(commerce, periode):
    depenses = dans_periode(commerce.depenses.all(), 'date', periode)
    return list(depenses.values('categorie').annotate(total=Sum('montant')).order_by('-total'))


def achats(commerce, periode):
    """Achats de marchandises et d'ingrédients de la période."""
    libelles = dict(MODES_PAIEMENT)
    resultat = []
    stock = dans_periode(
        commerce.mouvements.filter(type=MouvementStock.APPROVISIONNEMENT), 'date', periode,
    )
    for m in stock:
        resultat.append({
            'date': m.date, 'designation': m.nom_produit, 'quantite': f"{m.quantite} {m.unite}",
            'mode': libelles.get(m.mode_paiement, 'Pas encore payé'), 'montant': m.montant,
        })
    ingredients = dans_periode(
        commerce.mouvements_ingredients.filter(type=MouvementIngredient.ACHAT), 'date', periode,
    )
    for m in ingredients:
        resultat.append({
            'date': m.date, 'designation': m.nom_ingredient, 'quantite': f"{qte(m.quantite)} {m.unite}",
            'mode': libelles.get(m.mode_paiement, 'Pas encore payé'), 'montant': m.montant,
        })
    resultat.sort(key=lambda a: a['date'])
    return resultat


# --- Clients ----------------------------------------------------------------

def clients_avec_totaux(commerce):
    valide = Q(commandes__annulee=False)
    clients = commerce.clients.annotate(
        nb_commandes=Count('commandes', filter=valide),
        total=Sum('commandes__total', filter=valide),
        reste_du=Sum('commandes__total', filter=valide & Q(commandes__statut_paiement=Commande.AVOIR)),
        derniere_commande=Max('commandes__date_commande', filter=valide),
    ).order_by(Lower('nom'))
    return list(clients)


def totaux_commandes(commandes):
    """Totaux d'une liste de commandes non annulées."""
    total = sum((c.total for c in commandes), ZERO)
    du = sum((c.total for c in commandes if c.statut_paiement == Commande.AVOIR), ZERO)
    return {'nombre': len(commandes), 'total': total, 'paye': total - du, 'du': du}


def regrouper_commandes(commandes, type_):
    """Découpe des commandes par semaine ou par mois, du plus récent au plus ancien."""
    groupes = {}
    for commande in commandes:
        periode = periodes.creer(type_, commande.date_commande)
        groupes.setdefault(periode, []).append(commande)
    return [
        {'periode': periode, **totaux_commandes(liste)}
        for periode, liste in sorted(groupes.items(), key=lambda g: g[0].debut, reverse=True)
    ]


# --- Journal ----------------------------------------------------------------

def operations(commerce, periode=None, limite=None):
    """Journal unique des ventes, mouvements de stock et dépenses, du plus récent au plus ancien."""
    commandes = dans_periode(ventes_valides(commerce), 'date_commande', periode).prefetch_related('lignes')
    mouvements = dans_periode(commerce.mouvements.select_related('fournisseur'), 'date', periode)
    ingredients = dans_periode(commerce.mouvements_ingredients.all(), 'date', periode)
    depenses = dans_periode(commerce.depenses.all(), 'date', periode)
    if limite:
        commandes = commandes.order_by('-date_commande', '-cree_le')[:limite]
        mouvements = mouvements.order_by('-date', '-cree_le')[:limite]
        ingredients = ingredients.order_by('-date', '-cree_le')[:limite]
        depenses = depenses.order_by('-date', '-cree_le')[:limite]

    devise = commerce.devise
    journal = []

    for commande in commandes:
        articles = ', '.join(f"{l.quantite} × {l.nom_produit}" for l in commande.lignes.all())
        credit = commande.statut_paiement == Commande.AVOIR
        journal.append({
            'date': commande.date_commande,
            'cree_le': commande.cree_le,
            'type': 'Vente',
            'description': f"{commande.reference} · {commande.nom_client}"
                           + (' (en avoir)' if credit else '') + (f" : {articles}" if articles else ''),
            'impact': f"+{montant(commande.total, devise)}",
            'ton': 'success',
        })

    for mouvement in mouvements:
        description = f"{mouvement.get_type_display()} : {mouvement.nom_produit}"
        if mouvement.type == MouvementStock.APPROVISIONNEMENT and mouvement.fournisseur:
            description += f" ({mouvement.fournisseur.nom})"
        journal.append({
            'date': mouvement.date,
            'cree_le': mouvement.cree_le,
            'type': 'Stock',
            'description': description,
            'impact': f"{mouvement.quantite:+d} {mouvement.unite}",
            'ton': 'neutre',
        })

    for mouvement in ingredients:
        signe = '+' if mouvement.quantite > 0 else ''
        journal.append({
            'date': mouvement.date,
            'cree_le': mouvement.cree_le,
            'type': 'Stock',
            'description': f"{mouvement.get_type_display()} : {mouvement.nom_ingredient}",
            'impact': f"{signe}{qte(mouvement.quantite)} {mouvement.unite}",
            'ton': 'neutre',
        })

    for depense in depenses:
        journal.append({
            'date': depense.date,
            'cree_le': depense.cree_le,
            'type': 'Dépense',
            'description': f"{depense.reference} · {depense.libelle}",
            'impact': f"-{montant(depense.montant, devise)}",
            'ton': 'danger',
        })

    journal.sort(key=lambda o: (o['date'], o['cree_le']), reverse=True)
    for operation in journal:
        operation['date_affichee'] = date_format(operation['date'], 'd/m/Y')
    return journal[:limite] if limite else journal
