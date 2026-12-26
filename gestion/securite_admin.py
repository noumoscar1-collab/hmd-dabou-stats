"""Helpers de sécurité des comptes administrateur HMD.

Centralise :
- la génération et la normalisation des secrets (réponse libre / code secours),
- le verrouillage de la première installation,
- la règle stricte de passation avant suppression/désactivation d'un superutilisateur,
- le récapitulatif « une seule fois » stocké en session (jamais en base).
"""

import secrets
import string

from django.contrib.auth import get_user_model

# Alphabet sans caractères ambigus (0/O, 1/I/L) pour les codes lisibles à l'oral.
_ALPHABET_CODE = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CLE_SESSION_RECAP = "hmd_admin_secret_once"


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
    """Stocke le secret en clair UNIQUEMENT en session, pour une lecture unique."""
    request.session[_CLE_SESSION_RECAP] = donnees


def consommer_recapitulatif_session(request):
    """Retire et retourne le récapitulatif (une seule fois)."""
    return request.session.pop(_CLE_SESSION_RECAP, None)


def successeurs_potentials(cible):
    """Comptes actifs proposables comme successeur (hors cible et hors superusers actifs)."""
    return (
        _user_model().objects.filter(is_active=True)
        .exclude(pk=cible.pk)
        .exclude(is_superuser=True)
        .order_by("username")
    )
