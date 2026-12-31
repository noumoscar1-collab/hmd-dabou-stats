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


def peut_gerer_libelles_sig(user):
    """Autorise la personnalisation des libellés SIG (Statisticien / admin).

    Rôle ciblé demandé : Statisticien. L'admin (et superuser) reste autorisé
    pour cohérence avec le reste du module statistiques. Aucun autre service
    ne peut modifier les libellés officiels.
    """
    return est_admin_like(user) or role_utilisateur(user) == "statisticien" or a_capacite(user, CapaciteCode.GERER_INDICATEURS)


def peut_gerer_structure_sig(user):
    """Autorise l'ajout/l'ordre des colonnes et lignes SIG (Statisticien / admin).

    Même périmètre que la personnalisation des libellés : la structure des
    tableaux officiels reste verrouillée pour les comptes de service.
    """
    return peut_gerer_libelles_sig(user)


def peut_gerer_services(user):
    return est_admin_like(user) or a_capacite(user, CapaciteCode.GERER_SERVICES)


def peut_gerer_comptes(user):
    return est_admin_like(user) or a_capacite(user, CapaciteCode.GERER_COMPTES)


def peut_gerer_apparence(user):
    return est_admin_like(user) or a_capacite(user, CapaciteCode.GERER_APPARENCE)


def peut_voir_tous_tableaux_sig(user):
    """Vue consolidée de tous les tableaux SIG-DIIS : statisticien, admin ou capacité transversale."""
    return peut_acces_multi_services(user)


def tableaux_sig_visibles(user):
    """Tableaux SIG-DIIS visibles dans la liste `/statistiques/sig/`.

    - Statisticien / admin / vue globale : tout le référentiel (88 tableaux).
    - Compte de service : uniquement les tableaux de son service — pour les
      pilotes, ceux dont son code figure dans `services_attribues` du JSON pivot ;
      pour les autres, ceux dont il est le service référent ou rattaché par
      indicateur (affichés non ouverts tant qu'ils ne sont pas mappés).
    """
    from .grilles_sig import codes_pilotes_sig, services_attribues_tableau
    from .models import TableauSIG

    qs = TableauSIG.objects.select_related("service_cible").all()
    if peut_voir_tous_tableaux_sig(user):
        return qs
    service = service_utilisateur(user)
    if not service:
        return qs.none()

    codes_pilotes = list(codes_pilotes_sig())
    codes_pilotes_autorises = [
        code for code in codes_pilotes if service.code in services_attribues_tableau(code)
    ]
    non_pilotes_du_service = (
        models.Q(models.Q(service_cible=service) | models.Q(indicateurs__service=service))
        & ~models.Q(code__in=codes_pilotes)
    )
    return qs.filter(
        models.Q(code__in=codes_pilotes_autorises) | non_pilotes_du_service
    ).distinct()


def peut_modifier_tableau_sig_pour(user, tableau):
    """Vrai si l'utilisateur peut ouvrir et saisir ce tableau (contrôle serveur strict).

    Seuls les tableaux pilotes mappés dans le JSON pivot sont ouverts. Un compte
    non global doit en outre appartenir à `services_attribues` du pilote ; tout
    autre tableau (autre tableau pilote non attribué, tableau non pilote) est
    refusé par `403` en GET comme en POST.
    """
    from .grilles_sig import est_pilote_sig, services_attribues_tableau

    if not user or not user.is_authenticated:
        return False
    if tableau is None or not est_pilote_sig(tableau.code):
        return False
    if peut_voir_tous_tableaux_sig(user):
        return True
    service = service_utilisateur(user)
    if not service:
        return False
    return service.code in services_attribues_tableau(tableau.code)


def service_saisie_sig(user, service_demande=None):
    """Service auquel appartient une saisie de cellule SIG-DIIS.

    - Compte non global : toujours verrouillé sur `service_utilisateur(user)` (la vue
      rejette par ailleurs en `403` tout `service` POST différent du sien).
    - Vue globale : `service_demande` explicite résolu par `pk` si numérique, sinon
      par `code` (`None` si inexistant → `403`). Si absent, repli documenté sur le
      service rattaché au profil du statisticien/admin (souvent `None` → la vue
      exige alors un `service` explicite et répond `403`).
    """
    from .models import Service

    if not user or not user.is_authenticated:
        return None
    if not peut_voir_tous_tableaux_sig(user):
        return service_utilisateur(user)

    brut = str(service_demande if service_demande is not None else "").strip()
    if not brut:
        return service_utilisateur(user)
    if brut.isdigit():
        service = Service.objects.filter(pk=int(brut)).first()
        if service is not None:
            return service
    return Service.objects.filter(code=brut).first()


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
        "gerer_structure_sig": peut_gerer_structure_sig(user),
        "gerer_rapports": peut_gerer_rapports(user),
        "gerer_services": peut_gerer_services(user),
        "gerer_comptes": peut_gerer_comptes(user),
        "gerer_apparence": peut_gerer_apparence(user),
        "voir_tous_tableaux_sig": peut_voir_tous_tableaux_sig(user),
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
