"""Opérations qui modifient plusieurs tables à la fois (toujours dans une transaction)."""
from decimal import Decimal

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .forms import QUANTITE_MAX, fournisseur_par_nom
from .models import Commande, Compteur, LigneCommande, MouvementStock, Produit

TOTAL_MAX = Decimal('999999999999')


class OperationImpossible(Exception):
    """Erreur métier dont le message peut être montré à l'utilisateur."""


def _mouvement(produit, type_, quantite, **champs):
    champs.setdefault('prix_unitaire', produit.prix_achat)
    champs.setdefault('fournisseur', produit.fournisseur)
    return MouvementStock.objects.create(
        commerce_id=produit.commerce_id, produit=produit, nom_produit=produit.nom,
        unite=produit.unite, type=type_, quantite=quantite, **champs,
    )


@transaction.atomic
def creer_produit(formulaire):
    produit = formulaire.save(commit=False)
    produit.commerce = formulaire.commerce
    produit.fournisseur = fournisseur_par_nom(formulaire.commerce, formulaire.cleaned_data['fournisseur_nom'])
    produit.save()
    if produit.quantite:
        _mouvement(produit, MouvementStock.INITIAL, produit.quantite)
    return produit


@transaction.atomic
def modifier_produit(formulaire, quantite_affichee):
    """Enregistre les modifications d'un produit.

    La quantité est appliquée comme un écart par rapport à ce que l'utilisateur
    voyait, pour ne pas effacer une vente enregistrée entre-temps.
    """
    actuel = Produit.objects.select_for_update().get(pk=formulaire.instance.pk)
    ecart = formulaire.cleaned_data['quantite'] - quantite_affichee
    nouvelle_quantite = actuel.quantite + ecart
    if nouvelle_quantite < 0:
        raise OperationImpossible(
            f"Le stock a changé entre-temps (il reste {actuel.quantite}). Rechargez la page."
        )
    produit = formulaire.save(commit=False)
    produit.quantite = nouvelle_quantite
    produit.fournisseur = fournisseur_par_nom(formulaire.commerce, formulaire.cleaned_data['fournisseur_nom'])
    produit.save()
    if ecart:
        _mouvement(produit, MouvementStock.AJUSTEMENT, ecart)
    return produit


@transaction.atomic
def approvisionner(commerce, donnees):
    produit = Produit.objects.select_for_update().get(pk=donnees['produit'].pk, commerce=commerce)
    quantite = donnees['quantite']
    fournisseur = fournisseur_par_nom(commerce, donnees['fournisseur_nom'])
    produit.quantite += quantite
    produit.prix_achat = donnees['prix_achat']
    produit.fournisseur = fournisseur
    produit.save(update_fields=['quantite', 'prix_achat', 'fournisseur'])
    _mouvement(
        produit, MouvementStock.APPROVISIONNEMENT, quantite,
        prix_unitaire=donnees['prix_achat'], fournisseur=fournisseur, date=donnees['date'],
        observation=donnees['observation'], paye_en_caisse=donnees['paye_en_caisse'],
    )
    return produit


def lire_lignes(commerce, ids, quantites):
    """Valide les lignes d'une commande et regroupe les doublons."""
    demandes = {}
    if len(ids) != len(quantites):
        raise OperationImpossible('Lignes de commande incomplètes.')
    for identifiant, texte in zip(ids, quantites):
        if not identifiant:
            continue
        try:
            cle, quantite = int(identifiant), int(texte)
        except ValueError:
            raise OperationImpossible('Produit ou quantité non valide.')
        if not 1 <= quantite <= QUANTITE_MAX:
            raise OperationImpossible('Chaque quantité doit être au moins égale à 1.')
        demandes[cle] = demandes.get(cle, 0) + quantite
    if not demandes:
        raise OperationImpossible('Ajoutez au moins un produit à la commande.')

    produits = {p.pk: p for p in commerce.produits.filter(pk__in=list(demandes))}
    if len(produits) != len(demandes):
        raise OperationImpossible("Un des produits choisis n'existe pas.")
    return [(produits[cle], quantite) for cle, quantite in demandes.items()]


@transaction.atomic
def creer_commande(commerce, donnees, lignes):
    total = sum((produit.prix_vente * quantite for produit, quantite in lignes), Decimal('0'))
    if total > TOTAL_MAX:
        raise OperationImpossible('Le montant de la commande est trop élevé.')

    payee = donnees['statut_paiement'] == Commande.PAYEE
    commande = Commande.objects.create(
        commerce=commerce,
        reference=f"CMD-{Compteur.suivant(commerce.pk, 'commande'):04d}",
        nom_client=donnees['nom_client'],
        date_commande=donnees['date_commande'],
        statut_paiement=donnees['statut_paiement'],
        date_paiement=donnees['date_commande'] if payee else None,
        total=total,
    )
    for produit, quantite in lignes:
        # Décrément conditionnel : échoue si le stock est insuffisant au moment de l'écriture
        modifies = Produit.objects.filter(pk=produit.pk, quantite__gte=quantite).update(
            quantite=F('quantite') - quantite,
        )
        if not modifies:
            produit.refresh_from_db(fields=['quantite'])
            raise OperationImpossible(
                f"Stock insuffisant pour {produit.nom} : {produit.quantite} {produit.unite} disponible(s)."
            )
        LigneCommande.objects.create(
            commande=commande, produit=produit, nom_produit=produit.nom,
            categorie=produit.categorie, unite=produit.unite, quantite=quantite,
            prix_unitaire=produit.prix_vente, cout_unitaire=produit.prix_achat,
        )
    return commande


def marquer_payee(commande):
    return bool(Commande.objects.filter(
        pk=commande.pk, annulee=False, statut_paiement=Commande.AVOIR,
    ).update(statut_paiement=Commande.PAYEE, date_paiement=timezone.localdate()))


def marquer_livree(commande):
    return bool(Commande.objects.filter(
        pk=commande.pk, annulee=False, livree=False,
    ).update(livree=True, date_livraison=timezone.localdate()))


@transaction.atomic
def annuler_commande(commande):
    """Annule la commande et remet les articles en stock (une seule fois)."""
    if not Commande.objects.filter(pk=commande.pk, annulee=False).update(annulee=True):
        return False
    for ligne in commande.lignes.all():
        if ligne.produit_id:
            Produit.objects.filter(pk=ligne.produit_id).update(quantite=F('quantite') + ligne.quantite)
    return True
