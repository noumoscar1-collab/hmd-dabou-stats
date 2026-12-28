"""Permissions granulaires (capacités) et animations de connexion de l'HMD.

Ce module centralise les règles côté serveur afin d'éviter de disperser les
conditions de rôle dans les vues et les formulaires :

1. Les 5 rôles historiques restent intact (rétrocompatibilité totale).
2. Les capacités supplémentaires sont ADDITIVES : un compte existant sans
   capacité conserve exactement son comportement actuel.
3. Les mêmes helpers alimentent le contexte des templates pour masquer
   cohéremment les liens/boutons non autorisés dans l'interface.
"""

from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import models
from django.shortcuts import redirect


class AnimationConnexion(models.TextChoices):
    """Animations disponibles pour la connexion et la transition d'entrée."""

    HERITER = "heriter", "Hériter du défaut global"
    AUCUNE = "aucune", "Aucune"
    FONDU_DISCRET = "fondu_discret", "Fondu discret"
    SPINNER_MEDICAL = "spinner_medical", "Spinner médical"
    BARRE_PROGRESSION = "barre_progression", "Barre de progression"
    PULSE_LOGO = "pulse_logo", "Pulse logo"

    @classmethod
    def choix_services(cls):
        """Choix proposés sur un service (avec héritage du défaut global)."""
        return cls.choices

    @classmethod
    def choix_globaux(cls):
        """Choix proposés pour la valeur par défaut globale (pas d'héritage)."""
        return [(c, l) for c, l in cls.choices if c != cls.HERITER]


class CapaciteCode(models.TextChoices):
    """Capacités additionnelles combinables avec un rôle principal."""

    CREER_DOSSIER_PATIENT = (
        "creer_dossier_patient",
        "Enregistrer un ancien dossier patient (reprise carnet papier)",
    )
    OUVRIR_DOSSIER_PATIENT = (
        "ouvrir_dossier_patient",
        "Ouvrir / rechercher tout dossier patient existant (lecture)",
    )
    MODIFIER_DOSSIER_PATIENT = (
        "modifier_dossier_patient",
        "Modifier un dossier patient appartenant à un autre service",
    )
    ACCES_MULTI_SERVICES = (
        "acces_multi_services",
        "Consulter consultations, examens et statistiques de tous les services",
    )
    RETRAIT_RESULTAT = (
        "retrait_resultat",
        "Rechercher et clôturer un résultat par code unique (accueil)",
    )
    SAISIR_STATS_MULTI_SERVICES = (
        "saisir_stats_multi_services",
        "Saisir des statistiques pour tous les services",
    )
    GERER_INDICATEURS = "gerer_indicateurs", "Créer / gérer les indicateurs statistiques"
    GERER_RAPPORTS = "gerer_rapports", "Générer / enregistrer des rapports statistiques"
    GERER_SERVICES = "gerer_services", "Gérer les services de l'hôpital"
    GERER_COMPTES = "gerer_comptes", "Gérer les comptes et les capacités"
    GERER_APPARENCE = "gerer_apparence", "Gérer les images et animations de l'application"


ROLES_SANS_SERVICE_OBLIGATOIRE = {"admin", "statisticien"}


def _profil(user):
    return getattr(user, "profil", None)


def role_utilisateur(user):
    """Retourne le rôle principal (les superusers sont toujours administrateurs)."""
    if not user or not user.is_authenticated:
        return ""
    if user.is_superuser:
        return "admin"
    profil = _profil(user)
    return profil.role if profil else ""


def est_admin_like(user):
    return bool(user and user.is_authenticated and (user.is_superuser or role_utilisateur(user) == "admin"))


def est_admin_design(user):
    """Administrateur autorisé à gérer les designs de connexion.

    Conforme à la consigne : superuser OU rôle ADMIN_IT. Dans ce projet HMD le
    rôle administrateur applicatif est `admin` (ProfilUtilisateur.Role.ADMIN) ;
    on accepte donc admin/ADMIN_IT/superuser, sans ouvrir aux autres rôles.
    """
    if not user or not user.is_authenticated:
        return False
    role = role_utilisateur(user)
    return bool(user.is_superuser or role in {"admin", "ADMIN_IT"})


def service_utilisateur(user):
    profil = _profil(user)
    return profil.service if profil else None


def a_capacite(user, code):
    """Vrai si l'utilisateur est admin ou possède la capacité demandée."""
    if not user or not user.is_authenticated:
        return False
    if est_admin_like(user):
        return True
    profil = _profil(user)
    if not profil or not hasattr(profil, "capacites"):
        return False
    return profil.capacites.filter(code=code).exists()


def peut_saisie_accueil_auto(user):
    """Peut créer un dossier avec numéro généré automatiquement (Accueil / admin)."""
    return est_admin_like(user) or role_utilisateur(user) == "agent_accueil"


def peut_reprendre_dossier_patient(user):
    """Peut enregistrer un ancien dossier à partir d'un numéro de carnet papier."""
    return peut_saisie_accueil_auto(user) or a_capacite(user, CapaciteCode.CREER_DOSSIER_PATIENT)


def reprise_dossier_obligatoire(user):
    """Vrai pour un compte non-Accueil muni de la capacité de reprise : numéro manuel obligatoire."""
    return (
        bool(user and user.is_authenticated)
        and not peut_saisie_accueil_auto(user)
        and a_capacite(user, CapaciteCode.CREER_DOSSIER_PATIENT)
    )


def peut_caler_numerotation(user):
    """Calage du dernier numéro de dossier : réservé aux administrateurs."""
    return est_admin_like(user)


def peut_ouvrir_tous_dossiers(user):
    """Peut ouvrir/rechercher n'importe quel dossier patient (lecture).

    La capacité « modifier un dossier d'un autre service » implique aussi l'accès en lecture.
    """
    return (
        est_admin_like(user)
        or role_utilisateur(user) == "statisticien"
        or a_capacite(user, CapaciteCode.OUVRIR_DOSSIER_PATIENT)
        or a_capacite(user, CapaciteCode.MODIFIER_DOSSIER_PATIENT)
        or a_capacite(user, CapaciteCode.ACCES_MULTI_SERVICES)
    )


def peut_modifier_tous_dossiers(user):
    return est_admin_like(user) or a_capacite(user, CapaciteCode.MODIFIER_DOSSIER_PATIENT)


def peut_acces_multi_services(user):
    """Accès transversal aux consultations, demandes et statistiques."""
    return (
        est_admin_like(user)
        or role_utilisateur(user) == "statisticien"
        or a_capacite(user, CapaciteCode.ACCES_MULTI_SERVICES)
    )


def peut_retirer_resultat(user):
    return (
        est_admin_like(user)
        or role_utilisateur(user) in {"statisticien", "agent_accueil"}
        or a_capacite(user, CapaciteCode.RETRAIT_RESULTAT)
        or a_capacite(user, CapaciteCode.ACCES_MULTI_SERVICES)
    )


def peut_voir_stats(user):
    return (
        peut_acces_multi_services(user)
        or role_utilisateur(user) in {"medecin", "agent_accueil", "technicien_examen"}
    )


def peut_saisir_stats(user):
    return peut_voir_stats(user)


def peut_saisir_stats_multi_services(user):
    return est_admin_like(user) or a_capacite(user, CapaciteCode.SAISIR_STATS_MULTI_SERVICES)


def peut_gerer_indicateurs(user):
    return est_admin_like(user) or role_utilisateur(user) == "statisticien" or a_capacite(user, CapaciteCode.GERER_INDICATEURS)


def peut_gerer_rapports(user):
    return est_admin_like(user) or role_utilisateur(user) == "statisticien" or a_capacite(user, CapaciteCode.GERER_RAPPORTS)


def peut_gerer_services(user):
    return est_admin_like(user) or a_capacite(user, CapaciteCode.GERER_SERVICES)


def peut_gerer_comptes(user):
    return est_admin_like(user) or a_capacite(user, CapaciteCode.GERER_COMPTES)


def peut_gerer_apparence(user):
    return est_admin_like(user) or a_capacite(user, CapaciteCode.GERER_APPARENCE)


def contexte_permissions(user):
    """Dictionnaire de booléens exposé aux templates pour le masquage UI."""
    if not user or not user.is_authenticated:
        return {}
    return {
        "saisie_accueil_auto": peut_saisie_accueil_auto(user),
        "reprendre_dossier_patient": peut_reprendre_dossier_patient(user),
        "reprise_dossier_obligatoire": reprise_dossier_obligatoire(user),
        "caler_numerotation": peut_caler_numerotation(user),
        "ouvrir_tous_dossiers": peut_ouvrir_tous_dossiers(user),
        "modifier_tous_dossiers": peut_modifier_tous_dossiers(user),
        "acces_multi_services": peut_acces_multi_services(user),
        "retirer_resultat": peut_retirer_resultat(user),
        "voir_stats": peut_voir_stats(user),
        "saisir_stats": peut_saisir_stats(user),
        "saisir_stats_multi_services": peut_saisir_stats_multi_services(user),
        "gerer_indicateurs": peut_gerer_indicateurs(user),
        "gerer_rapports": peut_gerer_rapports(user),
        "gerer_services": peut_gerer_services(user),
        "gerer_comptes": peut_gerer_comptes(user),
        "gerer_apparence": peut_gerer_apparence(user),
    }


def exiger_capacite(code, redirect_to="tableau_de_bord", message="Accès non autorisé."):
    """Décorateur : @login_required + contrôle serveur d'une capacité.

    Les superusers et les comptes de rôle « admin » passent toujours.
    """

    def decorateur(view):
        @wraps(view)
        @login_required
        def wrapped(request, *args, **kwargs):
            if not a_capacite(request.user, code):
                messages.error(request, message)
                return redirect(redirect_to)
            return view(request, *args, **kwargs)

        return wrapped

    return decorateur


class CapaciteRequiredMixin:
    """Mixin équivalent pour les vues basées sur une classe (CBV)."""

    capacite_requise = None
    message_refus = "Accès non autorisé."
    redirect_refus = "tableau_de_bord"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("connexion")
        if self.capacite_requise and not a_capacite(request.user, self.capacite_requise):
            messages.error(request, self.message_refus)
            return redirect(self.redirect_refus)
        return super().dispatch(request, *args, **kwargs)
