from functools import wraps

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Max, Q, Sum
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import documents, periodes, services, stats
from .forms import (
    MODES_ACHAT, ApprovisionnementForm, CommandeForm, CommerceForm, DepenseForm, EncaissementForm,
    FournisseurForm, InscriptionForm, MotDePasseForm, ParametresForm, ProduitForm, liste_erreurs,
)
from .models import (
    CATEGORIES_PRODUIT, MODES_PAIEMENT, Commande, Commerce, Depense, MouvementStock,
)


def commerce_requis(vue):
    """Exige un compte connecté rattaché à un commerce, disponible dans request.commerce."""

    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        try:
            request.commerce = request.user.commerce
        except Commerce.DoesNotExist:
            return redirect('commerce_creer')
        return vue(request, *args, **kwargs)

    return never_cache(login_required(enveloppe))


def _retour(request, defaut):
    """Page d'où venait l'utilisateur, si elle appartient bien au site."""
    suivant = request.POST.get('next', '')
    if url_has_allowed_host_and_scheme(
        suivant, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
    ):
        return suivant
    return reverse(defaut)


def _echec(request, modale, erreurs, defaut):
    """Revient à la page d'origine en rouvrant la fenêtre avec la saisie et les erreurs."""
    request.session['etat_formulaire'] = {
        'modale': modale,
        'erreurs': erreurs,
        'donnees': {
            cle: request.POST.getlist(cle)
            for cle in request.POST if cle not in ('csrfmiddlewaretoken', 'next')
        },
    }
    return redirect(_retour(request, defaut))


def _contexte_modales(commerce):
    """Listes dont les fenêtres de saisie ont besoin."""
    return {
        'liste_produits': commerce.produits.order_by('nom'),
        'liste_fournisseurs': commerce.fournisseurs.all(),
        'liste_clients': commerce.clients.all(),
        'liste_ingredients': commerce.ingredients.select_related('produit'),
        'produits_fabriques': commerce.produits.filter(fabrique=True).order_by('nom'),
        'categories': [c for c, _ in CATEGORIES_PRODUIT],
        'categories_depense': [c for c, _ in Depense.CATEGORIES],
        'modes_paiement': MODES_PAIEMENT,
        'modes_achat': MODES_ACHAT,
        'aujourdhui': timezone.localdate().isoformat(),
    }


# --- Comptes ---------------------------------------------------------------

def Conn(request):
    if request.user.is_authenticated:
        return redirect('page')

    identifiant = ''
    if request.method == 'POST':
        identifiant = request.POST.get('identifiant', '').strip().lower()
        user = authenticate(request, username=identifiant, password=request.POST.get('password', ''))
        if user is not None:
            login(request, user)
            # « Se souvenir de moi » : deux semaines, sinon jusqu'à la fermeture du navigateur
            request.session.set_expiry(1209600 if request.POST.get('remember_me') else 0)
            return redirect('page')
        messages.error(request, "E-mail/téléphone ou mot de passe incorrect.")

    return render(request, 'connexion.html', {'identifiant': identifiant})


def Ins(request):
    if request.user.is_authenticated:
        return redirect('page')

    formulaire = InscriptionForm(request.POST or None)
    if request.method == 'POST':
        if formulaire.is_valid():
            donnees = formulaire.cleaned_data
            identifiant = donnees['identifiant']
            try:
                with transaction.atomic():
                    user = User.objects.create_user(
                        username=identifiant,
                        email=identifiant if '@' in identifiant else '',
                        password=donnees['password'],
                        first_name=donnees['nom_complet'],
                    )
                    Commerce.objects.create(
                        proprietaire=user,
                        nom=donnees['nom_commerce'],
                        type_commerce=donnees['type_commerce'],
                        contact=identifiant,
                        telephone='' if '@' in identifiant else identifiant[:40],
                    )
            except IntegrityError:
                messages.error(request, "Un compte existe déjà avec cet e-mail ou ce numéro.")
            else:
                login(request, user)
                messages.success(request, f"Bienvenue sur JeStock, {donnees['nom_complet']} !")
                return redirect('page')
        else:
            for erreur in liste_erreurs(formulaire):
                messages.error(request, erreur)

    return render(request, 'inscription.html', {'form': formulaire, 'types': Commerce.TYPES_COMMERCE})


@require_POST
def Deconn(request):
    logout(request)
    return redirect('Conn')


@never_cache
@login_required
def commerce_creer(request):
    if Commerce.objects.filter(proprietaire=request.user).exists():
        return redirect('page')
    formulaire = CommerceForm(request.POST or None)
    if request.method == 'POST' and formulaire.is_valid():
        commerce = formulaire.save(commit=False)
        commerce.proprietaire = request.user
        commerce.contact = request.user.email or request.user.username
        commerce.save()
        return redirect('page')
    return render(request, 'commerce_creer.html', {'form': formulaire})


# --- Accueil ---------------------------------------------------------------

@commerce_requis
def Page(request):
    commerce = request.commerce
    stock = commerce.produits.aggregate(
        produits=Count('pk'), unites=Sum('quantite', filter=Q(fabrique=False)),
    )
    soldes = stats.soldes(commerce)
    return render(request, 'Accueil.html', {
        'total_produits': stock['produits'],
        'total_unites': stock['unites'] or 0,
        'bilan': stats.bilan(commerce, periodes.creer('today')),
        'bilan_mois': stats.bilan(commerce, periodes.creer('month')),
        'soldes': soldes,
        'solde': sum(s['solde'] for s in soldes),
        'produits_faibles': commerce.produits.filter(
            fabrique=False, quantite__lte=F('seuil_alerte'),
        ).order_by('quantite')[:8],
        'ingredients_faibles': commerce.ingredients.filter(
            quantite__lte=F('seuil_alerte'),
        ).select_related('produit')[:8],
        'activites': stats.operations(commerce, limite=6),
        **_contexte_modales(commerce),
    })


# --- Stock -----------------------------------------------------------------

@commerce_requis
def produit(request):
    contexte = _contexte_modales(request.commerce)
    contexte['produits'] = request.commerce.produits.select_related('fournisseur').prefetch_related(
        'recette__ingredient',
    )
    return render(request, 'gestion.html', contexte)


@require_POST
@commerce_requis
def produit_ajouter(request):
    formulaire = ProduitForm(request.POST, commerce=request.commerce)
    if not formulaire.is_valid():
        return _echec(request, 'modal-add-product', liste_erreurs(formulaire), 'produit')
    nouveau = services.creer_produit(formulaire)
    messages.success(request, f"Produit « {nouveau.nom} » enregistré ({nouveau.code}).")
    if nouveau.fabrique:
        messages.success(request, "Indiquez maintenant les ingrédients qu'il utilise.")
        return redirect('recette', pk=nouveau.pk)
    return redirect(_retour(request, 'produit'))


@commerce_requis
def produit_modifier(request, pk):
    objet = get_object_or_404(request.commerce.produits, pk=pk)
    quantite_affichee = objet.quantite
    formulaire = ProduitForm(request.POST or None, instance=objet, commerce=request.commerce)
    if request.method == 'POST':
        try:
            quantite_affichee = int(request.POST.get('quantite_affichee', quantite_affichee))
        except ValueError:
            pass
        if formulaire.is_valid():
            try:
                services.modifier_produit(formulaire, quantite_affichee)
            except services.OperationImpossible as erreur:
                formulaire.add_error(None, str(erreur))
            else:
                messages.success(request, "Produit mis à jour.")
                return redirect('produit')
    return render(request, 'formulaire.html', {
        'form': formulaire,
        'titre': f"Modifier {objet.code}",
        'section': 'produit',
        'retour': reverse('produit'),
        'champs_caches': {'quantite_affichee': quantite_affichee},
        'champs_si_revente': ProduitForm.CHAMPS_REVENTE,
    })


@require_POST
@commerce_requis
def produit_supprimer(request, pk):
    objet = get_object_or_404(request.commerce.produits, pk=pk)
    nom = objet.nom
    objet.delete()
    messages.success(request, f"Produit « {nom} » supprimé. L'historique des ventes est conservé.")
    return redirect('produit')


@require_POST
@commerce_requis
def produit_approvisionner(request):
    formulaire = ApprovisionnementForm(request.POST, commerce=request.commerce)
    if not formulaire.is_valid():
        return _echec(request, 'modal-restock', liste_erreurs(formulaire), 'produit')
    objet = services.approvisionner(request.commerce, formulaire.cleaned_data)
    messages.success(
        request,
        f"Stock de « {objet.nom} » mis à jour : {objet.quantite} {objet.unite}.",
    )
    return redirect(_retour(request, 'produit'))


# --- Commandes -------------------------------------------------------------

@commerce_requis
def commande(request):
    commandes = request.commerce.commandes.prefetch_related('lignes')
    valides = commandes.filter(annulee=False)
    contexte = _contexte_modales(request.commerce)
    contexte.update(valides.aggregate(
        total_commandes=Count('pk'),
        nb_payees=Count('pk', filter=Q(statut_paiement=Commande.PAYEE)),
        nb_avoirs=Count('pk', filter=Q(statut_paiement=Commande.AVOIR)),
        nb_non_livrees=Count('pk', filter=Q(livree=False)),
    ))
    contexte['commandes'] = commandes
    return render(request, 'commande.html', contexte)


@require_POST
@commerce_requis
def commande_ajouter(request):
    formulaire = CommandeForm(request.POST)
    if not formulaire.is_valid():
        return _echec(request, 'modal-new-order', liste_erreurs(formulaire), 'commande')
    try:
        lignes = services.lire_lignes(
            request.commerce, request.POST.getlist('produit_id'), request.POST.getlist('quantite'),
        )
        nouvelle = services.creer_commande(request.commerce, formulaire.cleaned_data, lignes)
    except services.OperationImpossible as erreur:
        return _echec(request, 'modal-new-order', [str(erreur)], 'commande')
    messages.success(
        request, f"Commande {nouvelle.reference} enregistrée.",
        extra_tags=reverse('commande_recu', args=[nouvelle.pk]),
    )
    if nouvelle.sans_recette:
        messages.error(
            request,
            f"Aucun ingrédient déduit pour {', '.join(nouvelle.sans_recette)} : la recette est vide.",
        )
    return redirect(_retour(request, 'commande'))


@commerce_requis
def commande_recu(request, pk):
    objet = get_object_or_404(
        request.commerce.commandes.select_related('client').prefetch_related('lignes'), pk=pk,
    )
    return documents.telechargement(
        documents.recu_pdf(objet), f'recu-{objet.reference}.pdf', 'application/pdf',
    )


def _action_commande(request, pk, action, reussite, refus):
    objet = get_object_or_404(request.commerce.commandes, pk=pk)
    if action(objet):
        messages.success(request, f"Commande {objet.reference} {reussite}.")
    else:
        messages.error(request, f"Commande {objet.reference} : {refus}.")
    return redirect('commande')


@require_POST
@commerce_requis
def commande_payer(request, pk):
    formulaire = EncaissementForm(request.POST)
    if not formulaire.is_valid():
        get_object_or_404(request.commerce.commandes, pk=pk)
        messages.error(request, "Choisissez le moyen de paiement.")
        return redirect('commande')
    mode = formulaire.cleaned_data['mode_paiement']
    return _action_commande(
        request, pk, lambda c: services.marquer_payee(c, mode),
        'marquée payée', 'paiement impossible',
    )


@require_POST
@commerce_requis
def commande_livrer(request, pk):
    return _action_commande(request, pk, services.marquer_livree, 'marquée livrée', 'livraison impossible')


@require_POST
@commerce_requis
def commande_annuler(request, pk):
    return _action_commande(
        request, pk, services.annuler_commande, 'annulée, articles remis en stock', 'déjà annulée',
    )


# --- Caisse ----------------------------------------------------------------

@commerce_requis
def caisse(request):
    commerce = request.commerce
    contexte = _contexte_modales(commerce)
    soldes = stats.soldes(commerce)
    contexte.update({
        'soldes': soldes,
        'solde': sum(s['solde'] for s in soldes),
        'bilan': stats.bilan(commerce, periodes.creer('today')),
        'depenses': commerce.depenses.all(),
    })
    return render(request, 'caisse.html', contexte)


@require_POST
@commerce_requis
def depense_ajouter(request):
    formulaire = DepenseForm(request.POST)
    if not formulaire.is_valid():
        return _echec(request, 'modal-new-expense', liste_erreurs(formulaire), 'caisse')
    depense = formulaire.save(commit=False)
    depense.commerce = request.commerce
    depense.save()
    messages.success(request, f"Dépense {depense.reference} enregistrée.")
    return redirect(_retour(request, 'caisse'))


@require_POST
@commerce_requis
def depense_supprimer(request, pk):
    depense = get_object_or_404(request.commerce.depenses, pk=pk)
    reference = depense.reference
    depense.delete()
    messages.success(request, f"Dépense {reference} supprimée.")
    return redirect('caisse')


# --- Fournisseurs ----------------------------------------------------------

@commerce_requis
def fournisseur(request):
    fournisseurs = request.commerce.fournisseurs.prefetch_related('produits').annotate(
        derniere_livraison=Max(
            'mouvements__date', filter=Q(mouvements__type=MouvementStock.APPROVISIONNEMENT),
        ),
    ).order_by(Lower('nom'))
    contexte = _contexte_modales(request.commerce)
    contexte['fournisseurs'] = fournisseurs
    return render(request, 'fournisseur.html', contexte)


@require_POST
@commerce_requis
def fournisseur_ajouter(request):
    formulaire = FournisseurForm(request.POST, commerce=request.commerce)
    if not formulaire.is_valid():
        return _echec(request, 'modal-add-supplier', liste_erreurs(formulaire), 'fournisseur')
    objet = formulaire.save(commit=False)
    objet.commerce = request.commerce
    objet.save()
    messages.success(request, f"Fournisseur « {objet.nom} » enregistré.")
    return redirect('fournisseur')


@commerce_requis
def fournisseur_modifier(request, pk):
    objet = get_object_or_404(request.commerce.fournisseurs, pk=pk)
    formulaire = FournisseurForm(request.POST or None, instance=objet, commerce=request.commerce)
    if request.method == 'POST' and formulaire.is_valid():
        formulaire.save()
        messages.success(request, "Fournisseur mis à jour.")
        return redirect('fournisseur')
    return render(request, 'formulaire.html', {
        'form': formulaire,
        'titre': 'Modifier le fournisseur',
        'section': 'fournisseur',
        'retour': reverse('fournisseur'),
    })


@require_POST
@commerce_requis
def fournisseur_supprimer(request, pk):
    objet = get_object_or_404(request.commerce.fournisseurs, pk=pk)
    nom = objet.nom
    objet.delete()
    messages.success(request, f"Fournisseur « {nom} » supprimé.")
    return redirect('fournisseur')


# --- Historique et paramètres ----------------------------------------------

@commerce_requis
def historique(request):
    periode = periodes.depuis_requete(request)
    commerce = request.commerce
    annee = periode.debut.year
    mois = stats.chiffre_affaires_mensuel(commerce, annee)
    return render(request, 'historique.html', {
        'periode': periode,
        'types_periode': periodes.TYPES.items(),
        'bilan': stats.bilan(commerce, periode),
        'encaissements': stats.encaissements(commerce, periode),
        'categories_vendues': stats.ventes_par_categorie(commerce, periode),
        'meilleurs_produits': stats.ventes_par_produit(commerce, periode, limite=5),
        'operations': stats.operations(commerce, periode),
        'annee': annee,
        'mois': mois,
        'total_annee': sum(m['ventes'] for m in mois),
    })


@commerce_requis
def parametre(request):
    # Instance séparée : une saisie refusée ne doit pas modifier l'en-tête affiché
    instance = Commerce.objects.get(pk=request.commerce.pk)
    formulaire = ParametresForm(request.POST or None, instance=instance)
    if request.method == 'POST':
        if formulaire.is_valid():
            formulaire.save()
            messages.success(request, "Paramètres enregistrés.")
            return redirect('parametre')
        for erreur in liste_erreurs(formulaire):
            messages.error(request, erreur)
    return render(request, 'parametre.html', {'form': formulaire})


@commerce_requis
def mot_de_passe(request):
    formulaire = MotDePasseForm(request.user, request.POST or None)
    if request.method == 'POST' and formulaire.is_valid():
        update_session_auth_hash(request, formulaire.save())
        messages.success(request, "Mot de passe modifié.")
        return redirect('parametre')
    return render(request, 'formulaire.html', {
        'form': formulaire,
        'titre': 'Changer le mot de passe',
        'section': 'parametre',
        'retour': reverse('parametre'),
    })
