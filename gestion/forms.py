import re
from pathlib import Path

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from .models import (
    Capacite,
    CarteKPI,
    ConfigurationApparence,
    Consultation,
    ImageApplication,
    generer_code_service,
    DemandeExamen,
    DonneeStatistique,
    IndicateurStatistique,
    Patient,
    ProfilUtilisateur,
    RapportStatistique,
    ResultatExamen,
    SEQUENCE_ACCUEIL_AUTO,
    SequenceDossier,
    Service,
    calculer_age,
    format_numero_dossier,
)
from .securite_admin import normaliser_secret
from .permissions import (
    ROLES_SANS_SERVICE_OBLIGATOIRE,
    AnimationConnexion,
    CapaciteCode,
    a_capacite,
    peut_acces_multi_services,
    peut_ouvrir_tous_dossiers,
    peut_saisir_stats_multi_services,
    role_utilisateur,
)

User = get_user_model()


class ServiceSelectionField(forms.CharField):
    """Choix d'un service existant (datalist des services actifs) ou saisie d'un nouveau nom.

    Si la saisie ne correspond à aucun code ni nom existant, un nouveau Service est créé
    automatiquement avec un code unique dérivé du nom.
    """

    widget = forms.TextInput(attrs={
        "list": "services-hmd",
        "autocomplete": "off",
        "class": "form-control service-lookup",
        "placeholder": "Choisir un service ou saisir un nouveau nom",
    })

    def __init__(self, *args, type_service=Service.TypeService.CONSULTATION, **kwargs):
        self.type_service = type_service
        kwargs.setdefault(
            "help_text",
            "Sélectionnez un service existant ou tapez un nouveau nom : il sera ajouté automatiquement.",
        )
        super().__init__(*args, **kwargs)

    def prepare_value(self, value):
        if isinstance(value, Service):
            return value.nom
        if isinstance(value, int) or (isinstance(value, str) and value.strip().isdigit()):
            service = Service.objects.filter(pk=int(value)).first()
            if service:
                return service.nom
        return super().prepare_value(value)

    def clean(self, value):
        # Valeur déjà résolue (instance ou identifiant numérique transmis par un test/POST).
        if isinstance(value, Service):
            return value
        if isinstance(value, int) or (isinstance(value, str) and value.strip().isdigit()):
            service = Service.objects.filter(pk=int(value)).first()
            if service:
                return service
        texte = super().clean(value)
        if not texte:
            return None
        texte = " ".join(texte.split())
        existant = Service.objects.filter(Q(code__iexact=texte) | Q(nom__iexact=texte)).first()
        if existant:
            return existant
        return Service.objects.create(
            code=generer_code_service(texte),
            nom=texte,
            type_service=self.type_service,
        )


class ServiceSelectWidget(forms.Select):
    """<select> clair des services actifs + saisie d'un nouveau nom (si autorisé).

    - Le champ `service` reste un champ texte : une valeur de nom/code existant ou
      un nouveau nom est résolue par `ServiceSelectionField.clean`, ce qui conserve
      la rétrocompatibilité avec les anciens POST en saisie libre.
    - Le rendu propose néanmoins une vraie liste déroulante alimentée par
      `Service.objects.filter(actif=True)` (les 23 services HMD après seed).
    - La création d'un nouveau service n'est proposée que si l'utilisateur dispose
      de la capacité `gerer_services`.
    """

    template_name = "gestion/widgets/service_select.html"
    OPTION_NOUVEAU = "__nouveau__"

    def __init__(self, *args, peut_creer_service=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.peut_creer_service = peut_creer_service
        self._nouveau_saisi = ""

    def format_value(self, value):
        """Convertit une instance ou un pk en liste de noms pour pré-sélectionner l'option.

        `ChoiceWidget.optgroups` teste `str(subvalue) in value` : la valeur doit être
        une liste (comme `forms.Select.format_value`), sinon une chaîne vide ferait
        correspondre « — Aucun service — » par sous-chaîne avant le vrai service.
        """
        if isinstance(value, Service):
            nom = value.nom
        elif isinstance(value, int) or (isinstance(value, str) and value.strip().isdigit()):
            service = Service.objects.filter(pk=int(value)).first()
            nom = service.nom if service else ""
        elif isinstance(value, (list, tuple)):
            return [str(v) if v is not None else "" for v in value]
        else:
            nom = value or ""
        return [str(nom)]

    def value_from_datadict(self, data, files, name):
        """Lit soit le service choisi dans la liste, soit le nom du nouveau service."""
        brut = (data.get(name) or "").strip()
        if brut == self.OPTION_NOUVEAU:
            self._nouveau_saisi = (data.get(f"{name}_nouveau") or "").strip()
            return self._nouveau_saisi
        return brut

    def get_context(self, name, value, attrs):
        # Construit les options à chaque rendu : reflète immédiatement les services
        # ajoutés / activés / désactivés depuis « Services de l'hôpital ».
        services_actifs = list(Service.objects.filter(actif=True).order_by("code"))
        selection = value[0] if isinstance(value, (list, tuple)) and value else value
        choix = [("", "— Aucun service —")]
        choix += [(s.nom, f"{s.code} — {s.nom}") for s in services_actifs]
        if self.peut_creer_service:
            choix.append((self.OPTION_NOUVEAU, "+ Saisir un nouveau service…"))
        elif selection and selection == self._nouveau_saisi and self._nouveau_saisi:
            # Repli si la table est vide et qu'une valeur libre a été postée.
            choix.append((self._nouveau_saisi, self._nouveau_saisi))
        self.choices = choix
        contexte = super().get_context(name, value, attrs)
        contexte["widget"]["attrs"]["class"] = "form-select"
        contexte["peut_creer_service"] = self.peut_creer_service
        contexte["nouveau_nom"] = f"{name}_nouveau"
        contexte["nouveau_saisi"] = self._nouveau_saisi
        contexte["nb_actifs"] = len(services_actifs)
        return contexte


class CompteServiceSelectionField(ServiceSelectionField):
    """Sélection de service pour la création de compte, avec contrôle des droits."""

    def __init__(self, *args, peut_creer_service=True, **kwargs):
        self.peut_creer_service = peut_creer_service
        kwargs["widget"] = ServiceSelectWidget(peut_creer_service=peut_creer_service)
        super().__init__(*args, **kwargs)

    def clean(self, value):
        # Refuse un service désactivé ou la création non autorisée AVANT toute
        # écriture automatique dans la table Service (pk, code, nom ou instance).
        texte = " ".join(value.split()) if isinstance(value, str) else value
        if texte:
            existant = None
            if isinstance(texte, Service):
                existant = texte
            elif isinstance(texte, int) or (isinstance(texte, str) and texte.strip().isdigit()):
                existant = Service.objects.filter(pk=int(texte)).first()
            else:
                existant = Service.objects.filter(Q(code__iexact=texte) | Q(nom__iexact=texte)).first()
            if existant and not existant.actif:
                raise ValidationError(
                    "Ce service est désactivé : sélectionnez un service actif "
                    "ou réactivez-le dans « Services de l'hôpital »."
                )
            if not existant and not self.peut_creer_service:
                raise ValidationError(
                    "Vous n'avez pas le droit de créer un service : choisissez un service actif de la liste."
                )
        return super().clean(texte)


def _activer_selection_dynamique(form, champs, user=None):
    """Active la sélection hybride pour admin, statisticien et capacité multi-services.

    Les autres rôles conservent le cloisonnement strict sur leur propre service.
    """
    if not user or not (
        role_utilisateur(user) in {"admin", "statisticien"}
        or a_capacite(user, CapaciteCode.ACCES_MULTI_SERVICES)
        or a_capacite(user, CapaciteCode.MODIFIER_DOSSIER_PATIENT)
    ):
        return
    for nom_champ in champs:
        champ = form.fields.get(nom_champ)
        if champ is None:
            continue
        type_defaut = (
            Service.TypeService.PLATEAU_TECHNIQUE
            if nom_champ == "service_executant"
            else Service.TypeService.CONSULTATION
        )
        form.fields[nom_champ] = ServiceSelectionField(
            required=champ.required,
            label=champ.label,
            type_service=getattr(champ, "type_service_defaut", type_defaut),
        )


class PatientForm(forms.ModelForm):
    """Formulaire commun de saisie / modification d'un dossier patient (Accueil et reprise).

    - Accueil : le numéro de dossier est généré automatiquement (`ACCUEIL_AUTO`).
    - Reprise (`PatientRepriseForm`) : mêmes champs, mais numéro du carnet papier obligatoire.
    - En modification, le numéro de dossier est affiché en lecture seule (immuable).
    - Date de naissance facultative : si saisie, l'âge est calculé automatiquement côté
      client et recalculé/confirmé côté serveur ; sinon l'âge est saisi directement.
    - L'isolation par rôle/service est appliquée via l'argument `user`.
    """

    class Meta:
        model = Patient
        fields = [
            "identifiant_interne",
            "nom",
            "prenoms",
            "sexe",
            "date_naissance",
            "age_approx",
            "telephone",
            "adresse",
            "contact_urgence_nom",
            "contact_urgence_telephone",
            "type_couverture",
            "statut_dossier",
            "service",
        ]
        widgets = {
            "date_naissance": forms.DateInput(attrs={"type": "date", "class": "js-date-naissance"}),
            "age_approx": forms.NumberInput(attrs={"min": 0, "max": 130, "class": "js-age-approx"}),
            "adresse": forms.TextInput(),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.doublons_potentials = []
        self.doublon_numero = None
        self.doublon_numero_visible = False

        # Champs ayant une valeur par défaut au modèle : optionnels en saisie.
        self.fields["sexe"].required = False
        self.fields["statut_dossier"].required = False
        if not self.fields["sexe"].initial:
            self.fields["sexe"].initial = Patient.Sexe.NON_PRECISE
        if not self.fields["statut_dossier"].initial:
            self.fields["statut_dossier"].initial = Patient.StatutDossier.ACTIF

        # Date de naissance facultative ; âge saisi directement si elle est vide.
        self.fields["date_naissance"].required = False
        self.fields["date_naissance"].help_text = "Facultative. Si renseignée, l'âge est calculé automatiquement."
        self.fields["age_approx"].required = False
        self.fields["age_approx"].help_text = "Âge en années, à saisir directement si la date de naissance est inconnue."

        # Numéro de dossier : généré automatiquement à l'Accueil, jamais modifiable en édition.
        self.fields["identifiant_interne"].required = False
        self.fields["identifiant_interne"].widget.attrs["placeholder"] = "Généré automatiquement (ex. 00001/26)"
        if self.instance and self.instance.pk:
            self.fields["identifiant_interne"].disabled = True
            self.fields["identifiant_interne"].help_text = "Numéro de dossier immuable (non modifiable)."
        else:
            self.fields["identifiant_interne"].disabled = True
            self.fields["identifiant_interne"].help_text = "Sera généré automatiquement à l'enregistrement (format 00001/26)."

        # Isolation par rôle/service : un utilisateur non-admin ne voit que son service,
        # sauf capacité explicite « modifier_dossier_patient ».
        self.fields["service"].queryset = Service.objects.filter(actif=True).order_by("nom")
        if user and not (
            role_utilisateur(user) == "admin"
            or a_capacite(user, CapaciteCode.MODIFIER_DOSSIER_PATIENT)
        ):
            profil = getattr(user, "profil", None)
            if profil and profil.service_id:
                self.fields["service"].queryset = Service.objects.filter(pk=profil.service_id)
                self.fields["service"].initial = profil.service
                self.fields["service"].disabled = True
        _activer_selection_dynamique(self, ["service"], user)

    def clean_identifiant_interne(self):
        # Garantit l'immuabilité côté serveur (même si le POST est trafiqué).
        if self.instance and self.instance.pk:
            return self.instance.identifiant_interne
        return self.cleaned_data.get("identifiant_interne") or ""

    def clean_date_naissance(self):
        date_naissance = self.cleaned_data.get("date_naissance")
        if date_naissance and date_naissance > timezone.localdate():
            raise forms.ValidationError("La date de naissance ne peut pas être dans le futur.")
        return date_naissance

    def clean(self):
        cleaned = super().clean()
        # Valeurs par défaut si omises dans le POST.
        if not cleaned.get("sexe"):
            cleaned["sexe"] = Patient.Sexe.NON_PRECISE
        if not cleaned.get("statut_dossier"):
            cleaned["statut_dossier"] = Patient.StatutDossier.ACTIF
        # Normalisation légère (le modèle renormalise aussi).
        nom = (cleaned.get("nom") or "").strip()
        prenoms = (cleaned.get("prenoms") or "").strip()
        if nom:
            cleaned["nom"] = nom.upper()
        if prenoms:
            cleaned["prenoms"] = prenoms.title()
        # Nom et prénoms obligatoires (confirmé pour l'HMD).
        if not nom:
            self.add_error("nom", "Le nom du patient est obligatoire.")
        if not prenoms:
            self.add_error("prenoms", "Les prénoms du patient sont obligatoires.")

        # Confirmation / recalcul serveur de l'âge (cohérent avec le calcul JS).
        date_naissance = cleaned.get("date_naissance")
        if date_naissance:
            cleaned["age_approx"] = calculer_age(date_naissance)
        elif cleaned.get("age_approx") is not None and cleaned["age_approx"] > 130:
            self.add_error("age_approx", "L'âge saisi doit être compris entre 0 et 130 ans.")

        # Alerte non bloquante sur un dossier existant portant le même nom ou téléphone.
        self.doublons_potentials = []
        if nom:
            criteres = Q(nom__iexact=nom)
            telephone = (cleaned.get("telephone") or "").strip()
            if telephone:
                criteres |= Q(telephone=telephone)
            visibles = Patient.objects.all()
            if self.user is not None and not peut_ouvrir_tous_dossiers(self.user):
                profil = getattr(self.user, "profil", None)
                service_id = profil.service_id if profil else None
                if service_id:
                    visibles = visibles.filter(
                        Q(service_id=service_id) | Q(consultations__service_id=service_id) | Q(cree_par=self.user)
                    )
                else:
                    visibles = visibles.filter(cree_par=self.user)
            doublons = visibles.filter(criteres).exclude(pk=self.instance.pk).distinct().order_by("-date_creation")[:8]
            for existant in doublons:
                motifs = []
                if existant.nom.upper() == nom.upper():
                    motifs.append("même nom")
                if telephone and existant.telephone == telephone:
                    motifs.append("même téléphone")
                self.doublons_potentials.append({"patient": existant, "motifs": ", ".join(motifs)})
        return cleaned


class PatientRepriseForm(PatientForm):
    """Reprise d'un ancien dossier : parité complète avec la saisie Accueil.

    Seule différence : le numéro de dossier du carnet papier est saisi manuellement,
    obligatoire, contrôlé contre les doublons et n'alimente jamais la séquence
    automatique `ACCUEIL_AUTO`.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.doublon_numero = None
        if not (self.instance and self.instance.pk):
            champ = self.fields["identifiant_interne"]
            champ.disabled = False
            champ.required = True
            champ.label = "Numéro de dossier (carnet papier)"
            champ.widget.attrs.pop("placeholder", None)
            champ.widget.attrs["placeholder"] = "Ex. 00042/26 ou ancien numéro du carnet"
            champ.help_text = (
                "Obligatoire : saisissez le numéro du carnet papier. "
                "Aucun numéro n'est généré automatiquement en reprise."
            )

    def clean_identifiant_interne(self):
        if self.instance and self.instance.pk:
            return self.instance.identifiant_interne
        numero = " ".join((self.cleaned_data.get("identifiant_interne") or "").split()).upper()
        if not numero:
            raise forms.ValidationError("Le numéro de dossier du carnet papier est obligatoire.")
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9._/-]{2,39}", numero):
            raise forms.ValidationError(
                "Format de numéro invalide : utilisez le numéro du carnet (ex. 00042/26), "
                "sans espace ni caractère spécial."
            )
        existant = Patient.objects.filter(identifiant_interne__iexact=numero).exclude(pk=self.instance.pk).first()
        if existant:
            self.doublon_numero = existant
            self.doublon_numero_visible = True
            if self.user is not None and not peut_ouvrir_tous_dossiers(self.user):
                profil = getattr(self.user, "profil", None)
                service_id = profil.service_id if profil else None
                qs_visibles = Patient.objects.filter(pk=existant.pk)
                if service_id:
                    qs_visibles = qs_visibles.filter(
                        Q(service_id=service_id) | Q(consultations__service_id=service_id) | Q(cree_par=self.user)
                    )
                else:
                    qs_visibles = qs_visibles.filter(cree_par=self.user)
                self.doublon_numero_visible = qs_visibles.exists()
            raise forms.ValidationError("Ce numéro de dossier existe déjà : la reprise est refusée.")
        return numero


class CalageNumerotationForm(forms.Form):
    """Calage du dernier numéro de dossier attribué (format officiel XXXXX/AA)."""

    dernier_numero = forms.CharField(
        label="Dernier numéro de dossier attribué (format XXXXX/AA)",
        max_length=10,
        widget=forms.TextInput(attrs={"placeholder": "00150/26"}),
        help_text="Saisissez le dernier numéro du registre courant pour aligner la séquence "
                  "automatique de l'Accueil sur le carnet papier.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.annee_calage = None
        self.numero_calage = None

    def clean_dernier_numero(self):
        brut = (self.cleaned_data.get("dernier_numero") or "").strip().upper()
        match = re.fullmatch(r"(\d{5})/(\d{2})", brut)
        if not match:
            raise forms.ValidationError("Format attendu : 5 chiffres, barre oblique, 2 chiffres d'année (ex. 00150/26).")
        numero, annee_2 = int(match.group(1)), 2000 + int(match.group(2))
        annee_courante = timezone.localdate().year
        if annee_2 > annee_courante:
            raise forms.ValidationError("L'année du numéro ne peut pas être dans le futur.")
        if numero < 1:
            raise forms.ValidationError("Le dernier numéro attribué doit être au moins 00001.")

        # Anti-collision : on ne peut pas reculer sous le dernier numéro automatique
        # déjà attribué ni sous un numéro ACCUEIL_AUTO existant en base.
        sequence = SequenceDossier.objects.filter(prefixe=SEQUENCE_ACCUEIL_AUTO, annee=annee_2).first()
        plancher = sequence.dernier_numero if sequence else 0
        suffixe = f"/{annee_2 % 100:02d}"
        for identifiant in Patient.objects.filter(
            origine=Patient.OrigineDossier.ACCUEIL_AUTO, identifiant_interne__endswith=suffixe
        ).values_list("identifiant_interne", flat=True):
            corps = identifiant.split("/")[0]
            if corps.isdigit():
                plancher = max(plancher, int(corps))
        if numero < plancher:
            raise forms.ValidationError(
                f"Anti-collision : le calage ne peut pas être inférieur au dernier numéro "
                f"automatique attribué ({format_numero_dossier(plancher, annee_2) if plancher else 'aucun'})."
            )
        self.annee_calage = annee_2
        self.numero_calage = numero
        return brut


def _patients_autorises(user, service_id):
    """Patients sélectionnables : ceux du service du compte, ou tous si capacité de lecture globale."""
    if peut_ouvrir_tous_dossiers(user):
        return Patient.objects.order_by("-date_creation")
    return Patient.objects.filter(
        Q(service_id=service_id) | Q(consultations__service_id=service_id) | Q(cree_par=user)
    ).distinct().order_by("-date_creation")


class ConsultationForm(forms.ModelForm):
    class Meta:
        model = Consultation
        fields = [
            "patient",
            "service",
            "date_consultation",
            "motif",
            "informations_verifiees",
            "diagnostic",
            "prescription",
            "observations",
            "statut",
        ]
        widgets = {
            "date_consultation": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "motif": forms.TextInput(),
            "diagnostic": forms.Textarea(attrs={"rows": 3}),
            "prescription": forms.Textarea(attrs={"rows": 3}),
            "observations": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["date_consultation"].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"]
        self.fields["service"].queryset = Service.objects.filter(actif=True).order_by("nom")

        # Isolation par rôle/service, assouplie par les capacités granulaires.
        if user and not (role_utilisateur(user) == "admin" or peut_acces_multi_services(user)):
            profil = getattr(user, "profil", None)
            if profil and profil.service_id:
                self.fields["service"].queryset = Service.objects.filter(pk=profil.service_id)
                self.fields["service"].initial = profil.service
                # Cloisonnement : patients du service, ou déjà pris en charge par lui, ou créés par l'agent,
                # ou tous si le compte dispose de « ouvrir_dossier_patient ».
                self.fields["patient"].queryset = _patients_autorises(user, profil.service_id)
            elif peut_ouvrir_tous_dossiers(user):
                self.fields["patient"].queryset = Patient.objects.order_by("-date_creation")
            else:
                self.fields["patient"].queryset = Patient.objects.none()
        else:
            self.fields["service"].queryset = Service.objects.filter(actif=True).order_by("nom")
            self.fields["patient"].queryset = Patient.objects.order_by("-date_creation")
        _activer_selection_dynamique(self, ["service"], user)


class DemandeExamenForm(forms.ModelForm):
    class Meta:
        model = DemandeExamen
        fields = ["patient", "consultation", "service_demandeur", "service_executant", "nature_examen", "renseignements_cliniques"]
        widgets = {
            "nature_examen": forms.TextInput(),
            "renseignements_cliniques": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        actifs = Service.objects.filter(actif=True).order_by("nom")
        self.fields["patient"].queryset = Patient.objects.order_by("-date_creation")
        self.fields["consultation"].queryset = Consultation.objects.select_related("patient", "service").order_by("-date_consultation")[:200]
        self.fields["consultation"].required = False
        self.fields["service_demandeur"].queryset = actifs
        self.fields["service_executant"].queryset = actifs
        if user and not (role_utilisateur(user) in {"admin", "statisticien"} or peut_acces_multi_services(user)):
            profil = getattr(user, "profil", None)
            if profil and profil.service_id:
                self.fields["service_demandeur"].initial = profil.service
                self.fields["service_demandeur"].queryset = Service.objects.filter(pk=profil.service_id)
                self.fields["service_executant"].queryset = actifs.exclude(pk=profil.service_id)
                self.fields["patient"].queryset = _patients_autorises(user, profil.service_id)
                if peut_ouvrir_tous_dossiers(user):
                    self.fields["consultation"].queryset = Consultation.objects.select_related(
                        "patient", "service"
                    ).order_by("-date_consultation")[:200]
                else:
                    self.fields["consultation"].queryset = Consultation.objects.filter(
                        Q(service_id=profil.service_id) | Q(patient__service_id=profil.service_id)
                    ).select_related("patient", "service").order_by("-date_consultation")[:200]
            elif peut_ouvrir_tous_dossiers(user):
                self.fields["patient"].queryset = Patient.objects.order_by("-date_creation")
            else:
                self.fields["patient"].queryset = Patient.objects.none()
                self.fields["consultation"].queryset = Consultation.objects.none()
        _activer_selection_dynamique(self, ["service_demandeur", "service_executant"], user)

    def clean(self):
        cleaned = super().clean()
        demandeur = cleaned.get("service_demandeur")
        executant = cleaned.get("service_executant")
        if demandeur and executant and demandeur == executant:
            self.add_error("service_executant", "Le service exécutant doit être différent du service demandeur.")
        consultation = cleaned.get("consultation")
        patient = cleaned.get("patient")
        if consultation and patient and consultation.patient_id != patient.id:
            self.add_error("consultation", "La consultation sélectionnée ne correspond pas à ce patient.")
        return cleaned


class ResultatExamenForm(forms.ModelForm):
    class Meta:
        model = ResultatExamen
        fields = ["fichier_pdf", "commentaire"]
        widgets = {
            "commentaire": forms.TextInput(),
        }

    def clean_fichier_pdf(self):
        fichier = self.cleaned_data.get("fichier_pdf")
        if fichier:
            name = (fichier.name or "").lower()
            if not name.endswith(".pdf"):
                raise forms.ValidationError("Le fichier doit être au format PDF.")
        return fichier


class IndicateurStatistiqueForm(forms.ModelForm):
    class Meta:
        model = IndicateurStatistique
        fields = ["service", "code", "libelle", "unite", "type_calcul", "tableau_sig", "axe", "description", "actif"]
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["service"].queryset = Service.objects.filter(actif=True).order_by("nom")
        _activer_selection_dynamique(self, ["service"], user)


class DonneeStatistiqueForm(forms.ModelForm):
    class Meta:
        model = DonneeStatistique
        fields = ["service", "indicateur", "annee", "mois", "valeur", "commentaire"]
        widgets = {
            "annee": forms.NumberInput(attrs={"min": 2000, "max": 2100}),
            "commentaire": forms.TextInput(),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["service"].queryset = Service.objects.filter(actif=True).order_by("nom")
        self.fields["indicateur"].queryset = IndicateurStatistique.objects.filter(actif=True).select_related("service").order_by("service__nom", "libelle")
        self.fields["mois"].required = False
        if user and not (role_utilisateur(user) == "admin" or peut_saisir_stats_multi_services(user)):
            profil = getattr(user, "profil", None)
            if profil and profil.role == "statisticien":
                pass
            elif profil and profil.service_id:
                self.fields["service"].queryset = Service.objects.filter(pk=profil.service_id)
                self.fields["service"].initial = profil.service
                self.fields["indicateur"].queryset = IndicateurStatistique.objects.filter(actif=True, service_id=profil.service_id).order_by("libelle")
        _activer_selection_dynamique(self, ["service"], user)

    def clean(self):
        cleaned = super().clean()
        service = cleaned.get("service")
        indicateur = cleaned.get("indicateur")
        if service and indicateur and indicateur.service_id != service.id:
            self.add_error("indicateur", "Cet indicateur n'appartient pas au service sélectionné.")
        return cleaned


class ServiceForm(forms.ModelForm):
    """Création / modification d'un service, y compris son animation de connexion."""

    class Meta:
        model = Service
        fields = ["code", "nom", "type_service", "actif", "animation_connexion"]
        widgets = {
            "code": forms.TextInput(attrs={"placeholder": "Ex. CARDIO, LABO, HOSP-PED"}),
            "nom": forms.TextInput(attrs={"placeholder": "Ex. Cardiologie"}),
            "animation_connexion": forms.Select(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Par défaut : héritage de l'animation globale (valeur sûre en création rapide).
        self.fields["animation_connexion"].required = False
        self.fields["animation_connexion"].initial = self.initial.get("animation_connexion") or getattr(self.instance, "animation_connexion", None) or "heriter"

    def clean_code(self):
        import re

        code = (self.cleaned_data.get("code") or "").strip().upper()
        if not re.fullmatch(r"[A-Z0-9_-]{2,20}", code):
            raise forms.ValidationError(
                "Le code doit contenir 2 à 20 caractères (lettres majuscules, chiffres, - ou _)."
            )
        if Service.objects.filter(code=code).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ce code de service existe déjà.")
        return code

    def clean_nom(self):
        nom = (self.cleaned_data.get("nom") or "").strip()
        if nom and Service.objects.filter(nom__iexact=nom).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ce nom de service existe déjà sur un autre service.")
        return nom


def _champ_capacites():
    """Cases à cocher des capacités additionnelles combinables avec le rôle."""
    return forms.ModelMultipleChoiceField(
        queryset=Capacite.objects.all().order_by("code"),
        required=False,
        widget=forms.CheckboxSelectMultiple(attrs={"class": "hmd-capacites"}),
        label="Capacités supplémentaires",
        help_text="Permissions additionnelles : le rôle principal conserve ses droits habituels.",
    )


class CompteUtilisateurForm(forms.Form):
    """Création d'un compte avec rôle, service et capacités supplémentaires."""

    username = forms.CharField(label="Identifiant de connexion", max_length=150)
    first_name = forms.CharField(label="Prénom", max_length=150, required=False)
    last_name = forms.CharField(label="Nom", max_length=150, required=False)
    email = forms.EmailField(label="Adresse e-mail", required=False)
    password1 = forms.CharField(label="Mot de passe", widget=forms.PasswordInput, min_length=8)
    password2 = forms.CharField(label="Confirmer le mot de passe", widget=forms.PasswordInput)
    role = forms.ChoiceField(label="Rôle", choices=ProfilUtilisateur.Role.choices)
    # Sélecteur des services actifs (+ création conditionnelle si droit gerer_services).
    service = CompteServiceSelectionField(
        label="Service rattaché",
        required=False,
    )
    telephone = forms.CharField(label="Téléphone", max_length=30, required=False)
    capacites = _champ_capacites()

    def __init__(self, *args, peut_creer_service=True, **kwargs):
        """`peut_creer_service` provient des permissions de l'administrateur connecté."""
        super().__init__(*args, **kwargs)
        champ = self.fields["service"]
        champ.peut_creer_service = peut_creer_service
        champ.widget.peut_creer_service = peut_creer_service
        nb_actifs = Service.objects.filter(actif=True).count()
        if peut_creer_service:
            champ.help_text = (
                "Choisissez un service actif de l'HMD ou saisissez un nouveau nom. "
                "Obligatoire pour les rôles non admin/statisticien."
            )
            if not nb_actifs:
                champ.help_text += " Aucun service actif : utilisez « Restaurer les 23 services HMD » ou saisissez un nom."
        else:
            champ.help_text = (
                "Choisissez un service actif de l'HMD "
                "(obligatoire pour les rôles non admin/statisticien)."
            )

    def clean_username(self):
        username = (self.cleaned_data.get("username") or "").strip()
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError("Cet identifiant de connexion existe déjà.")
        return username

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("password1") != cleaned.get("password2"):
            self.add_error("password2", "Les mots de passe ne correspondent pas.")
        role = cleaned.get("role")
        if role and role not in ROLES_SANS_SERVICE_OBLIGATOIRE and not cleaned.get("service"):
            self.add_error("service", "Un service est requis pour ce rôle (isolation des données).")
        return cleaned


class ProfilUtilisateurForm(forms.ModelForm):
    """Modification du rôle, du service, des capacités et de l'activation d'un compte."""

    is_active = forms.BooleanField(label="Compte actif", required=False)
    capacites = _champ_capacites()

    class Meta:
        model = ProfilUtilisateur
        fields = ["role", "service", "telephone", "capacites"]

    def __init__(self, *args, peut_creer_service=True, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.user_id:
            self.fields["is_active"].initial = self.instance.user.is_active
        # Résout un service existant par code OU par nom (y compris après renommage)
        # sans créer de doublon ; bloque la saisie libre si l'acteur n'a pas le droit.
        self.fields["service"] = CompteServiceSelectionField(
            required=False,
            initial=self.instance.service if self.instance else None,
            peut_creer_service=peut_creer_service,
        )

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        if role and role not in ROLES_SANS_SERVICE_OBLIGATOIRE and not cleaned.get("service"):
            self.add_error("service", "Un service est requis pour ce rôle.")
        return cleaned


class RapportStatistiqueForm(forms.ModelForm):
    class Meta:
        model = RapportStatistique
        fields = ["titre", "type_rapport", "annee", "mois", "service", "commentaire"]
        widgets = {
            "annee": forms.NumberInput(attrs={"min": 2000, "max": 2100}),
            "commentaire": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["service"] = ServiceSelectionField(required=False)
        self.fields["mois"].required = False


class ConfigurationApparenceForm(forms.ModelForm):
    """Réglage global de l'animation de connexion et du délai d'overlay."""

    class Meta:
        model = ConfigurationApparence
        fields = ["animation_defaut", "delai_overlay_ms"]
        widgets = {
            "animation_defaut": forms.Select(choices=AnimationConnexion.choix_globaux()),
            "delai_overlay_ms": forms.NumberInput(attrs={"min": 100, "max": 2000, "step": 50}),
        }


class ImageApplicationForm(forms.ModelForm):
    """Téléversement d'une image clé avec validation stricte de format/taille/dimensions."""

    EXTENSIONS_AUTORISEES = {".jpg", ".jpeg", ".png", ".webp"}
    TAILLE_MAX_OCTETS = 5 * 1024 * 1024  # 5 Mo
    DIMENSION_MIN = 64
    DIMENSION_MAX = 6000

    class Meta:
        model = ImageApplication
        fields = ["fichier"]
        widgets = {"fichier": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"})}

    def clean_fichier(self):
        fichier = self.cleaned_data.get("fichier")
        if not fichier:
            raise ValidationError("Veuillez sélectionner une image à téléverser.")

        ext = Path(fichier.name or "").suffix.lower()
        if ext not in self.EXTENSIONS_AUTORISEES:
            raise ValidationError("Format non autorisé : utilisez JPG, PNG ou WEBP.")
        if fichier.size > self.TAILLE_MAX_OCTETS:
            raise ValidationError("L'image dépasse la taille maximale de 5 Mo.")

        # Vérification réelle du contenu (et pas seulement de l'extension) via Pillow.
        from PIL import Image

        try:
            fichier.seek(0)
            with Image.open(fichier) as img:
                img.verify()
            fichier.seek(0)
            with Image.open(fichier) as img:
                largeur, hauteur = img.size
        except Exception:
            raise ValidationError("Le fichier n'est pas une image valide ou est corrompu.")

        if not (self.DIMENSION_MIN <= largeur <= self.DIMENSION_MAX and self.DIMENSION_MIN <= hauteur <= self.DIMENSION_MAX):
            raise ValidationError(
                f"Dimensions acceptées : entre {self.DIMENSION_MIN} et {self.DIMENSION_MAX} px en largeur et en hauteur."
            )
        fichier.seek(0)
        return fichier


from .models import DesignConnexion

class DesignConnexionForm(forms.ModelForm):
    """Création / modification d'un design de connexion (admin uniquement).

    Important : le template doit utiliser enctype="multipart/form-data" pour
    permettre l'upload de la vidéo et des images depuis l'ordinateur.
    """

    TAILLE_MAX_MEDIA_OCTETS = 15 * 1024 * 1024  # 15 Mo (vidéo / images)
    EXTENSIONS_IMAGE = {".jpg", ".jpeg", ".png", ".webp"}

    class Meta:
        model = DesignConnexion
        fields = [
            "nom",
            "actif",
            "mode_visuel",
            "video_fond",
            "image_gauche",
            "type_fond_page",
            "couleur_fond_page",
            "image_fond_page",
            "couleur_teinte_fond",
            "opacite_teinte",
            "couleur_carte_formulaire",
            "opacite_carte_formulaire",
            "couleur_entete",
            "couleur_principale",
            "couleur_texte_formulaire",
        ]
        widgets = {
            "nom": forms.TextInput(attrs={"placeholder": "Ex. Thème bleu/émeraude HMD"}),
            "mode_visuel": forms.Select(attrs={"class": "form-select"}),
            "video_fond": forms.ClearableFileInput(attrs={"accept": "video/mp4,video/webm", "class": "form-control"}),
            "image_gauche": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp", "class": "form-control"}),
            "type_fond_page": forms.Select(attrs={"class": "form-select"}),
            "couleur_fond_page": forms.TextInput(attrs={"type": "color", "class": "form-control form-control-color"}),
            "image_fond_page": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp", "class": "form-control"}),
            "couleur_teinte_fond": forms.TextInput(attrs={"type": "color", "class": "form-control form-control-color"}),
            "opacite_teinte": forms.NumberInput(attrs={"type": "range", "min": 0, "max": 100, "step": 1, "class": "form-range"}),
            "couleur_carte_formulaire": forms.TextInput(attrs={"type": "color", "class": "form-control form-control-color"}),
            "opacite_carte_formulaire": forms.NumberInput(attrs={"type": "range", "min": 30, "max": 100, "step": 1, "class": "form-range"}),
            "couleur_entete": forms.TextInput(attrs={"type": "color", "class": "form-control form-control-color"}),
            "couleur_principale": forms.TextInput(attrs={"type": "color", "class": "form-control form-control-color"}),
            "couleur_texte_formulaire": forms.TextInput(attrs={"type": "color", "class": "form-control form-control-color"}),
        }

    def _clean_image_upload(self, champ):
        fichier = self.cleaned_data.get(champ)
        if not fichier or not getattr(fichier, "name", ""):
            return fichier
        # Ne pas revalider un fichier déjà stocké (instance existante).
        if not hasattr(fichier, "content_type"):
            return fichier
        ext = Path(getattr(fichier, "name", "") or "").suffix.lower()
        if ext not in self.EXTENSIONS_IMAGE:
            raise ValidationError("Format image non autorisé : utilisez JPG, PNG ou WEBP.")
        if getattr(fichier, "size", 0) > self.TAILLE_MAX_MEDIA_OCTETS:
            raise ValidationError("L'image dépasse la taille maximale de 15 Mo.")
        from PIL import Image
        try:
            fichier.seek(0)
            with Image.open(fichier) as img:
                img.verify()
            fichier.seek(0)
        except Exception:
            raise ValidationError("Le fichier n'est pas une image valide ou est corrompu.")
        return fichier

    def clean_video_fond(self):
        fichier = self.cleaned_data.get("video_fond")
        if not fichier or not getattr(fichier, "name", ""):
            return fichier
        ext = Path(getattr(fichier, "name", "") or "").suffix.lower()
        if ext not in {".mp4", ".webm"}:
            raise ValidationError("Format vidéo non autorisé : utilisez .mp4 ou .webm.")
        if getattr(fichier, "size", 0) > self.TAILLE_MAX_MEDIA_OCTETS:
            raise ValidationError("La vidéo dépasse la taille maximale de 15 Mo.")
        return fichier

    def clean_image_gauche(self):
        return self._clean_image_upload("image_gauche")

    def clean_image_fond_page(self):
        return self._clean_image_upload("image_fond_page")

    def clean_opacite_teinte(self):
        val = int(self.cleaned_data.get("opacite_teinte") or 0)
        if val < 0 or val > 100:
            raise ValidationError("L'opacité de teinte doit être comprise entre 0 et 100.")
        return val

    def clean_opacite_carte_formulaire(self):
        val = int(self.cleaned_data.get("opacite_carte_formulaire") or 95)
        if val < 30 or val > 100:
            raise ValidationError("L'opacité de la carte doit être comprise entre 30 et 100.")
        return val

    def clean(self):
        cleaned = super().clean()
        mode = cleaned.get("mode_visuel")
        video = cleaned.get("video_fond")
        # En mode vidéo, il faut une vidéo (nouvelle ou déjà enregistrée).
        if mode == "video" and not video and not (self.instance and getattr(self.instance, "video_fond", None)):
            self.add_error("video_fond", "Ajoutez une vidéo (.mp4/.webm) pour le mode vidéo.")
        return cleaned


# -------------------- Première installation & récupération admin --------------------

class PremiereInstallationAdminForm(forms.Form):
    """Création unique du premier superutilisateur depuis l'espace de connexion.

    La question est libre (avec suggestions non bloquantes) ; la réponse peut être
    rédigée librement ou générée automatiquement (HMD-XXXX-XXXX) si laissée vide.
    """

    QUESTIONS_SUGGEREES = [
        "Quel est le nom de votre premier établissement scolaire ?",
        "Quel est le prénom de votre mère ?",
        "Quelle ville avez-vous choisie comme lieu de naissance administrative ?",
        "Quel est votre numéro de matricule HMD ?",
    ]

    username = forms.CharField(
        label="Identifiant de connexion",
        max_length=150,
        widget=forms.TextInput(attrs={"autocomplete": "username", "placeholder": "Ex. admin_hmd"}),
    )
    email = forms.EmailField(
        label="Adresse e-mail",
        widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "admin@hmd-dabou.ci"}),
    )
    password = forms.CharField(
        label="Mot de passe",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        min_length=8,
    )
    password_confirm = forms.CharField(
        label="Confirmer le mot de passe",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    question_secrete = forms.CharField(
        label="Question de récupération (libre)",
        max_length=500,
        widget=forms.TextInput(attrs={
            "list": "questions-secours-hmd",
            "placeholder": "Rédigez votre propre question ou choisissez une suggestion",
            "autocomplete": "off",
        }),
        help_text="Choisissez ou rédigez librement une question que vous seul pouvez comprendre.",
    )
    reponse_secours = forms.CharField(
        label="Réponse / code de récupération (facultatif)",
        max_length=200,
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off", "placeholder": "Laisser vide pour générer HMD-XXXX-XXXX"}),
        help_text="Saisissez votre propre réponse/code, ou laissez vide pour générer un code unique affiché une seule fois.",
    )

    def clean_username(self):
        username = (self.cleaned_data.get("username") or "").strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("Cet identifiant de connexion existe déjà.")
        return username

    def clean_email(self):
        return (self.cleaned_data.get("email") or "").strip().lower()

    def clean_password(self):
        password = self.cleaned_data.get("password")
        if password:
            validate_password(password)
        return password

    def clean_question_secrete(self):
        question = (self.cleaned_data.get("question_secrete") or "").strip()
        if len(question) < 5:
            raise ValidationError("La question de récupération doit contenir au moins 5 caractères.")
        return question

    def clean_reponse_secours(self):
        reponse = (self.cleaned_data.get("reponse_secours") or "").strip()
        if reponse and len(normaliser_secret(reponse)) < 4:
            raise ValidationError("La réponse/code doit contenir au moins 4 caractères, ou être laissée vide.")
        return reponse

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("password") and cleaned.get("password_confirm") and cleaned["password"] != cleaned["password_confirm"]:
            self.add_error("password_confirm", "Les mots de passe ne correspondent pas.")
        return cleaned


class RecuperationIdentifiantForm(forms.Form):
    """Étape 1 de la récupération autonome : saisie de l'identifiant."""

    username = forms.CharField(
        label="Identifiant de connexion",
        max_length=150,
        widget=forms.TextInput(attrs={"autocomplete": "username", "placeholder": "Votre identifiant HMD"}),
    )


class RecuperationMotDePasseForm(forms.Form):
    """Étape 2 : réponse/code + nouveau mot de passe."""

    reponse = forms.CharField(
        label="Réponse ou code de récupération",
        max_length=200,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )
    password1 = forms.CharField(
        label="Nouveau mot de passe",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        min_length=8,
    )
    password2 = forms.CharField(
        label="Confirmer le nouveau mot de passe",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def clean_password1(self):
        password = self.cleaned_data.get("password1")
        if password:
            validate_password(password)
        return password

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("password1") and cleaned.get("password2") and cleaned["password1"] != cleaned["password2"]:
            self.add_error("password2", "Les mots de passe ne correspondent pas.")
        return cleaned


class ReinitialisationAdminForm(forms.Form):
    """Réinitialisation par un autre administrateur connecté (Voie B)."""

    password1 = forms.CharField(
        label="Nouveau mot de passe (facultatif : généré automatiquement si vide)",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        required=False,
        min_length=8,
    )
    password2 = forms.CharField(
        label="Confirmer le mot de passe",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        required=False,
    )
    question_secrete = forms.CharField(
        label="Mettre à jour la question de récupération (facultatif)",
        max_length=500,
        required=False,
        widget=forms.TextInput(attrs={"list": "questions-secours-hmd", "autocomplete": "off"}),
    )
    reponse_secours = forms.CharField(
        label="Réponse / code personnalisé (facultatif : généré si vide)",
        max_length=200,
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )

    def clean_password1(self):
        password = self.cleaned_data.get("password1")
        if password:
            validate_password(password)
        return password

    def clean_question_secrete(self):
        question = (self.cleaned_data.get("question_secrete") or "").strip()
        if question and len(question) < 5:
            raise ValidationError("La question doit contenir au moins 5 caractères.")
        return question

    def clean_reponse_secours(self):
        reponse = (self.cleaned_data.get("reponse_secours") or "").strip()
        if reponse and len(normaliser_secret(reponse)) < 4:
            raise ValidationError("La réponse/code doit contenir au moins 4 caractères.")
        return reponse

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get("password1"), cleaned.get("password2")
        if bool(p1) != bool(p2):
            self.add_error("password2", "Saisissez deux fois le mot de passe, ou laissez les deux champs vides.")
        elif p1 and p2 and p1 != p2:
            self.add_error("password2", "Les mots de passe ne correspondent pas.")
        return cleaned


# -------------------- Design des cartes KPI par service --------------------

class CarteKPIForm(forms.ModelForm):
    """Personnalise un bloc KPI pour LE service imposé par l'URL.

    Le service et la clé du bloc ne sont jamais éditables via le formulaire :
    l'isolation entre services est contrôlée côté serveur.
    """

    EXTENSIONS_IMAGE = {".jpg", ".jpeg", ".png", ".webp"}
    TAILLE_MAX_OCTETS = 15 * 1024 * 1024  # 15 Mo
    HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")

    class Meta:
        model = CarteKPI
        fields = ["mode_affichage", "couleur_fond", "couleur_texte", "image_fond", "opacite_voile"]
        widgets = {
            "mode_affichage": forms.Select(attrs={"class": "form-select"}),
            "couleur_fond": forms.TextInput(attrs={"type": "color", "class": "form-control form-control-color"}),
            "couleur_texte": forms.TextInput(attrs={"type": "color", "class": "form-control form-control-color"}),
            "image_fond": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp", "class": "form-control form-control-sm"}),
            "opacite_voile": forms.NumberInput(attrs={"type": "range", "min": 0, "max": 100, "step": 5, "class": "form-range"}),
        }

    supprimer_image = forms.BooleanField(
        label="Retirer l'image actuelle (revenir au mode couleur)",
        required=False,
    )

    def clean_couleur_fond(self):
        valeur = (self.cleaned_data.get("couleur_fond") or "").strip()
        if not self.HEX_COLOR.match(valeur):
            raise ValidationError("Saisissez une couleur hexadécimale valide (#RRGGBB).")
        return valeur.lower()

    def clean_couleur_texte(self):
        valeur = (self.cleaned_data.get("couleur_texte") or "").strip()
        if valeur and not self.HEX_COLOR.match(valeur):
            raise ValidationError("Saisissez une couleur hexadécimale valide (#RRGGBB), ou laissez vide.")
        return valeur.lower()

    def clean_image_fond(self):
        fichier = self.cleaned_data.get("image_fond")
        if not fichier or not getattr(fichier, "name", ""):
            return fichier
        # Un fichier déjà stocké (instance existante) n'est pas revalidé.
        if not hasattr(fichier, "content_type"):
            return fichier
        ext = Path(getattr(fichier, "name", "") or "").suffix.lower()
        if ext not in self.EXTENSIONS_IMAGE:
            raise ValidationError("Format image non autorisé : utilisez JPG, PNG ou WEBP.")
        if getattr(fichier, "size", 0) > self.TAILLE_MAX_OCTETS:
            raise ValidationError("L'image dépasse la taille maximale de 15 Mo.")
        from PIL import Image

        try:
            fichier.seek(0)
            with Image.open(fichier) as img:
                img.verify()
            fichier.seek(0)
        except Exception:
            raise ValidationError("Le fichier n'est pas une image valide ou est corrompu.")
        return fichier

    def clean_opacite_voile(self):
        valeur = int(self.cleaned_data.get("opacite_voile") or 0)
        if valeur < 0 or valeur > 100:
            raise ValidationError("L'opacité du voile doit être comprise entre 0 et 100.")
        return valeur

    def clean(self):
        cleaned = super().clean()
        mode = cleaned.get("mode_affichage")
        image_existante = bool(self.instance and self.instance.image_fond and self.instance.image_fond.name)
        image = cleaned.get("image_fond")
        retirer = cleaned.get("supprimer_image")
        if retirer:
            cleaned["image_fond"] = None if not image else image
        if mode in {CarteKPI.ModeAffichage.IMAGE, CarteKPI.ModeAffichage.MIXTE}:
            if not (image or (image_existante and not retirer)):
                self.add_error(
                    "image_fond",
                    "Téléversez une image pour le mode IMAGE ou MIXTE (ou passez en mode COULEUR).",
                )
        return cleaned


class CopieCarteKPIForm(forms.Form):
    """Copie d'un bloc (ou de tout un service) vers un autre bloc/service.

    Les images sont physiquement dupliquées sous un chemin UUID unique :
    aucune référence ni liaison n'est partagée entre source et destination.
    """

    TOUS_LES_BLOCS = "__all__"

    source_service = forms.ModelChoiceField(queryset=Service.objects.none(), label="Service source")
    source_cle = forms.ChoiceField(choices=CarteKPI.Cle.choices, label="Bloc source")
    destination_service = forms.ModelChoiceField(queryset=Service.objects.none(), label="Service destination")
    destination_cle = forms.ChoiceField(
        choices=[(TOUS_LES_BLOCS, "Tous les blocs du service destination")] + list(CarteKPI.Cle.choices),
        label="Bloc destination",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Seuls les services actifs sont proposés ; repli sur tous les services
        # si la table est vide ou totalement désactivée.
        services = Service.objects.filter(actif=True).order_by("code")
        if not services.exists():
            services = Service.objects.all().order_by("code")
        self.fields["source_service"].queryset = services
        self.fields["destination_service"].queryset = services

    def clean(self):
        cleaned = super().clean()
        src = cleaned.get("source_service")
        dst = cleaned.get("destination_service")
        src_cle = cleaned.get("source_cle")
        dst_cle = cleaned.get("destination_cle")
        if src and dst and src_cle == dst_cle:
            if dst_cle == self.TOUS_LES_BLOCS or (src.pk == dst.pk):
                self.add_error("destination_cle", "Choisissez une destination différente de la source.")
        return cleaned
