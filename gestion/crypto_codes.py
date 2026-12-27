"""Chiffrement réversible des codes d'accès consultables par l'administrateur HMD.

Règles de sécurité :
- Le mot de passe d'authentification reste UNIQUEMENT dans `auth_user.password`
  sous forme de hash Django (jamais modifié par ce module).
- Le code consultable est stocké chiffré dans `SecretCompte.code_acces_chiffre`
  via `cryptography.fernet.Fernet`.
- La clé est lue exclusivement depuis `SECRET_CODE_FERNET_KEY` (variable
  d'environnement à définir sur Render) ; à défaut, elle est dérivée proprement
  de `SECRET_KEY` avec une séparation de domaine, sans aucune valeur codée en dur.
"""

import base64
import hashlib
import os

from django.conf import settings
from cryptography.fernet import Fernet, InvalidToken

# Durée d'autorisation de révélation (en secondes) : courte et non renovable sans
# nouvelle confirmation du mot de passe de l'administrateur.
DELAI_REVELATION_SECONDES = 45

# Marqueur pour distinguer une valeur déjà chiffrée dans la session d'un texte brut.
PREFIXE_SESSION_CHIFFRE = "fernet:"

# Séparation de domaine : identifiant non secret du contexte de dérivation.
_CONTEXTE_DERIVATION = b"HMD-Dabou::codes-acces-compte::v1"


def _cle_fernet():
    """Construit l'objet Fernet depuis l'environnement ou une dérivation sûre.

    1. Si `SECRET_CODE_FERNET_KEY` contient une clé Fernet valide, elle est
       utilisée directement (recommandé en production sur Render).
    2. Si elle contient une phrase secrète arbitraire, on en dérive une clé
       Fernet 32 octets par SHA-256 + séparation de domaine.
    3. Sinon, on dérive depuis `settings.SECRET_KEY` (jamais de clé en dur).
    """
    cle_env = (getattr(settings, "SECRET_CODE_FERNET_KEY", "") or os.environ.get("SECRET_CODE_FERNET_KEY") or "").strip()
    if cle_env:
        try:
            return Fernet(cle_env.encode("ascii"))
        except (ValueError, TypeError):
            # Phrase secrète libre : dérivation déterministe et sûre.
            source = cle_env.encode("utf-8")
    else:
        source = str(settings.SECRET_KEY).encode("utf-8")
    digest = hashlib.sha256(_CONTEXTE_DERIVATION + source).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def chiffrer_code(code_en_clair):
    """Chiffre un code/mot de passe consultable ; renvoie '' si vide.

    Le résultat est une chaîne ASCII opaque (jeton Fernet) safe pour PostgreSQL
    et pour le stockage en session (jamais le texte en clair).
    """
    if not code_en_clair:
        return ""
    return _cle_fernet().encrypt(str(code_en_clair).encode("utf-8")).decode("ascii")


def dechiffrer_code(code_chiffre, defaut=""):
    """Déchiffre un jeton Fernet ; renvoie `defaut` si absent ou clé tournée.

    En cas de rotation de `SECRET_CODE_FERNET_KEY`, on ne lève pas d'exception
    vers l'interface : le code est simplement considéré comme indisponible.
    """
    if not code_chiffre:
        return defaut
    try:
        return _cle_fernet().decrypt(str(code_chiffre).encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        return defaut


def chiffrer_pour_session(texte):
    """Chiffre un secret avant écriture en session (django_session en PostgreSQL)."""
    if not texte:
        return texte
    return f"{PREFIXE_SESSION_CHIFFRE}{chiffrer_code(texte)}"


def dechiffrer_depuis_session(valeur):
    """Déchiffre un secret lu depuis la session ; compatibilité avec valeurs brutes."""
    if not isinstance(valeur, str):
        return valeur
    if valeur.startswith(PREFIXE_SESSION_CHIFFRE):
        return dechiffrer_code(valeur[len(PREFIXE_SESSION_CHIFFRE):], defaut="")
    return valeur
