"""
URL configuration for Projet project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path
from App import views
from django.urls import include, path

urlpatterns = [
    path('',views.Conn, name='Conn'),
    path('page/',views.Page, name='page'), 
    path('Ins/',views.Ins, name='Ins'),
    path('Deconn', views.Deconn, name='Deconn'),
    path('produit/', views.produit, name ='produit'),
    path('ajout/', views.ajout , name ='ajout'),
    path('appro/', views.appro , name ='appro'),
    path('vente/', views.vente , name ='vente'),
    path('depense/', views.depense , name ='depense'),
    path('caisse/', views.caisse , name ='caisse'),
    path('parametre/', views.parametre , name ='parametre'),
    path('paVente/', views.paVente , name ='paVente'),
    path('fournisseur/', views.fournisseur , name ='fournisseur'),
    path('historique/', views.historique , name ='historique'),
    path('admin/', admin.site.urls),
]
