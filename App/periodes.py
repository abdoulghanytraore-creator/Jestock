"""Périodes des bilans : jour, semaine, mois, trimestre, année, dates choisies ou tout.

L'année est une année d'activité : elle commence le jour de l'inscription du
commerçant et repart à chaque anniversaire.
"""
from dataclasses import dataclass
from datetime import date, timedelta

from django.utils import timezone
from django.utils.formats import date_format

TYPES = {
    'today': "Aujourd'hui", 'week': 'Cette semaine', 'month': 'Ce mois', 'quarter': 'Ce trimestre',
    'year': 'Cette année', 'custom': 'Période personnalisée',
}
TOUT = 'all'
NOMS_FICHIER = {'today': 'jour', 'week': 'semaine', 'month': 'mois', 'quarter': 'trimestre', 'year': 'annee'}


def _jour(valeur):
    return date_format(valeur, 'd/m/Y')


@dataclass(frozen=True)
class Periode:
    type: str
    debut: date | None = None
    fin: date | None = None

    @property
    def libelle(self):
        if self.type == 'today':
            return _jour(self.debut)
        if self.type == 'week':
            return f"Semaine du {_jour(self.debut)} au {_jour(self.fin)}"
        if self.type == 'month':
            return date_format(self.debut, 'F Y').capitalize()
        if self.type == 'quarter':
            return f"Trimestre du {_jour(self.debut)} au {_jour(self.fin)}"
        if self.type == 'year':
            if (self.debut.month, self.debut.day) == (1, 1):
                return f"Année {self.debut.year}"
            return f"Année du {_jour(self.debut)} au {_jour(self.fin)}"
        if self.type == 'custom':
            return f"Du {_jour(self.debut)} au {_jour(self.fin)}"
        return 'Depuis le début'

    @property
    def nom_fichier(self):
        if self.type == TOUT:
            return 'complet'
        if self.type == 'custom':
            return f'du-{self.debut.isoformat()}-au-{self.fin.isoformat()}'
        return f'{NOMS_FICHIER[self.type]}-{self.debut.isoformat()}'


def origine(commerce):
    """Jour de l'inscription : point de départ des années d'activité."""
    return timezone.localdate(commerce.proprietaire.date_joined)


def _anniversaire(depart, annee):
    try:
        return depart.replace(year=annee)
    except ValueError:  # inscrit un 29 février
        return date(annee, 2, 28)


def annee_activite(depart, jour):
    """L'année d'activité qui contient `jour`."""
    debut = _anniversaire(depart, jour.year)
    if debut > jour:
        debut = _anniversaire(depart, jour.year - 1)
    return Periode('year', debut, _anniversaire(depart, debut.year + 1) - timedelta(days=1))


def creer(type_, jour=None, fin=None, depart=None):
    """`depart` : jour de l'inscription ; sans lui, l'année est celle du calendrier."""
    jour = jour or timezone.localdate()
    if type_ == TOUT:
        return Periode(TOUT)
    if type_ == 'custom':
        fin = fin or timezone.localdate()
        return Periode(type_, min(jour, fin), max(jour, fin))
    if type_ == 'today':
        return Periode(type_, jour, jour)
    if type_ == 'week':
        lundi = jour - timedelta(days=jour.weekday())
        return Periode(type_, lundi, lundi + timedelta(days=6))
    if type_ == 'year':
        return annee_activite(depart or date(jour.year, 1, 1), jour)
    if type_ == 'quarter':
        debut = date(jour.year, (jour.month - 1) // 3 * 3 + 1, 1)
        suivant = (debut + timedelta(days=95)).replace(day=1)
        return Periode(type_, debut, suivant - timedelta(days=1))
    debut = jour.replace(day=1)
    mois_suivant = (debut + timedelta(days=32)).replace(day=1)
    return Periode('month', debut, mois_suivant - timedelta(days=1))


def _date(texte):
    try:
        jour = date.fromisoformat(texte or '')
    except ValueError:
        return None
    return jour if 2000 <= jour.year <= 2100 else None


def depuis_requete(request, defaut='month'):
    """Lit ?periode=...&date=... ou &debut=...&fin=..., en ignorant les valeurs fantaisistes."""
    type_ = request.GET.get('periode', defaut)
    if type_ not in TYPES and type_ != TOUT:
        type_ = defaut
    if type_ == 'custom':
        return creer(type_, _date(request.GET.get('debut')) or timezone.localdate().replace(day=1),
                     _date(request.GET.get('fin')))
    depart = origine(request.commerce) if type_ == 'year' else None
    return creer(type_, _date(request.GET.get('date')), depart=depart)
