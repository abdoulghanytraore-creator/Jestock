"""Gestion du stock : produits à vendre, matières premières, inventaire et mouvements."""
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import services, stats
from .forms import AchatMatiereForm, EntreeProduitForm, MatiereForm, ProduitForm, liste_erreurs
from .templatetags.jestock import qte
from .views import _contexte_modales, _echec, _retour, commerce_requis

ONGLETS = ['produits', 'matieres', 'inventaire', 'mouvements']


@commerce_requis
def stock(request):
    commerce = request.commerce
    produits = list(commerce.produits.select_related('fournisseur').prefetch_related('recette'))
    matieres = list(commerce.ingredients.select_related('fournisseur').prefetch_related('recettes'))
    # Pour filtrer les matières premières produit par produit
    for matiere in matieres:
        matiere.cles_produits = ''.join(f'|{l.produit_id}|' for l in matiere.recettes.all())

    alertes_produits = sum(p.statut != 'En stock' for p in produits)
    alertes_matieres = sum(m.statut != 'En stock' for m in matieres)
    onglet = request.GET.get('onglet')
    contexte = _contexte_modales(commerce)
    contexte.update({
        'onglet': onglet if onglet in ONGLETS else 'produits',
        'produits': produits,
        'matieres': matieres,
        'produits_avec_recette': sorted(
            (p for p in produits if p.recette.all()), key=lambda p: p.nom.casefold(),
        ),
        'categories_produits': sorted({p.categorie for p in produits}),
        'categories_matieres': sorted({m.categorie for m in matieres}),
        'alertes_produits': alertes_produits,
        'alertes_matieres': alertes_matieres,
        'ruptures': sum(a.statut == 'Rupture de stock' for a in produits + matieres),
        'mouvements': stats.mouvements(commerce),
        'types_mouvement': [
            'Stock initial', 'Approvisionnement matière première', 'Approvisionnement produit',
            'Fabrication / entrée produit fini', 'Vente produit fini', 'Retour en stock',
            "Ajustement d'inventaire",
        ],
    })
    return render(request, 'gestion.html', contexte)


def _quantite_affichee(request, defaut):
    try:
        valeur = Decimal(request.POST.get('quantite_affichee', ''))
    except InvalidOperation:
        return defaut
    return valeur if valeur.is_finite() else defaut


@require_POST
@commerce_requis
def article_enregistrer(request):
    """Ajoute ou modifie un article (le champ « id » est vide pour un ajout)."""
    commerce = request.commerce
    matiere = request.POST.get('type_stock') == 'matiere'
    identifiant = request.POST.get('id', '')
    objet = None
    if identifiant.isdigit():
        objet = get_object_or_404(commerce.ingredients if matiere else commerce.produits, pk=identifiant)
    quantite_avant = objet.quantite if objet else 0

    formulaire = (MatiereForm if matiere else ProduitForm)(request.POST, instance=objet, commerce=commerce)
    if not formulaire.is_valid():
        return _echec(request, 'modal-article', liste_erreurs(formulaire), 'produit')
    try:
        if matiere:
            if objet:
                article = services.modifier_matiere(formulaire, _quantite_affichee(request, quantite_avant))
            else:
                article = services.creer_matiere(formulaire)
        else:
            recette = services.lire_recette(
                commerce, request.POST.getlist('matiere_id'), request.POST.getlist('matiere_qte'),
                request.POST.getlist('matiere_unite'),
            )
            if objet:
                article = services.modifier_produit(
                    formulaire, int(_quantite_affichee(request, quantite_avant)), recette,
                )
            else:
                article = services.creer_produit(formulaire, recette)
    except services.OperationImpossible as erreur:
        return _echec(request, 'modal-article', [str(erreur)], 'produit')

    nature = 'Matière première' if matiere else 'Produit'
    action = 'mis à jour' if objet else 'enregistré'
    messages.success(request, f"{nature} « {article.nom} » ({article.code}) : {action}.")
    return redirect(_retour(request, 'produit'))


def _supprimer(request, manager, pk, nature, onglet):
    objet = get_object_or_404(manager, pk=pk)
    nom = objet.nom
    objet.delete()
    messages.success(request, f"{nature} « {nom} » supprimé(e). L'historique est conservé.")
    return redirect(f"{_retour(request, 'produit').split('?')[0]}?onglet={onglet}")


@require_POST
@commerce_requis
def produit_supprimer(request, pk):
    return _supprimer(request, request.commerce.produits, pk, 'Produit', 'produits')


@require_POST
@commerce_requis
def matiere_supprimer(request, pk):
    return _supprimer(request, request.commerce.ingredients, pk, 'Matière première', 'matieres')


@require_POST
@commerce_requis
def approvisionner(request):
    matiere = request.POST.get('type_stock') == 'matiere'
    formulaire = (AchatMatiereForm if matiere else EntreeProduitForm)(request.POST, commerce=request.commerce)
    if not formulaire.is_valid():
        return _echec(request, 'modal-restock', liste_erreurs(formulaire), 'produit')
    try:
        if matiere:
            article = services.acheter_matiere(request.commerce, formulaire.cleaned_data)
            texte = (f"Matière première « {article.nom} » approvisionnée : "
                     f"{qte(article.quantite)} {article.unite} en stock.")
        else:
            article, fabrication = services.entrer_produit(request.commerce, formulaire.cleaned_data)
            debut = 'Fabrication confirmée, matières premières déduites' if fabrication else 'Entrée enregistrée'
            texte = f"{debut} : {article.quantite} {article.unite} de {article.nom} en stock."
    except services.OperationImpossible as erreur:
        return _echec(request, 'modal-restock', [str(erreur)], 'produit')
    messages.success(request, texte)
    return redirect(_retour(request, 'produit'))


def _lire_comptages(donnees):
    """Champs « compte-<type>-<pk> » et « affiche-<type>-<pk> » du tableau d'inventaire."""
    saisies = []
    for cle, texte in donnees.items():
        if not cle.startswith('compte-'):
            continue
        _, type_, pk = cle.split('-', 2)
        compte = Decimal(texte.replace(',', '.'))
        affiche = Decimal(donnees.get(f'affiche-{type_}-{pk}', ''))
        if type_ not in ('produit', 'matiere') or not compte.is_finite() or not 0 <= compte <= 10**8:
            raise InvalidOperation
        if type_ == 'produit' and compte != compte.to_integral_value():
            raise InvalidOperation
        saisies.append((type_, int(pk), affiche, compte.quantize(Decimal('0.001'))))
    return saisies


@require_POST
@commerce_requis
def inventaire_valider(request):
    retour = f"{_retour(request, 'produit').split('?')[0]}?onglet=inventaire"
    try:
        nombre = services.valider_inventaire(request.commerce, _lire_comptages(request.POST))
    except (InvalidOperation, ValueError):
        messages.error(request, "Saisissez des quantités comptées valides (entières pour les produits).")
    except services.OperationImpossible as erreur:
        messages.error(request, str(erreur))
    else:
        messages.success(
            request,
            f"Inventaire validé : {nombre} ajustement(s) enregistré(s)." if nombre
            else "Inventaire validé : aucun écart constaté.",
        )
    return redirect(retour)
