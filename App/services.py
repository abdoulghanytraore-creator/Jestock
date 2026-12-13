"""Opérations qui modifient plusieurs tables à la fois (toujours dans une transaction)."""
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .forms import QUANTITE_MAX, client_par_nom, fournisseur_par_nom
from .models import (
    Commande, Compteur, Ingredient, LigneCommande, MouvementIngredient, MouvementStock, Produit,
)
from .templatetags.jestock import qte

TOTAL_MAX = Decimal('999999999999')
MILLIEME = Decimal('0.001')


class OperationImpossible(Exception):
    """Erreur métier dont le message peut être montré à l'utilisateur."""


# --- Mouvements ---------------------------------------------------------------

def _mouvement(produit, type_, quantite, **champs):
    """Note un mouvement ; `produit.quantite` doit déjà contenir le nouveau stock."""
    champs.setdefault('prix_unitaire', produit.prix_achat)
    champs.setdefault('fournisseur', produit.fournisseur)
    return MouvementStock.objects.create(
        commerce_id=produit.commerce_id, produit=produit, nom_produit=produit.nom,
        unite=produit.unite, type=type_, quantite=quantite, stock_apres=produit.quantite, **champs,
    )


def _mouvement_matiere(matiere, type_, quantite, **champs):
    return MouvementIngredient.objects.create(
        commerce_id=matiere.commerce_id, ingredient=matiere, nom_ingredient=matiere.nom,
        unite=matiere.unite, type=type_, quantite=quantite, stock_apres=matiere.quantite, **champs,
    )


# --- Articles -----------------------------------------------------------------

def lire_recette(commerce, ids, quantites, unites):
    """Valide les lignes de recette saisies pour un produit (quantités pour une unité)."""
    if not len(ids) == len(quantites) == len(unites):
        raise OperationImpossible('Lignes de recette incomplètes.')
    matieres = {str(m.pk): m for m in commerce.ingredients.all()}
    lignes = {}
    for identifiant, texte, unite in zip(ids, quantites, unites):
        if not identifiant:
            continue
        matiere = matieres.get(identifiant)
        if matiere is None:
            raise OperationImpossible("Une des matières premières choisies n'existe pas.")
        try:
            quantite = Decimal(texte.replace(',', '.'))
        except InvalidOperation:
            raise OperationImpossible(f'Quantité non valide pour {matiere.nom}.')
        if not quantite.is_finite() or not Decimal('0') < quantite <= QUANTITE_MAX:
            raise OperationImpossible(f'La quantité de {matiere.nom} doit être supérieure à zéro.')
        if unite not in matiere.unites_compatibles:
            raise OperationImpossible(f"L'unité « {unite} » ne convient pas pour {matiere.nom}.")
        if matiere.pk in lignes:
            raise OperationImpossible(f'{matiere.nom} figure deux fois dans la recette.')
        lignes[matiere.pk] = (matiere, quantite.quantize(Decimal('0.0001')), unite)
    return list(lignes.values())


def _enregistrer_recette(produit, lignes):
    produit.recette.all().delete()
    for matiere, quantite, unite in lignes:
        produit.recette.create(ingredient=matiere, quantite=quantite, unite=unite)


@transaction.atomic
def creer_produit(formulaire, recette=()):
    produit = formulaire.save(commit=False)
    produit.commerce = formulaire.commerce
    produit.fournisseur = fournisseur_par_nom(formulaire.commerce, formulaire.cleaned_data['fournisseur_nom'])
    produit.save()
    _enregistrer_recette(produit, recette)
    if produit.quantite:
        _mouvement(produit, MouvementStock.INITIAL, produit.quantite, observation="Création de l'article")
    return produit


@transaction.atomic
def modifier_produit(formulaire, quantite_affichee, recette=()):
    """Enregistre les modifications d'un produit.

    La quantité est appliquée comme un écart par rapport à ce que l'utilisateur
    voyait, pour ne pas effacer une vente enregistrée entre-temps.
    """
    actuel = Produit.objects.select_for_update().get(pk=formulaire.instance.pk)
    produit = formulaire.save(commit=False)
    ecart = formulaire.cleaned_data['quantite'] - quantite_affichee
    if actuel.quantite + ecart < 0:
        raise OperationImpossible(f"Le stock a changé entre-temps (il reste {actuel.quantite}). Rechargez la page.")
    produit.quantite = actuel.quantite + ecart
    produit.code = produit.code or actuel.code
    produit.fournisseur = fournisseur_par_nom(formulaire.commerce, formulaire.cleaned_data['fournisseur_nom'])
    produit.save()
    _enregistrer_recette(produit, recette)
    if ecart:
        _mouvement(produit, MouvementStock.AJUSTEMENT, ecart, observation='Correction de la fiche article')
    return produit


@transaction.atomic
def creer_matiere(formulaire):
    matiere = formulaire.save(commit=False)
    matiere.commerce = formulaire.commerce
    matiere.fournisseur = fournisseur_par_nom(formulaire.commerce, formulaire.cleaned_data['fournisseur_nom'])
    matiere.save()
    if matiere.quantite:
        _mouvement_matiere(matiere, MouvementIngredient.INITIAL, matiere.quantite, observation="Création de l'article")
    return matiere


@transaction.atomic
def modifier_matiere(formulaire, quantite_affichee):
    actuel = Ingredient.objects.select_for_update().get(pk=formulaire.instance.pk)
    ecart = formulaire.cleaned_data['quantite'] - quantite_affichee
    if actuel.quantite + ecart < 0:
        raise OperationImpossible(f"Le stock a changé entre-temps (il reste {qte(actuel.quantite)}). Rechargez la page.")
    matiere = formulaire.save(commit=False)
    matiere.quantite = actuel.quantite + ecart
    matiere.code = matiere.code or actuel.code
    matiere.fournisseur = fournisseur_par_nom(formulaire.commerce, formulaire.cleaned_data['fournisseur_nom'])
    matiere.save()
    if ecart:
        _mouvement_matiere(matiere, MouvementIngredient.AJUSTEMENT, ecart, observation='Correction de la fiche article')
    return matiere


# --- Approvisionnement : fabrication ou achat --------------------------------

def _fabriquer(produit, quantite, date, observation):
    """Retire les matières premières de la recette ; refuse tout s'il en manque une."""
    lignes = list(produit.recette.all())
    matieres = {
        m.pk: m for m in Ingredient.objects.select_for_update().filter(pk__in=[l.ingredient_id for l in lignes])
    }
    besoins, manques = {}, []
    for ligne in lignes:
        matiere = matieres[ligne.ingredient_id]
        ligne.ingredient = matiere
        besoin = ligne.besoin(quantite)
        if besoin is None:
            manques.append(f'{matiere.nom} (unités incompatibles : corrigez la recette)')
        elif besoin > matiere.quantite:
            manques.append(f'{matiere.nom} (manque {qte(besoin - matiere.quantite)} {matiere.unite})')
        besoins[matiere.pk] = besoin
    if manques:
        raise OperationImpossible(
            'Stock de matières premières insuffisant : ' + ', '.join(manques) + '. Opération annulée.'
        )
    motif = f'Consommé pour fabrication de {quantite} {produit.nom}'
    for matiere in matieres.values():
        matiere.quantite -= besoins[matiere.pk]
        matiere.save(update_fields=['quantite'])
        _mouvement_matiere(
            matiere, MouvementIngredient.FABRICATION, -besoins[matiere.pk], date=date,
            observation=motif + (f' — {observation}' if observation else ''),
        )


@transaction.atomic
def entrer_produit(commerce, donnees):
    """Entrée en stock d'un produit : fabrication s'il a une recette, sinon achat."""
    produit = Produit.objects.select_for_update().get(pk=donnees['produit'].pk, commerce=commerce)
    quantite, date, observation = donnees['quantite'], donnees['date'], donnees['observation']
    fabrication = produit.recette.exists()
    if fabrication:
        _fabriquer(produit, quantite, date, observation)
        produit.quantite += quantite
        produit.save(update_fields=['quantite'])
        _mouvement(
            produit, MouvementStock.FABRICATION, quantite, date=date, fournisseur=None,
            prix_unitaire=produit.cout_de_revient(), observation=observation,
        )
    else:
        prix = donnees['prix_achat']
        produit.quantite += quantite
        if prix is not None:
            produit.prix_achat = prix
        if donnees['fournisseur_nom']:
            produit.fournisseur = fournisseur_par_nom(commerce, donnees['fournisseur_nom'])
        produit.save(update_fields=['quantite', 'prix_achat', 'fournisseur'])
        _mouvement(
            produit, MouvementStock.APPROVISIONNEMENT, quantite, date=date, observation=observation,
            prix_unitaire=prix or 0, mode_paiement=donnees['mode_paiement'] if prix else '',
        )
    return produit, fabrication


@transaction.atomic
def acheter_matiere(commerce, donnees):
    matiere = Ingredient.objects.select_for_update().get(pk=donnees['matiere'].pk, commerce=commerce)
    quantite, prix = donnees['quantite'], donnees['prix_unitaire']
    fournisseur = fournisseur_par_nom(commerce, donnees['fournisseur_nom'])
    matiere.quantite += quantite
    if prix:
        matiere.prix_unitaire = prix
    matiere.fournisseur = fournisseur
    matiere.save(update_fields=['quantite', 'prix_unitaire', 'fournisseur'])
    _mouvement_matiere(
        matiere, MouvementIngredient.ACHAT, quantite, montant=(quantite * prix).quantize(Decimal('0.01')),
        date=donnees['date'], mode_paiement=donnees['mode_paiement'], observation=donnees['observation'],
        fournisseur=fournisseur,
    )
    return matiere


# --- Inventaire ---------------------------------------------------------------

@transaction.atomic
def valider_inventaire(commerce, saisies):
    """Régularise le stock d'après les quantités comptées.

    `saisies` : liste de (type, pk, quantité affichée, quantité comptée).
    Renvoie le nombre d'ajustements.
    """
    motif = f"Inventaire physique du {timezone.localdate():%d/%m/%Y}"
    ajustements = 0
    for type_, pk, affiche, compte in saisies:
        ecart = compte - affiche
        if not ecart:
            continue
        modele = Produit if type_ == 'produit' else Ingredient
        article = modele.objects.select_for_update().filter(pk=pk, commerce=commerce).first()
        if article is None:
            continue
        if article.quantite + ecart < 0:
            raise OperationImpossible(f'Le stock de {article.nom} a changé entre-temps. Rechargez la page.')
        detail = f"{motif} (théorique : {qte(affiche)} → compté : {qte(compte)})"
        if type_ == 'produit':
            article.quantite += int(ecart)
            article.save(update_fields=['quantite'])
            _mouvement(article, MouvementStock.AJUSTEMENT, int(ecart), observation=detail)
        else:
            article.quantite += ecart
            article.save(update_fields=['quantite'])
            _mouvement_matiere(article, MouvementIngredient.AJUSTEMENT, ecart, observation=detail)
        ajustements += 1
    return ajustements


# --- Commandes ----------------------------------------------------------------

def lire_lignes(commerce, ids, quantites, prix):
    """Valide les lignes d'une commande et regroupe les doublons de même prix."""
    if not len(ids) == len(quantites) == len(prix):
        raise OperationImpossible('Lignes de commande incomplètes.')
    demandes = {}
    for identifiant, texte, texte_prix in zip(ids, quantites, prix):
        if not identifiant:
            continue
        try:
            cle, quantite = int(identifiant), int(texte)
            montant = Decimal(texte_prix.replace(',', '.')) if texte_prix.strip() else None
        except (ValueError, InvalidOperation):
            raise OperationImpossible('Produit, quantité ou prix non valide.')
        if not 1 <= quantite <= QUANTITE_MAX:
            raise OperationImpossible('Chaque quantité doit être au moins égale à 1.')
        if montant is not None and (not montant.is_finite() or not 0 <= montant <= Decimal('9999999999')):
            raise OperationImpossible('Un prix unitaire n’est pas valide.')
        if montant is not None:
            montant = montant.quantize(Decimal('0.01'))
        demandes[cle, montant] = demandes.get((cle, montant), 0) + quantite
    if not demandes:
        raise OperationImpossible('Ajoutez au moins un produit à la commande.')

    produits = {p.pk: p for p in commerce.produits.filter(pk__in=[cle for cle, _ in demandes])}
    if any(cle not in produits for cle, _ in demandes):
        raise OperationImpossible("Un des produits choisis n'existe pas.")
    return [
        (produits[cle], quantite, produits[cle].prix_vente if montant is None else montant)
        for (cle, montant), quantite in demandes.items()
    ]


def _ajuster_stock(commande, avant, apres, produits):
    """Sort ou remet en stock la différence entre les anciennes et les nouvelles quantités."""
    for pk in sorted(set(avant) | set(apres)):
        ecart = apres.get(pk, 0) - avant.get(pk, 0)  # positif = à sortir
        if not ecart:
            continue
        base = Produit.objects.filter(pk=pk)
        if ecart > 0:
            # Décrément conditionnel : échoue si le stock est insuffisant au moment de l'écriture
            if not base.filter(quantite__gte=ecart).update(quantite=F('quantite') - ecart):
                produit = base.get()
                raise OperationImpossible(
                    f"Stock insuffisant pour {produit.nom} : {produit.quantite} {produit.unite} disponible(s)."
                )
        else:
            base.update(quantite=F('quantite') - ecart)
        produit = base.get()
        _mouvement(
            produit, MouvementStock.VENTE if ecart > 0 else MouvementStock.RETOUR, -ecart,
            date=commande.date_commande if ecart > 0 and not avant else timezone.localdate(),
            fournisseur=None, prix_unitaire=produits.get(pk, produit).prix_vente,
            observation=f'Commande {commande.reference}',
        )


def _quantites_par_produit(lignes):
    total = {}
    for pk, quantite in lignes:
        if pk:
            total[pk] = total.get(pk, 0) + quantite
    return total


@transaction.atomic
def enregistrer_commande(commerce, donnees, lignes, commande=None):
    """Crée une commande, ou modifie `commande`, en tenant le stock à jour."""
    anciennes = []
    if commande is not None:
        commande = Commande.objects.select_for_update().get(pk=commande.pk, commerce=commerce, annulee=False)
        anciennes = list(commande.lignes.all())
    # Les articles dont le produit a été supprimé ne sont pas dans le formulaire : on les garde
    conservees = [l for l in anciennes if not l.produit_id]

    total = sum((prix * quantite for _, quantite, prix in lignes), Decimal('0'))
    total += sum((l.montant for l in conservees), Decimal('0'))
    if total > TOTAL_MAX:
        raise OperationImpossible('Le montant de la commande est trop élevé.')

    client = client_par_nom(commerce, donnees['nom_client'], donnees.get('telephone_client', ''))
    payee = donnees['statut_paiement'] == Commande.PAYEE
    if not payee:
        date_paiement = None
    elif commande is None:
        date_paiement = donnees['date_commande']
    else:
        date_paiement = commande.date_paiement or timezone.localdate()

    valeurs = dict(
        client=client, nom_client=client.nom, date_commande=donnees['date_commande'],
        statut_paiement=donnees['statut_paiement'], mode_paiement=donnees['mode_paiement'],
        date_paiement=date_paiement, total=total,
    )
    if commande is None:
        commande = Commande.objects.create(
            commerce=commerce, reference=f"CMD-{Compteur.suivant(commerce.pk, 'commande'):04d}", **valeurs,
        )
    else:
        for nom, valeur in valeurs.items():
            setattr(commande, nom, valeur)
        commande.save()

    avant = _quantites_par_produit((l.produit_id, l.quantite) for l in anciennes)
    apres = _quantites_par_produit((p.pk, q) for p, q, _ in lignes)
    _ajuster_stock(commande, avant, apres, {p.pk: p for p, _, _ in lignes})

    # Le coût d'une ligne déjà vendue ne change pas quand on modifie la commande
    couts = {l.produit_id: l.cout_unitaire for l in anciennes if l.produit_id}
    commande.lignes.filter(produit__isnull=False).delete()
    for produit, quantite, prix in lignes:
        LigneCommande.objects.create(
            commande=commande, produit=produit, nom_produit=produit.nom, categorie=produit.categorie,
            unite=produit.unite, quantite=quantite, prix_unitaire=prix,
            cout_unitaire=couts.get(produit.pk, produit.cout_de_revient()),
        )
    return commande


def definir_livraison(commande, livree, date=None):
    return bool(Commande.objects.filter(pk=commande.pk, annulee=False).update(
        livree=livree, date_livraison=(date or timezone.localdate()) if livree else None,
    ))


@transaction.atomic
def annuler_commande(commande):
    """Annule la commande et remet les articles en stock (une seule fois)."""
    if not Commande.objects.filter(pk=commande.pk, annulee=False).update(annulee=True):
        return False
    avant = _quantites_par_produit((l.produit_id, l.quantite) for l in commande.lignes.all())
    _ajuster_stock(commande, avant, {}, {})
    return True
