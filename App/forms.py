from django import forms
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import Commande, Commerce, Depense, Fournisseur, Produit

QUANTITE_MAX = 1_000_000

CLASSE_CHAMP = (
    'w-full rounded border border-outline-variant bg-surface px-3 py-2.5 font-body text-body-md '
    'text-on-surface focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary'
)
CLASSE_CASE = 'w-5 h-5 rounded-sm border-outline-variant text-primary focus:ring-primary'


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


def fournisseur_par_nom(commerce, nom):
    """Retrouve un fournisseur sans tenir compte de la casse, ou le crée."""
    nom = (nom or '').strip()
    if not nom:
        return None
    # Comparaison en Python : SQLite ignore la casse des lettres accentuées dans iexact
    for fournisseur in commerce.fournisseurs.all():
        if fournisseur.nom.casefold() == nom.casefold():
            return fournisseur
    return Fournisseur.objects.create(commerce=commerce, nom=nom)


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
            'alertes_stock', 'fond_de_caisse',
        ]

    def clean_seuil_alerte_defaut(self):
        seuil = self.cleaned_data['seuil_alerte_defaut']
        if seuil < 1:
            raise ValidationError('Le seuil doit être au moins égal à 1.')
        return seuil


class ProduitForm(StyleMixin, forms.ModelForm):
    fournisseur_nom = forms.CharField(label='Fournisseur (facultatif)', max_length=150, required=False)
    quantite = forms.IntegerField(label='Quantité', min_value=0, max_value=QUANTITE_MAX)
    seuil_alerte = forms.IntegerField(label="Seuil d'alerte", min_value=0, max_value=QUANTITE_MAX)
    prix_achat = forms.DecimalField(label="Prix d'achat", min_value=0, max_digits=12, decimal_places=2)
    prix_vente = forms.DecimalField(label='Prix de vente', min_value=1, max_digits=12, decimal_places=2)
    unite = forms.CharField(label='Unité', max_length=30, required=False)

    class Meta:
        model = Produit
        fields = ['nom', 'categorie', 'prix_achat', 'prix_vente', 'quantite', 'seuil_alerte', 'unite']

    def __init__(self, *args, commerce, **kwargs):
        super().__init__(*args, **kwargs)
        self.commerce = commerce
        if self.instance.pk and self.instance.fournisseur:
            self.initial['fournisseur_nom'] = self.instance.fournisseur.nom

    def clean_unite(self):
        return self.cleaned_data['unite'] or 'unité'


class ApprovisionnementForm(forms.Form):
    produit = forms.ModelChoiceField(label='Produit', queryset=Produit.objects.none())
    quantite = forms.IntegerField(label='Quantité à ajouter', min_value=1, max_value=QUANTITE_MAX)
    prix_achat = forms.DecimalField(label="Prix d'achat unitaire", min_value=0, max_digits=12, decimal_places=2)
    fournisseur_nom = forms.CharField(label='Nom du fournisseur', max_length=150)
    date = forms.DateField(label="Date de l'approvisionnement")
    observation = forms.CharField(label='Observation', required=False, max_length=1000)
    paye_en_caisse = forms.BooleanField(label='Réglé avec la caisse', required=False)

    def __init__(self, *args, commerce, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['produit'].queryset = commerce.produits.all()

    def clean_date(self):
        return _date_non_future(self.cleaned_data['date'])


class CommandeForm(forms.Form):
    nom_client = forms.CharField(label='Nom du client', max_length=150)
    date_commande = forms.DateField(label='Date de la commande')
    statut_paiement = forms.ChoiceField(label='Statut du paiement', choices=Commande.STATUTS_PAIEMENT)

    def clean_date_commande(self):
        return _date_non_future(self.cleaned_data['date_commande'])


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
        autres = self.commerce.fournisseurs.exclude(pk=self.instance.pk)
        if any(f.nom.casefold() == nom.casefold() for f in autres):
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
