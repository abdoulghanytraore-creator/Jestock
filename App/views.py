from django.shortcuts import render
from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.contrib.auth.models import User
from django.contrib.auth import login
from django.contrib import messages
from django.db import transaction
from .models import Commerce
from django.contrib.auth import logout
from django.contrib import messages
from django.views.decorators.cache import never_cache
# Create your views here.
@login_required
@never_cache
def Page(request):
    #commerce = Commerce.objects.get(proprietaire=request.user)
    return render(request, 'Accueil.html') #créer la fonction qui retourne la page

def Conn(request):
    # Si l'utilisateur est déjà connecté, on l'envoie directement sur l'accueil
    if request.user.is_authenticated:
        return redirect('page')

    if request.method == 'POST':
        identifiant = request.POST.get('identifiant', '').strip().lower()
        password = request.POST.get('password', '')
        remember_me = request.POST.get('remember_me')

        user = authenticate(request, username=identifiant, password=password)

        if user is not None:
            login(request, user)
            # Gestion de "Se souvenir de moi"
            if not remember_me:
                request.session.set_expiry(0) # Expire à la fermeture du navigateur
            else:
                request.session.set_expiry(1209600) # Garde connecté pendant 2 semaines

            return redirect('page')
        else:
            messages.error(request, "E-mail/téléphone ou mot de passe incorrect.")

    return render(request, 'connexion.html')





def Ins(request):
    if request.method == 'POST':
        nom_complet = request.POST.get('nom_complet', '').strip()
        nom_commerce = request.POST.get('nom_commerce', '').strip()
        type_commerce = request.POST.get('type_commerce', 'autre')
        identifiant = request.POST.get('identifiant', '').strip().lower()
        password = request.POST.get('password', '')

        # 1. Vérifications de base
        if len(password) < 8:
            messages.error(request, "Le mot de passe doit contenir au moins 8 caractères.")
            return render(request, 'inscription.html')

        if User.objects.filter(username=identifiant).exists():
            messages.error(request, "Un compte existe déjà avec cet e-mail ou ce numéro.")
            return render(request, 'inscription.html')

        # 2. Création sécurisée (transaction.atomic évite de créer un User sans Commerce en cas d'erreur)
        try:
            with transaction.atomic():
                # Si l'identifiant contient '@', on le met aussi dans le champ email
                email = identifiant if '@' in identifiant else ''
                
                user = User.objects.create_user(
                    username=identifiant,
                    email=email,
                    password=password,
                    first_name=nom_complet
                )

                Commerce.objects.create(
                    proprietaire=user,
                    nom=nom_commerce,
                    type_commerce=type_commerce,
                    contact=identifiant
                )

            # 3. Connexion automatique et redirection
            login(request, user)
            messages.success(request, f"Bienvenue sur JeStock, {nom_complet} !")
            return redirect('page') 

        except Exception as e:
            messages.error(request, "Une erreur est survenue lors de la création du compte.")
            return render(request, 'inscription.html')

    return render(request, 'inscription.html')




from django.views.decorators.http import require_POST
from django.views.decorators.cache import never_cache

@require_POST
@never_cache
def Deconn(request):
    logout(request)
    messages.success(request, "Vous avez été déconnecté avec succès.")
    return redirect('Conn')


def produit(request):
    return render (request , 'gestion.html')

def ajout(request):
    return render (request, 'ajout.html')

def vente(request):
    return render (request, 'btVente.html')

def depense(request):
    return render (request, 'btDepense.html')

def appro(request):
    return render (request, 'btApprovisionner.html')

def caisse(request):
    return render (request, 'caisse.html')

def paVente(request):
    return render (request, 'vente.html')

def historique(request):
    return render (request, 'historique.html')

def parametre(request):
    return render (request, 'parametre.html')

def fournisseur(request):
    return render (request, 'fournisseur.html')
