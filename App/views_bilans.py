"""Aperçus et téléchargements des rapports, relevés et factures."""
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from . import documents, periodes, rapports
from .views import commerce_requis


def _document(request, nom):
    commerce = request.commerce
    if nom == 'facture':
        identifiant = request.GET.get('commande', '')
        if not identifiant.isdigit():
            raise Http404('Commande inconnue.')
        commande = get_object_or_404(
            commerce.commandes.select_related('client').prefetch_related('lignes'), pk=identifiant,
        )
        return rapports.facture(commande)
    if nom == 'releve':
        identifiant = request.GET.get('client', '')
        if not identifiant.isdigit():
            raise Http404('Client inconnu.')
        client = get_object_or_404(commerce.clients, pk=identifiant)
        return rapports.releve(client, periodes.depuis_requete(request, defaut=periodes.TOUT))

    periode = periodes.depuis_requete(request)
    if nom == 'caisse':
        return rapports.caisse(commerce, periode, request.GET.get('type', 'general'))
    if nom == 'general':
        return rapports.general(commerce, periode)
    if nom in rapports.MODULES:
        return rapports.MODULES[nom](commerce, periode)
    raise Http404('Rapport inconnu.')


@commerce_requis
def rapport(request, nom, format_fichier):
    if format_fichier not in ('html', 'pdf', 'csv'):
        raise Http404('Format inconnu.')
    document = _document(request, nom)
    if format_fichier == 'html':
        return render(request, 'partials/document.html', documents.en_apercu(request.commerce, document))
    if format_fichier == 'pdf':
        return documents.telechargement(
            documents.en_pdf(request.commerce, document), f'{document.nom_fichier}.pdf', 'application/pdf',
        )
    return documents.telechargement(
        documents.en_csv(request.commerce, document), f'{document.nom_fichier}.csv', 'text/csv; charset=utf-8',
    )
