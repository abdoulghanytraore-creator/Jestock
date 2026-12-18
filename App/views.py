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

from . import periodes, services, stats
from .forms import (
    MODES_ACHAT, CommandeForm, CommerceForm, DepenseForm, FournisseurForm, InscriptionForm,
    LivraisonForm, MotDePasseForm, ParametresForm, liste_erreurs,
)
from .models import (
    CATEGORIES_MATIERE, CATEGORIES_PRODUIT, MODES_PAIEMENT, UNITES, Commande, Commerce, Depense,
    MouvementStock,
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
    """Listes et données dont les fenêtres de saisie ont besoin."""
    produits = [
        {
            'id': p.pk, 'nom': p.nom, 'code': p.code, 'categorie': p.categorie, 'unite': p.unite,
            'prix_achat': float(p.prix_achat), 'prix_vente': float(p.prix_vente), 'quantite': p.quantite,
            'seuil_alerte': p.seuil_alerte,
            'fournisseur_nom': p.fournisseur.nom if p.fournisseur else '',
            'recette': [
                {'matiere': l.ingredient_id, 'quantite': float(l.quantite), 'unite': l.unite}
                for l in p.recette.all()
            ],
        }
        for p in commerce.produits.select_related('fournisseur').prefetch_related('recette').order_by('nom')
    ]
    matieres = [
        {
            'id': m.pk, 'nom': m.nom, 'code': m.code, 'categorie': m.categorie, 'unite': m.unite,
            'contenu_paquet': float(m.contenu_paquet) if m.contenu_paquet else '',
            'unite_contenu': m.unite_contenu, 'prix_unitaire': float(m.prix_unitaire),
            'quantite': float(m.quantite), 'seuil_alerte': float(m.seuil_alerte),
            'fournisseur_nom': m.fournisseur.nom if m.fournisseur else '', 'unites': m.unites_compatibles,
        }
        for m in commerce.ingredients.select_related('fournisseur')
    ]
    return {
        'donnees_produits': produits,
        'donnees_matieres': matieres,
        'liste_fournisseurs': commerce.fournisseurs.all(),
        'liste_clients': commerce.clients.all(),
        'categories_produit': [c for c, _ in CATEGORIES_PRODUIT],
        'categories_matiere': [c for c, _ in CATEGORIES_MATIERE],
        'unites': UNITES,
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
    stock = commerce.produits.aggregate(produits=Count('pk'), unites=Sum('quantite'))
    soldes = stats.soldes(commerce)
    return render(request, 'Accueil.html', {
        'total_produits': stock['produits'],
        'total_unites': stock['unites'] or 0,
        'bilan': stats.bilan(commerce, periodes.creer('today')),
        'bilan_mois': stats.bilan(commerce, periodes.creer('month')),
        'soldes': soldes,
        'solde': sum(s['solde'] for s in soldes),
        'produits_faibles': commerce.produits.filter(quantite__lte=F('seuil_alerte')).order_by('quantite')[:8],
        'matieres_faibles': commerce.ingredients.filter(quantite__lte=F('seuil_alerte'))[:8],
        'activites': stats.journal(commerce, limite=6),
        **_contexte_modales(commerce),
    })


# --- Commandes -------------------------------------------------------------

@commerce_requis
def commande(request):
    commandes = list(request.commerce.commandes.filter(annulee=False).prefetch_related('lignes'))
    donnees = [
        {
            'id': c.pk, 'reference': c.reference, 'client': c.nom_client, 'client_id': c.client_id,
            'date': c.date_commande.isoformat(), 'statut': c.statut_paiement, 'mode': c.mode_paiement,
            'mode_libelle': c.get_mode_paiement_display(), 'livree': c.livree,
            'date_livraison': c.date_livraison.isoformat() if c.date_livraison else '',
            'total': float(c.total),
            'lignes': [
                {'produit': l.produit_id, 'nom': l.nom_produit, 'quantite': l.quantite,
                 'prix': float(l.prix_unitaire)}
                for l in c.lignes.all()
            ],
        }
        for c in commandes
    ]
    contexte = _contexte_modales(request.commerce)
    contexte.update({
        'commandes': commandes,
        'donnees_commandes': donnees,
        'total_commandes': len(commandes),
        'nb_payees': sum(c.statut_paiement == Commande.PAYEE for c in commandes),
        'nb_avoirs': sum(c.statut_paiement == Commande.AVOIR for c in commandes),
        'nb_non_livrees': sum(not c.livree for c in commandes),
    })
    return render(request, 'commande.html', contexte)


@require_POST
@commerce_requis
def commande_enregistrer(request):
    """Crée une commande, ou modifie celle désignée par le champ « id »."""
    objet = None
    identifiant = request.POST.get('id', '')
    if identifiant.isdigit():
        objet = get_object_or_404(request.commerce.commandes.filter(annulee=False), pk=identifiant)
    formulaire = CommandeForm(request.POST)
    if not formulaire.is_valid():
        return _echec(request, 'modal-new-order', liste_erreurs(formulaire), 'commande')
    try:
        lignes = services.lire_lignes(
            request.commerce, request.POST.getlist('produit_id'), request.POST.getlist('quantite'),
            request.POST.getlist('prix'),
        )
        nouvelle = services.enregistrer_commande(request.commerce, formulaire.cleaned_data, lignes, objet)
    except services.OperationImpossible as erreur:
        return _echec(request, 'modal-new-order', [str(erreur)], 'commande')
    messages.success(
        request, f"Commande {nouvelle.reference} {'mise à jour' if objet else 'enregistrée'}.",
        extra_tags=f"{reverse('rapport', args=['facture', 'pdf'])}?commande={nouvelle.pk}",
    )
    return redirect(_retour(request, 'commande'))


@require_POST
@commerce_requis
def commande_livraison(request, pk):
    objet = get_object_or_404(request.commerce.commandes.filter(annulee=False), pk=pk)
    formulaire = LivraisonForm(request.POST)
    if formulaire.is_valid():
        livree = formulaire.cleaned_data['statut'] == 'livree'
        services.definir_livraison(objet, livree, formulaire.cleaned_data['date_livraison'])
        etat = 'livrée' if livree else 'non livrée'
        messages.success(request, f"Commande {objet.reference} marquée {etat}.")
    else:
        messages.error(request, ' '.join(liste_erreurs(formulaire)))
    return redirect('commande')


@require_POST
@commerce_requis
def commande_annuler(request, pk):
    objet = get_object_or_404(request.commerce.commandes, pk=pk)
    if services.annuler_commande(objet):
        messages.success(request, f"Commande {objet.reference} annulée et stock restitué.")
    else:
        messages.error(request, f"Commande {objet.reference} : déjà annulée.")
    return redirect('commande')


# --- Caisse ----------------------------------------------------------------

@commerce_requis
def caisse(request):
    commerce = request.commerce
    contexte = _contexte_modales(commerce)
    soldes = stats.soldes(commerce)
    contexte.update({
        'soldes': soldes,
        'solde': sum(s['solde'] for s in soldes),
        'entrees': sum(s['entrees'] for s in soldes),
        'couleur_solde': 'text-danger' if sum(s['solde'] for s in soldes) < 0 else '',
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
    fournisseurs = list(request.commerce.fournisseurs.prefetch_related('produits', 'matieres').annotate(
        livraison_produits=Max(
            'mouvements__date', filter=Q(mouvements__type=MouvementStock.APPROVISIONNEMENT),
        ),
        livraison_matieres=Max('achats_matieres__date'),
    ).order_by(Lower('nom')))
    for f in fournisseurs:
        dates = [d for d in (f.livraison_produits, f.livraison_matieres) if d]
        f.derniere_livraison = max(dates) if dates else None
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
    annee = periodes.annee_activite(periodes.origine(commerce), timezone.localdate())
    mois = stats.chiffre_affaires_mensuel(commerce, annee)
    return render(request, 'historique.html', {
        'periode': periode,
        'choix_periodes': [(cle, periodes.TYPES[cle]) for cle in ('month', 'week', 'today', 'quarter', 'year')],
        'types_periode': periodes.TYPES.items(),
        'bilan': stats.bilan(commerce, periode),
        'matieres_utilisees': stats.matieres_utilisees(commerce, periode, limite=3),
        'meilleurs_produits': stats.ventes_par_produit(commerce, periode, limite=3),
        'operations': stats.journal(commerce, periode),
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

def index(request):
    return render(request, 'index.html')
