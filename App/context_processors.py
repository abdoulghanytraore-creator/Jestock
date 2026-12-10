from django.db.models import F


def jestock(request):
    """Données communes à toutes les pages d'un commerce connecté."""
    commerce = getattr(request, 'commerce', None)
    if commerce is None:
        return {}
    nom = request.user.first_name or request.user.username
    initiales = ''.join(mot[0] for mot in nom.split()[:2]).upper()
    return {
        'commerce': commerce,
        'devise': commerce.devise,
        'initiales': initiales or 'JS',
        'nb_stock_faible': commerce.produits.filter(fabrique=False, quantite__lte=F('seuil_alerte')).count(),
        'nb_ingredients_faibles': commerce.ingredients.filter(quantite__lte=F('seuil_alerte')).count(),
        # Saisie à réafficher après une erreur, lue une seule fois
        'etat_formulaire': request.session.pop('etat_formulaire', None),
    }
