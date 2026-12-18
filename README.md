# JeStock

Application Django de gestion pour les petits commerces : gestion du stock (produits, matières premières,
inventaire), commandes et factures, relevés clients, caisse et dépenses, fournisseurs, rapports.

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

## Gestion du stock

- Deux sortes d'articles : les **produits à vendre** et les **matières premières**.
- Un produit peut avoir une **recette** : les matières nécessaires pour **une** unité (conversions g/kg et ml/L).
- **Fabriquer / Entrée** retire les matières premières et ajoute le produit fini. S'il en manque une, rien
  ne change. Un produit sans recette est simplement ajouté au stock (achat).
- Une **commande** retire seulement le produit fini. La modifier ou la supprimer ajuste le stock.
- L'**inventaire** compare les quantités comptées au stock et enregistre les écarts.
- L'**historique des mouvements** garde les entrées, sorties, ventes, retours et ajustements.

## Règles de calcul

- Il y a un solde par moyen de paiement (espèces, Mobile Money, virement) : solde de départ
  + commandes payées par ce moyen − dépenses et approvisionnements payés par ce moyen.
- **Chiffre d'affaires** = toutes les commandes non supprimées, y compris celles en avoir.
- **L'année** commence le jour de l'inscription et repart à chaque anniversaire. Le tableau mois par mois
  ne montre que les mois déjà commencés.
- **Résultat net estimé** = ventes − dépenses. **Bénéfice estimé** = ventes − coût des articles vendus − dépenses.
- Le coût d'un produit fabriqué vient du prix des matières de sa recette ; il est figé au moment de la vente.
- Les approvisionnements ne sont pas des « dépenses » : ne pas les saisir deux fois.
- Changer de devise change l'affichage, sans convertir les montants.

## Documents

Facture de chaque commande, relevé par client, rapport de caisse, rapports par module (stocks, commandes,
approvisionnements, dépenses, caisse, chiffre d'affaires) et rapport général. Chacun a un aperçu à l'écran,
s'imprime, et se télécharge en PDF ou en CSV (Excel).

## Organisation

| Fichier | Rôle |
|---|---|
| `App/models.py` | Données, unités et conversions |
| `App/forms.py` | Validation des saisies |
| `App/services.py` | Opérations sur les stocks et les commandes (transactions) |
| `App/stats.py`, `App/periodes.py` | Soldes, bilans, historiques |
| `App/rapports.py`, `App/documents.py` | Contenu des documents ; aperçu, PDF et CSV |
| `App/views.py`, `App/views_stock.py`, `App/views_bilans.py` | Pages et actions |
| `App/templates/` | Gabarits (`base.html`, `partials/` pour les fenêtres) |
| `App/static/App/` | JavaScript, CSS compilé, logo |

Chaque requête doit passer par `request.commerce` : un commerçant ne doit jamais voir les données d'un autre.
