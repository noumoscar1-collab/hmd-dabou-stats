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
python manage.py migrate                # peuple automatiquement services + 88 tableaux SIG-DIIS (idempotent)
python manage.py seed_services_hmd      # restaure les 23 services HMD (idempotent)
python manage.py charger_donnees_hmd    # indicateurs + tableaux SIG-DIIS (idempotent, optionnel)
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

## Consultation protégée des codes de comptes (administrateur)
- Le mot de passe d'authentification reste **uniquement haché par Django** dans `auth_user.password`. Un registre distinct `SecretCompte` conserve le code consultable **chiffré de façon réversible** (`cryptography.fernet`, champ `code_acces_chiffre`), renseigné uniquement à la création du compte ou à sa réinitialisation (Voie A / Voie B / première installation).
- **Clé Fernet à ajouter sur Render** : `SECRET_CODE_FERNET_KEY`, générée avec `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Si la variable est absente, une clé est dérivée proprement depuis `SECRET_KEY` (aucune clé codée en dur). Ne pas changer cette clé après coup sans réinitialiser les codes existants.
- Sur « Comptes & rôles » (`/utilisateurs/`), le code est affiché **masqué** (`••••••••`) avec un bouton « Afficher ». La révélation passe par `POST /utilisateurs/<pk>/code-acces/reveler/` : l'administrateur actif (`is_staff` ou rôle `admin`) doit saisir **son propre mot de passe**, vérifié côté serveur par `check_password`.
- Une autorisation de **45 secondes** est alors ouverte en session (identifiants + expiration uniquement, aucun clair en base ni en session) ; le client re-masque automatiquement à l'expiration ou au clic sur « Masquer » (`POST .../masquer/`), et toute nouvelle révélation exige une confirmation. Les réponses d'erreur JSON ne contiennent jamais de secret.
- **Audit lecture seule** `JournalConsultationCode` : enregistre `admin`, `compte_cible`, `action` (`REVELATION`, `MODIFICATION`, `ECHEC_MDP`), `date_consultation`, `adresse_ip` et `user_agent` tronqué. Consultable sur `/securite-admin/journal-codes/` et dans le Django admin (modèles `JournalConsultationCode` et `SecretCompte` en lecture seule). Les secrets du récapitulatif « une seule fois » sont aussi chiffrés avant écriture en session.

## Services de l'hôpital (23 services HMD)
- Le référentiel canonique des 23 services est défini dans `gestion/donnees_hmd.py` (`SERVICES_HMD`), partagé par `seed_services_hmd`, `charger_donnees_hmd`, la migration de données `0012_seed_services_hmd` et l'écran « Services de l'hôpital ».
- Sur Render, `manage.py migrate` insère automatiquement les 23 services dans PostgreSQL (migration `0012`, idempotente). Pour les restaurer à tout moment : `python manage.py seed_services_hmd` ou le bouton « Restaurer les 23 services HMD » de `/services/`.
- La commande ne crée jamais de doublon, met à jour nom/type si besoin et **conserve le statut actif/inactif** défini par l'administrateur.
- `/services/` affiche la liste complète avec statut actif/inactif, bouton Activer/Désactiver (sans suppression de l'historique), ajout d'un nouveau service et accès direct aux cartes KPI ; le champ `actif` est aussi modifiable dans le Django admin (`list_editable`).
- `/utilisateurs/nouveau/` propose un **sélecteur `<select>` des services actifs** ; la saisie d'un nouveau service n'est affichée/acceptée que pour les comptes disposant de la capacité `gerer_services`. Règle conservée : service obligatoire pour les rôles non admin/statisticien.
- Seuls les services actifs apparaissent dans le sélecteur de création de compte et dans « Cartes KPI par service » (`/apparence/#cartes-kpi`), avec un message de repli invitant à restaurer les 23 services si la table est vide.

## Plan SIG-DIIS (88 tableaux en 8 parties)
- Le référentiel est défini dans `gestion/referentiel_sig.py` (`TABLEAUX_SIG`, `INDICATEURS_*`) et chargé par `gestion/referentiel_sig.charger_referentiel_hmd` (idempotent, `get_or_create` sur colonnes uniques).
- Il est exécuté automatiquement par `migrate` (migration `0016_seed_tableaux_sig_diis`) et par le hook `post_migrate` sécurisé (`gestion/signaux.py`, qui journalise un avertissement sans bloquer si la base est indisponible), ainsi que par `build.py`.
- `/statistiques/sig/` affiche donc les 8 parties et les 88 tableaux dès le premier déploiement, avec les boutons « Bilan » et « Indicateurs ».

## Cartes KPI personnalisables par service
- Les 6 blocs du tableau de bord (`patients`, `consultations`, `consult_attente`, `demandes_examens`, `examens_attente`, `services_actifs`) ont une configuration **unique par service** (`CarteKPI`, contrainte `(service, cle)`).
- Chaque bloc accepte `mode_affichage` = `COULEUR` | `IMAGE` | `MIXTE`, `couleur_fond`, `couleur_texte` (optionnelle), `image_fond` et `opacite_voile` (voile de contraste pour la lisibilité).
- L'écran « Cartes KPI par service » affiche un bandeau avec le **service ciblé** (code + nom) pour éviter d'écraser un autre service ; réinitialisation par bloc ou par service.
- La copie d'un bloc vers un autre bloc ou d'un service vers un autre service **duplique physiquement l'image** via `default_storage` sous un chemin UUID unique : aucun partage de référence, aucune suppression croisée.
- Le tableau de bord affiche le design du service de l'utilisateur ; les administrateurs et comptes multi-services peuvent basculer de service via `?service=<id>` ou le sélecteur intégré.

## Médias persistants (Cloudflare R2 / S3)
Par défaut en développement, les médias (images KPI, images clés, vidéos, PDF) sont écrits dans `MEDIA_ROOT` (`./media`, éphémère sur Render Free). Pour une persistance sur **Cloudflare R2** (ou tout S3 compatible) :

1. Installer les dépendances : `django-storages[s3]` et `boto3` (déjà dans `requirements.txt`).
2. Définir les variables d'environnement :
   - `USE_R2_STORAGE=true`
   - `R2_BUCKET_NAME` : nom du bucket R2
   - `R2_ENDPOINT_URL` : `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`
   - `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` : clés API R2 (accès lecture/écriture sur le bucket)
   - `R2_CUSTOM_DOMAIN` : domaine public R2 (recommandé ; sinon l'URL est construite depuis l'endpoint et le bucket)
   - `R2_REGION_NAME=auto` (par défaut)
3. `STORAGES["default"]` bascule automatiquement sur `storages.backends.s3boto3.S3Boto3Storage` (ACL désactivés, adressage en chemin, `signature_query_auth=False`, `file_overwrite=False`) ; `staticfiles` reste servi par WhiteNoise.

## Variables d'environnement (production)
- `SECRET_KEY` : clé secrète Django (obligatoire en production)
- `DEBUG` : `False` en production
- `ALLOWED_HOSTS` : domaines autorisés, séparés par des virgules (ex: `monapp.onrender.com`)
- `CSRF_TRUSTED_ORIGINS` : origines HTTPS, séparées par des virgules (ex: `https://monapp.onrender.com`)
- `DATABASE_URL` : URL PostgreSQL (ex: `postgresql://user:pass@host:5432/dbname`) ; SQLite local si absente
- `USE_R2_STORAGE`, `R2_BUCKET_NAME`, `R2_ENDPOINT_URL`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_CUSTOM_DOMAIN` : stockage média persistant (voir ci-dessus)

## Déploiement (pour partager un lien)
GitHub ne fournit qu'un lien vers le code source. Pour partager un **lien utilisable** sur WhatsApp, déployez l'application (ex. Render) :

1. Pousser ce dépôt sur GitHub.
2. Sur https://render.com : New + > Web Service > connecter le repo GitHub.
3. Paramètres :
   - Build Command : `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate` (la migration `0016` et le hook `post_migrate` chargent automatiquement les 23 services, les 88 tableaux SIG-DIIS et les 65 indicateurs ; `python manage.py charger_donnees_hmd` reste disponible pour une restauration manuelle idempotente)
   - Start Command : `gunicorn config.wsgi:application`
   - Variables d'environnement : `SECRET_KEY`, `SECRET_CODE_FERNET_KEY` (clé Fernet pour les codes consultables, voir section dédiée), `DEBUG=False`, `ALLOWED_HOSTS=<votre-service>.onrender.com`, `CSRF_TRUSTED_ORIGINS=https://<votre-service>.onrender.com`, `DATABASE_URL=<PostgreSQL Render>`
   - **Ne pas définir** `DJANGO_SUPERUSER_PASSWORD` ni aucune variable `DJANGO_SUPERUSER_*`
4. Après déploiement, ouvrir `https://<votre-service>.onrender.com/premiere-installation/` et créer le premier administrateur depuis l'application. Conserver hors ligne la question et le code affichés une seule fois.

> Note : SQLite est adapté au test/démo. Pour une vraie production multi-utilisateurs, utiliser PostgreSQL.
> Sur Render Free, `/media/` est éphémère : un stockage persistant est à prévoir pour les PDF et images téléversés.
