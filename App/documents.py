"""Mise en forme d'un rapport : aperçu à l'écran, PDF et tableau pour Excel (CSV).

Dans les tableaux, une valeur Decimal est un montant d'argent ; les quantités
sont passées déjà mises en forme (texte).
"""
import csv
import io
from dataclasses import dataclass, field
from decimal import Decimal
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.utils import timezone
from django.utils.formats import date_format
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .templatetags.jestock import montant

BORDEAUX = colors.HexColor('#800000')
ROSE = colors.HexColor('#FDF2F2')
GRIS = colors.HexColor('#F5F5F5')
TRAIT = colors.HexColor('#E5E7EB')

BOUTIQUE = ParagraphStyle('boutique', fontName='Helvetica-Bold', fontSize=13, leading=16)
TEXTE = ParagraphStyle('texte', fontName='Helvetica', fontSize=9, leading=12)
GRAS = ParagraphStyle('gras', parent=TEXTE, fontName='Helvetica-Bold')
DROITE = ParagraphStyle('droite', parent=TEXTE, alignment=TA_RIGHT)
DROITE_GRAS = ParagraphStyle('droite-gras', parent=GRAS, alignment=TA_RIGHT)
TITRE = ParagraphStyle(
    'titre', parent=DROITE_GRAS, fontSize=16, leading=20, textColor=BORDEAUX,
)
SOUS_TITRE = ParagraphStyle(
    'sous-titre', parent=GRAS, fontSize=11, leading=14, spaceBefore=10, spaceAfter=4, textColor=BORDEAUX,
)


@dataclass
class Section:
    titre: str
    colonnes: list
    lignes: list
    total: list | None = None
    nouvelle_page: bool = False


@dataclass
class Document:
    titre: str
    sous_titre: str
    nom_fichier: str
    resume: list = field(default_factory=list)  # paires (libellé, valeur)
    sections: list = field(default_factory=list)
    encadre: list = field(default_factory=list)  # lignes sur la personne concernée
    mention: str = ''  # ex. « PAYÉE », « CLIENT À JOUR »
    note: str = ''
    resume_apres: bool = False  # totaux sous les tableaux plutôt qu'au-dessus


def _texte(valeur, devise):
    if isinstance(valeur, Decimal):
        return montant(valeur, devise)
    return '' if valeur is None else str(valeur)


def _alignements(section):
    """Une colonne est alignée à droite si elle contient des nombres."""
    toutes = section.lignes + ([section.total] if section.total else [])
    return [any(isinstance(l[i], (Decimal, int)) for l in toutes) for i in range(len(section.colonnes))]


def en_apercu(commerce, document):
    """Données prêtes à afficher dans la fenêtre d'aperçu."""
    devise = commerce.devise

    def cellules(valeurs, droite):
        return [{'texte': _texte(v, devise), 'droite': d} for v, d in zip(valeurs, droite)]

    sections = []
    for section in document.sections:
        droite = _alignements(section)
        sections.append({
            'titre': section.titre,
            'colonnes': cellules(section.colonnes, droite),
            'lignes': [cellules(l, droite) for l in section.lignes],
            'total': cellules(section.total, droite) if section.total else None,
        })
    return {
        'commerce': commerce,
        'document': document,
        'resume': [(libelle, _texte(valeur, devise)) for libelle, valeur in document.resume],
        'sections': sections,
        'genere_le': date_format(timezone.localtime(), 'd/m/Y H:i'),
    }


def _p(texte, style=TEXTE):
    return Paragraph(escape(texte), style)


def _entete(commerce, document, largeur):
    gauche = [_p(commerce.nom, BOUTIQUE)]
    gauche += [_p(v) for v in (commerce.adresse, commerce.telephone) if v]
    droite = [_p(document.titre.upper(), TITRE), _p(document.sous_titre, DROITE)]
    table = Table([[gauche, droite]], colWidths=[largeur * 0.45, largeur * 0.55])
    table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LINEBELOW', (0, 0), (-1, -1), 1.5, BORDEAUX),
        ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
    ]))
    return table


def _tableau(section, devise, largeur):
    nombre = len(section.colonnes)
    toutes = section.lignes + ([section.total] if section.total else [])
    droite = _alignements(section)

    donnees = [[_p(c, DROITE_GRAS if droite[i] else GRAS) for i, c in enumerate(section.colonnes)]]
    for ligne in section.lignes:
        donnees.append([_p(_texte(v, devise), DROITE if droite[i] else TEXTE) for i, v in enumerate(ligne)])
    if not section.lignes:
        donnees.append([_p('Aucune donnée sur cette période.')] + [''] * (nombre - 1))
    if section.total:
        donnees.append(
            [_p(_texte(v, devise), DROITE_GRAS if droite[i] else GRAS) for i, v in enumerate(section.total)]
        )

    # Largeur de chaque colonne proportionnelle à la longueur de son contenu
    poids = []
    for i in range(nombre):
        longueurs = [len(_texte(l[i], devise)) for l in toutes] + [len(section.colonnes[i])]
        poids.append(min(max(longueurs), 40) + 4)
    table = Table(donnees, colWidths=[largeur * p / sum(poids) for p in poids], repeatRows=1)

    style = [
        ('BACKGROUND', (0, 0), (-1, 0), GRIS),
        ('LINEABOVE', (0, 0), (-1, 0), 0.7, BORDEAUX),
        ('LINEBELOW', (0, 0), (-1, 0), 1.2, BORDEAUX),
        ('LINEBELOW', (0, 1), (-1, -1), 0.4, TRAIT),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
    ]
    if not section.lignes:
        style.append(('SPAN', (0, 1), (-1, 1)))
    if section.total:
        style.append(('BACKGROUND', (0, -1), (-1, -1), GRIS))
    table.setStyle(TableStyle(style))
    return table


def en_pdf(commerce, document):
    marge = 14 * mm
    largeur = A4[0] - 2 * marge
    elements = [_entete(commerce, document, largeur)]

    if document.encadre or document.mention:
        gauche = [_p(document.encadre[0], BOUTIQUE)] + [_p(t) for t in document.encadre[1:]] if document.encadre else []
        bloc = Table([[gauche, [_p(document.mention, TITRE)]]], colWidths=[largeur * 0.55, largeur * 0.45])
        bloc.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), ROSE), ('LINEBEFORE', (0, 0), (0, -1), 3, BORDEAUX),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 7), ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
        ]))
        elements += [Spacer(1, 4 * mm), bloc]

    def resume(alignement):
        table = Table(
            [[_p(libelle), _p(_texte(valeur, commerce.devise), DROITE_GRAS)] for libelle, valeur in document.resume],
            colWidths=[largeur * 0.4, largeur * 0.25], hAlign=alignement,
        )
        table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), GRIS), ('LINEBELOW', (0, 0), (-1, -1), 0.4, TRAIT)]))
        return [Spacer(1, 4 * mm), table]

    if document.resume and not document.resume_apres:
        elements += resume('LEFT')

    for section in document.sections:
        if section.nouvelle_page:
            elements.append(PageBreak())
        if section.titre:
            elements.append(_p(section.titre, SOUS_TITRE))
        else:
            elements.append(Spacer(1, 5 * mm))
        elements.append(_tableau(section, commerce.devise, largeur))

    if document.resume and document.resume_apres:
        elements += resume('RIGHT')

    if document.note:
        elements += [Spacer(1, 8 * mm), _p(document.note)]

    def pied(canvas, doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 7)
        canvas.setFillColor(colors.grey)
        edite = date_format(timezone.localtime(), 'd/m/Y H:i')
        canvas.drawString(doc.leftMargin, 8 * mm, f'Édité le {edite} avec JeStock')
        canvas.drawRightString(doc.pagesize[0] - doc.rightMargin, 8 * mm, f'Page {doc.page}')
        canvas.restoreState()

    tampon = io.BytesIO()
    doc = SimpleDocTemplate(
        tampon, pagesize=A4, title=document.titre,
        leftMargin=marge, rightMargin=marge, topMargin=marge, bottomMargin=15 * mm,
    )
    doc.build(elements, onFirstPage=pied, onLaterPages=pied)
    return tampon.getvalue()


def _cellule_csv(valeur):
    if isinstance(valeur, Decimal):
        entier = valeur == valeur.to_integral_value()
        return f'{valeur:.0f}' if entier else f'{valeur:.2f}'.replace('.', ',')
    if isinstance(valeur, int):
        return valeur
    texte = '' if valeur is None else str(valeur)
    # Empêche Excel d'interpréter une saisie comme une formule
    if texte.startswith(('=', '+', '-', '@', '\t', '\r')):
        texte = "'" + texte
    return texte


def en_csv(commerce, document):
    tampon = io.StringIO()
    ecrire = csv.writer(tampon, delimiter=';').writerow

    def ligne(valeurs):
        ecrire([_cellule_csv(v) for v in valeurs])

    ligne([commerce.nom])
    ligne([document.titre, document.sous_titre])
    ligne([f'Montants en {commerce.devise}'])
    for texte in document.encadre + ([document.mention] if document.mention else []):
        ligne([texte])
    if document.resume:
        ligne([])
        for paire in document.resume:
            ligne(paire)
    for section in document.sections:
        ligne([])
        ligne([section.titre])
        ligne(section.colonnes)
        for valeurs in section.lignes:
            ligne(valeurs)
        if section.total:
            ligne(section.total)
    if document.note:
        ligne([])
        ligne([document.note])
    # La marque BOM permet à Excel de lire correctement les accents
    return tampon.getvalue().encode('utf-8-sig')


def telechargement(contenu, nom_fichier, type_mime):
    reponse = HttpResponse(contenu, content_type=type_mime)
    reponse['Content-Disposition'] = f'attachment; filename="{nom_fichier}"'
    return reponse
