import calendar
import json
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import get_user_model, views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.db.models import Q
from django.http import FileResponse, HttpResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .forms import (
    CalageNumerotationForm,
    CarteKPIForm,
    CompteUtilisateurForm,
    ConfigurationApparenceForm,
    CopieCarteKPIForm,
    ConsultationForm,
    DemandeExamenForm,
    DesignConnexionForm,
    DonneeStatistiqueForm,
    ImageApplicationForm,
    IndicateurStatistiqueForm,
    PatientForm,
    PatientRepriseForm,
    PremiereInstallationAdminForm,
    ProfilUtilisateurForm,
    RapportStatistiqueForm,
    RecuperationIdentifiantForm,
    RecuperationMotDePasseForm,
    ReinitialisationAdminForm,
    ResultatExamenForm,
    ServiceForm,
)
from .donnees_hmd import SERVICES_HMD, synchroniser_services_hmd
from .media_utils import dupliquer_fichier_image, supprimer_fichier_stocke
from .models import (
    Capacite,
    CarteKPI,
    ConfigurationApparence,
    Consultation,
    DemandeExamen,
    DesignConnexion,
    DonneeStatistique,
    HistoriqueOperation,
    ImageApplication,
    IndicateurStatistique,
    JournalConsultationCode,
    Patient,
    ProfilUtilisateur,
    RapportStatistique,
    ResultatExamen,
    SEQUENCE_ACCUEIL_AUTO,
    SecuriteAdmin,
    SecretCompte,
    SequenceDossier,
    Service,
    TableauSIG,
    ValeurCelluleSIG,
    format_numero_dossier,
)
from .grilles_sig import calculer_valeurs, codes_pilotes_sig, compiler_grille, est_pilote_sig
from .permissions import (
    AnimationConnexion,
    CapaciteCode,
    a_capacite,
    est_admin_design,
    est_admin_like,
    exiger_capacite,
    peut_acces_multi_services,
    peut_caler_numerotation,
    peut_gerer_comptes,
    peut_gerer_indicateurs,
    peut_gerer_rapports,
    peut_gerer_services,
    peut_gerer_structure_sig,
    peut_modifier_tous_dossiers,
    peut_ouvrir_tous_dossiers,
    peut_reprendre_dossier_patient,
    peut_retirer_resultat,
    peut_saisie_accueil_auto,
    peut_saisir_stats,
    peut_saisir_stats_multi_services,
    peut_voir_stats,
    peut_voir_tous_tableaux_sig,
    reprise_dossier_obligatoire,
    service_saisie_sig,
    tableaux_sig_visibles,
    role_utilisateur,
    service_utilisateur,
)
from .crypto_codes import DELAI_REVELATION_SECONDES
from .securite_admin import (
    a_un_superutilisateur,
    consommer_recapitulatif_session,
    definir_secret_compte,
    enregistrer_autorisation_revelation,
    enregistrer_recapitulatif_session,
    est_administrateur_verifiable,
    generer_code_secours,
    generer_mot_de_passe,
    normaliser_secret,
    promouvoir_si_necessaire,
    revoquer_autorisation_revelation,
    successeurs_potentials,
    tracer_consultation_code,
    verifier_autorisation_revelation,
    verifier_passation,
)

User = get_user_model()


def _profil(user):
    return getattr(user, "profil", None)


def _role(user):
    return role_utilisateur(user)


def _is_admin_like(user):
    return est_admin_like(user)


def _service_user(user):
    return service_utilisateur(user)


def _log(user, action, obj=None, details=""):
    HistoriqueOperation.objects.create(
        acteur=user if getattr(user, "is_authenticated", False) else None,
        action=action,
        objet_type=obj.__class__.__name__ if obj else "",
        objet_id=str(obj.pk) if obj else "",
        details=details,
    )


def health(request):
    """Endpoint de santé léger pour Render / moniteurs (200 OK, sans base de données)."""
    from django.http import JsonResponse
    if request.method != "GET":
        return JsonResponse({"error": "method not allowed"}, status=405)
    return JsonResponse({"status": "ok", "service": "HMD Dabou"})


def _peut_voir_stats(user):
    return peut_voir_stats(user)


def _refuser_si_non_admin_design(request):
    """Retourne une réponse 403 si l'utilisateur n'est pas admin/superuser/ADMIN_IT."""
    if not est_admin_design(request.user):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied("Accès réservé à l'administrateur.")


def _peut_saisir_stats(user):
    return peut_saisir_stats(user)


def _peut_gerer_indicateurs(user):
    return peut_gerer_indicateurs(user)


def _peut_gerer_rapports(user):
    return peut_gerer_rapports(user)


def _filtrer_service_queryset(user, qs, champ_service="service"):
    """Restreint aux données du service, sauf accès transversal (admin, statisticien, capacité)."""
    if peut_acces_multi_services(user):
        return qs
    service = _service_user(user)
    if service:
        return qs.filter(**{champ_service: service})
    return qs.none()


def _patients_visibles(user):
    """Cloisonnement des dossiers patients, assoupli par « ouvrir_dossier_patient »."""
    qs = Patient.objects.select_related("service", "cree_par")
    if peut_ouvrir_tous_dossiers(user):
        return qs
    service = _service_user(user)
    if service:
        return qs.filter(
            Q(service=service) | Q(consultations__service=service) | Q(cree_par=user)
        ).distinct()
    # Utilisateur sans service affecté : ne voit que les dossiers qu'il a lui-même créés.
    return qs.filter(cree_par=user)


class HMDLoginView(auth_views.LoginView):
    """Vue de connexion : mêmes champs, CSRF et logique Django, plus l'animation par service.

    Le paramètre GET `?service=CODE` permet de prévisualiser l'animation d'un
    service sur la page de connexion. Après authentification, l'animation du
    service rattaché au compte (ou du service sélectionné) est mémorisée en
    session pour la transition d'entrée vers le tableau de bord.
    """

    template_name = "registration/login.html"

    def _service_et_animation(self):
        code = (self.request.GET.get("service") or "").strip()
        service = Service.objects.filter(code__iexact=code, actif=True).first() if code else None
        animation = service.animation_effective() if service else ConfigurationApparence.obtenir().animation_defaut
        return service, animation

    def get_context_data(self, **kwargs):
        contexte = super().get_context_data(**kwargs)
        service, animation = self._service_et_animation()
        contexte["service_connexion"] = service
        contexte["animation_connexion"] = animation
        contexte["animation_connexion_label"] = dict(AnimationConnexion.choix_globaux()).get(animation, "")
        # Design visuel configurable (couleurs/mode/vidéo) ; fallback sûr si aucun design actif.
        design = DesignConnexion.actif_ou_defaut()
        contexte["design_connexion"] = design
        contexte["design_actif"] = design  # alias demandé
        # Lien « première installation » uniquement si aucun superutilisateur n'existe.
        contexte["aucun_superutilisateur"] = not a_un_superutilisateur()
        return contexte

    def form_valid(self, form):
        reponse = super().form_valid(form)
        _, animation = self._service_et_animation()
        profil = getattr(self.request.user, "profil", None)
        if profil and profil.service_id:
            animation = profil.service.animation_effective()
        if animation != AnimationConnexion.AUCUNE:
            self.request.session["hmd_entree_animation"] = animation
        return reponse


@login_required
def tableau_de_bord(request):
    user = request.user
    consultations = _filtrer_service_queryset(user, Consultation.objects.all(), "service")
    demandes = DemandeExamen.objects.all()
    if not peut_acces_multi_services(user):
        service = _service_user(user)
        if service:
            demandes = demandes.filter(Q(service_demandeur=service) | Q(service_executant=service))
        else:
            demandes = demandes.none()

    # Design des 6 blocs KPI : strictement isolé par service.
    # Un compte mono-service ne peut consulter que le design de son propre service ;
    # l'administrateur / multi-services peut choisir un service via ?service=<id>.
    service_courant = _service_user(user)
    multi = peut_acces_multi_services(user) or est_admin_like(user)
    # Repli : si aucun service actif n'existe, on ne casse pas le tableau de bord.
    services_selectionnables = list(Service.objects.filter(actif=True).order_by("code"))
    if not services_selectionnables:
        services_selectionnables = list(Service.objects.all().order_by("code"))
    kpi_services = services_selectionnables if multi else ([service_courant] if service_courant else [])
    service_kpi = service_courant
    service_id = (request.GET.get("service") or "").strip()
    if service_id.isdigit():
        candidat = next((s for s in kpi_services if s.pk == int(service_id)), None)
        if candidat:
            service_kpi = candidat
    elif service_kpi is None and kpi_services:
        service_kpi = kpi_services[0]

    cartes = {}
    if service_kpi:
        cartes = {c.cle: c for c in CarteKPI.objects.filter(service=service_kpi)}

    nb_patients = _patients_visibles(user).count()
    nb_consultations = consultations.count()
    nb_consultations_attente = consultations.filter(statut=Consultation.Statut.EN_ATTENTE).count()
    nb_demandes = demandes.count()
    nb_demandes_attente = demandes.filter(statut=DemandeExamen.Statut.EN_ATTENTE).count()
    nb_services = Service.objects.filter(actif=True).count()
    blocs_kpi = [
        {"cle": CarteKPI.Cle.PATIENTS, "libelle": "Patients", "valeur": nb_patients, "icone": "bi-people", "defaut": "stat-blue"},
        {"cle": CarteKPI.Cle.CONSULTATIONS, "libelle": "Consultations", "valeur": nb_consultations, "icone": "bi-clipboard2-pulse", "defaut": "stat-teal"},
        {"cle": CarteKPI.Cle.CONSULT_ATTENTE, "libelle": "Consult. en attente", "valeur": nb_consultations_attente, "icone": "bi-hourglass-split", "defaut": "stat-amber"},
        {"cle": CarteKPI.Cle.DEMANDES_EXAMENS, "libelle": "Demandes examens", "valeur": nb_demandes, "icone": "bi-file-earmark-medical", "defaut": "stat-purple"},
        {"cle": CarteKPI.Cle.EXAMENS_ATTENTE, "libelle": "Examens en attente", "valeur": nb_demandes_attente, "icone": "bi-clock-history", "defaut": "stat-rose"},
        {"cle": CarteKPI.Cle.SERVICES_ACTIFS, "libelle": "Services actifs", "valeur": nb_services, "icone": "bi-building", "defaut": "stat-slate"},
    ]
    for bloc in blocs_kpi:
        carte = cartes.get(bloc["cle"])
        bloc["carte"] = carte
        bloc["style"] = carte.style_inline if carte else ""
        bloc["personnalise"] = bool(carte)

    ctx = {
        "nb_patients": nb_patients,
        "nb_consultations": nb_consultations,
        "nb_consultations_attente": nb_consultations_attente,
        "nb_demandes": nb_demandes,
        "nb_demandes_attente": nb_demandes_attente,
        "nb_resultats": ResultatExamen.objects.count(),
        "nb_services": nb_services,
        "dernieres_consultations": consultations.select_related("patient", "service", "agent")[:8],
        "dernieres_demandes": demandes.select_related("patient", "service_demandeur", "service_executant")[:8],
        "blocs_kpi": blocs_kpi,
        "service_kpi": service_kpi,
        "kpi_services": kpi_services,
        "peut_gerer_kpi": a_capacite(user, CapaciteCode.GERER_APPARENCE),
    }
    return render(request, "gestion/dashboard.html", ctx)


# -------------------- Services & comptes (administrateur) --------------------

@exiger_capacite(CapaciteCode.GERER_SERVICES, message="Seul l'administrateur peut gérer les services.")
def service_list(request):
    qs = Service.objects.annotate(
        nb_utilisateurs=models.Count("utilisateurs", distinct=True),
        nb_patients=models.Count("patients", distinct=True),
        nb_indicateurs=models.Count("indicateurs", distinct=True),
    ).order_by("code")
    type_service = request.GET.get("type_service") or ""
    q = (request.GET.get("q") or "").strip()
    if type_service:
        qs = qs.filter(type_service=type_service)
    if q:
        qs = qs.filter(Q(code__icontains=q) | Q(nom__icontains=q))
    return render(request, "gestion/service_list.html", {
        "services": qs,
        "types": Service.TypeService.choices,
        "animations": AnimationConnexion.choix_services(),
        "type_service": type_service,
        "q": q,
        "nb_services_hmd": len(SERVICES_HMD),
        "nb_actifs": Service.objects.filter(actif=True).count(),
        "nb_inactifs": Service.objects.filter(actif=False).count(),
    })


@exiger_capacite(CapaciteCode.GERER_SERVICES, message="Seul l'administrateur peut restaurer les services HMD.")
def service_seed_hmd(request):
    """Restaure les 23 services HMD depuis l'interface (idempotent, non destructif)."""
    if request.method != "POST":
        return redirect("service_list")
    crees, mis_a_jour = synchroniser_services_hmd()
    _log(request.user, "restauration_services_hmd", None, f"{crees} créé(s), {mis_a_jour} mis à jour")
    messages.success(
        request,
        f"Référentiel HMD synchronisé : {crees} service(s) créé(s), {mis_a_jour} mis à jour "
        f"({len(SERVICES_HMD)} services de référence). Le statut actif/inactif et les noms "
        f"renommés manuellement sont conservés.",
    )
    return redirect("service_list")


@exiger_capacite(CapaciteCode.GERER_SERVICES, message="Seul l'administrateur peut gérer les services.")
@require_POST
def service_nom_officiel(request, pk):
    """Rétablit le nom officiel HMD d'un service renommé (lève l'override manuel)."""
    service = get_object_or_404(Service, pk=pk)
    officiel = dict((code, nom) for code, nom, _ in SERVICES_HMD).get(service.code)
    if not officiel:
        messages.error(request, "Ce service n'appartient pas au référentiel officiel HMD.")
    elif Service.objects.filter(nom__iexact=officiel).exclude(pk=service.pk).exists():
        messages.error(request, "Un autre service porte déjà le nom officiel : rétablissement refusé.")
    else:
        service.nom = officiel
        service.save(update_fields=["nom"])
        _log(request.user, "retablissement_nom_service", service, f"{service.code} - {service.nom}")
        messages.success(request, f"Nom officiel « {service.nom} » rétabli.")
    return redirect("service_list")


@login_required
def numerotation_calage(request):
    """Réglage de calage du « dernier numéro de dossier » (`ACCUEIL_AUTO`, format XXXXX/AA)."""
    if not peut_caler_numerotation(request.user):
        raise PermissionDenied("Le calage de la numérotation est réservé aux administrateurs.")

    annee_courante = timezone.localdate().year
    if request.method == "POST":
        form = CalageNumerotationForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                sequence, _ = SequenceDossier.objects.select_for_update().get_or_create(
                    prefixe=SEQUENCE_ACCUEIL_AUTO,
                    annee=form.annee_calage,
                    defaults={"dernier_numero": 0},
                )
                sequence.dernier_numero = form.numero_calage
                sequence.save(update_fields=["dernier_numero"])
            _log(
                request.user,
                "calage_numerotation_dossier",
                None,
                f"Calage ACCUEIL_AUTO {form.annee_calage} : dernier numéro = "
                f"{format_numero_dossier(form.numero_calage, form.annee_calage)}",
            )
            prochain = format_numero_dossier(form.numero_calage + 1, form.annee_calage)
            messages.success(
                request,
                f"Calage enregistré : dernier numéro {form.cleaned_data['dernier_numero']}. "
                f"Prochain numéro Accueil attribué : {prochain} (sauf collision déjà occupée, qui sera sautée).",
            )
            return redirect("numerotation_calage")
    else:
        sequence = SequenceDossier.objects.filter(prefixe=SEQUENCE_ACCUEIL_AUTO, annee=annee_courante).first()
        form = CalageNumerotationForm(
            initial={"dernier_numero": format_numero_dossier(sequence.dernier_numero, annee_courante) if sequence and sequence.dernier_numero else ""}
        )

    sequence = SequenceDossier.objects.filter(prefixe=SEQUENCE_ACCUEIL_AUTO, annee=annee_courante).first()
    dernier = sequence.dernier_numero if sequence else 0
    return render(request, "gestion/numerotation_calage.html", {
        "form": form,
        "annee_courante": annee_courante,
        "dernier_numero_actuel": format_numero_dossier(dernier, annee_courante) if dernier else "—",
        "prochain_numero_estime": format_numero_dossier(dernier + 1, annee_courante) if dernier < 99999 else "Capacité annuelle atteinte",
    })


@exiger_capacite(CapaciteCode.GERER_SERVICES, message="Seul l'administrateur peut gérer les services.")
def service_form(request, pk=None):
    instance = get_object_or_404(Service, pk=pk) if pk else None
    if request.method == "POST":
        form = ServiceForm(request.POST, instance=instance)
        if form.is_valid():
            service = form.save()
            action = "modification_service" if instance else "creation_service"
            details = f"{service.code} - {service.nom}"
            if service.nom_personnalise:
                details += " (nom personnalisé protégé lors des restaurations HMD)"
            _log(request.user, action, service, details)
            messages.success(request, f"Service « {service.nom} » enregistré.")
            return redirect("service_list")
    else:
        form = ServiceForm(instance=instance)
    return render(request, "gestion/service_form.html", {
        "form": form,
        "titre": "Modifier le service" if instance else "Nouveau service",
        "service": instance,
    })


@exiger_capacite(CapaciteCode.GERER_SERVICES, message="Seul l'administrateur peut gérer les services.")
def service_toggle_actif(request, pk):
    if request.method != "POST":
        return redirect("service_list")
    service = get_object_or_404(Service, pk=pk)
    service.actif = not service.actif
    service.save(update_fields=["actif"])
    _log(request.user, "changement_actif_service", service, f"actif={service.actif}")
    messages.success(request, f"Service « {service.nom} » : {'activé' if service.actif else 'désactivé'}.")
    return redirect("service_list")


@exiger_capacite(CapaciteCode.GERER_COMPTES, message="Seul l'administrateur peut gérer les comptes utilisateurs.")
def utilisateur_list(request):
    profils = ProfilUtilisateur.objects.select_related("user", "service").prefetch_related("capacites").order_by("user__username")
    role = request.GET.get("role") or ""
    if role:
        profils = profils.filter(role=role)
    return render(request, "gestion/utilisateur_list.html", {
        "profils": profils,
        "roles": ProfilUtilisateur.Role.choices,
        "role": role,
        "delai_revelation": DELAI_REVELATION_SECONDES,
    })


@never_cache
@require_POST
@login_required
def compte_code_reveler(request, pk):
    """Révèle le code d'accès chiffré d'un compte après vérification STRICTE.

    Étapes :
    1. Vérifie que l'acteur est un administrateur actif (`is_staff` / rôle admin).
    2. Vérifie son PROPRE mot de passe via `check_password` (hash Django).
    3. Déchiffre le code du compte ciblé, ouvre une fenêtre de 45 s en session
       (sans jamais stocker le clair en base ni en session) et trace l'action.

    En cas d'échec : JSON d'erreur générique, aucun secret, trace `ECHEC_MDP`.
    """
    cible = get_object_or_404(User, pk=pk)

    if not est_administrateur_verifiable(request.user):
        tracer_consultation_code(
            request.user, cible, JournalConsultationCode.Action.ECHEC_MDP, request
        )
        return JsonResponse(
            {"erreur": "Accès réservé à un administrateur actif."}, status=403
        )

    mot_de_passe = request.POST.get("mot_de_passe") or ""
    if not mot_de_passe or not check_password(mot_de_passe, request.user.password):
        tracer_consultation_code(
            request.user, cible, JournalConsultationCode.Action.ECHEC_MDP, request
        )
        return JsonResponse(
            {"erreur": "Mot de passe administrateur incorrect. Aucun code n'a été révélé."},
            status=403,
        )

    secret = SecretCompte.objects.filter(user=cible).first()
    code_en_clair = secret.lire_code() if secret else ""
    enregistrer_autorisation_revelation(request.session, request.user, cible)
    tracer_consultation_code(
        request.user, cible, JournalConsultationCode.Action.REVELATION, request
    )
    # Réponse unique et non cacheable ; le client re-masque à expiration.
    return JsonResponse({
        "code": code_en_clair,
        "a_code": bool(code_en_clair),
        "compte": cible.username,
        "expire_dans": DELAI_REVELATION_SECONDES,
    })


@never_cache
@require_POST
@login_required
def compte_mdp_reinitialiser(request, pk):
    """Modification/réinitialisation du mot de passe protégée comme « Afficher ».

    - Contrôle admin/staff actif (`403` sinon) et CSRF (middleware Django).
    - Vérification du mot de passe de l'administrateur connecté via `check_password`.
    - Échec : `403` + message clair + trace `ECHEC_MDP` (admin, cible, IP, user_agent).
    - Succès : hash Django mis à jour + `SecretCompte` re-chiffré + trace `MODIFICATION`.
    """
    cible = get_object_or_404(User, pk=pk)

    if not est_administrateur_verifiable(request.user):
        tracer_consultation_code(
            request.user, cible, JournalConsultationCode.Action.ECHEC_MDP, request
        )
        return JsonResponse(
            {"erreur": "Accès réservé à un administrateur actif."}, status=403
        )

    mot_de_passe_admin = request.POST.get("mot_de_passe_admin") or request.POST.get("mot_de_passe") or ""
    if not mot_de_passe_admin or not check_password(mot_de_passe_admin, request.user.password):
        tracer_consultation_code(
            request.user, cible, JournalConsultationCode.Action.ECHEC_MDP, request
        )
        return JsonResponse(
            {"erreur": "Mot de passe administrateur incorrect. Aucun mot de passe n'a été modifié."},
            status=403,
        )

    nouveau_mdp = (request.POST.get("nouveau_mot_de_passe") or "").strip() or generer_mot_de_passe()
    try:
        validate_password(nouveau_mdp, user=cible)
    except ValidationError as exc:
        details_erreurs = getattr(exc, "messages", None) or [str(exc)]
        return JsonResponse(
            {"erreur": "Nouveau mot de passe refusé : " + " ".join(str(m) for m in details_erreurs)},
            status=400,
        )

    code_rotation = generer_code_secours()
    with transaction.atomic():
        cible.set_password(nouveau_mdp)
        cible.save(update_fields=["password"])
        # Tourne aussi le secret de récupération éventuel (Voie B sécurisée).
        securite = SecuriteAdmin.objects.filter(user=cible).first()
        if securite:
            securite.definir_secret(code_rotation)
            securite.definir_code_secours(code_rotation)
            securite.derniere_utilisation = None
            securite.save(update_fields=["derniere_utilisation"])
        # Met à jour SecretCompte (Fernet) et trace MODIFICATION avec admin, cible, IP, user_agent.
        definir_secret_compte(cible, nouveau_mdp, acteur=request.user, request=request)
    _log(
        request.user,
        "modification_mdp_protegee",
        cible,
        f"Mot de passe modifié via la modale MDP protégée pour {cible.username} (aucun secret journalisé)",
    )
    return JsonResponse({
        "ok": True,
        "compte": cible.username,
        "mot_de_passe": nouveau_mdp,
        "code_recuperation": code_rotation if securite else "",
        "message": f"Mot de passe du compte « {cible.username} » mis à jour.",
    })


@never_cache
@require_POST
@login_required
def compte_code_masquer(request, pk):
    """Referme la fenêtre de révélation côté serveur au clic sur « Masquer »."""
    cible = get_object_or_404(User, pk=pk)
    if not est_administrateur_verifiable(request.user):
        return JsonResponse({"erreur": "Accès réservé à un administrateur actif."}, status=403)
    revoquer_autorisation_revelation(request.session, admin=request.user, compte=cible)
    return JsonResponse({"masque": True})


@never_cache
@login_required
def journal_consultation_codes(request):
    """Section lecture seule de l'historique des consultations de codes.

    Réservée aux administrateurs ; aucun secret n'est affiché ni modifiable.
    """
    if not est_administrateur_verifiable(request.user):
        raise PermissionDenied("Réservé à un administrateur actif.")

    action = request.GET.get("action") or ""
    qs = JournalConsultationCode.objects.select_related(
        "admin", "compte_cible"
    ).order_by("-date_consultation")
    if action in JournalConsultationCode.Action.values:
        qs = qs.filter(action=action)
    return render(request, "gestion/journal_consultation_code.html", {
        "entrees": qs[:200],
        "actions": JournalConsultationCode.Action.choices,
        "action": action,
    })


@exiger_capacite(CapaciteCode.GERER_COMPTES, message="Seul l'administrateur peut créer des comptes.")
def utilisateur_create(request):
    # La saisie/création d'un nouveau service est réservée aux comptes ayant
    # la capacité « gérer les services » ; les autres voient uniquement le <select>.
    peut_creer_service = peut_gerer_services(request.user)
    if request.method == "POST":
        form = CompteUtilisateurForm(request.POST, peut_creer_service=peut_creer_service)
        if form.is_valid():
            d = form.cleaned_data
            service_cree = bool(d["service"] and d["service"].pk is None)
            user = User.objects.create_user(
                username=d["username"],
                first_name=d["first_name"],
                last_name=d["last_name"],
                email=d["email"],
                password=d["password1"],
            )
            profil = ProfilUtilisateur.objects.create(
                user=user,
                role=d["role"],
                service=d["service"],
                telephone=d["telephone"],
            )
            profil.capacites.set(d.get("capacites") or [])
            if service_cree:
                # Service saisi librement : on le trace explicitement dans l'audit.
                _log(request.user, "creation_service_via_compte", d["service"], d["service"].nom)
            # Le code d'accès consultable est chiffré (Fernet) et tracé ; le hash
            # Django d'authentification reste seul dans auth_user.password.
            definir_secret_compte(user, d["password1"], acteur=request.user, request=request)
            _log(
                request.user,
                "creation_compte",
                user,
                f"{user.username} ({d['role']}, capacités={[c.code for c in (d.get('capacites') or [])]})",
            )
            messages.success(request, f"Compte « {user.username} » créé.")
            return redirect("utilisateur_list")
    else:
        form = CompteUtilisateurForm(peut_creer_service=peut_creer_service)
    return render(request, "gestion/utilisateur_form.html", {"form": form, "titre": "Nouveau compte utilisateur"})


@exiger_capacite(CapaciteCode.GERER_COMPTES, message="Seul l'administrateur peut modifier les comptes.")
def utilisateur_update(request, pk):
    profil = get_object_or_404(ProfilUtilisateur.objects.select_related("user", "service"), pk=pk)
    cible = profil.user
    successeurs = successeurs_potentials(cible) if cible.is_superuser else User.objects.none()
    autres_superusers = User.objects.exclude(pk=cible.pk).filter(is_superuser=True, is_active=True).count()
    # Cohérence avec la création de compte : seul un administrateur habilité peut
    # créer un service à la volée ; les autres choisissent un service existant.
    peut_creer_service = peut_gerer_services(request.user)
    kwargs_form = {"peut_creer_service": peut_creer_service}

    if request.method == "POST":
        form = ProfilUtilisateurForm(request.POST, instance=profil, **kwargs_form)
        if form.is_valid():
            actif = form.cleaned_data.get("is_active", True)
            # Règle de passation : interdiction de désactiver le dernier superutilisateur actif.
            if cible.is_superuser and cible.is_active and not actif:
                sid = (request.POST.get("successeur_id") or "").strip()
                successeur = User.objects.filter(pk=int(sid), is_active=True).first() if sid.isdigit() else None
                autorise, motif = verifier_passation(cible, successeur)
                if not autorise:
                    form.add_error(None, motif)
                else:
                    with transaction.atomic():
                        promouvoir_si_necessaire(cible, successeur)
                        cible.is_active = False
                        cible.save(update_fields=["is_active"])
                        # form.save() applique rôle/service/téléphone ET enregistre les capacités M2M.
                        form.save()
                        _log(
                            request.user,
                            "desactivation_admin_avec_passation",
                            cible,
                            f"{cible.username} désactivé ; successeur={successeur.username if successeur else 'déjà présent'}",
                        )
                    messages.success(request, f"Compte « {cible.username} » désactivé après passation.")
                    return redirect("utilisateur_list")
            else:
                with transaction.atomic():
                    cible.is_active = actif
                    cible.save(update_fields=["is_active"])
                    # Régression corrigée : profil.save() ignorait les données nettoyées
                    # du formulaire (service, rôle, téléphone, capacités supplémentaires).
                    form.save()
                    _log(
                        request.user,
                        "modification_compte",
                        cible,
                        f"{cible.username} ({profil.role}, actif={actif}, capacités={[c.code for c in form.cleaned_data.get('capacites', [])]})",
                    )
                messages.success(request, f"Compte « {cible.username} » mis à jour.")
                return redirect("utilisateur_list")
    else:
        form = ProfilUtilisateurForm(instance=profil, **kwargs_form)
    return render(request, "gestion/utilisateur_form.html", {
        "form": form,
        "titre": f"Modifier le compte {cible.username}",
        "profil": profil,
        "cible_superuser": cible.is_superuser,
        "cible_active": cible.is_active,
        "successeurs": successeurs,
        "autres_superusers": autres_superusers,
        "passation_requise": cible.is_superuser and autres_superusers == 0,
    })


# -------------------- Sécurité admin : première installation & récupération --------------------

def premiere_installation(request):
    """Unique point d'entrée pour créer le premier superutilisateur depuis la connexion.

    Verrouillé définitivement dès qu'au moins un superutilisateur existe.
    """
    if a_un_superutilisateur():
        messages.info(request, "Un administrateur existe déjà : la création initiale est verrouillée.")
        return redirect("connexion")

    form = PremiereInstallationAdminForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            # Re-vérification atomique pour éviter une double création concurrente.
            if a_un_superutilisateur():
                messages.info(request, "Un administrateur existe déjà : la création initiale est verrouillée.")
                return redirect("connexion")
            d = form.cleaned_data
            user = User.objects.create_superuser(
                username=d["username"],
                email=d["email"],
                password=d["password"],
            )
            ProfilUtilisateur.objects.create(user=user, role=ProfilUtilisateur.Role.ADMIN)
            secret = d["reponse_secours"] or generer_code_secours()
            securite = SecuriteAdmin.objects.create(
                user=user,
                question_secrete=d["question_secrete"],
                reponse_hash=make_password(normaliser_secret(secret)),
            )
            if not d["reponse_secours"]:
                # Code secours généré : on le stocke aussi (hashé) comme second moyen.
                securite.definir_code_secours(secret)
            definir_secret_compte(user, d["password"], acteur=user, request=request)
            _log(None, "creation_premier_admin", user, "Premier superutilisateur créé via première installation")

        # Affichage en clair UNE SEULE FOIS via la session (jamais en base).
        enregistrer_recapitulatif_session(request, {
            "contexte": "premiere_installation",
            "username": user.username,
            "question": securite.question_secrete,
            "secret": secret,
            "secret_label": (
                "Votre réponse/code de récupération"
                if d["reponse_secours"] else "Votre code de récupération généré"
            ),
        })
        return redirect("admin_secret_recap")

    return render(request, "gestion/premiere_installation.html", {
        "form": form,
        "questions_suggerees": PremiereInstallationAdminForm.QUESTIONS_SUGGEREES,
    })


def admin_secret_recap(request):
    """Page récapitulative à affichage unique (secret consommé dès la première lecture)."""
    recap = consommer_recapitulatif_session(request)
    if not recap:
        messages.info(
            request,
            "Ce récapitulatif n'est affiché qu'une seule fois pour votre sécurité. "
            "Utilisez la réinitialisation par un administrateur si vous avez égaré vos codes.",
        )
        return redirect("connexion" if not request.user.is_authenticated else "tableau_de_bord")
    return render(request, "gestion/admin_secret_recap.html", {"recap": recap})


def mot_de_passe_oublie(request):
    """Voie A : récupération autonome par question libre + réponse/code haché.

    Étape 1 : identifiant -> affiche la question secrète enregistrée.
    Étape 2 : réponse/code + nouveau mot de passe -> rotation du hash après succès,
    puis affichage unique du nouveau secret.
    """
    if request.method == "POST" and request.POST.get("etape") == "2":
        username = (request.POST.get("username") or "").strip()
        form = RecuperationMotDePasseForm(request.POST)
        user = User.objects.filter(username__iexact=username, is_active=True).first()
        securite = SecuriteAdmin.objects.filter(user=user).first() if user else None
        essais = int(request.session.get("hmd_recup_essais", 0) or 0)

        if essais >= 10:
            form.add_error(None, "Trop de tentatives : réessayez plus tard ou demandez une réinitialisation à un administrateur.")
        elif form.is_valid() and securite and securite.verifier(form.cleaned_data["reponse"]):
            request.session.pop("hmd_recup_essais", None)
            code_rotation = generer_code_secours()
            with transaction.atomic():
                user.set_password(form.cleaned_data["password1"])
                user.save(update_fields=["password"])
                # Rotation : l'ancienne réponse/code ne peut plus être rejoué.
                securite.definir_secret(code_rotation)
                securite.definir_code_secours(code_rotation)
                securite.marquer_utilisation()
                definir_secret_compte(user, form.cleaned_data["password1"], acteur=None, request=request)
            _log(None, "recuperation_mot_de_passe", user, "Récupération autonome réussie ; secret tourné")
            enregistrer_recapitulatif_session(request, {
                "contexte": "recuperation",
                "username": user.username,
                "question": securite.question_secrete,
                "secret": code_rotation,
                "secret_label": "Nouveau code de récupération (l'ancienne réponse/code est désormais invalide)",
            })
            return redirect("admin_secret_recap")
        else:
            request.session["hmd_recup_essais"] = essais + 1
            form.add_error(None, "Réponse/code incorrect ou mot de passe non valide.")

        return render(request, "gestion/mot_de_passe_oublie.html", {
            "etape": 2,
            "form": form,
            "username": username,
            "question": securite.question_secrete if securite else "",
        })

    form = RecuperationIdentifiantForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        username = (form.cleaned_data["username"] or "").strip()
        user = User.objects.filter(username__iexact=username, is_active=True).first()
        securite = SecuriteAdmin.objects.filter(user=user).first() if user else None
        if securite:
            request.session.pop("hmd_recup_essais", None)
            return render(request, "gestion/mot_de_passe_oublie.html", {
                "etape": 2,
                "form": RecuperationMotDePasseForm(),
                "username": user.username,
                "question": securite.question_secrete,
            })
        # Message volontairement générique : ne révèle pas l'existence du compte.
        form.add_error(None, "Aucune procédure de récupération disponible pour cet identifiant.")
        return render(request, "gestion/mot_de_passe_oublie.html", {"etape": 1, "form": form})

    return render(request, "gestion/mot_de_passe_oublie.html", {"etape": 1, "form": form})


@login_required
def utilisateur_reinitialiser_mot_de_passe(request, pk):
    """Voie B : réinitialisation par un autre superutilisateur actif (journalisée)."""
    if not (request.user.is_active and request.user.is_superuser):
        raise PermissionDenied("Réservé à un superutilisateur actif.")

    cible = get_object_or_404(User, pk=pk)
    form = ReinitialisationAdminForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        nouveau_mdp = d["password1"] or generer_mot_de_passe()
        code_rotation = d["reponse_secours"] or generer_code_secours()
        question = d["question_secrete"]

        with transaction.atomic():
            cible.set_password(nouveau_mdp)
            cible.save(update_fields=["password"])
            securite, _ = SecuriteAdmin.objects.get_or_create(
                user=cible,
                defaults={
                    "question_secrete": question or "Quel est votre code de récupération HMD ?",
                    "reponse_hash": make_password(normaliser_secret(code_rotation)),
                },
            )
            if question:
                securite.question_secrete = question
            securite.definir_secret(code_rotation)
            securite.definir_code_secours(code_rotation)
            securite.derniere_utilisation = None
            securite.save(update_fields=["question_secrete", "derniere_utilisation"])
            definir_secret_compte(cible, nouveau_mdp, acteur=request.user, request=request)
        _log(
            request.user,
            "reinitialisation_mot_de_passe_admin",
            cible,
            "Mot de passe et secret de récupération réinitialisés par un administrateur (aucun secret journalisé)",
        )
        enregistrer_recapitulatif_session(request, {
            "contexte": "reinitialisation_admin",
            "username": cible.username,
            "question": securite.question_secrete,
            "secret": code_rotation,
            "secret_label": "Nouveau code de récupération du compte",
            "mot_de_passe": nouveau_mdp,
        })
        return redirect("admin_secret_recap")

    return render(request, "gestion/utilisateur_reinitialiser_mdp.html", {
        "form": form,
        "cible": cible,
        "securite": SecuriteAdmin.objects.filter(user=cible).first(),
    })


@login_required
def utilisateur_delete(request, pk):
    """Suppression d'un compte avec passation obligatoire du dernier superutilisateur.

    Les données métier (patients, consultations, examens, statistiques, rapports,
    historique, images) restent intactes : leurs FK vers User sont en SET_NULL.
    """
    if not (request.user.is_active and request.user.is_superuser):
        raise PermissionDenied("Réservé à un superutilisateur actif.")

    cible = get_object_or_404(User, pk=pk)
    successeurs = successeurs_potentials(cible)
    autorise, motif = verifier_passation(cible)
    autres_superusers = User.objects.exclude(pk=cible.pk).filter(is_superuser=True, is_active=True).count()

    if request.method == "POST":
        sid = (request.POST.get("successeur_id") or "").strip()
        successeur = User.objects.filter(pk=int(sid), is_active=True).first() if sid.isdigit() else None
        autorise, motif = verifier_passation(cible, successeur)
        if not autorise:
            messages.error(request, motif)
        else:
            est_soi = cible.pk == request.user.pk
            with transaction.atomic():
                promouvoir_si_necessaire(cible, successeur)
                _log(
                    request.user,
                    "suppression_compte",
                    None,
                    f"Compte '{cible.username}' supprimé ; successeur={successeur.username if successeur else 'déjà actif'} ; données métier conservées",
                )
                cible.delete()
            messages.success(
                request,
                f"Compte « {cible.username} » supprimé. Les services, statistiques et créations ont été conservés.",
            )
            return redirect("connexion" if est_soi else "utilisateur_list")

    return render(request, "gestion/utilisateur_confirm_delete.html", {
        "cible": cible,
        "successeurs": successeurs,
        "passation_requise": not autorise,
        "motif_passation": motif,
        "autres_superusers": autres_superusers,
        "est_soi": cible.pk == request.user.pk,
    })


# -------------------- Apparence : animations & images (administrateur) --------------------

@exiger_capacite(CapaciteCode.GERER_APPARENCE, message="Seul l'administrateur peut gérer l'apparence de l'application.")
def apparence_config(request):
    """Configuration globale de l'animation + aperçu/téléversement des images clés."""
    config = ConfigurationApparence.obtenir()
    if request.method == "POST":
        form = ConfigurationApparenceForm(request.POST, instance=config)
        if form.is_valid():
            form.save()
            _log(request.user, "modification_apparence", config, f"animation_defaut={config.animation_defaut}")
            messages.success(request, "Animation de connexion par défaut mise à jour.")
            return redirect("apparence_config")
    else:
        form = ConfigurationApparenceForm(instance=config)

    images = {
        cle: ImageApplication.objects.filter(cle=cle).first()
        for cle in ImageApplication.Cle.values
    }
    # Seuls les services actifs apparaissent dans les cartes KPI et les animations.
    services = list(Service.objects.filter(actif=True).order_by("code"))
    return render(request, "gestion/apparence.html", {
        "form": form,
        "config": config,
        "images": images,
        "services": services,
        "nb_services_hmd": len(SERVICES_HMD),
        "animations": AnimationConnexion.choix_services(),
        "capacites": Capacite.objects.all().order_by("code"),
    })


@exiger_capacite(CapaciteCode.GERER_APPARENCE, message="Seul l'administrateur peut gérer les images de l'application.")
def image_upload(request, cle):
    """Téléverse ou remplace l'image d'un emplacement clé (validation format/taille/dimensions)."""
    if cle not in ImageApplication.Cle.values or request.method != "POST":
        return redirect("apparence_config")
    objet, _ = ImageApplication.objects.get_or_create(cle=cle)
    form = ImageApplicationForm(request.POST, request.FILES, instance=objet)
    if form.is_valid():
        ancien_fichier = objet.fichier.name if objet.fichier else ""
        image = form.save(commit=False)
        image.modifie_par = request.user
        image.save()
        if ancien_fichier and ancien_fichier != image.fichier.name:
            objet.fichier.storage.delete(ancien_fichier)
        _log(request.user, "maj_image_application", image, f"{cle} -> {image.fichier.name}")
        messages.success(request, f"Image « {objet.get_cle_display()} » mise à jour.")
    else:
        for erreur in form.errors.values():
            messages.error(request, " ".join(erreur))
    return redirect("apparence_config")


@exiger_capacite(CapaciteCode.GERER_APPARENCE, message="Seul l'administrateur peut réinitialiser les images.")
def image_reset(request, cle):
    """Réinitialise une image : suppression du fichier et retour au fallback statique."""
    if cle not in ImageApplication.Cle.values or request.method != "POST":
        return redirect("apparence_config")
    objet, _ = ImageApplication.objects.get_or_create(cle=cle)
    if objet.fichier and objet.fichier.name:
        ancien = objet.fichier.name
        objet.fichier.delete(save=False)
        objet.fichier = ""
        objet.modifie_par = request.user
        objet.save()
        _log(request.user, "reset_image_application", objet, f"{cle} (suppression de {ancien})")
        messages.success(request, f"Image « {objet.get_cle_display()} » réinitialisée (image par défaut restaurée).")
    else:
        messages.info(request, "Cet emplacement utilise déjà l'image par défaut.")
    return redirect("apparence_config")

# -------------------- Designs des cartes KPI par service (administrateur) --------------------

COULEURS_DEFAUT_KPI = {
    CarteKPI.Cle.PATIENTS: "#2563eb",
    CarteKPI.Cle.CONSULTATIONS: "#0b7a75",
    CarteKPI.Cle.CONSULT_ATTENTE: "#d97706",
    CarteKPI.Cle.DEMANDES_EXAMENS: "#6d28d9",
    CarteKPI.Cle.EXAMENS_ATTENTE: "#be123c",
    CarteKPI.Cle.SERVICES_ACTIFS: "#334155",
}


def _verifier_cle_kpi(cle):
    """Refuse toute clé de bloc KPI inconnue (404)."""
    if cle not in CarteKPI.Cle.values:
        raise Http404("Bloc KPI inconnu.")
    return cle


@exiger_capacite(CapaciteCode.GERER_APPARENCE, message="Seul l'administrateur peut personnaliser les cartes KPI.")
def carte_kpi_liste(request, service_id):
    """Écran de personnalisation des 6 blocs KPI pour UN service ciblé."""
    service = get_object_or_404(Service, pk=service_id)
    cartes = {c.cle: c for c in CarteKPI.objects.filter(service=service)}
    blocs = []
    for cle, libelle in CarteKPI.Cle.choices:
        carte = cartes.get(cle)
        form = (
            CarteKPIForm(instance=carte)
            if carte
            else CarteKPIForm(initial={
                "mode_affichage": CarteKPI.ModeAffichage.COULEUR,
                "couleur_fond": COULEURS_DEFAUT_KPI.get(cle, "#2563eb"),
                "opacite_voile": 45,
            })
        )
        blocs.append({
            "cle": cle,
            "libelle": libelle,
            "carte": carte,
            "form": form,
            "style": carte.style_inline if carte else "",
            "defaut": f"background: {COULEURS_DEFAUT_KPI.get(cle, '#2563eb')}; color: #fff;",
        })
    form_copie = CopieCarteKPIForm(initial={
        "source_service": service,
        "destination_service": service,
    })
    # Sélecteur : services actifs uniquement ; repli sur le service courant s'il
    # est désactivé afin de ne jamais perdre l'accès à sa configuration.
    services_select = list(Service.objects.filter(actif=True).order_by("code"))
    if not services_select:
        services_select = [service]
    elif not service.actif and not any(s.pk == service.pk for s in services_select):
        services_select.append(service)
        services_select.sort(key=lambda s: s.code)
    return render(request, "gestion/carte_kpi_liste.html", {
        "service": service,
        "services": services_select,
        "nb_services_hmd": len(SERVICES_HMD),
        "blocs": blocs,
        "nb_personnalises": len(cartes),
        "form_copie": form_copie,
        "tous_les_blocs": CopieCarteKPIForm.TOUS_LES_BLOCS,
    })


@exiger_capacite(CapaciteCode.GERER_APPARENCE, message="Seul l'administrateur peut personnaliser les cartes KPI.")
def carte_kpi_editer(request, service_id, cle):
    """Crée/met à jour le design d'un bloc pour le service imposé par l'URL."""
    if request.method != "POST":
        return redirect("carte_kpi_liste", service_id=service_id)
    _verifier_cle_kpi(cle)
    service = get_object_or_404(Service, pk=service_id)
    # Ne jamais créer de ligne en base si la soumission est invalide : on part
    # d'une instance non enregistrée préremplie avec le style par défaut du bloc.
    carte = CarteKPI.objects.filter(service=service, cle=cle).first()
    instance = carte or CarteKPI(
        service=service,
        cle=cle,
        mode_affichage=CarteKPI.ModeAffichage.COULEUR,
        couleur_fond=COULEURS_DEFAUT_KPI.get(cle, "#2563eb"),
        opacite_voile=45,
    )
    ancien_fichier = carte.image_fond.name if carte and carte.image_fond else ""

    form = CarteKPIForm(request.POST, request.FILES, instance=instance)
    if form.is_valid():
        chosen = form.save(commit=False)
        chosen.service = service  # service imposé côté serveur : jamais issu du POST
        chosen.cle = cle
        chosen.modifie_par = request.user
        if form.cleaned_data.get("supprimer_image") and not request.FILES.get("image_fond"):
            chosen.image_fond = None
        chosen.save()
        if ancien_fichier and ancien_fichier != chosen.image_fond.name:
            supprimer_fichier_stocke(ancien_fichier)
        _log(
            request.user,
            "maj_carte_kpi",
            chosen,
            f"{service.code} / {cle} : mode={chosen.mode_affichage}, fond={chosen.couleur_fond}, voile={chosen.opacite_voile}%",
        )
        messages.success(request, f"Bloc « {chosen.get_cle_display()} » mis à jour pour le service {service.code} — {service.nom}.")
    else:
        for erreurs in form.errors.values():
            messages.error(request, " ".join(erreurs))
    return redirect("carte_kpi_liste", service_id=service.pk)


@exiger_capacite(CapaciteCode.GERER_APPARENCE, message="Seul l'administrateur peut réinitialiser les cartes KPI.")
def carte_kpi_reinitialiser_bloc(request, service_id, cle):
    """Réinitialise un bloc KPI d'un service (suppression du fichier et de la config)."""
    if request.method != "POST":
        return redirect("carte_kpi_liste", service_id=service_id)
    _verifier_cle_kpi(cle)
    service = get_object_or_404(Service, pk=service_id)
    carte = CarteKPI.objects.filter(service=service, cle=cle).first()
    if carte:
        fichier = carte.image_fond.name if carte.image_fond else ""
        carte.delete()
        supprimer_fichier_stocke(fichier)
        _log(request.user, "reset_carte_kpi", None, f"{service.code} / {cle} : retour au style par défaut")
        messages.success(request, f"Bloc « {carte.get_cle_display()} » réinitialisé pour {service.code}.")
    else:
        messages.info(request, "Ce bloc utilise déjà le style par défaut.")
    return redirect("carte_kpi_liste", service_id=service.pk)


@exiger_capacite(CapaciteCode.GERER_APPARENCE, message="Seul l'administrateur peut réinitialiser les cartes KPI.")
def carte_kpi_reinitialiser_service(request, service_id):
    """Réinitialise d'un seul coup les 6 blocs KPI d'un service."""
    if request.method != "POST":
        return redirect("carte_kpi_liste", service_id=service_id)
    service = get_object_or_404(Service, pk=service_id)
    cartes = list(CarteKPI.objects.filter(service=service))
    fichiers = [c.image_fond.name for c in cartes if c.image_fond and c.image_fond.name]
    nb = len(cartes)
    for carte in cartes:
        carte.delete()
    for fichier in fichiers:
        supprimer_fichier_stocke(fichier)
    if nb:
        _log(request.user, "reset_cartes_kpi_service", None, f"{service.code} : {nb} bloc(s) réinitialisé(s)")
        messages.success(request, f"Tous les blocs KPI de « {service.code} — {service.nom} » ont été réinitialisés.")
    else:
        messages.info(request, f"Le service {service.code} utilise déjà les styles par défaut.")
    return redirect("carte_kpi_liste", service_id=service.pk)


@exiger_capacite(CapaciteCode.GERER_APPARENCE, message="Seul l'administrateur peut copier les cartes KPI.")
def carte_kpi_copier(request):
    """Copie un bloc vers un autre bloc/service, ou duplique tout un service.

    Chaque image copiée est lue via default_storage puis réécrite sous un chemin
    UUID distinct : aucune liaison ni suppression croisée n'est possible.
    """
    if request.method != "POST":
        return redirect("apparence_config")
    form = CopieCarteKPIForm(request.POST)
    if not form.is_valid():
        for erreurs in form.errors.values():
            messages.error(request, " ".join(erreurs))
        src = form.cleaned_data.get("source_service") if hasattr(form, "cleaned_data") else None
        return redirect("carte_kpi_liste", service_id=src.pk) if src else redirect("apparence_config")

    src = form.cleaned_data["source_service"]
    dst = form.cleaned_data["destination_service"]
    src_cle = form.cleaned_data["source_cle"]
    dst_cle = form.cleaned_data["destination_cle"]
    paires = (
        [(cle, cle) for cle in CarteKPI.Cle.values]
        if dst_cle == CopieCarteKPIForm.TOUS_LES_BLOCS
        else [(src_cle, dst_cle)]
    )

    copies = 0
    for cle_source, cle_dest in paires:
        source = CarteKPI.objects.filter(service=src, cle=cle_source).first()
        if not source:
            # Duplication complète d'un service : un bloc non personnalisé dans la
            # source ramène le bloc destination au style par défaut (retour propre).
            if dst_cle == CopieCarteKPIForm.TOUS_LES_BLOCS:
                existant = CarteKPI.objects.filter(service=dst, cle=cle_dest).first()
                if existant:
                    ancien = existant.image_fond.name if existant.image_fond else ""
                    existant.delete()
                    supprimer_fichier_stocke(ancien)
                copies += 1
            else:
                messages.warning(request, f"Aucune personnalisation à copier pour {src.code} / {cle_source}.")
            continue
        destination = CarteKPI.objects.filter(service=dst, cle=cle_dest).first()
        ancien_fichier = destination.image_fond.name if destination and destination.image_fond else ""
        nouveau_fichier = ""
        if source.image_fond and source.image_fond.name:
            nouveau_fichier = dupliquer_fichier_image(source.image_fond)
            if not nouveau_fichier:
                messages.error(request, f"Image source introuvable pour {src.code} / {cle_source} : copie annulée.")
                continue
        if destination is None:
            destination = CarteKPI(service=dst, cle=cle_dest)
        destination.mode_affichage = source.mode_affichage
        destination.couleur_fond = source.couleur_fond
        destination.couleur_texte = source.couleur_texte
        destination.opacite_voile = source.opacite_voile
        destination.image_fond = nouveau_fichier or None
        destination.modifie_par = request.user
        destination.save()
        if ancien_fichier and ancien_fichier != destination.image_fond.name:
            supprimer_fichier_stocke(ancien_fichier)
        _log(
            request.user,
            "copie_carte_kpi",
            destination,
            f"{src.code}/{cle_source} -> {dst.code}/{cle_dest} (image dupliquée : {bool(nouveau_fichier)})",
        )
        copies += 1

    if copies:
        messages.success(request, f"{copies} bloc(s) traité(s) de {src.code} vers {dst.code} (images indépendantes).")
    return redirect("carte_kpi_liste", service_id=dst.pk)


# -------------------- Designs de connexion (administrateur / ADMIN_IT) --------------------

def _exiger_admin_design(request):
    """Contrôle serveur : réservé à superuser ou rôle admin/ADMIN_IT (403 sinon)."""
    if not est_admin_design(request.user):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied("Accès réservé à l'administrateur (superuser / ADMIN_IT).")


@login_required
def design_connexion_list(request):
    _exiger_admin_design(request)
    designs = DesignConnexion.objects.all().order_by("-actif", "nom")
    return render(request, "gestion/design_connexion_list.html", {"designs": designs})


@login_required
def design_connexion_create(request):
    _exiger_admin_design(request)
    if request.method == "POST":
        form = DesignConnexionForm(request.POST, request.FILES)
        if form.is_valid():
            design = form.save()
            _log(request.user, "creation_design_connexion", design, f"{design.nom} actif={design.actif}")
            messages.success(request, f"Design « {design.nom} » créé.")
            return redirect("design_connexion_list")
    else:
        form = DesignConnexionForm()
    return render(request, "gestion/design_connexion_form.html", {"form": form, "titre": "Nouveau design de connexion", "design": None})


@login_required
def design_connexion_update(request, pk):
    _exiger_admin_design(request)
    design = get_object_or_404(DesignConnexion, pk=pk)
    if request.method == "POST":
        form = DesignConnexionForm(request.POST, request.FILES, instance=design)
        if form.is_valid():
            design = form.save()
            _log(request.user, "modification_design_connexion", design, f"{design.nom} actif={design.actif}")
            messages.success(request, f"Design « {design.nom} » mis à jour.")
            return redirect("design_connexion_list")
    else:
        form = DesignConnexionForm(instance=design)
    return render(request, "gestion/design_connexion_form.html", {"form": form, "titre": f"Modifier le design « {design.nom} »", "design": design})


@login_required
def design_connexion_delete(request, pk):
    _exiger_admin_design(request)
    design = get_object_or_404(DesignConnexion, pk=pk)
    if request.method == "POST":
        nom = design.nom
        # Supprime le fichier vidéo associé si présent.
        if design.video_fond and design.video_fond.name:
            design.video_fond.delete(save=False)
        design.delete()
        _log(request.user, "suppression_design_connexion", details=nom)
        messages.success(request, f"Design « {nom} » supprimé.")
        return redirect("design_connexion_list")
    return render(request, "gestion/design_connexion_confirm_delete.html", {"design": design})


@login_required
def design_connexion_activer(request, pk):
    """Active un design (POST uniquement) : un seul design actif à la fois."""
    _exiger_admin_design(request)
    design = get_object_or_404(DesignConnexion, pk=pk)
    if request.method == "POST":
        design.actif = True
        design.save(update_fields=["actif", "date_modification"])
        _log(request.user, "activation_design_connexion", design, design.nom)
        messages.success(request, f"Design « {design.nom} » activé.")
    return redirect("design_connexion_list")



# -------------------- Patients --------------------

@login_required
def patient_list(request):
    q = (request.GET.get("q") or "").strip()
    patients = _patients_visibles(request.user)
    if q:
        patients = patients.filter(
            Q(identifiant_interne__icontains=q)
            | Q(nom__icontains=q)
            | Q(prenoms__icontains=q)
            | Q(nom_affichage__icontains=q)
            | Q(telephone__icontains=q)
        )
    return render(request, "gestion/patient_list.html", {
        "patients": patients[:300],
        "q": q,
        "peut_saisie_accueil_auto": peut_saisie_accueil_auto(request.user),
        "peut_reprendre_dossier_patient": peut_reprendre_dossier_patient(request.user),
    })


def _appliquer_cloisonnement_patient(request, patient):
    """Applique la traçabilité agent et le cloisonnement par service à un dossier."""
    patient.cree_par = patient.cree_par or request.user
    patient.modifie_par = request.user
    if not (peut_modifier_tous_dossiers(request.user) or peut_acces_multi_services(request.user)):
        service = _service_user(request.user)
        if service:
            patient.service = service


@login_required
def patient_create(request):
    """Saisie Accueil : numéro généré automatiquement (`ACCUEIL_AUTO`, format XXXXX/AA)."""
    if reprise_dossier_obligatoire(request.user):
        # Un compte non-Accueil muni de la capacité de reprise doit saisir le numéro du carnet.
        messages.info(
            request,
            "Votre compte est habilité à la reprise de dossier : veuillez saisir manuellement "
            "le numéro du carnet papier.",
        )
        return redirect("patient_reprise_create")
    if not peut_saisie_accueil_auto(request.user):
        raise PermissionDenied("La création de dossier avec numéro automatique est réservée à l'Accueil.")

    if request.method == "POST":
        form = PatientForm(request.POST, user=request.user)
        if form.is_valid():
            patient = form.save(commit=False)
            patient.origine = Patient.OrigineDossier.ACCUEIL_AUTO
            _appliquer_cloisonnement_patient(request, patient)
            patient.save()
            _log(
                request.user,
                "creation_patient",
                patient,
                f"Patient {patient.identifiant_interne} créé (origine ACCUEIL_AUTO, agent {request.user.username})",
            )
            messages.success(request, f"Patient enregistré. Numéro de dossier : {patient.identifiant_interne}")
            return redirect("patient_detail", pk=patient.pk)
    else:
        form = PatientForm(user=request.user)
    return render(request, "gestion/patient_form.html", {
        "form": form,
        "titre": "Nouveau patient",
        "mode_reprise": False,
    })


@login_required
def patient_reprise_create(request):
    """Reprise d'ancien patient : formulaire identique à l'Accueil, numéro carnet obligatoire.

    Réservée à l'Accueil/admin et aux comptes non-Accueil disposant de la capacité
    `CREER_DOSSIER_PATIENT`. Le numéro est saisi manuellement (jamais généré) et
    contrôlé contre les doublons ; l'origine `REPRISE_CARNET` est tracée.
    """
    if not peut_reprendre_dossier_patient(request.user):
        raise PermissionDenied(
            "Vous ne disposez pas de la capacité requise pour reprendre un ancien dossier patient."
        )

    if request.method == "POST":
        form = PatientRepriseForm(request.POST, user=request.user)
        if form.is_valid():
            with transaction.atomic():
                patient = form.save(commit=False)
                patient.identifiant_interne = form.cleaned_data["identifiant_interne"]
                patient.origine = Patient.OrigineDossier.REPRISE_CARNET
                _appliquer_cloisonnement_patient(request, patient)
                patient.save()
            service_code = patient.service.code if patient.service else "sans service"
            _log(
                request.user,
                "reprise_dossier_patient",
                patient,
                f"Reprise carnet papier du dossier {patient.identifiant_interne} ; service={service_code} ; "
                f"agent={request.user.username}",
            )
            messages.success(
                request,
                f"Reprise du dossier {patient.identifiant_interne} enregistrée (numéro du carnet conservé).",
            )
            return redirect("patient_detail", pk=patient.pk)
    else:
        form = PatientRepriseForm(user=request.user)
    return render(request, "gestion/patient_form.html", {
        "form": form,
        "titre": "Reprise d'un ancien dossier patient (carnet papier)",
        "mode_reprise": True,
    })


@login_required
def patient_update(request, pk):
    """Modification d'un dossier patient : code dossier immuable, traçabilité et cloisonnement."""
    patient = get_object_or_404(_patients_visibles(request.user), pk=pk)
    # Contrôle serveur : ouvrir/rechercher ne donne pas automatiquement le droit de modifier hors service.
    service = _service_user(request.user)
    peut_modifier = (
        peut_modifier_tous_dossiers(request.user)
        or peut_acces_multi_services(request.user)
        or (service and patient.service_id == service.id)
        or (patient.cree_par_id == request.user.id)
        or _is_admin_like(request.user)
    )
    if not peut_modifier:
        messages.error(request, "Vous pouvez consulter ce dossier, mais pas le modifier.")
        return redirect("patient_detail", pk=patient.pk)

    if request.method == "POST":
        form = PatientForm(request.POST, instance=patient, user=request.user)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.modifie_par = request.user
            if not (peut_modifier_tous_dossiers(request.user) or peut_acces_multi_services(request.user)):
                if service:
                    updated.service = service
            updated.identifiant_interne = patient.identifiant_interne  # garde-fou serveur
            updated.origine = patient.origine
            updated.save()
            _log(request.user, "modification_patient", updated, f"Dossier {updated.identifiant_interne} modifié")
            messages.success(request, f"Dossier {updated.identifiant_interne} mis à jour (numéro inchangé).")
            return redirect("patient_detail", pk=updated.pk)
    else:
        form = PatientForm(instance=patient, user=request.user)
    return render(request, "gestion/patient_form.html", {
        "form": form,
        "titre": f"Modifier le dossier {patient.identifiant_interne}",
        "mode_reprise": patient.origine == Patient.OrigineDossier.REPRISE_CARNET,
    })


@login_required
def patient_detail(request, pk):
    patient = get_object_or_404(_patients_visibles(request.user), pk=pk)
    consultations = patient.consultations.select_related("service", "agent")[:30]
    demandes = patient.demandes_examens.select_related("service_demandeur", "service_executant")[:30]
    return render(request, "gestion/patient_detail.html", {
        "patient": patient,
        "consultations": consultations,
        "demandes": demandes,
    })


# -------------------- Consultations --------------------

@login_required
def consultation_list(request):
    qs = Consultation.objects.select_related("patient", "service", "agent")
    qs = _filtrer_service_queryset(request.user, qs, "service")
    statut = request.GET.get("statut") or ""
    service_id = request.GET.get("service") or ""
    q = (request.GET.get("q") or "").strip()
    if statut:
        qs = qs.filter(statut=statut)
    if service_id:
        qs = qs.filter(service_id=service_id)
    if q:
        qs = qs.filter(
            Q(patient__identifiant_interne__icontains=q)
            | Q(patient__nom__icontains=q)
            | Q(patient__prenoms__icontains=q)
            | Q(patient__nom_affichage__icontains=q)
            | Q(motif__icontains=q)
        )
    services = Service.objects.filter(actif=True).order_by("nom")
    return render(request, "gestion/consultation_list.html", {
        "consultations": qs[:300],
        "services": services,
        "statuts": Consultation.Statut.choices,
        "statut": statut,
        "service_id": service_id,
        "q": q,
    })


@login_required
def consultation_create(request):
    initial = {}
    patient_id = request.GET.get("patient")
    if patient_id:
        initial["patient"] = patient_id
    if request.method == "POST":
        form = ConsultationForm(request.POST, user=request.user)
        if form.is_valid():
            consultation = form.save(commit=False)
            if not consultation.agent_id:
                consultation.agent = request.user
            consultation.modifie_par = request.user
            # Cloisonnement : imposer le service de l'utilisateur si pas d'accès transversal.
            if not peut_acces_multi_services(request.user):
                service = _service_user(request.user)
                if service:
                    consultation.service = service
            consultation.save()
            _log(request.user, "creation_consultation", consultation, f"Consultation {consultation.pk} créée")
            messages.success(request, "Consultation enregistrée.")
            return redirect("consultation_detail", pk=consultation.pk)
    else:
        form = ConsultationForm(initial=initial, user=request.user)
    return render(request, "gestion/consultation_form.html", {"form": form, "titre": "Nouvelle consultation / prise en charge"})


@login_required
def consultation_detail(request, pk):
    consultation = get_object_or_404(
        Consultation.objects.select_related("patient", "service", "agent"), pk=pk
    )
    if not peut_acces_multi_services(request.user):
        service = _service_user(request.user)
        if service and consultation.service_id != service.id:
            messages.error(request, "Accès non autorisé à cette consultation.")
            return redirect("consultation_list")
    demandes = consultation.demandes_examens.select_related("service_demandeur", "service_executant").all()
    return render(request, "gestion/consultation_detail.html", {"consultation": consultation, "demandes": demandes})


# -------------------- Demandes d'examens --------------------

def _demandes_visibles(user):
    qs = DemandeExamen.objects.select_related("patient", "service_demandeur", "service_executant", "demande_par")
    if peut_acces_multi_services(user):
        return qs
    service = _service_user(user)
    if service:
        return qs.filter(Q(service_demandeur=service) | Q(service_executant=service))
    return qs.none()


@login_required
def demande_examen_list(request):
    qs = _demandes_visibles(request.user)
    statut = request.GET.get("statut") or ""
    code = (request.GET.get("code") or "").strip()
    if statut:
        qs = qs.filter(statut=statut)
    if code:
        qs = qs.filter(code_unique__icontains=code)
    return render(request, "gestion/demande_examen_list.html", {
        "demandes": qs[:300],
        "statuts": DemandeExamen.Statut.choices,
        "statut": statut,
        "code": code,
    })


@login_required
def demande_examen_create(request):
    initial = {}
    for k in ("patient", "consultation"):
        if request.GET.get(k):
            initial[k] = request.GET.get(k)
    if request.method == "POST":
        form = DemandeExamenForm(request.POST, user=request.user)
        if form.is_valid():
            demande = form.save(commit=False)
            demande.demande_par = request.user
            # Cloisonnement : le service demandeur est imposé pour un utilisateur rattaché.
            if not peut_acces_multi_services(request.user):
                service = _service_user(request.user)
                if service:
                    demande.service_demandeur = service
            elif not demande.service_demandeur_id:
                service = _service_user(request.user)
                if service:
                    demande.service_demandeur = service
            demande.save()
            _log(request.user, "creation_demande_examen", demande, f"Demande {demande.code_unique} créée")
            messages.success(request, f"Demande créée. Code unique à remettre au patient : {demande.code_unique}")
            return redirect("demande_examen_detail", pk=demande.pk)
    else:
        form = DemandeExamenForm(initial=initial, user=request.user)
    return render(request, "gestion/demande_examen_form.html", {"form": form, "titre": "Nouvelle demande d'examen"})


@login_required
def demande_examen_detail(request, pk):
    demande = get_object_or_404(
        DemandeExamen.objects.select_related("patient", "consultation", "service_demandeur", "service_executant", "demande_par"),
        pk=pk,
    )
    if not (_is_admin_like(request.user) or _role(request.user) == "statisticien"):
        service = _service_user(request.user)
        if not service or (demande.service_demandeur_id != service.id and demande.service_executant_id != service.id):
            messages.error(request, "Accès non autorisé à cette demande.")
            return redirect("demande_examen_list")
    resultats = demande.resultats.select_related("transmis_par").all()
    return render(request, "gestion/demande_examen_detail.html", {
        "demande": demande,
        "resultats": resultats,
        "statuts": DemandeExamen.Statut.choices,
        "resultat_form": ResultatExamenForm(),
    })


def _peut_consulter_demande(user, demande):
    """Accès à une demande : admin/statisticien/capacité, services concernés, ou retrait autorisé."""
    if peut_acces_multi_services(user) or peut_retirer_resultat(user):
        return True
    service = _service_user(user)
    if service:
        return demande.service_demandeur_id == service.id or demande.service_executant_id == service.id
    return False


@login_required
def resultat_retrait(request):
    """Coin accueil : saisie du code unique remis au patient pour retirer le résultat PDF."""
    code = (request.GET.get("code") or request.POST.get("code") or "").strip().upper()
    demande = None
    if code:
        demande = DemandeExamen.objects.select_related(
            "patient", "service_demandeur", "service_executant"
        ).filter(code_unique__iexact=code).first()
        if demande and not _peut_consulter_demande(request.user, demande):
            messages.error(request, "Accès non autorisé à cette demande.")
            demande = None

    if demande and request.method == "POST" and request.POST.get("action") == "cloturer":
        if not peut_retirer_resultat(request.user):
            messages.error(request, "Vous n'êtes pas autorisé à clôturer le retrait du résultat.")
        elif not demande.resultats.exists():
            messages.error(request, "Aucun résultat PDF n'a encore été déposé pour cette demande.")
        elif demande.statut != DemandeExamen.Statut.CLOTUREE:
            ancien = demande.statut
            demande.statut = DemandeExamen.Statut.CLOTUREE
            demande.save(update_fields=["statut"])
            _log(request.user, "retrait_resultat_examen", demande, f"{ancien} -> {demande.statut} (retrait accueil)")
            messages.success(request, "Résultat remis au patient. Demande clôturée.")
        return redirect("resultat_retrait")

    resultats = demande.resultats.select_related("transmis_par").all() if demande else []
    return render(request, "gestion/resultat_retrait.html", {
        "code": code,
        "demande": demande,
        "resultats": resultats,
    })


@login_required
def resultat_pdf_download(request, pk):
    """Téléchargement contrôlé du PDF de résultat (accès réservé aux personnes habilitées)."""
    from .models import ResultatExamen

    resultat = get_object_or_404(ResultatExamen.objects.select_related("demande"), pk=pk)
    if not _peut_consulter_demande(request.user, resultat.demande):
        messages.error(request, "Accès non autorisé à ce résultat.")
        return redirect("tableau_de_bord")
    nom = f"resultat_{resultat.demande.code_unique}.pdf"
    return FileResponse(resultat.fichier_pdf.open("rb"), as_attachment=True, filename=nom)


@login_required
def demande_examen_statut(request, pk):
    demande = get_object_or_404(DemandeExamen, pk=pk)
    if request.method != "POST":
        return redirect("demande_examen_detail", pk=pk)
    if not peut_acces_multi_services(request.user):
        service = _service_user(request.user)
        if not service or (demande.service_demandeur_id != service.id and demande.service_executant_id != service.id):
            messages.error(request, "Action non autorisée.")
            return redirect("demande_examen_list")
    nouveau = request.POST.get("statut")
    valeurs = {c for c, _ in DemandeExamen.Statut.choices}
    if nouveau not in valeurs:
        messages.error(request, "Statut invalide.")
        return redirect("demande_examen_detail", pk=pk)
    ancien = demande.statut
    demande.statut = nouveau
    demande.save(update_fields=["statut"])
    _log(request.user, "changement_statut_demande", demande, f"{ancien} -> {nouveau}")
    messages.success(request, "Statut mis à jour.")
    return redirect("demande_examen_detail", pk=pk)


@login_required
def resultat_examen_deposer(request, pk):
    demande = get_object_or_404(DemandeExamen, pk=pk)
    if request.method != "POST":
        return redirect("demande_examen_detail", pk=pk)
    # Seul le service exécutant (ou accès transversal) dépose le résultat.
    if not peut_acces_multi_services(request.user):
        service = _service_user(request.user)
        if not service or demande.service_executant_id != service.id:
            messages.error(request, "Seul le service exécutant peut déposer le résultat.")
            return redirect("demande_examen_detail", pk=pk)
    form = ResultatExamenForm(request.POST, request.FILES)
    if form.is_valid():
        resultat = form.save(commit=False)
        resultat.demande = demande
        resultat.transmis_par = request.user
        resultat.save()
        demande.statut = DemandeExamen.Statut.RESULTAT_DISPONIBLE
        demande.save(update_fields=["statut"])
        _log(request.user, "depot_resultat_examen", demande, f"Résultat déposé pour {demande.code_unique}")
        messages.success(request, "Résultat PDF transmis. Le service demandeur peut le consulter.")
    else:
        messages.error(request, "Erreur lors du dépôt. Vérifiez que le fichier est un PDF.")
    return redirect("demande_examen_detail", pk=pk)


# -------------------- Statistiques --------------------


@login_required
def sig_libelles_edit(request, code):
    """Écran de personnalisation des libellés d'un tableau SIG-DIIS.

    Accès réservé Statisticien/admin (contrôle serveur). Les libellés modifiés
    ne remplacent jamais les clés techniques ni le JSON officiel : ils sont
    stockés dans `SurchargeLibelleSIG` et appliqués à l'affichage uniquement.
    """
    from .permissions import peut_gerer_libelles_sig
    from .grilles_sig import GRILLES_SIG
    from .services.sig_libelles import lister_elements_libelles
    from .models import SurchargeLibelleSIG

    if not peut_gerer_libelles_sig(request.user):
        raise PermissionDenied("Seul le statisticien ou l'administrateur peut personnaliser les libellés SIG.")

    tableau = get_object_or_404(TableauSIG, code=code)
    spec = GRILLES_SIG.get(str(code))
    if spec is None:
        raise Http404("Grille SIG introuvable.")

    elements = lister_elements_libelles(spec)
    # Index des surcharges existantes (actives ou non) pour pré-remplir.
    existantes = {
        (s.cible, s.cle_element or ""): s
        for s in SurchargeLibelleSIG.objects.filter(code_tableau=str(code))
    }

    if request.method == "POST":
        nb_modifies = 0
        for el in elements:
            champ = f"libelle__{el['cible']}__{el['cle_element']}"
            valeur = (request.POST.get(champ) or "").strip()
            cle = (el['cible'], el['cle_element'] or "")
            existante = existantes.get(cle)
            officiel = (el["libelle_officiel"] or "").strip()
            # Vide ou identique à l'officiel => on désactive la surcharge (réinitialisation douce).
            if not valeur or valeur == officiel:
                if existante and existante.actif:
                    existante.actif = False
                    existante.modifie_par = request.user
                    existante.save(update_fields=["actif", "modifie_par", "mis_a_jour_le"])
                    nb_modifies += 1
                continue
            if existante:
                if existante.libelle_personnalise != valeur or not existante.actif:
                    existante.libelle_personnalise = valeur
                    existante.actif = True
                    existante.modifie_par = request.user
                    existante.save(update_fields=["libelle_personnalise", "actif", "modifie_par", "mis_a_jour_le"])
                    nb_modifies += 1
            else:
                SurchargeLibelleSIG.objects.create(
                    code_tableau=str(code),
                    cible=el["cible"],
                    cle_element=el["cle_element"] or "",
                    libelle_personnalise=valeur,
                    actif=True,
                    modifie_par=request.user,
                )
                nb_modifies += 1
        _log(request.user, "maj_libelles_sig", tableau, f"T{code}: {nb_modifies} libelle(s) modifie(s)/reinitialise(s)")
        messages.success(request, f"Libellés du tableau T{code} enregistrés ({nb_modifies} changement(s)).")
        return redirect("sig_libelles_edit", code=code)

    # Prépare les lignes pour le template.
    lignes = []
    for el in elements:
        existante = existantes.get((el["cible"], el["cle_element"] or ""))
        actif = bool(existante and existante.actif)
        lignes.append({
            **el,
            "valeur_actuelle": existante.libelle_personnalise if actif else "",
            "actif": actif,
            "nom_champ": f"libelle__{el['cible']}__{el['cle_element']}",
        })

    return render(request, "gestion/sig_libelles_edit.html", {
        "tableau": tableau,
        "code": str(code),
        "lignes": lignes,
        "nb_actives": sum(1 for l in lignes if l["actif"]),
    })


@login_required
def sig_structure_edit(request, code):
    """Écran Statisticien : colonnes et lignes personnalisées ordonnées d'un pilote.

    Les ajouts sont stockés dans `AjoutColonneSIG` / `AjoutLigneSIG` avec une clé
    stable et une position 1-based ; la fusion est validée par
    `construire_spec_effective` (qui réutilise `valider_spec_pivot` et
    `compiler_spec_pivot` sans les modifier) avant tout commit. Toute collision
    géométrique fontionne en rollback, sans altérer le JSON officiel ni les
    saisies existantes.
    """
    from .permissions import peut_gerer_structure_sig
    from .grilles_sig import GRILLES_SIG
    from .models import AjoutColonneSIG, AjoutLigneSIG
    from .services import sig_grille_perso as service

    if not peut_gerer_structure_sig(request.user):
        raise PermissionDenied("Seul le statisticien ou l'administrateur peut modifier la structure SIG.")

    code = str(code)
    tableau = get_object_or_404(TableauSIG, code=code)
    if code not in GRILLES_SIG:
        raise Http404("Grille SIG pilote introuvable.")

    if request.method == "POST":
        action = (request.POST.get("action") or "").strip()
        genre = (request.POST.get("genre") or "").strip()
        modele = {"colonne": AjoutColonneSIG, "ligne": AjoutLigneSIG}.get(genre)
        if modele is None:
            messages.error(request, "Genre d'élément invalide.")
            return redirect("sig_structure_edit", code=code)

        # Case à cocher : le champ caché « 0 » précède la case « 1 » dans le
        # formulaire ; en son absence (appel direct), la valeur par défaut est vraie.
        choix_totaux = request.POST.getlist("inclure_dans_totaux")
        brut_totaux = choix_totaux[-1].strip().lower() if choix_totaux else "1"
        inclure_totaux = brut_totaux not in ("", "0", "false", "off", "non")

        with transaction.atomic():
            try:
                if action == "ajouter":
                    cle = service.verifier_nouvelle_cle(code, genre, request.POST.get("cle"))
                    libelle = (request.POST.get("libelle") or "").strip()
                    if not libelle:
                        raise ValueError("Un libellé est obligatoire.")
                    types = (modele.TypeContenu.values if hasattr(modele.TypeContenu, "values")
                             else [c[0] for c in modele.TypeContenu.choices])
                    type_contenu = (request.POST.get("type") or modele.TypeContenu.SAISIE).strip()
                    if type_contenu not in types:
                        raise ValueError("Type de contenu invalide.")
                    ajout = modele.objects.create(
                        code_tableau=code, cle=cle, libelle=libelle,
                        type=type_contenu, ordre=1,
                        inclure_dans_totaux=inclure_totaux,
                        cree_par=request.user, modifie_par=request.user,
                    )
                    service.positionner_ajout(
                        ajout,
                        reference_cle=(request.POST.get("reference") or "").strip(),
                        position=(request.POST.get("position") or "fin").strip(),
                    )
                    ajout.save()
                    libelle_action = f"ajout {genre} {cle}"
                elif action in ("modifier", "positionner", "activer", "desactiver", "supprimer"):
                    ajout = get_object_or_404(modele, pk=request.POST.get("pk"), code_tableau=code)
                    if action == "modifier":
                        libelle = (request.POST.get("libelle") or "").strip()
                        if not libelle:
                            raise ValueError("Un libellé est obligatoire.")
                        types = [c[0] for c in ajout.__class__.TypeContenu.choices]
                        type_contenu = (request.POST.get("type") or ajout.type).strip()
                        if type_contenu not in types:
                            raise ValueError("Type de contenu invalide.")
                        ajout.libelle = libelle
                        ajout.type = type_contenu
                        ajout.inclure_dans_totaux = inclure_totaux
                    elif action == "positionner":
                        service.positionner_ajout(
                            ajout,
                            reference_cle=(request.POST.get("reference") or "").strip(),
                            position=(request.POST.get("position") or "fin").strip(),
                        )
                    elif action == "activer":
                        ajout.actif = True
                    elif action == "desactiver":
                        ajout.actif = False
                    else:
                        ajout.delete()
                    ajout.modifie_par = request.user
                    if action != "supprimer":
                        ajout.save()
                    service.normaliser_ordres(code, genre)
                    libelle_action = f"{action} {genre} {ajout.cle}"
                else:
                    raise ValueError("Action inconnue.")

                # Validation géométrique complète avant validation de la transaction.
                contexte = service.construire_spec_effective(code)
                if contexte is None:
                    raise ValueError("Grille effective introuvable.")
            except (ValueError, KeyError) as exc:
                transaction.set_rollback(True)
                messages.error(request, f"Modification refusée : {exc}")
                return redirect("sig_structure_edit", code=code)

        _log(request.user, "maj_structure_sig", tableau, f"T{code} : {libelle_action}")
        messages.success(request, f"Structure du tableau T{code} mise à jour ({libelle_action}).")
        return redirect("sig_structure_edit", code=code)

    colonnes = list(AjoutColonneSIG.objects.filter(code_tableau=code).order_by("ordre", "id"))
    lignes = list(AjoutLigneSIG.objects.filter(code_tableau=code).order_by("ordre", "id"))
    for element in colonnes + lignes:
        element.type_choices = element.__class__.TypeContenu.choices
    ancres_colonnes = service.elements_ordonnables(code, "colonne")
    ancres_lignes = service.elements_ordonnables(code, "ligne")
    contexte = service.construire_spec_effective(code)
    return render(request, "gestion/sig_structure_edit.html", {
        "tableau": tableau,
        "code": code,
        "list_ajouts": [
            ("colonne", "colonne", ancres_colonnes, AjoutColonneSIG.TypeContenu.choices),
            ("ligne", "ligne", ancres_lignes, AjoutLigneSIG.TypeContenu.choices),
        ],
        "tableaux_ajouts": [
            ("Colonnes personnalisées", colonnes, ancres_colonnes, "colonne"),
            ("Lignes personnalisées", lignes, ancres_lignes, "ligne"),
        ],
        "nb_colonnes_effectif": len(contexte["spec"]["colonnes"]),
        "nb_lignes_effectif": len(contexte["spec"]["lignes"]),
        "nb_fusions_effectif": len(contexte["spec"]["fusions"]),
    })


@login_required
def sig_tableaux(request):
    """Plan officiel du rapport mensuel SIG-DIIS, cloisonné par service.

    Un compte de service ne voit que les tableaux attribués à son service ;
    le statisticien et l'administrateur voient les 88 tableaux / 8 parties.
    """
    visibles = tableaux_sig_visibles(request.user)
    section = request.GET.get("section") or ""
    tableaux = visibles.filter(section=section) if section else visibles
    nb_indicateurs = {
        row["tableau_sig_id"]: row["total"]
        for row in IndicateurStatistique.objects.filter(tableau_sig__isnull=False)
        .values("tableau_sig_id").annotate(total=models.Count("id"))
    }
    groupes = {}
    for t in tableaux:
        groupe = groupes.setdefault(t.section, {"label": t.get_section_display(), "sous_sections": {}})
        sous = groupe["sous_sections"].setdefault(t.sous_section or "-", [])
        sous.append({
            "tableau": t,
            "nb_indicateurs": nb_indicateurs.get(t.id, 0),
            "est_pilote": est_pilote_sig(t.code),
        })
    return render(request, "gestion/sig_tableaux.html", {
        "groupes": groupes,
        "sections": TableauSIG.Section.choices,
        "section": section,
        "total_tableaux": visibles.count(),
        "vue_globale": peut_voir_tous_tableaux_sig(request.user),
        "mon_service": service_utilisateur(request.user),
        "pilotes_codes": list(codes_pilotes_sig()),
    })


def _periode_sig(request):
    """Lit la période (mois/année) demandée pour une grille SIG-DIIS."""
    aujourd_hui = timezone.localdate()
    try:
        annee = int(request.GET.get("annee") or aujourd_hui.year)
    except (TypeError, ValueError):
        annee = aujourd_hui.year
    if not 1900 <= annee <= 2100:
        annee = aujourd_hui.year
    mois_brut = request.GET.get("mois")
    if mois_brut in (None, "", "0"):
        mois = aujourd_hui.month
    else:
        try:
            mois = int(mois_brut)
        except (TypeError, ValueError):
            mois = aujourd_hui.month
        if not 1 <= mois <= 12:
            mois = aujourd_hui.month
    return annee, mois


def _fmt_dec(v):
    """Formate un Decimal pour l'affichage sans tronquer les zéros entiers.

    Corrige le bug historique de `.rstrip("0")` appliqué sans point décimal qui
    transformait `"100"` en `"1"`. Ex. `Decimal("100.00")` -> `"100"`, `Decimal("0.50")` -> `"0.5"`.
    """
    if v is None or v == "":
        return ""
    d = Decimal(str(v))
    if d == 0:
        return "0"
    s = format(d, "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def _resoudre_service_sig(brut):
    """Résout un service par `pk` (si numérique) ou par `code` (None si introuvable)."""
    brut = str(brut or "").strip()
    if not brut:
        return None
    if brut.isdigit():
        s = Service.objects.filter(pk=int(brut)).first()
        if s is not None:
            return s
    return Service.objects.filter(code=brut).first()


def _nom_affichage_user(user):
    return (user.get_full_name() or user.username) if user else ""


def _trace_ligne(row):
    date_txt = ""
    if row.date_modification:
        dt = timezone.localtime(row.date_modification) if timezone.is_aware(row.date_modification) else row.date_modification
        date_txt = dt.strftime("%d/%m/%Y %H:%M:%S")
    return {
        "modifie_par": _nom_affichage_user(row.modifie_par),
        "username": row.modifie_par.username if row.modifie_par else "",
        "date_modification": date_txt,
    }


def _valeurs_sig_pour_periode(tableau, annee, mois, service=None, service_code=None, cle_par_coord=None):
    """Valeurs d'une grille pour une période, consolidées ou filtrées par service.

    Toutes les valeurs sont indexées par leur **clé stable de cellule**
    (`ValeurCelluleSIG.cle_cellule`, ou à défaut la clé reconstituée depuis la
    grille effective) : une insertion de colonne/ligne au milieu ne décale
    donc jamais une saisie existante.

    Retourne `(valeurs_par_cle, details_par_cle, traces_par_cle, derniere_trace)`.
    Le filtrage `service` / `service_code` est impératif côté appelant : un compte
    de service ne doit jamais appeler cette fonction sans périmètre service.
    """
    cle_par_coord = cle_par_coord or {}
    qs = ValeurCelluleSIG.objects.filter(tableau=tableau, annee=annee, mois=mois).select_related(
        "service", "modifie_par"
    )
    if service is not None:
        qs = qs.filter(service=service)
    elif service_code:
        qs = qs.filter(service__code=service_code)
    valeurs = {}
    details = {}
    traces = {}
    dernieres_dates = {}
    trace_globale = None
    date_max_globale = None
    for row in qs.order_by("service__nom", "id"):
        cle = (row.cle_cellule or "").strip() or cle_par_coord.get(
            (row.ligne, row.colonne),
            f"heritage:{tableau.code}:{row.ligne}.{row.colonne}",
        )
        valeurs[cle] = (valeurs.get(cle, Decimal("0")) or Decimal("0")) + row.valeur
        date_txt = _trace_ligne(row)["date_modification"]
        details.setdefault(cle, []).append({
            "service": row.service.nom,
            "service_code": row.service.code,
            "valeur": _fmt_dec(row.valeur),
            "modifie_par": _nom_affichage_user(row.modifie_par),
            "date_modification": date_txt,
        })
        if row.date_modification and (
            cle not in dernieres_dates or row.date_modification > dernieres_dates[cle]
        ):
            dernieres_dates[cle] = row.date_modification
            traces[cle] = _trace_ligne(row)
        if row.date_modification and (date_max_globale is None or row.date_modification > date_max_globale):
            date_max_globale = row.date_modification
            trace_globale = _trace_ligne(row)
    return valeurs, details, traces, trace_globale


def _injecter_valeurs_grille(grille, valeurs, details=None, totaux=None, traces=None):
    """Attache les valeurs saisies / calculées et la traçabilité aux cellules."""
    from .services.sig_grille_perso import cle_cellule

    details = details or {}
    totaux = totaux or {}
    traces = traces or {}
    for ligne in grille["lignes"]:
        for cell in ligne:
            cle = cell.get("cle") or cle_cellule(cell.get("cle_ligne", ""), cell.get("cle_colonne", ""))
            if cell["type"] == "saisie":
                cell["valeur"] = _fmt_dec(valeurs.get(cle))
                cell["details"] = details.get(cle, [])
                cell["trace"] = traces.get(cle) or {}
                cell["infobulle"] = "\n".join(
                    f"{d['service_code']} : {d['valeur']} (par {d['modifie_par']}, le {d['date_modification']})"
                    for d in cell["details"]
                )
            elif cell["type"] == "calcul":
                cell["valeur"] = _fmt_dec(totaux.get(cle))
            elif cell["type"] == "bloque":
                cell["valeur"] = ""
    return grille


def _totaux_grille_effective(contexte, valeurs_par_cle, jours_mois):
    """Calcule les totaux par clé stable, sans régression sur le pivot officiel.

    Sans ajout actif, `calculer_valeurs` reste appelé tel quel sur la grille de
    base ; avec ajouts, le calcul équivalent s'applique à la grille fusionnée.
    """
    from .services.sig_grille_perso import calculer_totaux_effectifs, cle_cellule

    grille = contexte["grille"]
    if not contexte["a_ajouts"]:
        valeurs_coord = {
            contexte["coord_par_cle"][cle]: val
            for cle, val in valeurs_par_cle.items()
            if cle in contexte["coord_par_cle"]
        }
        par_coord = calculer_valeurs(grille["code"], valeurs_coord, jours_mois=jours_mois)
        return {
            cle_cellule(cell["cle_ligne"], cell["cle_colonne"]): par_coord.get(coord)
            for coord, cell in grille["calculees"].items()
        }
    return calculer_totaux_effectifs(grille, valeurs_par_cle, jours_mois=jours_mois)


@login_required
def sig_tableau_detail(request, code):
    """Affiche la grille HTML officielle d'un tableau pilote SIG-DIIS (GET cloisonné)."""
    from .permissions import peut_modifier_tableau_sig_pour

    tableau = get_object_or_404(TableauSIG, code=code)
    if not peut_modifier_tableau_sig_pour(request.user, tableau):
        if not est_pilote_sig(tableau.code):
            raise PermissionDenied(
                "Ce tableau n'est pas encore ouvert à la saisie (pilotes en cours : "
                + ", ".join(f"T{c}" for c in codes_pilotes_sig()) + ")."
            )
        raise PermissionDenied("Ce tableau SIG-DIIS n'est pas attribué à votre service.")

    annee, mois = _periode_sig(request)
    jours_mois = calendar.monthrange(annee, mois)[1]
    vue_globale = peut_voir_tous_tableaux_sig(request.user)
    service_user = service_utilisateur(request.user)

    if not vue_globale and not service_user:
        raise PermissionDenied("Aucun service rattaché à votre compte.")

    service_param = (request.GET.get("service") or "").strip()
    service_filtre = None
    service_inconnu = False
    if vue_globale:
        if service_param:
            service_filtre = _resoudre_service_sig(service_param)
            service_inconnu = service_filtre is None
    else:
        # Un compte de service ne peut ni consulter ni filtrer sur un autre service.
        if service_param and service_param not in (str(service_user.pk), service_user.code):
            raise PermissionDenied("Vous ne pouvez pas consulter les données d'un autre service.")
        service_filtre = service_user

    # Grille effective : surcharges de libellés + ajouts ordonnés appliqués sur
    # une COPIE de la spec pivot. Le cache JSON / le moteur restent intacts.
    from .services.sig_grille_perso import construire_spec_effective

    contexte_grille = construire_spec_effective(code)
    if contexte_grille is None:
        raise Http404("Grille SIG introuvable.")
    spec_affichee = contexte_grille["spec"]
    grille = contexte_grille["grille"]
    # Le titre DB reste un fallback uniquement si aucune surcharge n'est définie.
    grille["titre"] = spec_affichee.get("titre") or tableau.titre or grille["titre"]

    kwargs_valeurs = {"cle_par_coord": contexte_grille["cle_par_coord"]}
    if not vue_globale:
        valeurs, details, traces, trace_globale = _valeurs_sig_pour_periode(
            tableau, annee, mois, service=service_user, **kwargs_valeurs
        )
    elif service_filtre is not None:
        valeurs, details, traces, trace_globale = _valeurs_sig_pour_periode(
            tableau, annee, mois, service=service_filtre, **kwargs_valeurs
        )
    elif service_inconnu:
        valeurs, details, traces, trace_globale = _valeurs_sig_pour_periode(
            tableau, annee, mois, service_code=service_param, **kwargs_valeurs
        )
    else:
        # Consolidation multi-services (statisticien / admin uniquement).
        valeurs, details, traces, trace_globale = _valeurs_sig_pour_periode(
            tableau, annee, mois, **kwargs_valeurs
        )

    totaux = _totaux_grille_effective(contexte_grille, valeurs, jours_mois)
    _injecter_valeurs_grille(grille, valeurs, details, totaux, traces)

    services = list(Service.objects.filter(actif=True).order_by("nom")) if vue_globale else []
    service_ref = getattr(tableau, "service_cible", None)
    service_correction_code = (
        service_filtre.code if service_filtre
        else (service_ref.code if service_ref else (services[0].code if services else ""))
    )

    from .permissions import peut_gerer_libelles_sig
    return render(request, "gestion/sig_tableau.html", {
        "tableau": tableau,
        "grille": grille,
        "peut_gerer_libelles_sig": peut_gerer_libelles_sig(request.user),
        "peut_gerer_structure_sig": peut_gerer_structure_sig(request.user),
        "a_ajouts_structuraux": contexte_grille["a_ajouts"],
        "annee": annee,
        "mois": mois,
        "mois_choices": DonneeStatistique.Mois.choices,
        "annees": list(range(annee - 2, annee + 3)),
        "jours_mois": jours_mois,
        "vue_globale": vue_globale,
        "mon_service": service_user,
        "services": services,
        "services_disponibles": services,
        "service_code": service_filtre.code if service_filtre else (service_param if service_inconnu else ""),
        "service_filtre": service_filtre,
        "service_correction_code": service_correction_code,
        "trace": trace_globale or {"modifie_par": "", "date_modification": ""},
        "pilotes_codes": list(codes_pilotes_sig()),
        "est_pilote": True,
        "total_tableaux": tableaux_sig_visibles(request.user).count(),
        "nb_cellules": len(grille["saisissables"]),
    })


@login_required
@require_POST
def sig_cellule_sauvegarder(request, code):
    """Sauvegarde AJAX d'une case d'un pilote SIG-DIIS, avec traçabilité (POST uniquement).

    Sécurité serveur :
    - GET refusé (`405`), anonyme redirigé (`302`) et protégé par CSRF ;
    - `403` si le tableau n'est pas un pilote ouvert / attribué au service ;
    - `403` si un compte de service tente de poster pour un autre `service` ;
    - `400` si la case est calculée, bloquée (`blk`), libellée ou inconnue ;
    - persistance par clé stable `(tableau, service, cle_cellule, annee, mois)`
      (les coordonnées affichées sont actualisées pour traçabilité), recalcul des
      totaux non stockés et journalisation `HistoriqueOperation`.
    """
    from .permissions import peut_modifier_tableau_sig_pour
    from .services.sig_grille_perso import construire_spec_effective

    tableau = get_object_or_404(TableauSIG, code=code)
    if not peut_modifier_tableau_sig_pour(request.user, tableau):
        raise PermissionDenied("Ce tableau SIG-DIIS n'est pas ouvert à votre saisie.")

    contexte_grille = construire_spec_effective(code)
    if contexte_grille is None:
        raise PermissionDenied("Grille non disponible.")
    grille = contexte_grille["grille"]
    cle_par_coord = contexte_grille["cle_par_coord"]

    if request.POST:
        data = request.POST.dict()
    else:
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"ok": False, "erreur": "Requête JSON invalide."}, status=400)
        if not isinstance(data, dict):
            return JsonResponse({"ok": False, "erreur": "Requête JSON invalide."}, status=400)

    cle_cible = ""
    cle_postee = str(data.get("cle") or "").strip()
    ligne = ""
    colonne = ""
    if cle_postee in grille["saisissables"].values():
        cle_cible = cle_postee
        ligne, colonne = grille["cle_coords"][cle_cible]

    if not cle_cible:
        ligne = str(data.get("ligne") or "").strip()
        colonne = str(data.get("colonne") or "").strip()
    if (not ligne or not colonne) and data.get("coord") and "." in str(data["coord"]):
        ligne_brute, col_brute = str(data["coord"]).split(".", 1)
        ligne = ligne or ligne_brute.strip()
        colonne = colonne or col_brute.strip()
    if (not ligne or not colonne) and cle_postee:
        coords_cle = grille["cle_coords"].get(cle_postee)
        if coords_cle:
            ligne, colonne = coords_cle

    coord = (ligne, colonne)
    if coord in grille["calculees"]:
        return JsonResponse({"ok": False, "erreur": "Cellule calculée en lecture seule : saisie interdite."}, status=400)
    if coord in grille["bloquees"]:
        return JsonResponse({"ok": False, "erreur": "Cellule bloquée (grisée) : saisie interdite."}, status=400)
    if coord not in grille["saisissables"]:
        return JsonResponse({"ok": False, "erreur": "Coordonnée de cellule inconnue ou non saisissable."}, status=400)
    cle_cible = cle_cible or cle_par_coord[coord]

    # Filtre tolérant aux anciennes lignes sans clé stable (migration 0019 les
    # renseigne toutes ; ce repli protège les bases importées manuellement).
    def _filtre_cellule():
        return models.Q(cle_cellule=cle_cible) | models.Q(
            cle_cellule="", ligne=ligne, colonne=colonne
        )

    try:
        annee = int(data.get("annee"))
        if not 1900 <= annee <= 2100:
            raise ValueError
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "erreur": "Année invalide."}, status=400)

    mois_brut = data.get("mois")
    if mois_brut in ("", None, 0, "0"):
        mois = None
    else:
        try:
            mois = int(mois_brut)
            if not 1 <= mois <= 12:
                raise ValueError
        except (TypeError, ValueError):
            return JsonResponse({"ok": False, "erreur": "Mois invalide."}, status=400)
    jours_mois = calendar.monthrange(annee, mois)[1] if mois else 30

    vue_globale = peut_voir_tous_tableaux_sig(request.user)
    service_user = service_utilisateur(request.user)
    service_demande = data.get("service", data.get("service_id"))
    service_demande_txt = str(service_demande).strip() if service_demande is not None else ""

    if not vue_globale:
        if service_user is None:
            raise PermissionDenied("Aucun service rattaché à votre compte.")
        if service_demande_txt and service_demande_txt not in (str(service_user.pk), service_user.code):
            raise PermissionDenied("Vous ne pouvez pas modifier les données d'un autre service.")

    service = service_saisie_sig(request.user, service_demande_txt or None)
    if service is None:
        raise PermissionDenied("Service de saisie invalide ou obligatoire (précisez le service à corriger).")

    brut = data.get("valeur")
    with transaction.atomic():
        qs_cellule = ValeurCelluleSIG.objects.filter(
            tableau=tableau, service=service, annee=annee, mois=mois
        ).filter(_filtre_cellule())
        if brut is None or str(brut).strip() == "":
            supprimes, _ = qs_cellule.delete()
            if supprimes:
                _log(request.user, "suppression_cellule_sig", tableau,
                     f"T{tableau.code} | {service.code} | {annee}/{mois or '-'} | {cle_cible} ({ligne}.{colonne}) : suppression | par {request.user.username}")
            valeur_sauvee = None
        else:
            try:
                valeur_dec = Decimal(str(brut).strip().replace(",", "."))
                if not valeur_dec.is_finite() or abs(valeur_dec) >= Decimal("1000000000000"):
                    raise InvalidOperation
                valeur_dec = valeur_dec.quantize(Decimal("0.01"))
            except (InvalidOperation, ValueError):
                return JsonResponse({"ok": False, "erreur": "Valeur numérique invalide."}, status=400)

            ancienne = qs_cellule.first()
            ancienne_valeur = _fmt_dec(ancienne.valeur) if ancienne else ""
            if ancienne is not None:
                # Une ligne historique sans clé reçoit sa clé stable et ses
                # coordonnées actualisées sans changer d'identité logique.
                ancienne.cle_cellule = cle_cible
                ancienne.ligne = ligne
                ancienne.colonne = colonne
                ancienne.valeur = valeur_dec
                ancienne.modifie_par = request.user
                ancienne.save()
                cellule = ancienne
            else:
                cellule = ValeurCelluleSIG.objects.create(
                    tableau=tableau, service=service, ligne=ligne, colonne=colonne,
                    cle_cellule=cle_cible, annee=annee, mois=mois,
                    valeur=valeur_dec, modifie_par=request.user,
                )
            valeur_sauvee = cellule.valeur
            _log(
                request.user,
                "saisie_cellule_sig",
                tableau,
                f"T{tableau.code} | {service.code} | {annee}/{mois or '-'} | {cle_cible} ({ligne}.{colonne}) : "
                f"{ancienne_valeur or 'vide'} -> {_fmt_dec(valeur_dec)} | par {request.user.username}",
            )

    # Recalcul des valeurs visibles et des totaux SANS FUITE inter-services :
    # - compte de service : toujours limité à son propre service ;
    # - vue globale : limité à `service_filtre` si précisé, sinon consolidation multi-services.
    service_filtre_param = str(data.get("service_filtre") or "").strip()
    scope_service_code = None
    if not vue_globale:
        scope_service = service
    elif service_filtre_param:
        scope_service = _resoudre_service_sig(service_filtre_param)
        scope_service_code = service_filtre_param if scope_service is None else None
    else:
        scope_service = None

    valeurs, details, traces, trace_globale = _valeurs_sig_pour_periode(
        tableau, annee, mois, service=scope_service, service_code=scope_service_code,
        cle_par_coord=cle_par_coord,
    )
    totaux = _totaux_grille_effective(contexte_grille, valeurs, jours_mois)
    consolide_affiche = _fmt_dec(valeurs.get(cle_cible))

    # Consolidation tous services (indicateur complémentaire pour le statisticien).
    if vue_globale and (scope_service is not None or scope_service_code):
        somme_tous = sum(
            (r.valeur for r in ValeurCelluleSIG.objects.filter(
                tableau=tableau, annee=annee, mois=mois
            ).filter(_filtre_cellule())),
            Decimal("0"),
        )
        consolide_tous = _fmt_dec(somme_tous)
    else:
        consolide_tous = consolide_affiche

    from .services.sig_grille_perso import cle_cellule
    coord_par_cle_toutes = {
        cle_cellule(cell["cle_ligne"], cell["cle_colonne"]): (cell["ligne"], cell["colonne"])
        for ligne_grille in contexte_grille["grille"]["lignes"]
        for cell in ligne_grille
        if cell.get("cle_ligne") and cell.get("cle_colonne")
    }
    totaux_reponse = {}
    for cle, value in totaux.items():
        if cle in coord_par_cle_toutes:
            coord = coord_par_cle_toutes[cle]
            totaux_reponse[f"{coord[0]}.{coord[1]}"] = _fmt_dec(value)
    totaux_reponse.update({cle: _fmt_dec(v) for cle, v in totaux.items()})

    trace_vide = {"modifie_par": "", "username": "", "date_modification": ""}
    return JsonResponse({
        "ok": True,
        "cle": cle_cible,
        "ligne": ligne,
        "colonne": colonne,
        "coord": f"{ligne}.{colonne}",
        "annee": annee,
        "mois": mois,
        "service": service.code,
        "service_nom": service.nom,
        "valeur": _fmt_dec(valeur_sauvee),
        "valeur_affichee": consolide_affiche,
        "consolide": consolide_affiche,
        "consolide_tous_services": consolide_tous,
        "trace": traces.get(cle_cible, trace_vide),
        "trace_globale": trace_globale or trace_vide,
        "details": details.get(cle_cible, []),
        "totaux": totaux_reponse,
        "totaux_par_cle": {cle: _fmt_dec(v) for cle, v in totaux.items()},
    })


@login_required
def indicateur_list(request):
    qs = IndicateurStatistique.objects.select_related("service").all()
    if not _peut_gerer_indicateurs(request.user):
        qs = _filtrer_service_queryset(request.user, qs, "service")
    service_id = request.GET.get("service") or ""
    tableau = request.GET.get("tableau") or ""
    if service_id:
        qs = qs.filter(service_id=service_id)
    if tableau:
        qs = qs.filter(tableau_sig__code=tableau)
    return render(request, "gestion/indicateur_list.html", {
        "indicateurs": qs.select_related("service", "tableau_sig"),
        "services": Service.objects.filter(actif=True).order_by("nom"),
        "tableaux": TableauSIG.objects.all(),
        "service_id": service_id,
        "tableau": tableau,
        "peut_gerer": _peut_gerer_indicateurs(request.user),
    })


@login_required
def indicateur_create(request):
    if not _peut_gerer_indicateurs(request.user):
        messages.error(request, "Seul l'administrateur ou le statisticien peut créer des indicateurs.")
        return redirect("indicateur_list")
    if request.method == "POST":
        form = IndicateurStatistiqueForm(request.POST, user=request.user)
        if form.is_valid():
            indicateur = form.save()
            _log(request.user, "creation_indicateur", indicateur, indicateur.libelle)
            messages.success(request, "Indicateur créé.")
            return redirect("indicateur_list")
    else:
        form = IndicateurStatistiqueForm(user=request.user)
    return render(request, "gestion/indicateur_form.html", {"form": form, "titre": "Nouvel indicateur statistique"})


@login_required
def donnee_statistique_create(request):
    if not _peut_saisir_stats(request.user):
        messages.error(request, "Vous n'avez pas les droits pour saisir des statistiques.")
        return redirect("tableau_de_bord")
    if request.method == "POST":
        form = DonneeStatistiqueForm(request.POST, user=request.user)
        if form.is_valid():
            donnee = form.save(commit=False)
            donnee.saisi_par = request.user
            # Upsert manuel (même indicateur/service/année/mois).
            existing = DonneeStatistique.objects.filter(
                indicateur=donnee.indicateur,
                service=donnee.service,
                annee=donnee.annee,
                mois=donnee.mois,
            ).first()
            if existing:
                existing.valeur = donnee.valeur
                existing.commentaire = donnee.commentaire
                existing.saisi_par = request.user
                existing.source = donnee.source
                existing.save()
                _log(request.user, "maj_donnee_statistique", existing, str(existing.valeur))
                messages.success(request, "Donnée statistique mise à jour pour cette période.")
            else:
                donnee.save()
                _log(request.user, "creation_donnee_statistique", donnee, str(donnee.valeur))
                messages.success(request, "Donnée statistique enregistrée.")
            return redirect("donnee_statistique_list")
    else:
        initial = {"annee": timezone.now().year}
        tableau = request.GET.get("tableau") or ""
        indicateur_id = request.GET.get("indicateur") or ""
        service_id = request.GET.get("service") or ""
        if service_id:
            initial["service"] = service_id
        if indicateur_id:
            initial["indicateur"] = indicateur_id
        form = DonneeStatistiqueForm(initial=initial, user=request.user)
        if tableau:
            # On limite la liste d'indicateurs au tableau SIG sélectionné si possible.
            form.fields["indicateur"].queryset = form.fields["indicateur"].queryset.filter(tableau_sig__code=tableau)
    return render(request, "gestion/donnee_statistique_form.html", {"form": form, "titre": "Saisie statistique"})


@login_required
def donnee_statistique_list(request):
    if not _peut_voir_stats(request.user):
        messages.error(request, "Accès non autorisé.")
        return redirect("tableau_de_bord")
    qs = DonneeStatistique.objects.select_related("service", "indicateur", "saisi_par")
    qs = _filtrer_service_queryset(request.user, qs, "service")
    annee = request.GET.get("annee") or ""
    mois = request.GET.get("mois") or ""
    service_id = request.GET.get("service") or ""
    if annee:
        qs = qs.filter(annee=annee)
    if mois:
        qs = qs.filter(mois=mois)
    if service_id:
        qs = qs.filter(service_id=service_id)
    return render(request, "gestion/donnee_statistique_list.html", {
        "donnees": qs[:500],
        "services": Service.objects.filter(actif=True).order_by("nom"),
        "annee": annee,
        "mois": mois,
        "service_id": service_id,
        "mois_choices": DonneeStatistique.Mois.choices,
    })


def _calcul_tv(valeur_courante, valeur_reference):
    """Taux de variation en % : ((Vf - Vi) / Vi) * 100. Retourne None si Vi est nul/absent."""
    if valeur_reference is None or valeur_courante is None:
        return None
    try:
        ref = Decimal(valeur_reference)
        cour = Decimal(valeur_courante)
    except Exception:
        return None
    if ref == 0:
        return None
    return ((cour - ref) / ref) * Decimal("100")


@login_required
def bilan_statistique(request):
    if not _peut_voir_stats(request.user):
        messages.error(request, "Accès non autorisé.")
        return redirect("tableau_de_bord")

    annee = int(request.GET.get("annee") or timezone.now().year)
    mois = request.GET.get("mois") or ""
    service_id = request.GET.get("service") or ""
    annee_ref = annee - 1

    qs = DonneeStatistique.objects.select_related("service", "indicateur")
    qs = _filtrer_service_queryset(request.user, qs, "service")
    filtres = {"annee": annee}
    filtres_ref = {"annee": annee_ref}
    if mois:
        filtres["mois"] = mois
        filtres_ref["mois"] = mois
    else:
        filtres["mois__isnull"] = True
        filtres_ref["mois__isnull"] = True
    if service_id:
        filtres["service_id"] = service_id
        filtres_ref["service_id"] = service_id

    courantes = list(qs.filter(**filtres))
    refs = qs.filter(**filtres_ref)
    ref_map = {(d.service_id, d.indicateur_id): d.valeur for d in refs}

    lignes = []
    total_courant = Decimal("0")
    total_ref = Decimal("0")
    for d in courantes:
        ref_val = ref_map.get((d.service_id, d.indicateur_id))
        tv = _calcul_tv(d.valeur, ref_val)
        lignes.append({
            "service": d.service,
            "indicateur": d.indicateur,
            "valeur": d.valeur,
            "valeur_ref": ref_val,
            "tv": tv,
            "commentaire": d.commentaire,
        })
        total_courant += Decimal(d.valeur)
        if ref_val is not None:
            total_ref += Decimal(ref_val)

    # Regrouper par service pour l'affichage.
    services_map = {}
    for l in lignes:
        sid = l["service"].id
        services_map.setdefault(sid, {"service": l["service"], "lignes": []})
        services_map[sid]["lignes"].append(l)
    groupes = list(services_map.values())

    ctx = {
        "annee": annee,
        "annee_ref": annee_ref,
        "mois": mois,
        "service_id": service_id,
        "groupes": groupes,
        "lignes": lignes,
        "total_courant": total_courant,
        "total_ref": total_ref,
        "total_tv": _calcul_tv(total_courant, total_ref) if total_ref else None,
        "services": Service.objects.filter(actif=True).order_by("nom"),
        "mois_choices": DonneeStatistique.Mois.choices,
        "peut_generer_rapport": _peut_gerer_rapports(request.user),
    }
    return render(request, "gestion/bilan_statistique.html", ctx)


@login_required
def export_bilan_csv(request):
    if not _peut_voir_stats(request.user):
        messages.error(request, "Accès non autorisé.")
        return redirect("tableau_de_bord")
    annee = int(request.GET.get("annee") or timezone.now().year)
    mois = request.GET.get("mois") or ""
    service_id = request.GET.get("service") or ""
    annee_ref = annee - 1

    qs = DonneeStatistique.objects.select_related("service", "indicateur")
    qs = _filtrer_service_queryset(request.user, qs, "service")
    filtres = {"annee": annee}
    filtres_ref = {"annee": annee_ref}
    if mois:
        filtres["mois"] = mois
        filtres_ref["mois"] = mois
    else:
        filtres["mois__isnull"] = True
        filtres_ref["mois__isnull"] = True
    if service_id:
        filtres["service_id"] = service_id
        filtres_ref["service_id"] = service_id
    courantes = list(qs.filter(**filtres).order_by("service__nom", "indicateur__libelle"))
    ref_map = {(d.service_id, d.indicateur_id): d.valeur for d in qs.filter(**filtres_ref)}

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    nom = f"bilan_{annee}" + (f"_{mois}" if mois else "_annuel") + ".csv"
    response["Content-Disposition"] = f'attachment; filename="{nom}"'
    response.write("\ufeff")  # BOM Excel
    import csv
    w = csv.writer(response, delimiter=";")
    w.writerow(["Service", "Code service", "Indicateur", "Unité", f"Valeur {annee_ref}", f"Valeur {annee}", "Taux de variation (%)", "Commentaire"])
    for d in courantes:
        ref_val = ref_map.get((d.service_id, d.indicateur_id))
        tv = _calcul_tv(d.valeur, ref_val)
        w.writerow([
            d.service.nom,
            d.service.code,
            d.indicateur.libelle,
            d.indicateur.unite,
            str(ref_val).replace(".", ",") if ref_val is not None else "",
            str(d.valeur).replace(".", ","),
            f"{tv:.2f}".replace(".", ",") if tv is not None else "",
            d.commentaire,
        ])
    _log(request.user, "export_bilan_csv", details=nom)
    return response


@login_required
def rapport_create(request):
    if not _peut_gerer_rapports(request.user):
        messages.error(request, "Seul l'administrateur ou le statisticien peut générer un rapport.")
        return redirect("bilan_statistique")
    if request.method == "POST":
        form = RapportStatistiqueForm(request.POST)
        if form.is_valid():
            rapport = form.save(commit=False)
            rapport.genere_par = request.user
            rapport.save()
            _log(request.user, "creation_rapport", rapport, rapport.titre)
            messages.success(request, "Rapport enregistré. Vous pouvez consulter le bilan correspondant.")
            # rediriger vers bilan filtré
            url = f"/statistiques/bilan/?annee={rapport.annee}"
            if rapport.mois:
                url += f"&mois={rapport.mois}"
            if rapport.service_id:
                url += f"&service={rapport.service_id}"
            return redirect(url)
    else:
        initial = {"annee": timezone.now().year, "titre": f"Bilan statistique {timezone.now().year}"}
        form = RapportStatistiqueForm(initial=initial)
    return render(request, "gestion/rapport_form.html", {"form": form, "titre": "Nouveau rapport statistique"})


@login_required
def rapport_list(request):
    qs = RapportStatistique.objects.select_related("service", "genere_par")
    if not peut_acces_multi_services(request.user):
        qs = _filtrer_service_queryset(request.user, qs, "service")
    return render(request, "gestion/rapport_list.html", {"rapports": qs[:200]})
