"""Contexte global : profil, permissions UI, images et animations HMD."""

from .models import ConfigurationApparence, ImageApplication, Service
from .permissions import AnimationConnexion, contexte_permissions, est_admin_design


def profil_utilisateur(request):
    profil = None
    if getattr(request, "user", None) and request.user.is_authenticated:
        profil = getattr(request.user, "profil", None)
    return {
        "profil_utilisateur": profil,
        "services_actifs": Service.objects.filter(actif=True).order_by("nom"),
    }


def apparence_et_permissions(request):
    """Expose les droits calculés côté serveur et les images/animations effectives.

    - `hmd_perms` : utilisé dans les templates pour masquer liens et boutons.
    - `images_hmd` : URL téléversée ou fallback statique pour chaque emplacement clé.
    - `animation_entree` : animation jouée une seule fois après la connexion
      (retirée de la session dès la première page affichée).
    """
    config = ConfigurationApparence.obtenir()
    images = {
        cle: ImageApplication.objects.filter(cle=cle).first()
        for cle in ImageApplication.Cle.values
    }
    images_urls = {cle: (obj.url_affichage if obj else None) for cle, obj in images.items()}

    # Services ayant une animation explicite : proposés dans le sélecteur de la page de connexion.
    services_animations = [
        {
            "code": s.code,
            "nom": s.nom,
            "animation": s.animation_effective(),
            "libelle": s.get_animation_connexion_display(),
        }
        for s in Service.objects.filter(actif=True).exclude(animation_connexion=AnimationConnexion.HERITER).order_by("code")
    ]

    animation_entree = ""
    if (
        getattr(request, "user", None)
        and request.user.is_authenticated
        and "hmd_entree_animation" in request.session
    ):
        animation_entree = request.session.pop("hmd_entree_animation", "") or ""

    return {
        "hmd_perms": contexte_permissions(request.user),
        "peut_gerer_design_connexion": est_admin_design(request.user),
        "images_hmd": images_urls,
        "images_hmd_objets": images,
        "animation_defaut": config.animation_defaut,
        "delai_overlay_ms": config.delai_overlay_ms,
        "services_animations": services_animations,
        "animation_entree": animation_entree,
        "animations_choices": AnimationConnexion.choix_services(),
    }
