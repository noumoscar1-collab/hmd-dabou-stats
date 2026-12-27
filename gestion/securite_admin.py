"""Helpers de sécurité des comptes administrateur HMD.

Centralise :
- la génération et la normalisation des secrets (réponse libre / code secours),
- le verrouillage de la première installation,
- la règle stricte de passation avant suppression/désactivation d'un superutilisateur,
- le récapitulatif « une seule fois » stocké en session (jamais en base).
"""

import ipaddress
import secrets
import string
import time

from django.contrib.auth import get_user_model

from .crypto_codes import (
    DELAI_REVELATION_SECONDES,
    chiffrer_pour_session,
    dechiffrer_depuis_session,
)
from .permissions import est_admin_like

# Alphabet sans caractères ambigus (0/O, 1/I/L) pour les codes lisibles à l'oral.
_ALPHABET_CODE = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CLE_SESSION_RECAP = "hmd_admin_secret_once"
_CLE_SESSION_REVELATION = "hmd_code_revelation"


def _user_model():
    """Résolution tardive du modèle User (évite tout souci d'ordre de chargement)."""
    return get_user_model()


def normaliser_secret(texte):
    """Normalise une réponse/code avant hachage et vérification (comparaison insensible)."""
    return " ".join((texte or "").strip().lower().split())


def generer_code_secours():
    """Génère un code unique lisible : HMD-XXXX-XXXX."""
    bloc = lambda: "".join(secrets.choice(_ALPHABET_CODE) for _ in range(4))
    return f"HMD-{bloc()}-{bloc()}"


def generer_mot_de_passe(longueur=16):
    """Génère un mot de passe robuste lorsqu'un administrateur n'en saisit pas."""
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*_-"
    return "".join(secrets.choice(alphabet) for _ in range(longueur))


def a_un_superutilisateur():
    """Vrai dès qu'au moins un superutilisateur existe dans la base."""
    return _user_model().objects.filter(is_superuser=True).exists()


def verifier_passation(cible, successeur=None):
    """Applique la règle de passation avant suppression/désactivation d'un admin.

    Renvoie (autorise: bool, message: str). Si `cible` n'est pas superutilisateur,
    l'action est libre. Sinon il doit exister au moins un AUTRE superutilisateur
    actif, ou un `successeur` actif promu lors de l'action.
    """
    if not getattr(cible, "is_superuser", False):
        return True, ""

    autres_actifs = _user_model().objects.exclude(pk=cible.pk).filter(is_superuser=True, is_active=True).count()
    if autres_actifs > 0:
        return True, ""

    if (
        successeur is not None
        and getattr(successeur, "is_active", False)
        and getattr(successeur, "pk", None) != cible.pk
    ):
        return True, ""

    return (
        False,
        "Action bloquée : aucun autre administrateur (superutilisateur) actif. "
        "Nommez et promouvez d'abord un administrateur successeur avant de supprimer "
        "ou désactiver ce compte.",
    )


def promouvoir_successeur(successeur):
    """Promouvoir un compte actif en superutilisateur administrateur (passation)."""
    from .models import ProfilUtilisateur

    successeur.is_superuser = True
    successeur.is_staff = True
    successeur.is_active = True
    successeur.save(update_fields=["is_superuser", "is_staff", "is_active"])

    profil, _ = ProfilUtilisateur.objects.get_or_create(
        user=successeur,
        defaults={"role": ProfilUtilisateur.Role.ADMIN},
    )
    if profil.role != ProfilUtilisateur.Role.ADMIN:
        profil.role = ProfilUtilisateur.Role.ADMIN
        profil.save(update_fields=["role"])


def promouvoir_si_necessaire(cible, successeur):
    """Ne promeut le successeur que s'il n'existe aucun autre superuser actif."""
    if not successeur:
        return False
    autres_actifs = _user_model().objects.exclude(pk=cible.pk).filter(is_superuser=True, is_active=True).exists()
    if autres_actifs:
        return False
    promouvoir_successeur(successeur)
    return True


def enregistrer_recapitulatif_session(request, donnees):
    """Stocke le récapitulatif pour une lecture unique, secrets chiffrés en session.

    La session Django étant stockée en base (PostgreSQL sur Render), les valeurs
    `secret` et `mot_de_passe` sont chiffrées avant écriture : aucun mot de passe
    ni code de récupération n'apparaît en clair dans la base de données.
    """
    copie = dict(donnees)
    for cle in ("secret", "mot_de_passe"):
        if cle in copie:
            copie[cle] = chiffrer_pour_session(copie[cle])
    request.session[_CLE_SESSION_RECAP] = copie


def consommer_recapitulatif_session(request):
    """Retire et déchiffre le récapitulatif (une seule fois)."""
    recap = request.session.pop(_CLE_SESSION_RECAP, None)
    if not isinstance(recap, dict):
        return None
    for cle in ("secret", "mot_de_passe"):
        if cle in recap:
            recap[cle] = dechiffrer_depuis_session(recap[cle])
    return recap


# -------------------- Consultation protégée des codes de comptes --------------------

def est_administrateur_verifiable(user):
    """Vrai seulement pour un admin actif (`is_staff` ou rôle admin / superuser).

    Utilisé avant toute révélation d'un code d'accès : le contrôle serveur
    complète le masquage de l'interface.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return bool(user.is_active and (user.is_staff or est_admin_like(user)))


def _adresse_ip_client(request):
    """Extrait une IP valide (proxy Render X-Forwarded-For ou REMOTE_ADDR)."""
    brut = (request.META.get("HTTP_X_FORWARDED_FOR") or "").split(",")[0].strip()
    brut = brut or (request.META.get("REMOTE_ADDR") or "").strip()
    try:
        return str(ipaddress.ip_address(brut))[:45]
    except ValueError:
        return ""


def tracer_consultation_code(admin, compte_cible, action, request=None):
    """Écrit une trace d'audit (jamais le secret en clair).

    - `action` : `JournalConsultationCode.Action.REVELATION`, `MODIFICATION`
      ou `ECHEC_MDP`.
    - `user_agent` est tronqué à 255 caractères pour tenir dans la colonne.
    """
    from .models import JournalConsultationCode

    meta = request.META if request is not None else {}
    return JournalConsultationCode.objects.create(
        admin=admin if getattr(admin, "is_authenticated", False) else None,
        compte_cible=compte_cible,
        action=action,
        adresse_ip=_adresse_ip_client(request) if request is not None else "",
        user_agent=(meta.get("HTTP_USER_AGENT") or "")[:255],
    )


def definir_secret_compte(user, code_en_clair, acteur=None, request=None):
    """Crée/met à jour le code chiffré d'un compte et trace la MODIFICATION.

    Appelé uniquement lors d'une création ou d'une réinitialisation/modification
    de mot de passe. Ne touche jamais à `auth_user.password` (hash Django).
    """
    from .models import JournalConsultationCode, SecretCompte

    secret, _ = SecretCompte.objects.update_or_create(user=user)
    secret.definir_code(code_en_clair)
    tracer_consultation_code(
        acteur,
        user,
        JournalConsultationCode.Action.MODIFICATION,
        request,
    )
    return secret


def enregistrer_autorisation_revelation(session, admin, compte):
    """Ouvre une fenêtre courte (45 s) liée à (admin, compte) dans la session.

    Aucun texte en clair n'est stocké en session : uniquement les identifiants
    et l'horodatage d'expiration. Passé ce délai, une nouvelle confirmation du
    mot de passe admin est obligatoire.
    """
    session[_CLE_SESSION_REVELATION] = {
        "admin_id": admin.pk,
        "compte_id": compte.pk,
        "expire": time.time() + DELAI_REVELATION_SECONDES,
    }


def verifier_autorisation_revelation(session, admin, compte):
    """Vrai si la fenêtre de révélation est encore valide pour ce couple."""
    autorisation = session.get(_CLE_SESSION_REVELATION)
    if not isinstance(autorisation, dict):
        return False
    valide = (
        autorisation.get("admin_id") == admin.pk
        and autorisation.get("compte_id") == compte.pk
        and float(autorisation.get("expire", 0)) > time.time()
    )
    if not valide:
        session.pop(_CLE_SESSION_REVELATION, None)
    return valide


def revoquer_autorisation_revelation(session, admin=None, compte=None):
    """Referme la fenêtre de révélation (« Masquer » ou expiration côté client)."""
    autorisation = session.get(_CLE_SESSION_REVELATION)
    if not isinstance(autorisation, dict):
        return
    if admin is not None and autorisation.get("admin_id") != admin.pk:
        return
    if compte is not None and autorisation.get("compte_id") != compte.pk:
        return
    session.pop(_CLE_SESSION_REVELATION, None)


def successeurs_potentials(cible):
    """Comptes actifs proposables comme successeur (hors cible et hors superusers actifs)."""
    return (
        _user_model().objects.filter(is_active=True)
        .exclude(pk=cible.pk)
        .exclude(is_superuser=True)
        .order_by("username")
    )
