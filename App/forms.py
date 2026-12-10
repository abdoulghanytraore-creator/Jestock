from decimal import Decimal

from django import forms
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import (
    ESPECES, MODES_PAIEMENT, Client, Commande, Commerce, Depense, Fournisseur, Ingredient, Produit,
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


class ProduitForm(StyleMixin, forms.ModelForm):
    REVENTE = 'revente'
    FABRIQUE = 'fabrique'

    type_produit = forms.ChoiceField(
        label='Type de produit', required=False,
        choices=[(REVENTE, 'Je l\'achète puis je le revends'), (FABRIQUE, 'Je le fabrique avec des ingrédients')],
    )
    fournisseur_nom = forms.CharField(label='Fournisseur (facultatif)', max_length=150, required=False)
    quantite = forms.IntegerField(label='Quantité', min_value=0, max_value=QUANTITE_MAX, required=False)
    seuil_alerte = forms.IntegerField(label="Seuil d'alerte", min_value=0, max_value=QUANTITE_MAX, required=False)
    prix_achat = forms.DecimalField(
        label="Prix d'achat", min_value=0, max_digits=12, decimal_places=2, required=False,
    )
    prix_vente = forms.DecimalField(label='Prix de vente', min_value=1, max_digits=12, decimal_places=2)
    unite = forms.CharField(label='Unité', max_length=30, required=False)

    field_order = [
        'nom', 'categorie', 'type_produit', 'prix_vente', 'unite',
        'prix_achat', 'quantite', 'seuil_alerte', 'fournisseur_nom',
    ]
    # Champs sans objet pour un produit fabriqué
    CHAMPS_REVENTE = ['prix_achat', 'quantite', 'seuil_alerte', 'fournisseur_nom']

    class Meta:
        model = Produit
        fields = ['nom', 'categorie', 'prix_achat', 'prix_vente', 'quantite', 'seuil_alerte', 'unite']

    def __init__(self, *args, commerce, **kwargs):
        super().__init__(*args, **kwargs)
        self.commerce = commerce
        if self.instance.pk:
            self.initial['type_produit'] = self.FABRIQUE if self.instance.fabrique else self.REVENTE
            if self.instance.fournisseur:
                self.initial['fournisseur_nom'] = self.instance.fournisseur.nom

    def clean_unite(self):
        return self.cleaned_data['unite'] or 'unité'

    def clean(self):
        donnees = super().clean()
        fabrique = donnees.get('type_produit') == self.FABRIQUE
        self.instance.fabrique = fabrique
        if fabrique:
            donnees.update(prix_achat=Decimal('0'), quantite=0, seuil_alerte=0, fournisseur_nom='')
            for champ in self.CHAMPS_REVENTE:
                self.errors.pop(champ, None)
        else:
            for champ in ['prix_achat', 'quantite', 'seuil_alerte']:
                if donnees.get(champ) is None and champ not in self.errors:
                    self.add_error(champ, 'Ce champ est obligatoire.')
        return donnees


class ApprovisionnementForm(forms.Form):
    produit = forms.ModelChoiceField(label='Produit', queryset=Produit.objects.none())
    quantite = forms.IntegerField(label='Quantité à ajouter', min_value=1, max_value=QUANTITE_MAX)
    prix_achat = forms.DecimalField(label="Prix d'achat unitaire", min_value=0, max_digits=12, decimal_places=2)
    fournisseur_nom = forms.CharField(label='Nom du fournisseur', max_length=150)
    date = forms.DateField(label="Date de l'approvisionnement")
    observation = forms.CharField(label='Observation', required=False, max_length=1000)
    mode_paiement = forms.ChoiceField(label='Payé avec', choices=MODES_ACHAT, required=False)

    def __init__(self, *args, commerce, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['produit'].queryset = commerce.produits.filter(fabrique=False)

    def clean_date(self):
        return _date_non_future(self.cleaned_data['date'])


class CommandeForm(forms.Form):
    nom_client = forms.CharField(label='Nom du client', max_length=150)
    telephone_client = forms.CharField(label='Téléphone du client', max_length=40, required=False)
    date_commande = forms.DateField(label='Date de la commande')
    statut_paiement = forms.ChoiceField(label='Statut du paiement', choices=Commande.STATUTS_PAIEMENT)
    mode_paiement = forms.ChoiceField(label='Moyen de paiement', choices=MODES_PAIEMENT, required=False)

    def clean_date_commande(self):
        return _date_non_future(self.cleaned_data['date_commande'])

    def clean_mode_paiement(self):
        return self.cleaned_data['mode_paiement'] or ESPECES


class EncaissementForm(forms.Form):
    mode_paiement = forms.ChoiceField(label='Moyen de paiement', choices=MODES_PAIEMENT)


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


class ClientForm(StyleMixin, forms.ModelForm):
    class Meta:
        model = Client
        fields = ['nom', 'telephone']

    def __init__(self, *args, commerce, **kwargs):
        super().__init__(*args, **kwargs)
        self.commerce = commerce

    def clean_nom(self):
        nom = self.cleaned_data['nom']
        if _par_nom(self.commerce.clients.exclude(pk=self.instance.pk), nom):
            raise ValidationError('Un client porte déjà ce nom.')
        return nom


class IngredientForm(StyleMixin, forms.ModelForm):
    produit = forms.ModelChoiceField(
        label='Inventaire (pour quel produit ?)', queryset=Produit.objects.none(), required=False,
        empty_label='Commun à plusieurs produits',
    )
    unite = forms.CharField(label='Unité (kg, L, sachet…)', max_length=30)
    quantite = forms.DecimalField(label='Quantité en stock', min_value=0, max_digits=12, decimal_places=3)
    seuil_alerte = forms.DecimalField(label="Seuil d'alerte", min_value=0, max_digits=12, decimal_places=3)
    prix_unitaire = forms.DecimalField(
        label="Prix d'achat d'une unité", min_value=0, max_digits=14, decimal_places=4, required=False,
    )

    class Meta:
        model = Ingredient
        fields = ['nom', 'produit', 'unite', 'quantite', 'seuil_alerte', 'prix_unitaire']

    def __init__(self, *args, commerce, **kwargs):
        super().__init__(*args, **kwargs)
        self.commerce = commerce
        choix = commerce.produits.filter(fabrique=True)
        if self.instance.pk and self.instance.produit_id:
            choix = choix | commerce.produits.filter(pk=self.instance.produit_id)
        self.fields['produit'].queryset = choix.order_by('nom')
        self.fields['produit'].label_from_instance = lambda p: p.nom

    def clean_prix_unitaire(self):
        return self.cleaned_data['prix_unitaire'] or Decimal('0')

    def clean(self):
        donnees = super().clean()
        nom = donnees.get('nom')
        if nom:
            meme_inventaire = self.commerce.ingredients.filter(produit=donnees.get('produit'))
            if _par_nom(meme_inventaire.exclude(pk=self.instance.pk), nom):
                self.add_error('nom', 'Cet ingrédient existe déjà dans cet inventaire.')
        return donnees


class AchatIngredientForm(forms.Form):
    ingredient = forms.ModelChoiceField(label='Ingrédient', queryset=Ingredient.objects.none())
    quantite = forms.DecimalField(
        label='Quantité achetée', min_value=Decimal('0.001'), max_value=QUANTITE_MAX,
        max_digits=12, decimal_places=3,
    )
    montant_total = forms.DecimalField(label='Prix total payé', min_value=0, max_digits=12, decimal_places=2)
    mode_paiement = forms.ChoiceField(label='Payé avec', choices=MODES_ACHAT, required=False)
    date = forms.DateField(label="Date de l'achat")
    observation = forms.CharField(label='Observation', required=False, max_length=1000)

    def __init__(self, *args, commerce, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['ingredient'].queryset = commerce.ingredients.all()

    def clean_date(self):
        return _date_non_future(self.cleaned_data['date'])


class LigneRecetteForm(StyleMixin, forms.Form):
    ingredient = forms.ModelChoiceField(label='Ingrédient', queryset=Ingredient.objects.none())
    quantite = forms.DecimalField(
        label='Quantité utilisée', min_value=Decimal('0.001'), max_value=QUANTITE_MAX,
        max_digits=12, decimal_places=3,
    )

    def __init__(self, *args, produit, **kwargs):
        super().__init__(*args, **kwargs)
        champ = self.fields['ingredient']
        # Les ingrédients de ce produit et les communs ; pas ceux réservés à un autre
        champ.queryset = (
            produit.commerce.ingredients.filter(produit=produit)
            | produit.commerce.ingredients.filter(produit=None)
        )
        champ.label_from_instance = lambda i: f"{i.nom} ({i.unite})" + ('' if i.produit_id else ' · commun')


class RendementForm(StyleMixin, forms.Form):
    rendement_recette = forms.IntegerField(
        label='Cette recette permet de faire (nombre d\'unités)', min_value=1, max_value=QUANTITE_MAX,
    )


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
