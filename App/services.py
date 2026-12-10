"""Opérations qui modifient plusieurs tables à la fois (toujours dans une transaction)."""
from decimal import Decimal

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .forms import QUANTITE_MAX, client_par_nom, fournisseur_par_nom
from .models import (
    Commande, Compteur, Consommation, Ingredient, LigneCommande, MouvementIngredient,
    MouvementStock, Produit,
)
from .templatetags.jestock import qte

TOTAL_MAX = Decimal('999999999999')
MILLIEME = Decimal('0.001')


class OperationImpossible(Exception):
    """Erreur métier dont le message peut être montré à l'utilisateur."""


# --- Produits vendus --------------------------------------------------------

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
    produit = formulaire.save(commit=False)
    ecart = 0
    if not produit.fabrique:
        ecart = formulaire.cleaned_data['quantite'] - quantite_affichee
        if actuel.quantite + ecart < 0:
            raise OperationImpossible(
                f"Le stock a changé entre-temps (il reste {actuel.quantite}). Rechargez la page."
            )
        produit.quantite = actuel.quantite + ecart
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
        observation=donnees['observation'], mode_paiement=donnees['mode_paiement'],
    )
    return produit


# --- Ingrédients ------------------------------------------------------------

def _mouvement_ingredient(ingredient, type_, quantite, **champs):
    return MouvementIngredient.objects.create(
        commerce_id=ingredient.commerce_id, ingredient=ingredient, nom_ingredient=ingredient.nom,
        unite=ingredient.unite, type=type_, quantite=quantite, **champs,
    )


@transaction.atomic
def creer_ingredient(formulaire):
    ingredient = formulaire.save(commit=False)
    ingredient.commerce = formulaire.commerce
    ingredient.save()
    if ingredient.quantite:
        _mouvement_ingredient(ingredient, MouvementIngredient.INITIAL, ingredient.quantite)
    return ingredient


@transaction.atomic
def modifier_ingredient(formulaire, quantite_affichee):
    actuel = Ingredient.objects.select_for_update().get(pk=formulaire.instance.pk)
    ecart = formulaire.cleaned_data['quantite'] - quantite_affichee
    if actuel.quantite + ecart < 0:
        raise OperationImpossible(
            f"Le stock a changé entre-temps (il reste {qte(actuel.quantite)}). Rechargez la page."
        )
    ingredient = formulaire.save(commit=False)
    ingredient.quantite = actuel.quantite + ecart
    ingredient.save()
    if ecart:
        _mouvement_ingredient(ingredient, MouvementIngredient.AJUSTEMENT, ecart)
    return ingredient


@transaction.atomic
def acheter_ingredient(commerce, donnees):
    ingredient = Ingredient.objects.select_for_update().get(pk=donnees['ingredient'].pk, commerce=commerce)
    quantite, total = donnees['quantite'], donnees['montant_total']
    ingredient.quantite += quantite
    ingredient.prix_unitaire = (total / quantite).quantize(Decimal('0.0001'))
    ingredient.save(update_fields=['quantite', 'prix_unitaire'])
    _mouvement_ingredient(
        ingredient, MouvementIngredient.ACHAT, quantite, montant=total, date=donnees['date'],
        mode_paiement=donnees['mode_paiement'], observation=donnees['observation'],
    )
    return ingredient


# --- Commandes --------------------------------------------------------------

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


def _ingredients_necessaires(produit, quantite):
    """Quantité de chaque ingrédient pour fabriquer `quantite` unités."""
    if not produit.fabrique:
        return []
    return [
        (ligne.ingredient_id, (ligne.quantite * quantite / produit.rendement_recette).quantize(MILLIEME))
        for ligne in produit.recette.all()
    ]


def _retirer_ingredients(besoins):
    """Retire les ingrédients du stock, ou refuse tout s'il en manque un."""
    ingredients = {i.pk: i for i in Ingredient.objects.select_for_update().filter(pk__in=list(besoins))}
    manques = [
        f"{i.nom} (il faut {qte(besoins[i.pk])} {i.unite}, il reste {qte(i.quantite)})"
        for i in ingredients.values() if i.quantite < besoins[i.pk]
    ]
    if manques:
        raise OperationImpossible('Ingrédients insuffisants : ' + ' ; '.join(manques) + '.')
    for ingredient in ingredients.values():
        ingredient.quantite -= besoins[ingredient.pk]
        ingredient.save(update_fields=['quantite'])
    return ingredients


@transaction.atomic
def creer_commande(commerce, donnees, lignes):
    """Enregistre une vente et diminue le stock (produits revendus ou ingrédients)."""
    total = sum((produit.prix_vente * quantite for produit, quantite in lignes), Decimal('0'))
    if total > TOTAL_MAX:
        raise OperationImpossible('Le montant de la commande est trop élevé.')

    detail = [(p, q, _ingredients_necessaires(p, q), p.cout_de_revient()) for p, q in lignes]
    besoins = {}
    for _, _, necessaires, _ in detail:
        for ingredient_id, quantite in necessaires:
            besoins[ingredient_id] = besoins.get(ingredient_id, Decimal('0')) + quantite
    ingredients = _retirer_ingredients(besoins)

    payee = donnees['statut_paiement'] == Commande.PAYEE
    client = client_par_nom(commerce, donnees['nom_client'], donnees.get('telephone_client', ''))
    commande = Commande.objects.create(
        commerce=commerce,
        reference=f"CMD-{Compteur.suivant(commerce.pk, 'commande'):04d}",
        client=client,
        nom_client=client.nom,
        date_commande=donnees['date_commande'],
        statut_paiement=donnees['statut_paiement'],
        mode_paiement=donnees['mode_paiement'] if payee else '',
        date_paiement=donnees['date_commande'] if payee else None,
        total=total,
    )
    for produit, quantite, necessaires, cout in detail:
        if not produit.fabrique:
            # Décrément conditionnel : échoue si le stock est insuffisant au moment de l'écriture
            modifies = Produit.objects.filter(pk=produit.pk, quantite__gte=quantite).update(
                quantite=F('quantite') - quantite,
            )
            if not modifies:
                produit.refresh_from_db(fields=['quantite'])
                raise OperationImpossible(
                    f"Stock insuffisant pour {produit.nom} : {produit.quantite} {produit.unite} disponible(s)."
                )
        ligne = LigneCommande.objects.create(
            commande=commande, produit=produit, nom_produit=produit.nom,
            categorie=produit.categorie, unite=produit.unite, quantite=quantite,
            prix_unitaire=produit.prix_vente, cout_unitaire=cout, fabrique=produit.fabrique,
        )
        for ingredient_id, utilise in necessaires:
            ingredient = ingredients[ingredient_id]
            Consommation.objects.create(
                ligne=ligne, ingredient=ingredient, nom_ingredient=ingredient.nom,
                unite=ingredient.unite, quantite=utilise,
            )
    # Produits fabriqués vendus sans recette : rien n'a pu être déduit
    commande.sans_recette = [p.nom for p, _, necessaires, _ in detail if p.fabrique and not necessaires]
    return commande


def marquer_payee(commande, mode):
    return bool(Commande.objects.filter(
        pk=commande.pk, annulee=False, statut_paiement=Commande.AVOIR,
    ).update(statut_paiement=Commande.PAYEE, date_paiement=timezone.localdate(), mode_paiement=mode))


def marquer_livree(commande):
    return bool(Commande.objects.filter(
        pk=commande.pk, annulee=False, livree=False,
    ).update(livree=True, date_livraison=timezone.localdate()))


@transaction.atomic
def annuler_commande(commande):
    """Annule la commande et remet les articles et ingrédients en stock (une seule fois)."""
    if not Commande.objects.filter(pk=commande.pk, annulee=False).update(annulee=True):
        return False
    for ligne in commande.lignes.prefetch_related('consommations'):
        if ligne.produit_id and not ligne.fabrique:
            Produit.objects.filter(pk=ligne.produit_id).update(quantite=F('quantite') + ligne.quantite)
        for consommation in ligne.consommations.all():
            if consommation.ingredient_id:
                ingredient = Ingredient.objects.select_for_update().get(pk=consommation.ingredient_id)
                ingredient.quantite += consommation.quantite
                ingredient.save(update_fields=['quantite'])
    return True
