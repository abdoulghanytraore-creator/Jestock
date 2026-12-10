"""Périodes des bilans : un jour, une semaine, un mois, une année ou tout."""
from dataclasses import dataclass
from datetime import date, timedelta

from django.utils import timezone
from django.utils.formats import date_format

TYPES = {'today': 'Jour', 'week': 'Semaine', 'month': 'Mois', 'year': 'Année'}
TOUT = 'all'


@dataclass(frozen=True)
class Periode:
    type: str
    debut: date | None = None
    fin: date | None = None

    @property
    def libelle(self):
        if self.type == 'today':
            return date_format(self.debut, 'd/m/Y')
        if self.type == 'week':
            return f"Semaine du {date_format(self.debut, 'd/m/Y')} au {date_format(self.fin, 'd/m/Y')}"
        if self.type == 'month':
            return date_format(self.debut, 'F Y').capitalize()
        if self.type == 'year':
            return f"Année {self.debut.year}"
        return 'Depuis le début'

    @property
    def date_repere(self):
        """Date conservée quand on change de type de période : aujourd'hui si elle est affichée."""
        aujourdhui = timezone.localdate()
        if self.debut and self.debut <= aujourdhui <= self.fin:
            return aujourdhui
        return self.debut

    @property
    def date_precedente(self):
        return (self.debut - timedelta(days=1)).isoformat() if self.debut else ''

    @property
    def date_suivante(self):
        """Premier jour de la période d'après, sauf si elle est dans le futur."""
        if not self.fin or self.fin >= timezone.localdate():
            return ''
        return (self.fin + timedelta(days=1)).isoformat()

    @property
    def parametres(self):
        """Paramètres d'adresse qui désignent cette période."""
        if self.type == TOUT:
            return f'periode={TOUT}'
        return f'periode={self.type}&date={self.debut.isoformat()}'

    @property
    def nom_fichier(self):
        noms = {'today': 'jour', 'week': 'semaine', 'month': 'mois', 'year': 'annee'}
        if self.type == TOUT:
            return 'complet'
        return f'{noms[self.type]}-{self.debut.isoformat()}'


def creer(type_, jour=None):
    jour = jour or timezone.localdate()
    if type_ == TOUT:
        return Periode(TOUT)
    if type_ == 'today':
        return Periode(type_, jour, jour)
    if type_ == 'week':
        lundi = jour - timedelta(days=jour.weekday())
        return Periode(type_, lundi, lundi + timedelta(days=6))
    if type_ == 'year':
        return Periode(type_, date(jour.year, 1, 1), date(jour.year, 12, 31))
    debut = jour.replace(day=1)
    mois_suivant = (debut + timedelta(days=32)).replace(day=1)
    return Periode('month', debut, mois_suivant - timedelta(days=1))


def depuis_requete(request, defaut='month', avec_tout=False):
    """Lit ?periode=...&date=... en ignorant les valeurs fantaisistes."""
    type_ = request.GET.get('periode', defaut)
    if type_ not in TYPES and not (avec_tout and type_ == TOUT):
        type_ = defaut
    try:
        jour = date.fromisoformat(request.GET.get('date', ''))
    except ValueError:
        jour = None
    if jour and not 2000 <= jour.year <= 2100:
        jour = None
    return creer(type_, jour)
