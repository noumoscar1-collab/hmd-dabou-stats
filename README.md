# HMD - Hôpital Méthodiste de Dabou

Application Django de gestion des dossiers patients, consultations, examens (PDF) et statistiques (SIG-DIIS).

## Prérequis
- Python 3.13+
- pip

## Installation locale (Windows / PowerShell)
```powershell
cd "C:\RAP HMD\HMD_APP"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py charger_donnees_hmd
python manage.py createsuperuser
python manage.py runserver
```
Puis ouvrir http://127.0.0.1:8000/

## Variables d'environnement (production)
- `SECRET_KEY` : clé secrète Django (obligatoire en production)
- `DEBUG` : `False` en production
- `ALLOWED_HOSTS` : domaines autorisés, séparés par des virgules (ex: `monapp.onrender.com`)
- `CSRF_TRUSTED_ORIGINS` : origines HTTPS, séparées par des virgules (ex: `https://monapp.onrender.com`)
- `DATABASE_URL` : URL PostgreSQL (ex: `postgresql://user:pass@host:5432/dbname`) ; SQLite local si absente
- `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_EMAIL`, `DJANGO_SUPERUSER_PASSWORD` : création du 1er superutilisateur via `python manage.py creer_superadmin_env` (à retirer après première connexion)

## Déploiement (pour partager un lien)
GitHub ne fournit qu'un lien vers le code source. Pour partager un **lien utilisable** sur WhatsApp, déployez l'application (ex. Render) :

1. Pousser ce dépôt sur GitHub.
2. Sur https://render.com : New + > Web Service > connecter le repo GitHub.
3. Paramètres :
   - Build Command : `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate`
   - Start Command : `gunicorn config.wsgi:application`
   - Variables d'environnement : `SECRET_KEY`, `DEBUG=False`, `ALLOWED_HOSTS=<votre-service>.onrender.com`, `CSRF_TRUSTED_ORIGINS=https://<votre-service>.onrender.com`
4. Après déploiement, créer un admin via le Shell Render : `python manage.py createsuperuser`

> Note : SQLite est adapté au test/démo. Pour une vraie production multi-utilisateurs, utiliser PostgreSQL.
