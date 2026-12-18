from decimal import Decimal

from django import forms
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import (
    CATEGORIES_MATIERE, MODES_PAIEMENT, UNITES, Client, Commande, Commerce, Depense, Fournisseur,
    Ingredient, Produit,
)

QUANTITE_MAX = 1_000_000

CLASSE_CHAMP = (
    'w-full rounded border border-outline-variant bg-surface px-3 py-2.5 font-body text-body-md '
    'text-on-surface focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary'
)
CLASSE_CASE = 'w-5 h-5 rounded-sm border-outline-variant text-primary focus:ring-primary'

# Pour un achat : on peut aussi ne pas l'avoir encore payé
MODES_ACHAT = MODES_PAIEMENT + [('', 'Pas encore payé')]


class StyleMixin:
    """Applique le style JeStock aux champs rendus par Django."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for champ in self.fields.values():
            classe = CLASSE_CASE if isinstance(champ.widget, forms.CheckboxInput) else CLASSE_CHAMP
            champ.widget.attrs.setdefault('class', classe)


def _date_non_future(valeur):
    if valeur and valeur > timezone.localdate():
        raise ValidationError('La date ne peut pas être dans le futur.')
    return valeur


def _par_nom(queryset, nom):
    """Cherche sans tenir compte de la casse (SQLite ignore celle des lettres accentuées)."""
    return next((o for o in queryset if o.nom.casefold() == nom.casefold()), None)


def fournisseur_par_nom(commerce, nom):
    """Retrouve un fournisseur, ou le crée."""
    nom = (nom or '').strip()
    if not nom:
        return None
    return _par_nom(commerce.fournisseurs.all(), nom) or Fournisseur.objects.create(commerce=commerce, nom=nom)


def client_par_nom(commerce, nom, telephone=''):
    """Retrouve la fiche d'un client, ou la crée ; complète son téléphone s'il manquait."""
    nom = nom.strip()
    client = _par_nom(commerce.clients.all(), nom)
    if client is None:
        return Client.objects.create(commerce=commerce, nom=nom, telephone=telephone)
    if telephone and not client.telephone:
        client.telephone = telephone
        client.save(update_fields=['telephone'])
    return client


class InscriptionForm(forms.Form):
    nom_complet = forms.CharField(label='Nom complet', max_length=150)
    nom_commerce = forms.CharField(label='Nom du commerce', max_length=150)
    type_commerce = forms.ChoiceField(label='Type de commerce', choices=Commerce.TYPES_COMMERCE)
    identifiant = forms.CharField(label='E-mail ou téléphone', max_length=150)
    password = forms.CharField(label='Mot de passe', strip=False)

    def clean_identifiant(self):
        identifiant = self.cleaned_data['identifiant'].lower()
        if User.objects.filter(username__iexact=identifiant).exists():
            raise ValidationError('Un compte existe déjà avec cet e-mail ou ce numéro.')
        return identifiant

    def clean(self):
        donnees = super().clean()
        password = donnees.get('password')
        if password:
            identifiant = donnees.get('identifiant', '')
            utilisateur = User(
                username=identifiant,
                email=identifiant if '@' in identifiant else '',
                first_name=donnees.get('nom_complet', ''),
            )
            try:
                validate_password(password, user=utilisateur)
            except ValidationError as erreur:
                self.add_error('password', erreur)
        return donnees


class CommerceForm(StyleMixin, forms.ModelForm):
    """Création du commerce pour un compte qui n'en a pas encore."""

    class Meta:
        model = Commerce
        fields = ['nom', 'type_commerce', 'telephone']
        labels = {'type_commerce': 'Type de commerce'}


class ParametresForm(forms.ModelForm):
    class Meta:
        model = Commerce
        fields = [
            'nom', 'telephone', 'adresse', 'seuil_alerte_defaut', 'devise',
            'alertes_stock', 'fond_de_caisse', 'solde_initial_mobile', 'solde_initial_virement',
        ]

    def clean_seuil_alerte_defaut(self):
        seuil = self.cleaned_data['seuil_alerte_defaut']
        if seuil < 1:
            raise ValidationError('Le seuil doit être au moins égal à 1.')
        return seuil


def _code_libre(manager, commerce, code, instance):
    if code and manager.filter(commerce=commerce, code__iexact=code).exclude(pk=instance.pk).exists():
        raise ValidationError('Ce code article existe déjà dans le stock.')
    return code


class ProduitForm(forms.ModelForm):
    """Produit à vendre."""

    code = forms.CharField(label='Code article', max_length=20, required=False)
    unite = forms.CharField(label='Unité', max_length=30, required=False)
    prix_achat = forms.DecimalField(label="Prix d'achat / Coût", min_value=0, max_digits=12, decimal_places=2)
    prix_vente = forms.DecimalField(label='Prix de vente', min_value=1, max_digits=12, decimal_places=2)
    quantite = forms.IntegerField(label='Quantité disponible', min_value=0, max_value=QUANTITE_MAX)
    seuil_alerte = forms.IntegerField(label="Seuil d'alerte", min_value=0, max_value=QUANTITE_MAX)
    fournisseur_nom = forms.CharField(label='Fournisseur', max_length=150, required=False)

    class Meta:
        model = Produit
        fields = ['nom', 'code', 'categorie', 'unite', 'prix_achat', 'prix_vente', 'quantite', 'seuil_alerte']

    def __init__(self, *args, commerce, **kwargs):
        super().__init__(*args, **kwargs)
        self.commerce = commerce

    def clean_unite(self):
        return self.cleaned_data['unite'] or 'unité'

    def clean_code(self):
        return _code_libre(Produit.objects, self.commerce, self.cleaned_data['code'], self.instance)


class MatiereForm(forms.ModelForm):
    """Matière première."""

    code = forms.CharField(label='Code article', max_length=20, required=False)
    categorie = forms.ChoiceField(label='Catégorie', choices=CATEGORIES_MATIERE)
    unite = forms.ChoiceField(label='Unité de mesure', choices=[(u, u) for u in UNITES])
    contenu_paquet = forms.DecimalField(
        label="Contenu d'un paquet", min_value=Decimal('0.001'), max_digits=12, decimal_places=3, required=False,
    )
    unite_contenu = forms.ChoiceField(
        label='Unité du contenu', required=False, choices=[('', 'Unité libre')] + [(u, u) for u in UNITES[:-1]],
    )
    prix_unitaire = forms.DecimalField(label="Prix d'achat / Coût", min_value=0, max_digits=14, decimal_places=4)
    quantite = forms.DecimalField(label='Quantité disponible', min_value=0, max_digits=12, decimal_places=3)
    seuil_alerte = forms.DecimalField(label="Seuil d'alerte", min_value=0, max_digits=12, decimal_places=3)
    fournisseur_nom = forms.CharField(label='Fournisseur', max_length=150, required=False)

    class Meta:
        model = Ingredient
        fields = [
            'nom', 'code', 'categorie', 'unite', 'contenu_paquet', 'unite_contenu', 'prix_unitaire',
            'quantite', 'seuil_alerte',
        ]

    def __init__(self, *args, commerce, **kwargs):
        super().__init__(*args, **kwargs)
        self.commerce = commerce

    def clean_code(self):
        return _code_libre(Ingredient.objects, self.commerce, self.cleaned_data['code'], self.instance)

    def clean(self):
        donnees = super().clean()
        nom = donnees.get('nom')
        if nom and _par_nom(self.commerce.ingredients.exclude(pk=self.instance.pk), nom):
            self.add_error('nom', 'Cette matière première existe déjà.')
        if donnees.get('unite') != 'paquet':
            donnees.update(contenu_paquet=None, unite_contenu='')
        return donnees


class EntreeProduitForm(forms.Form):
    """Fabrication (produit avec recette) ou achat d'un produit."""

    produit = forms.ModelChoiceField(label='Produit', queryset=Produit.objects.none())
    quantite = forms.IntegerField(label='Quantité', min_value=1, max_value=QUANTITE_MAX)
    date = forms.DateField(label='Date')
    prix_achat = forms.DecimalField(
        label="Prix d'achat unitaire", min_value=0, max_digits=12, decimal_places=2, required=False,
    )
    fournisseur_nom = forms.CharField(label='Nom du fournisseur', max_length=150, required=False)
    mode_paiement = forms.ChoiceField(label='Payé avec', choices=MODES_ACHAT, required=False)
    observation = forms.CharField(label='Observation', required=False, max_length=1000)

    def __init__(self, *args, commerce, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['produit'].queryset = commerce.produits.all()

    def clean_date(self):
        return _date_non_future(self.cleaned_data['date'])


class AchatMatiereForm(forms.Form):
    matiere = forms.ModelChoiceField(label='Matière première', queryset=Ingredient.objects.none())
    quantite = forms.DecimalField(
        label='Quantité achetée', min_value=Decimal('0.001'), max_value=QUANTITE_MAX,
        max_digits=12, decimal_places=3,
    )
    date = forms.DateField(label="Date d'approvisionnement")
    prix_unitaire = forms.DecimalField(label="Prix d'achat unitaire", min_value=0, max_digits=12, decimal_places=2)
    fournisseur_nom = forms.CharField(label='Nom du fournisseur', max_length=150)
    mode_paiement = forms.ChoiceField(label='Payé avec', choices=MODES_ACHAT, required=False)
    observation = forms.CharField(label='Observation', required=False, max_length=1000)

    def __init__(self, *args, commerce, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['matiere'].queryset = commerce.ingredients.all()

    def clean_date(self):
        return _date_non_future(self.cleaned_data['date'])


class CommandeForm(forms.Form):
    nom_client = forms.CharField(label='Nom du client', max_length=150)
    telephone_client = forms.CharField(label='Téléphone du client', max_length=40, required=False)
    date_commande = forms.DateField(label='Date de la commande')
    statut_paiement = forms.ChoiceField(label='Statut du paiement', choices=Commande.STATUTS_PAIEMENT)
    mode_paiement = forms.ChoiceField(label='Mode de paiement', choices=MODES_PAIEMENT)

    def clean_date_commande(self):
        return _date_non_future(self.cleaned_data['date_commande'])


class LivraisonForm(forms.Form):
    statut = forms.ChoiceField(label='Statut de livraison', choices=[('livree', 'Livrée'), ('non-livree', 'Non livrée')])
    date_livraison = forms.DateField(label='Date réelle de livraison', required=False)

    def clean_date_livraison(self):
        return _date_non_future(self.cleaned_data['date_livraison'])


class DepenseForm(forms.ModelForm):
    class Meta:
        model = Depense
        fields = ['libelle', 'categorie', 'montant', 'date', 'mode_paiement', 'observation']

    def clean_date(self):
        return _date_non_future(self.cleaned_data['date'])


class FournisseurForm(StyleMixin, forms.ModelForm):
    class Meta:
        model = Fournisseur
        fields = ['nom', 'telephone', 'ville']

    def __init__(self, *args, commerce, **kwargs):
        super().__init__(*args, **kwargs)
        self.commerce = commerce

    def clean_nom(self):
        nom = self.cleaned_data['nom']
        if _par_nom(self.commerce.fournisseurs.exclude(pk=self.instance.pk), nom):
            raise ValidationError('Ce fournisseur existe déjà.')
        return nom


class MotDePasseForm(StyleMixin, PasswordChangeForm):
    pass


def liste_erreurs(formulaire):
    """Transforme les erreurs d'un formulaire en phrases lisibles."""
    messages = []
    for nom, erreurs in formulaire.errors.items():
        champ = formulaire.fields.get(nom)
        prefixe = f"{champ.label or nom.replace('_', ' ').capitalize()} : " if champ else ''
        messages.extend(prefixe + str(e) for e in erreurs)
    return messages
