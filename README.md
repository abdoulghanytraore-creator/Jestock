# JeStock

Application Django de gestion pour les petits commerces : produits vendus, ingrédients et recettes,
fournisseurs, commandes et reçus, clients, caisse et dépenses, bilans téléchargeables.

## Installation

Il faut Python 3.12 ou plus récent.

```powershell
python -m venv .venv
.venv\Scripts\activate          # Linux / macOS : source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Puis ouvrir http://127.0.0.1:8000/ et créer un compte.

Pour accéder à `/admin/` : `python manage.py createsuperuser`.

> **Après une mise à jour du code**, relancer `pip install -r requirements.txt` et `python manage.py migrate`.
> La base `db.sqlite3` n'est plus versionnée : sauvegardez la vôtre avant un `git pull` qui la retire du dépôt.

## Tests

```powershell
python manage.py test App
```

## Modifier les styles

La feuille de style compilée (`App/static/App/css/app.css`) est versionnée : Node.js n'est nécessaire
que si vous changez des classes Tailwind dans les gabarits, le JavaScript ou `assets/app.css`.

```powershell
npm install
npm run css          # ou : npm run css:watch
```

## Mise en ligne

Variables d'environnement à définir :

| Variable | Valeur |
|---|---|
| `DJANGO_DEBUG` | `0` |
| `DJANGO_SECRET_KEY` | une **nouvelle** clé, jamais celle de l'historique Git |
| `DJANGO_ALLOWED_HOSTS` | `exemple.com,www.exemple.com` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://exemple.com` (si derrière un proxy) |
| `DJANGO_SSL_REDIRECT` | `0` seulement si la redirection HTTPS est faite ailleurs |

Générer une clé :

```powershell
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

Puis `python manage.py collectstatic` et lancer `Projet.wsgi` avec un serveur WSGI (gunicorn, waitress…).
SQLite convient pour un usage léger ; il faut sauvegarder régulièrement le fichier.

## Produits vendus et ingrédients

- Un produit **revendu** a son propre stock, qui diminue à chaque vente.
- Un produit **fabriqué** (gnomi, gahou…) n'a pas de stock : sa **recette** indique les ingrédients
  utilisés pour un certain nombre d'unités, et chaque commande les retire.
- Chaque ingrédient appartient à l'inventaire d'un produit, ou est commun à plusieurs.
- Une commande est refusée s'il manque un ingrédient. Un produit fabriqué sans recette se vend,
  avec un avertissement.

## Règles de calcul

- Il y a un solde par moyen de paiement (espèces, Mobile Money, virement) : solde de départ
  + commandes payées par ce moyen − dépenses, achats de stock et achats d'ingrédients payés par ce moyen.
- **Chiffre d'affaires** = toutes les commandes non annulées, y compris celles en avoir.
- **Bénéfice estimé** = ventes − coût des articles vendus − dépenses.
- Le coût d'un produit fabriqué vient du prix des ingrédients de sa recette ; il est figé au moment de la vente.
- Les achats de stock et d'ingrédients ne sont pas des « dépenses » : ils comptent dans le coût des
  articles quand ceux-ci sont vendus. Ne pas les saisir aussi comme dépense.
- Un achat remplace le prix d'achat par le dernier prix saisi.
- Annuler une commande remet les articles ou les ingrédients en stock et la retire des ventes et des soldes.
- Changer de devise change l'affichage, sans convertir les montants.

## Fiches téléchargeables

Reçu de chaque commande (PDF), bilan, ventes, dépenses et achats, chiffre d'affaires par mois,
fiche par client et inventaire des ingrédients (PDF et CSV pour Excel). Les périodes possibles :
jour, semaine, mois, année.

## Organisation

| Fichier | Rôle |
|---|---|
| `App/models.py` | Données |
| `App/forms.py` | Validation des saisies |
| `App/services.py` | Opérations sur les stocks et les commandes (transactions) |
| `App/stats.py`, `App/periodes.py` | Soldes, bilans, fiches clients, journal |
| `App/rapports.py`, `App/documents.py` | Contenu et fabrication des PDF et CSV |
| `App/views.py`, `App/views_ingredients.py`, `App/views_bilans.py` | Pages et actions |
| `App/templates/` | Gabarits (`base.html`, `partials/` pour les fenêtres) |
| `App/static/App/` | JavaScript, CSS compilé, logo |

Chaque requête doit passer par `request.commerce` : un commerçant ne doit jamais voir les données d'un autre.
