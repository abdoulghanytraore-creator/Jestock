from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def montant(valeur, devise='FCFA'):
    """Affiche 12500 sous la forme « 12 500 FCFA »."""
    valeur = Decimal(valeur or 0).quantize(Decimal('0.01'))
    decimales = 0 if devise == 'FCFA' and valeur == valeur.to_integral_value() else 2
    texte = f"{valeur:,.{decimales}f}".replace(',', ' ').replace('.', ',')
    return f"{texte} {devise}"
