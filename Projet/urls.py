"""
URL configuration for Projet project.

https://docs.djangoproject.com/en/6.1/topics/http/urls/
"""
from django.contrib import admin
from django.urls import path

from App import views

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

    path('commande/', views.commande, name='commande'),
    path('commande/ajouter/', views.commande_ajouter, name='commande_ajouter'),
    path('commande/<int:pk>/payer/', views.commande_payer, name='commande_payer'),
    path('commande/<int:pk>/livrer/', views.commande_livrer, name='commande_livrer'),
    path('commande/<int:pk>/annuler/', views.commande_annuler, name='commande_annuler'),

    path('caisse/', views.caisse, name='caisse'),
    path('caisse/depense/ajouter/', views.depense_ajouter, name='depense_ajouter'),
    path('caisse/depense/<int:pk>/supprimer/', views.depense_supprimer, name='depense_supprimer'),

    path('fournisseur/', views.fournisseur, name='fournisseur'),
    path('fournisseur/ajouter/', views.fournisseur_ajouter, name='fournisseur_ajouter'),
    path('fournisseur/<int:pk>/modifier/', views.fournisseur_modifier, name='fournisseur_modifier'),
    path('fournisseur/<int:pk>/supprimer/', views.fournisseur_supprimer, name='fournisseur_supprimer'),

    path('historique/', views.historique, name='historique'),
    path('parametre/', views.parametre, name='parametre'),
    path('parametre/mot-de-passe/', views.mot_de_passe, name='mot_de_passe'),

    path('index/', views.index, name='index'),

    path('admin/', admin.site.urls),
]
