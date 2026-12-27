from django import forms
from django.contrib import admin

from .models import (
    CarteKPI,
    Consultation,
    DemandeExamen,
    DesignConnexion,
    DonneeStatistique,
    HistoriqueOperation,
    IndicateurStatistique,
    JournalConsultationCode,
    Patient,
    ProfilUtilisateur,
    RapportStatistique,
    ResultatExamen,
    SecuriteAdmin,
    SecretCompte,
    SequenceDossier,
    Service,
    TableauSIG,
)


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("code", "nom", "type_service", "actif")
    list_display_links = ("code", "nom")
    # Le statut d'activation est directement modifiable/enregistrable en base (PostgreSQL).
    list_editable = ("actif",)
    list_filter = ("type_service", "actif")
    search_fields = ("code", "nom")


@admin.register(ProfilUtilisateur)
class ProfilUtilisateurAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "service", "telephone")
    list_filter = ("role", "service")
    search_fields = ("user__username", "user__first_name", "user__last_name")


@admin.register(SecuriteAdmin)
class SecuriteAdminAdmin(admin.ModelAdmin):
    """Les réponses/codes sont uniquement des hashes : jamais éditables ni affichés en clair."""

    list_display = ("user", "question_secrete", "date_creation", "date_mise_a_jour", "derniere_utilisation")
    search_fields = ("user__username", "question_secrete")
    readonly_fields = ("reponse_hash", "code_secours_hash", "date_creation", "date_mise_a_jour", "derniere_utilisation")


@admin.register(SecretCompte)
class SecretCompteAdmin(admin.ModelAdmin):
    """Registre des codes chiffrés : consultable en lecture seule, jamais en clair."""

    list_display = ("user", "date_creation", "date_maj", "a_un_code")
    search_fields = ("user__username",)
    readonly_fields = ("user", "code_acces_chiffre", "date_creation", "date_maj")

    @admin.display(boolean=True, description="Code enregistré")
    def a_un_code(self, obj):
        return bool(obj.code_acces_chiffre)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(JournalConsultationCode)
class JournalConsultationCodeAdmin(admin.ModelAdmin):
    """Historique strictement lecture seule des consultations de codes."""

    list_display = ("date_consultation", "admin", "compte_cible", "action", "adresse_ip")
    list_filter = ("action", "date_consultation")
    search_fields = ("admin__username", "compte_cible__username", "adresse_ip")
    readonly_fields = (
        "admin", "compte_cible", "action", "date_consultation", "adresse_ip", "user_agent",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CarteKPI)
class CarteKPIAdmin(admin.ModelAdmin):
    list_display = ("service", "cle", "mode_affichage", "couleur_fond", "opacite_voile", "date_modification")
    list_filter = ("service", "cle", "mode_affichage")
    search_fields = ("service__code", "service__nom")


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ("identifiant_interne", "nom", "prenoms", "sexe", "date_naissance", "age_approx", "service", "statut_dossier", "date_creation")
    list_filter = ("sexe", "statut_dossier", "service")
    search_fields = ("identifiant_interne", "nom", "prenoms", "nom_affichage", "telephone")
    readonly_fields = ("identifiant_interne", "date_creation", "date_modification", "cree_par", "modifie_par")


@admin.register(Consultation)
class ConsultationAdmin(admin.ModelAdmin):
    list_display = ("patient", "service", "date_consultation", "agent", "informations_verifiees", "statut")
    list_filter = ("service", "statut", "informations_verifiees")
    search_fields = ("patient__identifiant_interne", "patient__nom", "patient__prenoms", "motif", "diagnostic")
    list_select_related = ("patient", "service", "agent")


class ResultatExamenInline(admin.TabularInline):
    model = ResultatExamen
    extra = 0


@admin.register(DemandeExamen)
class DemandeExamenAdmin(admin.ModelAdmin):
    list_display = ("code_unique", "patient", "service_demandeur", "service_executant", "nature_examen", "statut", "date_demande")
    list_filter = ("statut", "service_demandeur", "service_executant")
    search_fields = ("code_unique", "patient__identifiant_interne", "nature_examen")
    list_select_related = ("patient", "service_demandeur", "service_executant")
    readonly_fields = ("code_unique", "date_demande")
    inlines = [ResultatExamenInline]


@admin.register(ResultatExamen)
class ResultatExamenAdmin(admin.ModelAdmin):
    list_display = ("demande", "transmis_par", "date_transmission", "fichier_pdf")
    list_filter = ("date_transmission",)
    search_fields = ("demande__code_unique", "demande__patient__identifiant_interne")
    list_select_related = ("demande", "transmis_par")


@admin.register(TableauSIG)
class TableauSIGAdmin(admin.ModelAdmin):
    list_display = ("code", "section", "sous_section", "titre", "service_cible", "actif")
    list_filter = ("section", "service_cible", "actif")
    search_fields = ("code", "titre", "sous_section")


@admin.register(IndicateurStatistique)
class IndicateurStatistiqueAdmin(admin.ModelAdmin):
    list_display = ("code", "libelle", "service", "tableau_sig", "axe", "type_calcul", "unite", "actif")
    list_filter = ("service", "tableau_sig", "type_calcul", "actif")
    search_fields = ("code", "libelle", "axe")


@admin.register(DonneeStatistique)
class DonneeStatistiqueAdmin(admin.ModelAdmin):
    list_display = ("service", "indicateur", "annee", "mois", "valeur", "source", "saisi_par", "date_saisie")
    list_filter = ("service", "annee", "mois", "source")
    search_fields = ("indicateur__libelle", "service__nom")
    list_select_related = ("service", "indicateur", "saisi_par")


@admin.register(RapportStatistique)
class RapportStatistiqueAdmin(admin.ModelAdmin):
    list_display = ("titre", "type_rapport", "annee", "mois", "service", "genere_par", "date_generation")
    list_filter = ("type_rapport", "annee", "mois", "service")
    search_fields = ("titre", "commentaire")


@admin.register(HistoriqueOperation)
class HistoriqueOperationAdmin(admin.ModelAdmin):
    list_display = ("date_action", "acteur", "action", "objet_type", "objet_id")
    list_filter = ("action", "objet_type")
    search_fields = ("action", "details", "objet_id")
    readonly_fields = ("date_action",)


@admin.register(SequenceDossier)
class SequenceDossierAdmin(admin.ModelAdmin):
    list_display = ("prefixe", "annee", "dernier_numero")
    list_filter = ("annee", "prefixe")
    readonly_fields = ("prefixe", "annee", "dernier_numero")


class DesignConnexionAdminForm(forms.ModelForm):
    class Meta:
        model = DesignConnexion
        fields = "__all__"
        widgets = {
            "couleur_fond_page": forms.TextInput(attrs={"type": "color"}),
            "couleur_teinte_fond": forms.TextInput(attrs={"type": "color"}),
            "couleur_carte_formulaire": forms.TextInput(attrs={"type": "color"}),
            "couleur_entete": forms.TextInput(attrs={"type": "color"}),
            "couleur_principale": forms.TextInput(attrs={"type": "color"}),
            "couleur_texte_formulaire": forms.TextInput(attrs={"type": "color"}),
            "couleur_accent": forms.TextInput(attrs={"type": "color"}),
            "couleur_panneau": forms.TextInput(attrs={"type": "color"}),
        }


@admin.register(DesignConnexion)
class DesignConnexionAdmin(admin.ModelAdmin):
    form = DesignConnexionAdminForm
    list_display = ("nom", "mode_visuel", "actif", "couleur_principale", "couleur_entete", "couleur_fond_page", "date_modification")
    list_filter = ("actif", "mode_visuel", "type_fond_page")
    search_fields = ("nom",)
    list_editable = ("actif",)
