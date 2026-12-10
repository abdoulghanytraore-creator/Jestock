"""Fiches clients et téléchargement des rapports."""
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from . import documents, periodes, rapports, stats
from .forms import ClientForm
from .views import commerce_requis

RAPPORTS = {'ventes': rapports.ventes, 'depenses': rapports.depenses, 'bilan': rapports.bilan}


def telecharger(commerce, document, format_fichier):
    if format_fichier == 'pdf':
        return documents.telechargement(
            documents.en_pdf(commerce, document), f'{document.nom_fichier}.pdf', 'application/pdf',
        )
    if format_fichier == 'csv':
        return documents.telechargement(
            documents.en_csv(commerce, document), f'{document.nom_fichier}.csv', 'text/csv; charset=utf-8',
        )
    raise Http404('Format inconnu.')


@commerce_requis
def rapport(request, nom, format_fichier):
    periode = periodes.depuis_requete(request)
    if nom == 'chiffre-affaires':
        document = rapports.chiffre_affaires(request.commerce, periode.debut.year)
    elif nom in RAPPORTS:
        document = RAPPORTS[nom](request.commerce, periode)
    else:
        raise Http404('Rapport inconnu.')
    return telecharger(request.commerce, document, format_fichier)


@commerce_requis
def clients(request):
    liste = stats.clients_avec_totaux(request.commerce)
    return render(request, 'clients.html', {
        'clients': liste,
        'total_du': sum((c.reste_du or 0 for c in liste), 0),
    })


@commerce_requis
def client_detail(request, pk):
    client = get_object_or_404(request.commerce.clients, pk=pk)
    periode = periodes.depuis_requete(request, defaut=periodes.TOUT, avec_tout=True)
    commandes = list(stats.dans_periode(
        client.commandes.filter(annulee=False), 'date_commande', periode,
    ).prefetch_related('lignes'))
    decoupage = 'week' if request.GET.get('par') == 'week' else 'month'
    return render(request, 'client_detail.html', {
        'client': client,
        'periode': periode,
        'types_periode': [(periodes.TOUT, 'Tout')] + list(periodes.TYPES.items()),
        'commandes': commandes,
        'totaux': stats.totaux_commandes(commandes),
        'decoupage': decoupage,
        'groupes': stats.regrouper_commandes(commandes, decoupage),
    })


@commerce_requis
def client_modifier(request, pk):
    client = get_object_or_404(request.commerce.clients, pk=pk)
    formulaire = ClientForm(request.POST or None, instance=client, commerce=request.commerce)
    if request.method == 'POST' and formulaire.is_valid():
        formulaire.save()
        # Le nouveau nom apparaît aussi sur les anciennes commandes
        client.commandes.update(nom_client=client.nom)
        messages.success(request, "Client mis à jour.")
        return redirect('client_detail', pk=client.pk)
    return render(request, 'formulaire.html', {
        'form': formulaire,
        'titre': 'Modifier le client',
        'retour': reverse('client_detail', args=[client.pk]),
    })


@commerce_requis
def client_fiche(request, pk, format_fichier):
    client = get_object_or_404(request.commerce.clients, pk=pk)
    periode = periodes.depuis_requete(request, defaut=periodes.TOUT, avec_tout=True)
    return telecharger(request.commerce, rapports.fiche_client(client, periode), format_fichier)
