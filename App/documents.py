"""Fabrication des fichiers téléchargeables : PDF et tableaux pour Excel (CSV).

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
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, A5
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import Commande
from .templatetags.jestock import montant

BORDEAUX = colors.HexColor('#800000')
GRIS = colors.HexColor('#F5F5F5')
TRAIT = colors.HexColor('#D9D9D9')

TITRE = ParagraphStyle('titre', fontName='Helvetica-Bold', fontSize=16, leading=20, textColor=BORDEAUX)
BOUTIQUE = ParagraphStyle('boutique', fontName='Helvetica-Bold', fontSize=12, leading=15)
TEXTE = ParagraphStyle('texte', fontName='Helvetica', fontSize=9, leading=12)
GRAS = ParagraphStyle('gras', parent=TEXTE, fontName='Helvetica-Bold')
DROITE = ParagraphStyle('droite', parent=TEXTE, alignment=TA_RIGHT)
DROITE_GRAS = ParagraphStyle('droite-gras', parent=GRAS, alignment=TA_RIGHT)
ENTETE = ParagraphStyle('entete', parent=GRAS, textColor=colors.white)
ENTETE_DROITE = ParagraphStyle('entete-droite', parent=ENTETE, alignment=TA_RIGHT)
SOUS_TITRE = ParagraphStyle('sous-titre', parent=GRAS, fontSize=11, leading=14, spaceBefore=10, spaceAfter=4)
CENTRE = ParagraphStyle('centre', parent=TEXTE, alignment=TA_CENTER)


@dataclass
class Section:
    titre: str
    colonnes: list
    lignes: list
    total: list | None = None


@dataclass
class Document:
    titre: str
    sous_titre: str
    nom_fichier: str
    resume: list = field(default_factory=list)  # paires (libellé, valeur)
    sections: list = field(default_factory=list)


def _texte(valeur, devise):
    if isinstance(valeur, Decimal):
        return montant(valeur, devise)
    return '' if valeur is None else str(valeur)


def _p(texte, style=TEXTE):
    return Paragraph(escape(texte), style)


def _entete_boutique(commerce):
    elements = [_p(commerce.nom, BOUTIQUE)]
    coordonnees = ' · '.join(v for v in (commerce.adresse, commerce.telephone) if v)
    if coordonnees:
        elements.append(_p(coordonnees))
    return elements


def _tableau(section, devise, largeur):
    nombre = len(section.colonnes)
    # Une colonne est alignée à droite si elle contient des nombres
    toutes = section.lignes + ([section.total] if section.total else [])
    droite = [any(isinstance(l[i], (Decimal, int)) for l in toutes) for i in range(nombre)]

    donnees = [[_p(c, ENTETE_DROITE if droite[i] else ENTETE) for i, c in enumerate(section.colonnes)]]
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
        ('BACKGROUND', (0, 0), (-1, 0), BORDEAUX),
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


def _pied_de_page(canvas, doc):
    canvas.saveState()
    canvas.setFont('Helvetica', 7)
    canvas.setFillColor(colors.grey)
    edite = date_format(timezone.localtime(), 'd/m/Y H:i')
    canvas.drawString(doc.leftMargin, 8 * mm, f'Édité le {edite} avec JeStock')
    canvas.drawRightString(doc.pagesize[0] - doc.rightMargin, 8 * mm, f'Page {doc.page}')
    canvas.restoreState()


def _construire(elements, titre, taille, marge):
    tampon = io.BytesIO()
    doc = SimpleDocTemplate(
        tampon, pagesize=taille, title=titre,
        leftMargin=marge, rightMargin=marge, topMargin=marge, bottomMargin=15 * mm,
    )
    doc.build(elements, onFirstPage=_pied_de_page, onLaterPages=_pied_de_page)
    return tampon.getvalue()


def en_pdf(commerce, document):
    marge = 15 * mm
    largeur = A4[0] - 2 * marge
    elements = _entete_boutique(commerce) + [
        Spacer(1, 6 * mm), _p(document.titre, TITRE), _p(document.sous_titre),
    ]
    if document.resume:
        resume = Table(
            [[_p(libelle), _p(_texte(valeur, commerce.devise), DROITE_GRAS)] for libelle, valeur in document.resume],
            colWidths=[largeur * 0.4, largeur * 0.25], hAlign='LEFT',
        )
        resume.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), GRIS), ('LINEBELOW', (0, 0), (-1, -1), 0.4, TRAIT)]))
        elements += [Spacer(1, 4 * mm), resume]
    for section in document.sections:
        elements += [_p(section.titre, SOUS_TITRE), _tableau(section, commerce.devise, largeur)]
    return _construire(elements, document.titre, A4, marge)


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
    # La marque BOM permet à Excel de lire correctement les accents
    return tampon.getvalue().encode('utf-8-sig')


def telechargement(contenu, nom_fichier, type_mime):
    reponse = HttpResponse(contenu, content_type=type_mime)
    reponse['Content-Disposition'] = f'attachment; filename="{nom_fichier}"'
    return reponse


def recu_pdf(commande):
    """Reçu au format A5 d'une commande."""
    commerce = commande.commerce
    devise = commerce.devise
    marge = 10 * mm
    largeur = A5[0] - 2 * marge

    elements = _entete_boutique(commerce) + [
        Spacer(1, 5 * mm),
        _p(f'Reçu n° {commande.reference}', TITRE),
        _p(f"Date : {date_format(commande.date_commande, 'd/m/Y')}"),
        _p(f'Client : {commande.nom_client}'),
    ]
    if commande.client and commande.client.telephone:
        elements.append(_p(f'Téléphone : {commande.client.telephone}'))
    if commande.annulee:
        elements.append(_p('COMMANDE ANNULÉE', TITRE))
    elements.append(Spacer(1, 4 * mm))

    articles = Section(
        titre='',
        colonnes=['Article', 'Qté', 'Prix unitaire', 'Montant'],
        lignes=[[l.nom_produit, l.quantite, l.prix_unitaire, l.montant] for l in commande.lignes.all()],
        total=['TOTAL', '', '', commande.total],
    )
    elements.append(_tableau(articles, devise, largeur))
    elements.append(Spacer(1, 5 * mm))

    if commande.statut_paiement == Commande.PAYEE:
        paiement = f'Payée ({commande.get_mode_paiement_display()})'
        if commande.date_paiement:
            paiement += f" le {date_format(commande.date_paiement, 'd/m/Y')}"
    else:
        paiement = f'En avoir : reste à payer {montant(commande.total, devise)}'
    elements.append(_p(f'Paiement : {paiement}', GRAS))
    livraison = (
        f"Livrée le {date_format(commande.date_livraison, 'd/m/Y')}" if commande.livree else 'À livrer'
    )
    elements.append(_p(f'Livraison : {livraison}'))
    elements += [Spacer(1, 8 * mm), _p('Merci pour votre confiance !', CENTRE)]
    return _construire(elements, f'Reçu {commande.reference}', A5, marge)
