"""
URL configuration for Projet project.

https://docs.djangoproject.com/en/6.1/topics/http/urls/
"""
from django.contrib import admin
from django.urls import path

from App import views, views_bilans, views_ingredients

urlpatterns = [
    path('', views.Conn, name='Conn'),
    path('page/', views.Page, name='page'),
    path('Ins/', views.Ins, name='Ins'),
    path('Deconn/', views.Deconn, name='Deconn'),
    path('commerce/creer/', views.commerce_creer, name='commerce_creer'),

    path('produit/', views.produit, name='produit'),
    path('produit/ajouter/', views.produit_ajouter, name='produit_ajouter'),
    path('produit/approvisionner/', views.produit_approvisionner, name='produit_approvisionner'),
    path('produit/<int:pk>/modifier/', views.produit_modifier, name='produit_modifier'),
    path('produit/<int:pk>/supprimer/', views.produit_supprimer, name='produit_supprimer'),
    path('produit/<int:pk>/recette/', views_ingredients.recette, name='recette'),
    path('produit/<int:pk>/recette/<int:ligne_pk>/retirer/', views_ingredients.recette_retirer, name='recette_retirer'),

    path('ingredients/', views_ingredients.ingredients, name='ingredients'),
    path('ingredients/ajouter/', views_ingredients.ingredient_ajouter, name='ingredient_ajouter'),
    path('ingredients/acheter/', views_ingredients.ingredient_acheter, name='ingredient_acheter'),
    path('ingredients/fiche/<str:format_fichier>/', views_ingredients.ingredient_fiche, name='ingredient_fiche'),
    path('ingredients/<int:pk>/modifier/', views_ingredients.ingredient_modifier, name='ingredient_modifier'),
    path('ingredients/<int:pk>/supprimer/', views_ingredients.ingredient_supprimer, name='ingredient_supprimer'),

    path('commande/', views.commande, name='commande'),
    path('commande/ajouter/', views.commande_ajouter, name='commande_ajouter'),
    path('commande/<int:pk>/payer/', views.commande_payer, name='commande_payer'),
    path('commande/<int:pk>/livrer/', views.commande_livrer, name='commande_livrer'),
    path('commande/<int:pk>/annuler/', views.commande_annuler, name='commande_annuler'),
    path('commande/<int:pk>/recu/', views.commande_recu, name='commande_recu'),

    path('clients/', views_bilans.clients, name='clients'),
    path('clients/<int:pk>/', views_bilans.client_detail, name='client_detail'),
    path('clients/<int:pk>/modifier/', views_bilans.client_modifier, name='client_modifier'),
    path('clients/<int:pk>/fiche/<str:format_fichier>/', views_bilans.client_fiche, name='client_fiche'),

    path('caisse/', views.caisse, name='caisse'),
    path('caisse/depense/ajouter/', views.depense_ajouter, name='depense_ajouter'),
    path('caisse/depense/<int:pk>/supprimer/', views.depense_supprimer, name='depense_supprimer'),

    path('fournisseur/', views.fournisseur, name='fournisseur'),
    path('fournisseur/ajouter/', views.fournisseur_ajouter, name='fournisseur_ajouter'),
    path('fournisseur/<int:pk>/modifier/', views.fournisseur_modifier, name='fournisseur_modifier'),
    path('fournisseur/<int:pk>/supprimer/', views.fournisseur_supprimer, name='fournisseur_supprimer'),

    path('historique/', views.historique, name='historique'),
    path('rapports/<slug:nom>/<str:format_fichier>/', views_bilans.rapport, name='rapport'),
    path('parametre/', views.parametre, name='parametre'),
    path('parametre/mot-de-passe/', views.mot_de_passe, name='mot_de_passe'),

    path('admin/', admin.site.urls),
]
