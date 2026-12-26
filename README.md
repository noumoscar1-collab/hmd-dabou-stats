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
python manage.py runserver
```
Puis ouvrir http://127.0.0.1:8000/premiere-installation/ pour créer le premier compte administrateur.

## Sécurité des comptes administrateur

- **Aucune variable `DJANGO_SUPERUSER_*` n'est nécessaire** (ni `DJANGO_SUPERUSER_PASSWORD` sur Render).
- `/premiere-installation/` est accessible **uniquement tant qu'aucun superutilisateur n'existe** ; elle se verrouille dès le premier compte créé et un lien vers `/mot-de-passe-oublie/` prend le relais sur `/connexion/`.
- Formulaire : identifiant, e-mail, mot de passe + confirmation, **question de récupération libre** (suggestions non bloquantes) et réponse/code libre ou code généré `HMD-XXXX-XXXX` si le champ est laissé vide.
- Les réponses/codes sont stockés **uniquement hachés** (`SecuriteAdmin` : `reponse_hash`, `code_secours_hash`) ; la question et le secret sont affichés **une seule fois** sur une page récapitulative, puis rotation du hash à chaque récupération réussie (anti-rejeu).
- **Voie A** (`/mot-de-passe-oublie/`) : identifiant → question → réponse/code + nouveau mot de passe → rotation et nouveau code affiché une seule fois.
- **Voie B** : un autre superutilisateur connecté peut réinitialiser le mot de passe et le secret depuis la liste des comptes ; l'action est journalisée sans jamais consigner le secret.
- **Passation obligatoire** : la suppression ou la désactivation du dernier superutilisateur actif est bloquée tant qu'un successeur actif n'est pas nommé (et promu) ; l'auto-suppression sans successeur est interdite.
- **Conservation des données** : toutes les FK de traçabilité métier vers `User` sont en `SET_NULL, null=True, blank=True` ; supprimer un compte ne supprime aucun dossier, service, statistique, résultat ou rapport.

## Variables d'environnement (production)
- `SECRET_KEY` : clé secrète Django (obligatoire en production)
- `DEBUG` : `False` en production
- `ALLOWED_HOSTS` : domaines autorisés, séparés par des virgules (ex: `monapp.onrender.com`)
- `CSRF_TRUSTED_ORIGINS` : origines HTTPS, séparées par des virgules (ex: `https://monapp.onrender.com`)
- `DATABASE_URL` : URL PostgreSQL (ex: `postgresql://user:pass@host:5432/dbname`) ; SQLite local si absente

## Déploiement (pour partager un lien)
GitHub ne fournit qu'un lien vers le code source. Pour partager un **lien utilisable** sur WhatsApp, déployez l'application (ex. Render) :

1. Pousser ce dépôt sur GitHub.
2. Sur https://render.com : New + > Web Service > connecter le repo GitHub.
3. Paramètres :
   - Build Command : `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate`
   - Start Command : `gunicorn config.wsgi:application`
   - Variables d'environnement : `SECRET_KEY`, `DEBUG=False`, `ALLOWED_HOSTS=<votre-service>.onrender.com`, `CSRF_TRUSTED_ORIGINS=https://<votre-service>.onrender.com`, `DATABASE_URL=<PostgreSQL Render>`
   - **Ne pas définir** `DJANGO_SUPERUSER_PASSWORD` ni aucune variable `DJANGO_SUPERUSER_*`
4. Après déploiement, ouvrir `https://<votre-service>.onrender.com/premiere-installation/` et créer le premier administrateur depuis l'application. Conserver hors ligne la question et le code affichés une seule fois.

> Note : SQLite est adapté au test/démo. Pour une vraie production multi-utilisateurs, utiliser PostgreSQL.
> Sur Render Free, `/media/` est éphémère : un stockage persistant est à prévoir pour les PDF et images téléversés.
