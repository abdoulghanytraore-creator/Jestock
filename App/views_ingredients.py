"""Inventaires des ingrédients et recettes des produits fabriqués."""
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import rapports, services
from .forms import AchatIngredientForm, IngredientForm, LigneRecetteForm, RendementForm, liste_erreurs
from .templatetags.jestock import qte
from .views import _contexte_modales, _echec, _retour, commerce_requis
from .views_bilans import telecharger

COMMUNS = 'communs'


def groupes_inventaire(commerce):
    """Un inventaire par produit fabriqué, plus celui des ingrédients communs."""
    par_produit = {}
    for ingredient in commerce.ingredients.select_related('produit'):
        par_produit.setdefault(ingredient.produit_id, []).append(ingredient)

    produits = {p.pk: p for p in commerce.produits.filter(fabrique=True)}
    for liste in par_produit.values():
        if liste[0].produit:
            produits.setdefault(liste[0].produit_id, liste[0].produit)

    groupes = [
        {'cle': str(p.pk), 'titre': f'Ingrédients pour {p.nom}', 'nom': p.nom, 'produit': p,
         'ingredients': par_produit.get(p.pk, [])}
        for p in sorted(produits.values(), key=lambda p: p.nom.casefold())
    ]
    if None in par_produit:
        groupes.append({
            'cle': COMMUNS, 'titre': 'Ingrédients communs à plusieurs produits', 'nom': 'Communs',
            'produit': None, 'ingredients': par_produit[None],
        })
    for groupe in groupes:
        groupe['valeur'] = sum((i.valeur for i in groupe['ingredients']), Decimal('0'))
    return groupes


def _groupes_choisis(request):
    tous = groupes_inventaire(request.commerce)
    choix = request.GET.get('inventaire', '')
    choisis = [g for g in tous if g['cle'] == choix]
    return tous, choisis or tous, choix if choisis else ''


@commerce_requis
def ingredients(request):
    tous, affiches, choix = _groupes_choisis(request)
    contexte = _contexte_modales(request.commerce)
    contexte.update({'onglets': tous, 'groupes': affiches, 'choix': choix})
    return render(request, 'ingredients.html', contexte)


@commerce_requis
def ingredient_fiche(request, format_fichier):
    _, affiches, _ = _groupes_choisis(request)
    return telecharger(request.commerce, rapports.inventaire(request.commerce, affiches), format_fichier)


@require_POST
@commerce_requis
def ingredient_ajouter(request):
    formulaire = IngredientForm(request.POST, commerce=request.commerce)
    if not formulaire.is_valid():
        return _echec(request, 'modal-add-ingredient', liste_erreurs(formulaire), 'ingredients')
    nouveau = services.creer_ingredient(formulaire)
    messages.success(request, f"Ingrédient « {nouveau.nom} » enregistré.")
    return redirect(_retour(request, 'ingredients'))


@require_POST
@commerce_requis
def ingredient_acheter(request):
    formulaire = AchatIngredientForm(request.POST, commerce=request.commerce)
    if not formulaire.is_valid():
        return _echec(request, 'modal-buy-ingredient', liste_erreurs(formulaire), 'ingredients')
    objet = services.acheter_ingredient(request.commerce, formulaire.cleaned_data)
    messages.success(request, f"Achat enregistré : il y a maintenant {qte(objet.quantite)} {objet.unite} de {objet.nom}.")
    return redirect(_retour(request, 'ingredients'))


@commerce_requis
def ingredient_modifier(request, pk):
    objet = get_object_or_404(request.commerce.ingredients, pk=pk)
    quantite_affichee = objet.quantite
    formulaire = IngredientForm(request.POST or None, instance=objet, commerce=request.commerce)
    if request.method == 'POST':
        try:
            quantite_affichee = Decimal(request.POST.get('quantite_affichee', ''))
        except InvalidOperation:
            pass
        if formulaire.is_valid():
            try:
                services.modifier_ingredient(formulaire, quantite_affichee)
            except services.OperationImpossible as erreur:
                formulaire.add_error(None, str(erreur))
            else:
                messages.success(request, "Ingrédient mis à jour.")
                return redirect('ingredients')
    return render(request, 'formulaire.html', {
        'form': formulaire,
        'titre': "Modifier l'ingrédient",
        'retour': reverse('ingredients'),
        'champs_caches': {'quantite_affichee': str(quantite_affichee)},
    })


@require_POST
@commerce_requis
def ingredient_supprimer(request, pk):
    objet = get_object_or_404(request.commerce.ingredients, pk=pk)
    nom = objet.nom
    objet.delete()
    messages.success(request, f"Ingrédient « {nom} » supprimé, ainsi que sa place dans les recettes.")
    return redirect('ingredients')


def _produit_fabrique(request, pk):
    produit = get_object_or_404(request.commerce.produits, pk=pk)
    if not produit.fabrique:
        raise Http404("Ce produit n'a pas de recette.")
    return produit


@commerce_requis
def recette(request, pk):
    produit = _produit_fabrique(request, pk)
    envoi_rendement = request.method == 'POST' and 'rendement_recette' in request.POST
    rendement = RendementForm(
        request.POST if envoi_rendement else None,
        initial={'rendement_recette': produit.rendement_recette},
    )
    ajout = LigneRecetteForm(
        request.POST if request.method == 'POST' and not envoi_rendement else None, produit=produit,
    )

    if rendement.is_bound and rendement.is_valid():
        produit.rendement_recette = rendement.cleaned_data['rendement_recette']
        produit.save(update_fields=['rendement_recette'])
        messages.success(request, "Recette mise à jour.")
        return redirect('recette', pk=produit.pk)
    if ajout.is_bound and ajout.is_valid():
        # Ajouter deux fois le même ingrédient remplace sa quantité
        produit.recette.update_or_create(
            ingredient=ajout.cleaned_data['ingredient'],
            defaults={'quantite': ajout.cleaned_data['quantite']},
        )
        messages.success(request, "Ingrédient ajouté à la recette.")
        return redirect('recette', pk=produit.pk)

    lignes = [
        {'objet': l, 'cout': (l.quantite * l.ingredient.prix_unitaire).quantize(Decimal('0.01'))}
        for l in produit.recette.select_related('ingredient')
    ]
    cout = produit.cout_de_revient()
    contexte = _contexte_modales(request.commerce)
    contexte.update({
        'produit': produit, 'lignes': lignes, 'rendement': rendement, 'ajout': ajout,
        'cout': cout, 'marge': produit.prix_vente - cout,
    })
    return render(request, 'recette.html', contexte)


@require_POST
@commerce_requis
def recette_retirer(request, pk, ligne_pk):
    produit = _produit_fabrique(request, pk)
    get_object_or_404(produit.recette, pk=ligne_pk).delete()
    messages.success(request, "Ingrédient retiré de la recette.")
    return redirect('recette', pk=produit.pk)
