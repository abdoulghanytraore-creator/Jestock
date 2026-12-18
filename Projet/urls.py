"""
URL configuration for Projet project.

https://docs.djangoproject.com/en/6.1/topics/http/urls/
"""
from django.contrib import admin
from django.urls import path

from App import views, views_bilans, views_stock

urlpatterns = [
    path('', views.Conn, name='Conn'),
    path('page/', views.Page, name='page'),
    path('Ins/', views.Ins, name='Ins'),
    path('Deconn/', views.Deconn, name='Deconn'),
    path('commerce/creer/', views.commerce_creer, name='commerce_creer'),

    path('produit/', views_stock.stock, name='produit'),
    path('produit/article/', views_stock.article_enregistrer, name='article_enregistrer'),
    path('produit/approvisionner/', views_stock.approvisionner, name='produit_approvisionner'),
    path('produit/inventaire/', views_stock.inventaire_valider, name='inventaire_valider'),
    path('produit/<int:pk>/supprimer/', views_stock.produit_supprimer, name='produit_supprimer'),
    path('produit/matiere/<int:pk>/supprimer/', views_stock.matiere_supprimer, name='matiere_supprimer'),

    path('commande/', views.commande, name='commande'),
    path('commande/enregistrer/', views.commande_enregistrer, name='commande_enregistrer'),
    path('commande/<int:pk>/livraison/', views.commande_livraison, name='commande_livraison'),
    path('commande/<int:pk>/annuler/', views.commande_annuler, name='commande_annuler'),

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

    path('index/', views.index, name='index'),

    path('admin/', admin.site.urls),
]
