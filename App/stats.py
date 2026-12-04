"""Calculs affichés sur l'accueil, la caisse et l'historique."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Sum
from django.utils import timezone
from django.utils.formats import date_format

from .models import Commande, Depense, LigneCommande, MouvementStock
from .templatetags.jestock import montant

ZERO = Decimal('0')
PERIODES = {'today': "Aujourd'hui", 'week': 'Cette semaine', 'month': 'Ce mois'}


def _decimal(expression):
    return ExpressionWrapper(expression, output_field=DecimalField(max_digits=20, decimal_places=2))


def _somme(queryset, expression):
    return queryset.aggregate(total=Sum(expression))['total'] or ZERO


def debut_periode(periode):
    aujourdhui = timezone.localdate()
    if periode == 'today':
        return aujourdhui
    if periode == 'week':
        return aujourdhui - timedelta(days=aujourdhui.weekday())
    return aujourdhui.replace(day=1)


def ventes_valides(commerce):
    return commerce.commandes.filter(annulee=False)


def total_encaisse(commerce):
    return _somme(ventes_valides(commerce).filter(statut_paiement=Commande.PAYEE), 'total')


def solde_caisse(commerce):
    """Fond initial + commandes payées − sorties en espèces (dépenses et achats)."""
    depenses = _somme(commerce.depenses.filter(mode_paiement=Depense.ESPECES), 'montant')
    achats = _somme(
        commerce.mouvements.filter(type=MouvementStock.APPROVISIONNEMENT, paye_en_caisse=True),
        _decimal(F('quantite') * F('prix_unitaire')),
    )
    return commerce.fond_de_caisse + total_encaisse(commerce) - depenses - achats


def bilan(commerce, debut):
    """Ventes, dépenses et bénéfice estimé depuis la date donnée."""
    commandes = ventes_valides(commerce).filter(date_commande__gte=debut)
    resume = commandes.aggregate(total=Sum('total'), nombre=Count('pk'))
    depenses = commerce.depenses.filter(date__gte=debut)
    total_depenses = _somme(depenses, 'montant')
    cout = _somme(
        LigneCommande.objects.filter(commande__in=commandes),
        _decimal(F('quantite') * F('cout_unitaire')),
    )
    ventes = resume['total'] or ZERO
    return {
        'ventes': ventes,
        'nombre_ventes': resume['nombre'],
        'depenses': total_depenses,
        'nombre_depenses': depenses.count(),
        'cout': cout,
        'benefice': ventes - cout - total_depenses,
    }


def ventes_par_categorie(commerce, debut):
    lignes = LigneCommande.objects.filter(
        commande__commerce=commerce, commande__annulee=False, commande__date_commande__gte=debut,
    )
    groupes = lignes.values('categorie').annotate(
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


def meilleurs_produits(commerce, debut, limite=5):
    lignes = LigneCommande.objects.filter(
        commande__commerce=commerce, commande__annulee=False, commande__date_commande__gte=debut,
    )
    return list(
        lignes.values('nom_produit', 'unite').annotate(
            vendus=Sum('quantite'),
            revenu=Sum(_decimal(F('quantite') * F('prix_unitaire'))),
        ).order_by('-vendus', '-revenu')[:limite]
    )


def operations(commerce, debut=None, limite=None):
    """Journal unique des ventes, mouvements de stock et dépenses, du plus récent au plus ancien."""
    commandes = ventes_valides(commerce).prefetch_related('lignes')
    mouvements = commerce.mouvements.select_related('fournisseur')
    depenses = commerce.depenses.all()
    if debut:
        commandes = commandes.filter(date_commande__gte=debut)
        mouvements = mouvements.filter(date__gte=debut)
        depenses = depenses.filter(date__gte=debut)
    if limite:
        commandes = commandes.order_by('-date_commande', '-cree_le')[:limite]
        mouvements = mouvements.order_by('-date', '-cree_le')[:limite]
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
