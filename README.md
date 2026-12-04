# JeStock

Application Django de gestion de stock pour les petits commerces : produits, approvisionnements,
fournisseurs, commandes, caisse et dépenses, historique et paramètres.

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

## Règles de calcul

- **Solde de caisse** = fond de caisse initial + commandes payées − dépenses en « Caisse espèces »
  − approvisionnements cochés « Réglé avec la caisse ».
- Les commandes payées sont considérées comme encaissées en espèces.
- **Ventes** = toutes les commandes non annulées, y compris celles en avoir.
- **Bénéfice estimé** = ventes − prix d'achat des articles vendus − dépenses.
- Les prix d'achat et de vente sont figés sur chaque ligne au moment de la vente.
- Un approvisionnement remplace le prix d'achat du produit par le dernier prix saisi.
- Annuler une commande remet les articles en stock et la retire des ventes et de la caisse.
- Changer de devise change l'affichage, sans convertir les montants.

## Organisation

| Fichier | Rôle |
|---|---|
| `App/models.py` | Données |
| `App/forms.py` | Validation des saisies |
| `App/services.py` | Opérations sur le stock et les commandes (transactions) |
| `App/stats.py` | Calculs de la caisse, des indicateurs et du journal |
| `App/views.py` | Pages et actions |
| `App/templates/` | Gabarits (`base.html`, `partials/` pour les fenêtres) |
| `App/static/App/` | JavaScript, CSS compilé, logo |

Chaque requête doit passer par `request.commerce` : un commerçant ne doit jamais voir les données d'un autre.
