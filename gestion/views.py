from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model, views as auth_views
from django.contrib.auth.decorators import login_required
from django.db import models
from django.db.models import Q
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .forms import (
    CompteUtilisateurForm,
    ConfigurationApparenceForm,
    ConsultationForm,
    DemandeExamenForm,
    DesignConnexionForm,
    DonneeStatistiqueForm,
    ImageApplicationForm,
    IndicateurStatistiqueForm,
    PatientForm,
    ProfilUtilisateurForm,
    RapportStatistiqueForm,
    ResultatExamenForm,
    ServiceForm,
)
from .models import (
    Capacite,
    ConfigurationApparence,
    Consultation,
    DemandeExamen,
    DesignConnexion,
    DonneeStatistique,
    HistoriqueOperation,
    ImageApplication,
    IndicateurStatistique,
    Patient,
    ProfilUtilisateur,
    RapportStatistique,
    ResultatExamen,
    Service,
    TableauSIG,
)
from .permissions import (
    AnimationConnexion,
    CapaciteCode,
    a_capacite,
    est_admin_design,
    est_admin_like,
    exiger_capacite,
    peut_acces_multi_services,
    peut_gerer_comptes,
    peut_gerer_indicateurs,
    peut_gerer_rapports,
    peut_gerer_services,
    peut_modifier_tous_dossiers,
    peut_ouvrir_tous_dossiers,
    peut_retirer_resultat,
    peut_saisir_stats,
    peut_saisir_stats_multi_services,
    peut_voir_stats,
    role_utilisateur,
    service_utilisateur,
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

    ctx = {
        "nb_patients": _patients_visibles(user).count(),
        "nb_consultations": consultations.count(),
        "nb_consultations_attente": consultations.filter(statut=Consultation.Statut.EN_ATTENTE).count(),
        "nb_demandes": demandes.count(),
        "nb_demandes_attente": demandes.filter(statut=DemandeExamen.Statut.EN_ATTENTE).count(),
        "nb_resultats": ResultatExamen.objects.count(),
        "nb_services": Service.objects.filter(actif=True).count(),
        "dernieres_consultations": consultations.select_related("patient", "service", "agent")[:8],
        "dernieres_demandes": demandes.select_related("patient", "service_demandeur", "service_executant")[:8],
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
    })


@exiger_capacite(CapaciteCode.GERER_SERVICES, message="Seul l'administrateur peut gérer les services.")
def service_form(request, pk=None):
    instance = get_object_or_404(Service, pk=pk) if pk else None
    if request.method == "POST":
        form = ServiceForm(request.POST, instance=instance)
        if form.is_valid():
            service = form.save()
            action = "modification_service" if instance else "creation_service"
            _log(request.user, action, service, f"{service.code} - {service.nom}")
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
    })


@exiger_capacite(CapaciteCode.GERER_COMPTES, message="Seul l'administrateur peut créer des comptes.")
def utilisateur_create(request):
    if request.method == "POST":
        form = CompteUtilisateurForm(request.POST)
        if form.is_valid():
            d = form.cleaned_data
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
            _log(
                request.user,
                "creation_compte",
                user,
                f"{user.username} ({d['role']}, capacités={[c.code for c in (d.get('capacites') or [])]})",
            )
            messages.success(request, f"Compte « {user.username} » créé.")
            return redirect("utilisateur_list")
    else:
        form = CompteUtilisateurForm()
    return render(request, "gestion/utilisateur_form.html", {"form": form, "titre": "Nouveau compte utilisateur"})


@exiger_capacite(CapaciteCode.GERER_COMPTES, message="Seul l'administrateur peut modifier les comptes.")
def utilisateur_update(request, pk):
    profil = get_object_or_404(ProfilUtilisateur.objects.select_related("user"), pk=pk)
    if request.method == "POST":
        form = ProfilUtilisateurForm(request.POST, instance=profil)
        if form.is_valid():
            actif = form.cleaned_data.get("is_active", True)
            profil.user.is_active = actif
            profil.user.save(update_fields=["is_active"])
            profil.save()
            _log(
                request.user,
                "modification_compte",
                profil.user,
                f"{profil.user.username} ({profil.role}, actif={actif}, capacités={[c.code for c in form.cleaned_data.get('capacites', [])]})",
            )
            messages.success(request, f"Compte « {profil.user.username} » mis à jour.")
            return redirect("utilisateur_list")
    else:
        form = ProfilUtilisateurForm(instance=profil)
    return render(request, "gestion/utilisateur_form.html", {
        "form": form,
        "titre": f"Modifier le compte {profil.user.username}",
        "profil": profil,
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
    services = Service.objects.all().order_by("code")
    return render(request, "gestion/apparence.html", {
        "form": form,
        "config": config,
        "images": images,
        "services": services,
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
    return render(request, "gestion/patient_list.html", {"patients": patients[:300], "q": q})


@login_required
def patient_create(request):
    if request.method == "POST":
        form = PatientForm(request.POST, user=request.user)
        if form.is_valid():
            patient = form.save(commit=False)
            # Traçabilité : auteur de la création.
            patient.cree_par = request.user
            patient.modifie_par = request.user
            # Si l'utilisateur est rattaché à un service, on force le cloisonnement.
            if not (peut_modifier_tous_dossiers(request.user) or peut_acces_multi_services(request.user)):
                service = _service_user(request.user)
                if service:
                    patient.service = service
            patient.save()
            _log(request.user, "creation_patient", patient, f"Patient {patient.identifiant_interne} créé")
            messages.success(request, f"Patient enregistré. Numéro de dossier : {patient.identifiant_interne}")
            return redirect("patient_detail", pk=patient.pk)
    else:
        form = PatientForm(user=request.user)
    return render(request, "gestion/patient_form.html", {"form": form, "titre": "Nouveau patient"})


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
            updated.save()
            _log(request.user, "modification_patient", updated, f"Dossier {updated.identifiant_interne} modifié")
            messages.success(request, f"Dossier {updated.identifiant_interne} mis à jour (numéro inchangé).")
            return redirect("patient_detail", pk=updated.pk)
    else:
        form = PatientForm(instance=patient, user=request.user)
    return render(request, "gestion/patient_form.html", {"form": form, "titre": f"Modifier le dossier {patient.identifiant_interne}"})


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
def sig_tableaux(request):
    """Plan officiel du rapport mensuel SIG-DIIS : 82 tableaux groupés par section."""
    tableaux = TableauSIG.objects.select_related("service_cible").all()
    section = request.GET.get("section") or ""
    if section:
        tableaux = tableaux.filter(section=section)
    nb_indicateurs = {
        row["tableau_sig_id"]: row["total"]
        for row in IndicateurStatistique.objects.filter(tableau_sig__isnull=False)
        .values("tableau_sig_id").annotate(total=models.Count("id"))
    }
    groupes = {}
    for t in tableaux:
        groupe = groupes.setdefault(t.section, {"label": t.get_section_display(), "sous_sections": {}})
        sous = groupe["sous_sections"].setdefault(t.sous_section or "-", [])
        sous.append({"tableau": t, "nb_indicateurs": nb_indicateurs.get(t.id, 0)})
    return render(request, "gestion/sig_tableaux.html", {
        "groupes": groupes,
        "sections": TableauSIG.Section.choices,
        "section": section,
        "total_tableaux": TableauSIG.objects.count(),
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
