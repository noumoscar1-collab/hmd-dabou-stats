from django.urls import path
from django.contrib.auth import views as auth_views

from . import views

urlpatterns = [
    path("connexion/", views.HMDLoginView.as_view(), name="connexion"),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="deconnexion"),

    # Sécurité des comptes administrateur (première installation, récupération, passation)
    path("premiere-installation/", views.premiere_installation, name="premiere_installation"),
    path("mot-de-passe-oublie/", views.mot_de_passe_oublie, name="mot_de_passe_oublie"),
    path("securite-admin/recapitulatif/", views.admin_secret_recap, name="admin_secret_recap"),
    path("securite-admin/journal-codes/", views.journal_consultation_codes, name="journal_consultation_codes"),

    path("", views.tableau_de_bord, name="tableau_de_bord"),

    path("services/", views.service_list, name="service_list"),
    path("services/nouveau/", views.service_form, name="service_create"),
    path("services/<int:pk>/modifier/", views.service_form, name="service_update"),
    path("services/<int:pk>/actif/", views.service_toggle_actif, name="service_toggle_actif"),
    path("services/restaurer-hmd/", views.service_seed_hmd, name="service_seed_hmd"),
    path("services/<int:pk>/nom-officiel/", views.service_nom_officiel, name="service_nom_officiel"),
    path("utilisateurs/", views.utilisateur_list, name="utilisateur_list"),
    path("utilisateurs/nouveau/", views.utilisateur_create, name="utilisateur_create"),
    path("utilisateurs/<int:pk>/modifier/", views.utilisateur_update, name="utilisateur_update"),
    path("utilisateurs/<int:pk>/supprimer/", views.utilisateur_delete, name="utilisateur_delete"),
    path("utilisateurs/<int:pk>/reinitialiser-mot-de-passe/", views.utilisateur_reinitialiser_mot_de_passe, name="utilisateur_reinitialiser_mot_de_passe"),
    path("utilisateurs/<int:pk>/code-acces/reveler/", views.compte_code_reveler, name="compte_code_reveler"),
    path("utilisateurs/<int:pk>/code-acces/masquer/", views.compte_code_masquer, name="compte_code_masquer"),
    path("utilisateurs/<int:pk>/mot-de-passe/modifier/", views.compte_mdp_reinitialiser, name="compte_mdp_reinitialiser"),
    path("parametres/numerotation/", views.numerotation_calage, name="numerotation_calage"),
    path("apparence/", views.apparence_config, name="apparence_config"),
    path("apparence/images/<str:cle>/televerser/", views.image_upload, name="image_upload"),
    path("apparence/images/<str:cle>/reinitialiser/", views.image_reset, name="image_reset"),

    # Designs des cartes KPI du tableau de bord (isolés par service)
    path("apparence/cartes-kpi/<int:service_id>/", views.carte_kpi_liste, name="carte_kpi_liste"),
    path("apparence/cartes-kpi/<int:service_id>/<str:cle>/editer/", views.carte_kpi_editer, name="carte_kpi_editer"),
    path("apparence/cartes-kpi/<int:service_id>/<str:cle>/reinitialiser/", views.carte_kpi_reinitialiser_bloc, name="carte_kpi_reinitialiser_bloc"),
    path("apparence/cartes-kpi/<int:service_id>/reinitialiser-service/", views.carte_kpi_reinitialiser_service, name="carte_kpi_reinitialiser_service"),
    path("apparence/cartes-kpi/copier/", views.carte_kpi_copier, name="carte_kpi_copier"),

    # Designs de connexion (réservé administrateur / ADMIN_IT)
    path("parametres/design-connexion/", views.design_connexion_list, name="design_connexion_list"),
    path("parametres/design-connexion/nouveau/", views.design_connexion_create, name="design_connexion_create"),
    path("parametres/design-connexion/<int:pk>/modifier/", views.design_connexion_update, name="design_connexion_update"),
    path("parametres/design-connexion/<int:pk>/supprimer/", views.design_connexion_delete, name="design_connexion_delete"),
    path("parametres/design-connexion/<int:pk>/activer/", views.design_connexion_activer, name="design_connexion_activer"),

    path("patients/", views.patient_list, name="patient_list"),
    path("patients/nouveau/", views.patient_create, name="patient_create"),
    path("patients/reprise/", views.patient_reprise_create, name="patient_reprise_create"),
    path("patients/<int:pk>/", views.patient_detail, name="patient_detail"),
    path("patients/<int:pk>/modifier/", views.patient_update, name="patient_update"),

    path("consultations/", views.consultation_list, name="consultation_list"),
    path("consultations/nouvelle/", views.consultation_create, name="consultation_create"),
    path("consultations/<int:pk>/", views.consultation_detail, name="consultation_detail"),

    path("examens/", views.demande_examen_list, name="demande_examen_list"),
    path("examens/retrait/", views.resultat_retrait, name="resultat_retrait"),
    path("examens/resultat/<int:pk>/pdf/", views.resultat_pdf_download, name="resultat_pdf_download"),
    path("examens/nouvelle/", views.demande_examen_create, name="demande_examen_create"),
    path("examens/<int:pk>/", views.demande_examen_detail, name="demande_examen_detail"),
    path("examens/<int:pk>/statut/", views.demande_examen_statut, name="demande_examen_statut"),
    path("examens/<int:pk>/resultat/", views.resultat_examen_deposer, name="resultat_examen_deposer"),

    path("statistiques/sig/", views.sig_tableaux, name="sig_tableaux"),
    path("statistiques/sig/<slug:code>/", views.sig_tableau_detail, name="sig_tableau_detail"),
    path("statistiques/sig/<slug:code>/cellule/", views.sig_cellule_sauvegarder, name="sig_cellule_sauvegarder"),
    path("statistiques/sig/<slug:code>/libelles/", views.sig_libelles_edit, name="sig_libelles_edit"),
    path("statistiques/sig/<slug:code>/structure/", views.sig_structure_edit, name="sig_structure_edit"),
    path("statistiques/indicateurs/", views.indicateur_list, name="indicateur_list"),
    path("statistiques/indicateurs/nouveau/", views.indicateur_create, name="indicateur_create"),
    path("statistiques/saisie/", views.donnee_statistique_create, name="donnee_statistique_create"),
    path("statistiques/donnees/", views.donnee_statistique_list, name="donnee_statistique_list"),
    path("statistiques/bilan/", views.bilan_statistique, name="bilan_statistique"),
    path("statistiques/rapport/nouveau/", views.rapport_create, name="rapport_create"),
    path("statistiques/rapports/", views.rapport_list, name="rapport_list"),
    path("statistiques/export.csv", views.export_bilan_csv, name="export_bilan_csv"),
]
