import copy
import io
import json
import os
import re
import subprocess
import sys
import time
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from gestion.permissions import CapaciteCode

from django.core.files.storage import default_storage
from django.core.management import call_command
from django.db import IntegrityError, OperationalError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .apps import GestionConfig
from .donnees_hmd import synchroniser_services_hmd
from .referentiel_sig import TABLEAUX_SIG
from .signaux import charger_referentiel_apres_migration
from .forms import CalageNumerotationForm, PatientForm, PatientRepriseForm, ServiceForm
from .models import (
    SEQUENCE_ACCUEIL_AUTO,
    Capacite,
    CarteKPI,
    Consultation,
    DemandeExamen,
    HistoriqueOperation,
    IndicateurStatistique,
    JournalConsultationCode,
    Patient,
    ProfilUtilisateur,
    ResultatExamen,
    SecuriteAdmin,
    SecretCompte,
    SequenceDossier,
    Service,
    TableauSIG,
    ValeurCelluleSIG,
    calculer_age,
    format_numero_dossier,
    generer_numero_dossier,
)


class GenerationCodeDossierTests(TestCase):
    def setUp(self):
        self.service = Service.objects.create(code="CLI", nom="Clinique", type_service=Service.TypeService.CONSULTATION)
        self.user = get_user_model().objects.create_user(username="agent1", password="testpass123")

    def test_format_code_dossier_par_defaut(self):
        code = generer_numero_dossier(annee=2026)
        self.assertEqual(code, "00001/26")

    def test_serie_parametrable_sans_prefixe_dans_le_numero(self):
        code = generer_numero_dossier(prefixe="2", annee=2026)
        self.assertRegex(code, r"^\d{5}/26$")
        self.assertFalse(code.startswith("1-"))

    def test_increment_sequentiel_meme_annee(self):
        c1 = generer_numero_dossier(annee=2026)
        c2 = generer_numero_dossier(annee=2026)
        c3 = generer_numero_dossier(annee=2026)
        self.assertEqual(c1, "00001/26")
        self.assertEqual(c2, "00002/26")
        self.assertEqual(c3, "00003/26")

    def test_reset_sequence_par_annee(self):
        c2025 = generer_numero_dossier(annee=2025)
        c2026 = generer_numero_dossier(annee=2026)
        self.assertEqual(c2025, "00001/25")
        self.assertEqual(c2026, "00001/26")

    def test_unicite_creation_multiple_patients(self):
        p1 = Patient.objects.create(nom="DIALLO", prenoms="Awa", service=self.service, cree_par=self.user)
        p2 = Patient.objects.create(nom="KONE", prenoms="Moussa", service=self.service, cree_par=self.user)
        p3 = Patient.objects.create(nom="YAO", prenoms="Koffi", service=self.service, cree_par=self.user)
        codes = [p1.identifiant_interne, p2.identifiant_interne, p3.identifiant_interne]
        self.assertEqual(codes, ["00001/26", "00002/26", "00003/26"])
        self.assertEqual(len(codes), len(set(codes)))

    def test_code_immuable_apres_creation(self):
        p = Patient.objects.create(nom="TEST", prenoms="Patient", service=self.service)
        code_initial = p.identifiant_interne
        p.nom = "AUTRE"
        p.identifiant_interne = "9-99999/99"  # tentative de modification
        p.save()
        p.refresh_from_db()
        self.assertEqual(p.identifiant_interne, code_initial)
        self.assertEqual(p.nom, "AUTRE")

    def test_retrocompatibilite_ancien_numero(self):
        ancien = Patient.objects.create(identifiant_interne="MED-GEN-2026-0001", nom="ANCIEN", prenoms="Dossier")
        self.assertEqual(ancien.identifiant_interne, "MED-GEN-2026-0001")
        nouveau = Patient.objects.create(nom="NOUVEAU", prenoms="Dossier")
        self.assertEqual(nouveau.identifiant_interne, "00001/26")

    def test_unicite_contrainte_base(self):
        Patient.objects.create(identifiant_interne="1-00001/26", nom="A", prenoms="Un")
        with self.assertRaises(Exception):
            # La contrainte unique DB doit refuser le doublon.
            Patient.objects.create(identifiant_interne="1-00001/26", nom="B", prenoms="Deux")

    def test_nom_et_prenoms_obligatoires(self):
        with self.assertRaises(ValidationError):
            Patient.objects.create(nom="SANS_PRENOM", service=self.service)
        with self.assertRaises(ValidationError):
            Patient.objects.create(prenoms="SansNom", service=self.service)
        form = PatientForm(data={"nom": "", "prenoms": "Jean", "service": self.service.pk}, user=self.user)
        self.assertFalse(form.is_valid())
        self.assertIn("nom", form.errors)

    def test_formulaire_creation_code_non_saisissable(self):
        form = PatientForm(data={"nom": "KOUASSI", "prenoms": "Jean", "service": self.service.pk}, user=self.user)
        self.assertTrue(form.fields["identifiant_interne"].disabled)
        self.assertTrue(form.is_valid(), form.errors)
        patient = form.save(commit=False)
        patient.cree_par = self.user
        patient.save()
        self.assertEqual(patient.identifiant_interne, "00001/26")

    def test_formulaire_modification_code_lecture_seule(self):
        patient = Patient.objects.create(nom="BAMBA", prenoms="Aïcha", service=self.service, cree_par=self.user)
        code = patient.identifiant_interne
        form = PatientForm(
            data={"identifiant_interne": "HACK-2099-9999", "nom": "BAMBA", "prenoms": "Aïcha", "service": self.service.pk},
            instance=patient,
            user=self.user,
        )
        self.assertTrue(form.fields["identifiant_interne"].disabled)
        self.assertTrue(form.is_valid(), form.errors)
        updated = form.save()
        self.assertEqual(updated.identifiant_interne, code)

    def test_isolation_service_sur_edition(self):
        autre_service = Service.objects.create(code="LAB", nom="Laboratoire", type_service=Service.TypeService.PLATEAU_TECHNIQUE)
        ProfilUtilisateur.objects.create(user=self.user, role=ProfilUtilisateur.Role.MEDECIN, service=self.service)
        p_ok = Patient.objects.create(nom="OK", prenoms="Patient", service=self.service)
        p_autre = Patient.objects.create(nom="AUTRE", prenoms="Patient", service=autre_service)
        self.client.force_login(self.user)
        rep_ok = self.client.get(reverse("patient_update", args=[p_ok.pk]))
        self.assertEqual(rep_ok.status_code, 200)
        rep_refuse = self.client.get(reverse("patient_update", args=[p_autre.pk]))
        self.assertEqual(rep_refuse.status_code, 404)
        # Le formulaire n'autorise que le service de l'utilisateur.
        form = PatientForm(user=self.user)
        self.assertEqual(list(form.fields["service"].queryset), [self.service])

    def test_prise_en_charge_enregistre_observations(self):
        patient = Patient.objects.create(nom="TRAORE", prenoms="Mariam", service=self.service)
        consultation = Consultation.objects.create(
            patient=patient,
            service=self.service,
            agent=self.user,
            motif="Contrôle",
            informations_verifiees=True,
            diagnostic="Paludisme simple",
            prescription="ACT 20mg",
            observations="Patient référé pour bilan biologique",
        )
        self.assertEqual(consultation.observations, "Patient référé pour bilan biologique")
        self.assertTrue(consultation.informations_verifiees)


class CircuitExamenEtSigTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="accueil", password="testpass123")
        # La migration 0012 précharge les 23 services HMD : on réutilise les référentiels.
        self.service_demandeur, _ = Service.objects.get_or_create(code="MED-GEN", defaults={"nom": "Médecine Générale"})
        self.service_executant, _ = Service.objects.get_or_create(
            code="LABO", defaults={"nom": "Laboratoire", "type_service": Service.TypeService.PLATEAU_TECHNIQUE}
        )
        ProfilUtilisateur.objects.create(
            user=self.user, role=ProfilUtilisateur.Role.AGENT_ACCUEIL, service=self.service_demandeur
        )
        self.patient = Patient.objects.create(nom="KOUADIO", prenoms="Awa", service=self.service_demandeur)
        self.demande = DemandeExamen.objects.create(
            patient=self.patient,
            service_demandeur=self.service_demandeur,
            service_executant=self.service_executant,
            nature_examen="NFS",
            demande_par=self.user,
        )
        self.resultat = ResultatExamen.objects.create(
            demande=self.demande,
            fichier_pdf=SimpleUploadedFile("nfs.pdf", b"%PDF-1.4\ncontenu test", content_type="application/pdf"),
            transmis_par=self.user,
        )

    def test_tableaux_sig_charges_depuis_pdf(self):
        call_command("charger_donnees_hmd", verbosity=0)
        self.assertEqual(TableauSIG.objects.count(), 88)
        self.assertEqual(TableauSIG.objects.get(code="1").section, "I")
        self.assertEqual(TableauSIG.objects.get(code="80").section, "VIII")

    def test_retrait_resultat_par_code_unique(self):
        self.client.force_login(self.user)
        url = reverse("resultat_retrait")
        rep = self.client.get(url, {"code": self.demande.code_unique})
        self.assertEqual(rep.status_code, 200)
        self.assertContains(rep, self.demande.code_unique)
        self.assertContains(rep, "Télécharger le PDF")

        rep_pdf = self.client.get(reverse("resultat_pdf_download", args=[self.resultat.pk]))
        self.assertEqual(rep_pdf.status_code, 200)
        self.assertEqual(rep_pdf["Content-Type"], "application/pdf")

        rep_post = self.client.post(url, {"code": self.demande.code_unique, "action": "cloturer"})
        self.assertEqual(rep_post.status_code, 302)
        self.demande.refresh_from_db()
        self.assertEqual(self.demande.statut, DemandeExamen.Statut.CLOTUREE)

    def test_acces_resultat_refuse_autre_service(self):
        autre = get_user_model().objects.create_user(username="autre", password="testpass123")
        service_autre, _ = Service.objects.get_or_create(code="PED", defaults={"nom": "Pédiatrie"})
        ProfilUtilisateur.objects.create(user=autre, role=ProfilUtilisateur.Role.MEDECIN, service=service_autre)
        self.client.force_login(autre)
        rep = self.client.get(reverse("resultat_retrait"), {"code": self.demande.code_unique})
        self.assertEqual(rep.status_code, 200)
        self.assertContains(rep, "Aucune demande accessible")
        rep_pdf = self.client.get(reverse("resultat_pdf_download", args=[self.resultat.pk]))
        self.assertEqual(rep_pdf.status_code, 302)


class GestionServicesEtComptesTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(username="admin_hmd", password="testpass123")
        ProfilUtilisateur.objects.create(user=self.admin, role=ProfilUtilisateur.Role.ADMIN)
        self.service, _ = Service.objects.get_or_create(code="MED-GEN", defaults={"nom": "Médecine Générale"})

    def test_admin_cree_un_service_depuis_l_application(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("service_list")).status_code, 200)
        rep = self.client.post(reverse("service_create"), {
            "code": " neuro ",
            "nom": " Neurologie ",
            "type_service": Service.TypeService.CONSULTATION,
            "actif": "on",
        })
        self.assertEqual(rep.status_code, 302)
        s = Service.objects.get(code="NEURO")
        self.assertEqual(s.nom, "Neurologie")
        # Doublon refusé
        rep2 = self.client.post(reverse("service_create"), {
            "code": "NEURO", "nom": "Autre", "type_service": Service.TypeService.CONSULTATION, "actif": "on",
        })
        self.assertEqual(rep2.status_code, 200)
        self.assertEqual(Service.objects.filter(code="NEURO").count(), 1)

    def test_admin_active_desactive_un_service(self):
        self.client.force_login(self.admin)
        rep = self.client.post(reverse("service_toggle_actif", args=[self.service.pk]))
        self.assertEqual(rep.status_code, 302)
        self.service.refresh_from_db()
        self.assertFalse(self.service.actif)

    def test_admin_cree_un_compte_avec_role_et_service(self):
        self.client.force_login(self.admin)
        rep = self.client.post(reverse("utilisateur_create"), {
            "username": "dr_diallo",
            "first_name": "Awa",
            "last_name": "Diallo",
            "email": "awa@hmd.ci",
            "password1": "motdepasse123",
            "password2": "motdepasse123",
            "role": ProfilUtilisateur.Role.MEDECIN,
            "service": self.service.pk,
            "telephone": "0700000000",
        })
        self.assertEqual(rep.status_code, 302)
        u = get_user_model().objects.get(username="dr_diallo")
        self.assertTrue(u.check_password("motdepasse123"))
        self.assertEqual(u.profil.role, ProfilUtilisateur.Role.MEDECIN)
        self.assertEqual(u.profil.service, self.service)

    def test_non_admin_ne_peut_pas_gerer_services(self):
        autre = get_user_model().objects.create_user(username="medecin", password="testpass123")
        ProfilUtilisateur.objects.create(user=autre, role=ProfilUtilisateur.Role.MEDECIN, service=self.service)
        self.client.force_login(autre)
        self.assertEqual(self.client.get(reverse("service_list")).status_code, 302)
        self.assertEqual(self.client.get(reverse("service_create")).status_code, 302)
        self.assertEqual(self.client.get(reverse("utilisateur_list")).status_code, 302)

    def test_selection_service_existant_ou_saisie_libre(self):
        form_existant = PatientForm(
            data={"nom": "KONE", "prenoms": "Awa", "service": "MED-GEN"}, user=self.admin
        )
        self.assertTrue(form_existant.is_valid(), form_existant.errors)
        self.assertEqual(form_existant.cleaned_data["service"], self.service)
        nb_avant = Service.objects.count()
        self.assertGreaterEqual(nb_avant, 23)  # référentiel HMD préchargé par la migration 0012

        form_nouveau = PatientForm(
            data={"nom": "DIALLO", "prenoms": "Moussa", "service": "Nouvelle Cardiologie"}, user=self.admin
        )
        self.assertTrue(form_nouveau.is_valid(), form_nouveau.errors)
        nouveau = form_nouveau.cleaned_data["service"]
        self.assertEqual(nouveau.nom, "Nouvelle Cardiologie")
        self.assertEqual(nouveau.code, "NOUVELLECARD")
        patient = form_nouveau.save(commit=False)
        patient.save()
        self.assertEqual(patient.service, nouveau)
        self.assertEqual(Service.objects.count(), nb_avant + 1)

    def test_compte_cree_service_absent_a_la_volee(self):
        self.client.force_login(self.admin)
        rep = self.client.post(reverse("utilisateur_create"), {
            "username": "tech_imagerie",
            "password1": "motdepasse123",
            "password2": "motdepasse123",
            "role": ProfilUtilisateur.Role.TECHNICIEN_EXAMEN,
            "service": "IRM & Scanner",
        })
        self.assertEqual(rep.status_code, 302)
        u = get_user_model().objects.get(username="tech_imagerie")
        self.assertEqual(u.profil.service.nom, "IRM & Scanner")

    def test_patient_cree_avec_service_saisi_librement_via_http(self):
        self.client.force_login(self.admin)
        rep = self.client.post(reverse("patient_create"), {
            "nom": "BAMBA",
            "prenoms": "Fatou",
            "sexe": Patient.Sexe.FEMININ,
            "service": "Ophtalmologie",
        })
        self.assertEqual(rep.status_code, 302)
        patient = Patient.objects.get(nom="BAMBA")
        self.assertEqual(patient.service.nom, "Ophtalmologie")
        self.assertRegex(patient.identifiant_interne, r"^\d{5}/\d{2}$")


class ModificationCompteTests(TestCase):
    """Régression de /utilisateurs/<pk>/modifier/ : persistance du service et des capacités."""

    @staticmethod
    def _ligne_html(html, username):
        """Extrait la ligne <tr> du tableau correspondant à un identifiant."""
        for morceau in html.split("<tr>")[1:]:
            ligne = morceau.split("</tr>")[0]
            if f">{username}<" in ligne:
                return ligne
        raise AssertionError(f"Ligne introuvable pour le compte {username}")

    def setUp(self):
        self.admin = get_user_model().objects.create_user(username="admin_modif", password="testpass123")
        ProfilUtilisateur.objects.create(user=self.admin, role=ProfilUtilisateur.Role.ADMIN)
        self.service_initial, _ = Service.objects.get_or_create(
            code="MED-GEN", defaults={"nom": "Médecine Générale"}
        )
        self.cardio = Service.objects.get(code="CARDIO")
        self.cap_rapports = Capacite.objects.get(code=CapaciteCode.GERER_RAPPORTS)
        self.cap_ouvrir = Capacite.objects.get(code=CapaciteCode.OUVRIR_DOSSIER_PATIENT)

    def test_formulaire_modification_preselecte_service_et_capacites(self):
        """Le formulaire GET présélectionne le service courant (pas « — Aucun service — »)."""
        self.client.force_login(self.admin)
        cible = get_user_model().objects.create_user(username="cardio_preselect", password="testpass123")
        profil = ProfilUtilisateur.objects.create(
            user=cible, role=ProfilUtilisateur.Role.MEDECIN, service=self.cardio
        )
        profil.capacites.add(self.cap_rapports)

        rep = self.client.get(reverse("utilisateur_update", args=[profil.pk]))
        self.assertEqual(rep.status_code, 200)
        html = rep.content.decode("utf-8")
        self.assertIn(f'<option value="{self.cardio.nom}" selected>', html)
        self.assertNotIn('<option value="" selected>', html)
        self.assertRegex(
            html, rf'name="capacites" value="{self.cap_rapports.pk}"[^>]*checked'
        )

    def test_post_persiste_service_et_capacites_en_base_et_dans_liste(self):
        """Les cases cochées et le service choisi sont enregistrés puis affichés sur /utilisateurs/."""
        self.client.force_login(self.admin)
        cible = get_user_model().objects.create_user(username="cardio_hmd", password="testpass123")
        profil = ProfilUtilisateur.objects.create(
            user=cible,
            role=ProfilUtilisateur.Role.MEDECIN,
            service=self.service_initial,
        )
        self.assertEqual(profil.capacites.count(), 0)

        rep = self.client.post(reverse("utilisateur_update", args=[profil.pk]), {
            "role": ProfilUtilisateur.Role.MEDECIN,
            "service": self.cardio.nom,  # saisie par nom (« Cardiologie »), pas par code
            "telephone": "07 00 11 22 33",
            "is_active": "on",
            "capacites": [str(self.cap_rapports.pk), str(self.cap_ouvrir.pk)],
        })
        self.assertEqual(rep.status_code, 302)
        self.assertEqual(rep.url, reverse("utilisateur_list"))
        from django.contrib.messages import get_messages
        self.assertTrue(any("mis à jour" in str(m) for m in get_messages(rep.wsgi_request)))

        profil.refresh_from_db()
        self.assertEqual(profil.service, self.cardio)
        self.assertEqual(profil.telephone, "07 00 11 22 33")
        self.assertCountEqual(
            list(profil.capacites.values_list("code", flat=True)),
            [self.cap_rapports.code, self.cap_ouvrir.code],
        )
        cible.refresh_from_db()
        self.assertTrue(cible.is_active)

        html = self.client.get(reverse("utilisateur_list")).content.decode("utf-8")
        ligne = self._ligne_html(html, "cardio_hmd")
        self.assertIn("Cardiologie", ligne)
        self.assertIn("CARDIO", ligne)
        self.assertNotIn("Médecine Générale", ligne)
        self.assertIn(self.cap_rapports.get_code_display(), ligne)
        self.assertIn(self.cap_ouvrir.get_code_display(), ligne)
        self.assertNotIn("— (droits du rôle uniquement)", ligne)

    def test_post_decoche_capacites_et_change_service_par_code(self):
        """Décocher toutes les cases vide la M2M ; le code de service résout le FK existant."""
        self.client.force_login(self.admin)
        cible = get_user_model().objects.create_user(username="medecin_code", password="testpass123")
        profil = ProfilUtilisateur.objects.create(
            user=cible,
            role=ProfilUtilisateur.Role.MEDECIN,
            service=self.cardio,
        )
        profil.capacites.set([self.cap_rapports, self.cap_ouvrir])
        nb_services = Service.objects.count()

        rep = self.client.post(reverse("utilisateur_update", args=[profil.pk]), {
            "role": ProfilUtilisateur.Role.MEDECIN,
            "service": self.service_initial.code,  # « MED-GEN »
            "telephone": "",
            "is_active": "on",
            # aucune clé « capacites » : toutes les cases décochées
        })
        self.assertEqual(rep.status_code, 302)
        profil.refresh_from_db()
        self.assertEqual(profil.service, self.service_initial)
        self.assertEqual(profil.capacites.count(), 0)
        self.assertEqual(Service.objects.count(), nb_services)

        ligne = self._ligne_html(
            self.client.get(reverse("utilisateur_list")).content.decode("utf-8"), "medecin_code"
        )
        self.assertIn("Médecine Générale", ligne)
        self.assertIn("MED-GEN", ligne)
        self.assertNotIn("Cardiologie", ligne)
        self.assertIn("— (droits du rôle uniquement)", ligne)

    def test_service_renomme_resolu_sans_doublon_ni_rupture_de_liaison(self):
        """Un service renommé est retrouvé par son nouveau nom : FK et dossiers préservés."""
        self.client.force_login(self.admin)
        patient = Patient.objects.create(
            nom="KOUASSI", prenoms="Aya", service=self.cardio, cree_par=self.admin
        )
        self.cardio.nom = "Cardiologie Adulte"
        self.cardio.save(update_fields=["nom"])
        cible = get_user_model().objects.create_user(username="cardio_renomme", password="testpass123")
        profil = ProfilUtilisateur.objects.create(
            user=cible, role=ProfilUtilisateur.Role.MEDECIN, service=self.service_initial
        )
        nb_services = Service.objects.count()

        rep = self.client.post(reverse("utilisateur_update", args=[profil.pk]), {
            "role": ProfilUtilisateur.Role.MEDECIN,
            "service": "Cardiologie Adulte",
            "is_active": "on",
            "capacites": [str(self.cap_rapports.pk)],
        })
        self.assertEqual(rep.status_code, 302)
        self.assertEqual(Service.objects.count(), nb_services)
        self.assertEqual(Service.objects.filter(code="CARDIO").count(), 1)
        self.assertEqual(Service.objects.filter(nom="Cardiologie Adulte").count(), 1)
        profil.refresh_from_db()
        self.assertEqual(profil.service_id, self.cardio.pk)
        patient.refresh_from_db()
        self.assertEqual(patient.service_id, self.cardio.pk)

        ligne = self._ligne_html(
            self.client.get(reverse("utilisateur_list")).content.decode("utf-8"), "cardio_renomme"
        )
        self.assertIn("Cardiologie Adulte", ligne)
        self.assertIn("CARDIO", ligne)
        self.assertIn(self.cap_rapports.get_code_display(), ligne)

    def test_passation_admin_conserve_aussi_les_changements_du_formulaire(self):
        """La branche désactivation avec passation enregistre également service et capacités."""
        super_admin = get_user_model().objects.create_superuser(
            username="admin_passation", email="passation@hmd.ci", password="testpass123"
        )
        profil_super = ProfilUtilisateur.objects.create(
            user=super_admin, role=ProfilUtilisateur.Role.ADMIN, service=self.service_initial
        )
        self.client.force_login(super_admin)

        rep = self.client.post(reverse("utilisateur_update", args=[profil_super.pk]), {
            "role": ProfilUtilisateur.Role.ADMIN,
            "service": self.cardio.nom,
            "telephone": "07 99 88 77 66",
            "successeur_id": str(self.admin.pk),
            "capacites": [str(self.cap_ouvrir.pk)],
        })
        self.assertEqual(rep.status_code, 302)
        super_admin.refresh_from_db()
        self.admin.refresh_from_db()
        profil_super.refresh_from_db()
        self.assertFalse(super_admin.is_active)
        self.assertTrue(self.admin.is_superuser)
        self.assertEqual(profil_super.service, self.cardio)
        self.assertEqual(profil_super.telephone, "07 99 88 77 66")
        self.assertEqual(list(profil_super.capacites.values_list("code", flat=True)), [self.cap_ouvrir.code])

    def test_capacite_gerer_comptes_sans_gerer_services_ne_cree_pas_de_service(self):
        """Un gestionnaire de comptes ne peut pas créer un service doublon à la volée."""
        gestionnaire = get_user_model().objects.create_user(username="gestionnaire", password="testpass123")
        profil_g = ProfilUtilisateur.objects.create(
            user=gestionnaire, role=ProfilUtilisateur.Role.STATISTICIEN
        )
        profil_g.capacites.add(Capacite.objects.get(code=CapaciteCode.GERER_COMPTES))
        cible = get_user_model().objects.create_user(username="cible_g", password="testpass123")
        profil = ProfilUtilisateur.objects.create(
            user=cible, role=ProfilUtilisateur.Role.MEDECIN, service=self.service_initial
        )
        nb_services = Service.objects.count()
        self.client.force_login(gestionnaire)

        rep = self.client.post(reverse("utilisateur_update", args=[profil.pk]), {
            "role": ProfilUtilisateur.Role.MEDECIN,
            "service": "Service Inventé Sans Droit",
            "is_active": "on",
        })
        self.assertEqual(rep.status_code, 200)
        self.assertTrue(rep.context["form"].errors.get("service"))
        self.assertEqual(Service.objects.count(), nb_services)
        profil.refresh_from_db()
        self.assertEqual(profil.service, self.service_initial)


class PermissionsGranulairesTests(TestCase):
    def setUp(self):
        self.User = get_user_model()
        self.service_a = Service.objects.create(code="MED-A", nom="Médecine A")
        self.service_b = Service.objects.create(code="LAB-B", nom="Labo B", type_service=Service.TypeService.PLATEAU_TECHNIQUE)
        self.patient_b = Patient.objects.create(nom="PATIENT", prenoms="Service B", service=self.service_b)
        self.medecin = self.User.objects.create_user(username="med_a", password="testpass123")
        self.profil = ProfilUtilisateur.objects.create(user=self.medecin, role=ProfilUtilisateur.Role.MEDECIN, service=self.service_a)

    def test_medecin_sans_capacite_ne_peut_pas_ouvrir_dossier_autre_service(self):
        self.client.force_login(self.medecin)
        rep = self.client.get(reverse("patient_detail", args=[self.patient_b.pk]))
        self.assertEqual(rep.status_code, 404)

    def test_capacite_ouvrir_dossier_permet_lecture_mais_pas_modification(self):
        from .models import Capacite
        cap = Capacite.objects.get(code="ouvrir_dossier_patient")
        self.profil.capacites.add(cap)
        self.client.force_login(self.medecin)
        rep = self.client.get(reverse("patient_detail", args=[self.patient_b.pk]))
        self.assertEqual(rep.status_code, 200)
        # la modification est refusée côté serveur (redirection)
        rep_mod = self.client.post(reverse("patient_update", args=[self.patient_b.pk]), {
            "nom": "PATIENT", "prenoms": "Modifie", "service": self.service_b.pk,
        })
        self.assertEqual(rep_mod.status_code, 302)
        self.patient_b.refresh_from_db()
        self.assertEqual(self.patient_b.prenoms, "Service B")

    def test_capacite_modifier_dossier_autorise_modification(self):
        from .models import Capacite
        cap = Capacite.objects.get(code="modifier_dossier_patient")
        self.profil.capacites.add(cap)
        self.client.force_login(self.medecin)
        rep = self.client.post(reverse("patient_update", args=[self.patient_b.pk]), {
            "nom": "PATIENT", "prenoms": "Modifie", "service": self.service_b.pk,
        })
        self.assertEqual(rep.status_code, 302)
        self.patient_b.refresh_from_db()
        self.assertEqual(self.patient_b.prenoms, "Modifie")

    def test_retrocompatibilite_compte_existant_sans_capacite(self):
        # Le compte créé sans capacité garde exactement son comportement d'avant.
        self.assertEqual(self.profil.capacites.count(), 0)
        self.client.force_login(self.medecin)
        self.assertEqual(self.client.get(reverse("service_list")).status_code, 302)
        self.assertEqual(self.client.get(reverse("utilisateur_list")).status_code, 302)

    def test_animation_service_et_defaut_global(self):
        from .models import ConfigurationApparence
        config = ConfigurationApparence.obtenir()
        self.assertEqual(config.animation_defaut, "fondu_discret")
        self.service_a.animation_connexion = "spinner_medical"
        self.service_a.save()
        self.assertEqual(self.service_a.animation_effective(), "spinner_medical")
        self.service_a.animation_connexion = "heriter"
        self.service_a.save()
        self.assertEqual(self.service_a.animation_effective(), config.animation_defaut)


class ApparenceImagesTests(TestCase):
    def setUp(self):
        self.User = get_user_model()
        self.admin = self.User.objects.create_user(username="admin_img", password="testpass123")
        ProfilUtilisateur.objects.create(user=self.admin, role=ProfilUtilisateur.Role.ADMIN)

    def _image_upload(self, nom="test.png", content_type="image/png"):
        from io import BytesIO
        from PIL import Image
        buf = BytesIO()
        Image.new("RGB", (120, 80), color=(10, 77, 104)).save(buf, format="PNG")
        buf.seek(0)
        return SimpleUploadedFile(nom, buf.read(), content_type=content_type)

    def test_admin_peut_televerser_et_reinitialiser_image(self):
        self.client.force_login(self.admin)
        rep = self.client.post(reverse("image_upload", args=["banniere_connexion"]), {
            "fichier": self._image_upload(),
        })
        self.assertEqual(rep.status_code, 302)
        from .models import ImageApplication
        img = ImageApplication.objects.get(cle="banniere_connexion")
        self.assertTrue(img.est_personnalisee)
        rep2 = self.client.post(reverse("image_reset", args=["banniere_connexion"]))
        self.assertEqual(rep2.status_code, 302)
        img.refresh_from_db()
        self.assertFalse(img.est_personnalisee)

    def test_refus_format_non_autorise(self):
        self.client.force_login(self.admin)
        mauvais = SimpleUploadedFile("note.txt", b"pas une image", content_type="text/plain")
        rep = self.client.post(reverse("image_upload", args=["logo_application"]), {"fichier": mauvais})
        self.assertEqual(rep.status_code, 302)
        from .models import ImageApplication
        img = ImageApplication.objects.get(cle="logo_application")
        self.assertFalse(img.est_personnalisee)

    def test_non_admin_refuse(self):
        autre = self.User.objects.create_user(username="simple", password="testpass123")
        ProfilUtilisateur.objects.create(user=autre, role=ProfilUtilisateur.Role.MEDECIN, service=Service.objects.create(code="X", nom="X"))
        self.client.force_login(autre)
        rep = self.client.get(reverse("apparence_config"))
        self.assertEqual(rep.status_code, 302)


class DesignConnexionTests(TestCase):
    def setUp(self):
        self.User = get_user_model()
        self.admin = self.User.objects.create_user(username="admin_design", password="testpass123")
        ProfilUtilisateur.objects.create(user=self.admin, role=ProfilUtilisateur.Role.ADMIN)
        self.medecin = self.User.objects.create_user(username="med_design", password="testpass123")
        self.service = Service.objects.create(code="MED-D", nom="Médecine Design")
        ProfilUtilisateur.objects.create(user=self.medecin, role=ProfilUtilisateur.Role.MEDECIN, service=self.service)

    def test_non_admin_bloque_sur_gestion_designs(self):
        self.client.force_login(self.medecin)
        for url in [
            reverse("design_connexion_list"),
            reverse("design_connexion_create"),
        ]:
            rep = self.client.get(url)
            self.assertEqual(rep.status_code, 403, url)

    def test_anonyme_redirige_vers_connexion(self):
        rep = self.client.get(reverse("design_connexion_list"))
        self.assertEqual(rep.status_code, 302)
        self.assertIn("/connexion/", rep.url)

    def test_admin_peut_creer_et_activer_un_design(self):
        self.client.force_login(self.admin)
        rep = self.client.post(reverse("design_connexion_create"), {
            "nom": "Thème bleu",
            "mode_visuel": "couleur",
            "type_fond_page": "couleur",
            "couleur_fond_page": "#f0f9ff",
            "couleur_teinte_fond": "#0f766e",
            "opacite_teinte": "45",
            "couleur_carte_formulaire": "#ffffff",
            "opacite_carte_formulaire": "95",
            "couleur_entete": "#0f766e",
            "couleur_principale": "#0284c7",
            "couleur_texte_formulaire": "#0f172a",
            "actif": "on",
        })
        self.assertEqual(rep.status_code, 302)
        from .models import DesignConnexion
        d = DesignConnexion.objects.get(nom="Thème bleu")
        self.assertTrue(d.actif)
        # création d'un second actif => le premier est désactivé
        self.client.post(reverse("design_connexion_create"), {
            "nom": "Thème sombre",
            "mode_visuel": "couleur",
            "type_fond_page": "couleur",
            "couleur_fond_page": "#0b1220",
            "couleur_teinte_fond": "#0f766e",
            "opacite_teinte": "35",
            "couleur_carte_formulaire": "#111827",
            "opacite_carte_formulaire": "96",
            "couleur_entete": "#134e4a",
            "couleur_principale": "#38bdf8",
            "couleur_texte_formulaire": "#e5e7eb",
            "actif": "on",
        })
        d.refresh_from_db()
        d2 = DesignConnexion.objects.get(nom="Thème sombre")
        self.assertFalse(d.actif)
        self.assertTrue(d2.actif)

    def test_page_connexion_affiche_design_actif_sans_svg_visage(self):
        from .models import DesignConnexion
        DesignConnexion.objects.create(
            nom="Actif test",
            actif=True,
            mode_visuel="couleur",
            type_fond_page="couleur",
            couleur_fond_page="#eef7fb",
            couleur_carte_formulaire="#fffaf0",
            couleur_principale="#123456",
            couleur_entete="#654321",
            couleur_texte_formulaire="#111111",
        )
        rep = self.client.get(reverse("connexion"))
        self.assertEqual(rep.status_code, 200)
        contenu = rep.content.decode("utf-8")
        self.assertIn("--c-primary: #123456", contenu)
        self.assertIn("--bg-card: #fffaf0", contenu)
        # L'ancien SVG visage/ECG ne doit plus être présent
        self.assertNotIn("ecg-face", contenu)
        self.assertNotIn("SURVEILLANCE ACTIVE", contenu)
        self.assertNotIn("Les pupilles suivent", contenu)


class SecuriteAdminTests(TestCase):
    """Première installation, récupération autonome, réinitialisation par pair et passation."""

    MDP = "MotDePasseHmd!2026"

    def _installer_premier_admin(self, question="Quel est votre code HMD ?", reponse="Ma reponse HMD", username="admin_hmd"):
        rep = self.client.post(reverse("premiere_installation"), {
            "username": username,
            "email": f"{username}@hmd-dabou.ci",
            "password": self.MDP,
            "password_confirm": self.MDP,
            "question_secrete": question,
            "reponse_secours": reponse,
        })
        self.assertEqual(rep.status_code, 302)
        self.assertEqual(rep.url, reverse("admin_secret_recap"))
        return get_user_model().objects.get(username=username)

    def test_premiere_installation_unique_et_hashage(self):
        # Aucun superuser : lien de première installation visible sur /connexion/.
        login = self.client.get(reverse("connexion"))
        self.assertContains(login, reverse("premiere_installation"))
        self.assertNotContains(login, reverse("mot_de_passe_oublie"))
        self.assertEqual(self.client.get(reverse("premiere_installation")).status_code, 200)

        user = self._installer_premier_admin()
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.check_password(self.MDP))
        self.assertEqual(user.profil.role, ProfilUtilisateur.Role.ADMIN)

        sec = SecuriteAdmin.objects.get(user=user)
        self.assertNotEqual(sec.reponse_hash, "Ma reponse HMD")
        self.assertTrue(sec.verifier("  ma REPONSE hmd "))
        self.assertFalse(sec.verifier("mauvaise reponse"))

        # Récapitulatif affiché une seule fois.
        recap = self.client.get(reverse("admin_secret_recap"))
        self.assertContains(recap, "Ma reponse HMD")
        recap2 = self.client.get(reverse("admin_secret_recap"))
        self.assertEqual(recap2.status_code, 302)
        self.assertNotContains(self.client.get(reverse("admin_secret_recap"), follow=True), "Ma reponse HMD")

        # Verrouillage définitif.
        self.assertEqual(self.client.get(reverse("premiere_installation")).status_code, 302)
        login2 = self.client.get(reverse("connexion"))
        self.assertNotContains(login2, reverse("premiere_installation"))
        self.assertContains(login2, reverse("mot_de_passe_oublie"))

    def test_code_secours_genere_si_reponse_vide(self):
        rep = self.client.post(reverse("premiere_installation"), {
            "username": "admin_code",
            "email": "admin_code@hmd-dabou.ci",
            "password": self.MDP,
            "password_confirm": self.MDP,
            "question_secrete": "Quelle est ma ville ?",
            "reponse_secours": "",
        })
        self.assertEqual(rep.status_code, 302)
        recap = self.client.get(reverse("admin_secret_recap"))
        contenu = recap.content.decode("utf-8")
        import re
        codes = re.findall(r"HMD-[A-Z2-9]{4}-[A-Z2-9]{4}", contenu)
        self.assertEqual(len(codes), 1)
        sec = SecuriteAdmin.objects.get(user__username="admin_code")
        self.assertTrue(sec.verifier(codes[0]))
        self.assertTrue(check_password(codes[0].strip().lower(), sec.code_secours_hash))

    def test_recuperation_autonome_rotation_anti_rejeu(self):
        user = self._installer_premier_admin(reponse="Reponse Initiale HMD")
        self.client.get(reverse("admin_secret_recap"))  # consomme le récapitulatif initial

        self.assertEqual(self.client.get(reverse("mot_de_passe_oublie")).status_code, 200)
        etape1 = self.client.post(reverse("mot_de_passe_oublie"), {
            "etape": "1", "username": user.username,
        })
        self.assertContains(etape1, "Quel est votre code HMD ?")
        self.assertNotContains(etape1, "Reponse Initiale HMD")

        # Mauvaise réponse : aucun changement.
        mauvais = self.client.post(reverse("mot_de_passe_oublie"), {
            "etape": "2", "username": user.username, "reponse": "FAUX",
            "password1": "NouveauMotDePasse!2026", "password2": "NouveauMotDePasse!2026",
        })
        self.assertEqual(mauvais.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.check_password(self.MDP))

        # Bonne réponse (normalisée) : mot de passe changé + hash tourné.
        bon = self.client.post(reverse("mot_de_passe_oublie"), {
            "etape": "2", "username": user.username, "reponse": "  reponse INITIALE hmd ",
            "password1": "NouveauMotDePasse!2026", "password2": "NouveauMotDePasse!2026",
        })
        self.assertEqual(bon.status_code, 302)
        self.assertEqual(bon.url, reverse("admin_secret_recap"))
        user.refresh_from_db()
        self.assertTrue(user.check_password("NouveauMotDePasse!2026"))
        sec = SecuriteAdmin.objects.get(user=user)
        self.assertIsNotNone(sec.derniere_utilisation)
        self.assertFalse(sec.verifier("Reponse Initiale HMD"))

        recap = self.client.get(reverse("admin_secret_recap"))
        import re
        nouveau_code = re.search(r"HMD-[A-Z2-9]{4}-[A-Z2-9]{4}", recap.content.decode("utf-8")).group(0)
        self.assertTrue(sec.verifier(nouveau_code))
        # L'ancien secret ne permet plus une seconde réinitialisation.
        rejeu = self.client.post(reverse("mot_de_passe_oublie"), {
            "etape": "2", "username": user.username, "reponse": "Reponse Initiale HMD",
            "password1": "EncoreUnAutre!2026", "password2": "EncoreUnAutre!2026",
        })
        self.assertEqual(rejeu.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.check_password("NouveauMotDePasse!2026"))

    def test_reinitialisation_par_autre_admin_journalisee(self):
        admin1 = self._installer_premier_admin(username="admin_un")
        self.client.get(reverse("admin_secret_recap"))
        cible = get_user_model().objects.create_user(username="agent_x", password=self.MDP)
        ProfilUtilisateur.objects.create(user=cible, role=ProfilUtilisateur.Role.AGENT_ACCUEIL)

        # Anonyme refusé.
        self.assertEqual(
            self.client.get(reverse("utilisateur_reinitialiser_mot_de_passe", args=[cible.pk])).status_code, 302
        )
        self.client.force_login(admin1)
        rep = self.client.post(reverse("utilisateur_reinitialiser_mot_de_passe", args=[cible.pk]), {})
        self.assertEqual(rep.status_code, 302)
        self.assertEqual(rep.url, reverse("admin_secret_recap"))
        recap = self.client.get(reverse("admin_secret_recap"))
        import html
        import re
        contenu = recap.content.decode("utf-8")
        mdp = html.unescape(re.search(r'id="secret-mdp"[^>]*>([^<]+)<', contenu).group(1).strip())
        code = html.unescape(re.search(r'id="secret-recup"[^>]*>([^<]+)<', contenu).group(1).strip())
        cible.refresh_from_db()
        self.assertTrue(cible.check_password(mdp))
        sec = SecuriteAdmin.objects.get(user=cible)
        self.assertTrue(sec.verifier(code))
        self.assertTrue(
            HistoriqueOperation.objects.filter(
                acteur=admin1, action="reinitialisation_mot_de_passe_admin", objet_id=str(cible.pk)
            ).exists()
        )
        # Aucun secret dans les détails d'audit.
        self.assertNotIn(mdp, HistoriqueOperation.objects.latest("date_action").details)
        self.assertNotIn(code, HistoriqueOperation.objects.latest("date_action").details)

        # Un non-superuser ne peut pas appeler la voie B.
        self.client.force_login(cible)
        self.assertEqual(
            self.client.get(reverse("utilisateur_reinitialiser_mot_de_passe", args=[admin1.pk])).status_code, 403
        )

    def test_passation_bloque_suppression_et_desactivation_dernier_admin(self):
        admin1 = self._installer_premier_admin(username="admin_unique")
        self.client.get(reverse("admin_secret_recap"))
        successeur = get_user_model().objects.create_user(username="successeur", password=self.MDP)
        ProfilUtilisateur.objects.create(user=successeur, role=ProfilUtilisateur.Role.AGENT_ACCUEIL)
        self.client.force_login(admin1)

        # Pas de successeur : suppression bloquée.
        rep = self.client.post(reverse("utilisateur_delete", args=[admin1.pk]), {})
        self.assertEqual(rep.status_code, 200)
        self.assertTrue(get_user_model().objects.filter(pk=admin1.pk).exists())

        # Désactivation sans successeur : bloquée.
        profil_admin = admin1.profil
        rep2 = self.client.post(reverse("utilisateur_update", args=[profil_admin.pk]), {
            "role": ProfilUtilisateur.Role.ADMIN,
            "telephone": "",
        })
        self.assertEqual(rep2.status_code, 200)
        admin1.refresh_from_db()
        self.assertTrue(admin1.is_active)

        # Avec successeur : promotion + suppression.
        rep3 = self.client.post(reverse("utilisateur_delete", args=[admin1.pk]), {
            "successeur_id": str(successeur.pk),
        })
        self.assertEqual(rep3.status_code, 302)
        successeur.refresh_from_db()
        self.assertTrue(successeur.is_superuser)
        self.assertEqual(successeur.profil.role, ProfilUtilisateur.Role.ADMIN)
        self.assertFalse(get_user_model().objects.filter(pk=admin1.pk).exists())

    def test_desactivation_dernier_admin_avec_successeur(self):
        admin1 = self._installer_premier_admin(username="admin_desact")
        self.client.get(reverse("admin_secret_recap"))
        successeur = get_user_model().objects.create_user(username="relais", password=self.MDP)
        ProfilUtilisateur.objects.create(user=successeur, role=ProfilUtilisateur.Role.STATISTICIEN)
        self.client.force_login(admin1)

        rep = self.client.post(reverse("utilisateur_update", args=[admin1.profil.pk]), {
            "role": ProfilUtilisateur.Role.ADMIN,
            "telephone": "",
            "successeur_id": str(successeur.pk),
        })
        self.assertEqual(rep.status_code, 302)
        admin1.refresh_from_db()
        successeur.refresh_from_db()
        self.assertFalse(admin1.is_active)
        self.assertTrue(successeur.is_superuser)

    def test_suppression_admin_conserve_donnees_metier(self):
        admin1 = self._installer_premier_admin(username="admin_a")
        self.client.get(reverse("admin_secret_recap"))
        admin2 = get_user_model().objects.create_superuser(username="admin_b", email="b@hmd.ci", password=self.MDP)
        ProfilUtilisateur.objects.create(user=admin2, role=ProfilUtilisateur.Role.ADMIN)

        service = Service.objects.create(code="TEST", nom="Service test")
        patient = Patient.objects.create(nom="KOUASSI", prenoms="Aya", service=service, cree_par=admin1)
        consultation = Consultation.objects.create(patient=patient, service=service, agent=admin1)
        self.client.force_login(admin2)
        rep = self.client.post(reverse("utilisateur_delete", args=[admin1.pk]), {})
        self.assertEqual(rep.status_code, 302)
        self.assertTrue(Patient.objects.filter(pk=patient.pk).exists())
        self.assertTrue(Consultation.objects.filter(pk=consultation.pk).exists())
        self.assertTrue(Service.objects.filter(pk=service.pk).exists())
        patient.refresh_from_db()
        consultation.refresh_from_db()
        self.assertIsNone(patient.cree_par)
        self.assertIsNone(consultation.agent)

    def test_audit_des_fk_vers_user_en_set_null(self):
        from django.apps import apps
        from django.conf import settings
        from django.db import models as db_models

        autorises_cascade = {"ProfilUtilisateur", "SecuriteAdmin"}
        verifes = 0
        for modele in apps.get_app_config("gestion").get_models():
            for champ in modele._meta.get_fields():
                if isinstance(champ, (db_models.ForeignKey, db_models.OneToOneField)) and champ.remote_field.model._meta.label == settings.AUTH_USER_MODEL:
                    if modele.__name__ in autorises_cascade:
                        self.assertEqual(champ.remote_field.on_delete, db_models.CASCADE)
                    else:
                        verifes += 1
                        self.assertEqual(champ.remote_field.on_delete, db_models.SET_NULL, f"{modele.__name__}.{champ.name}")
                        self.assertTrue(champ.null, f"{modele.__name__}.{champ.name}")
        self.assertGreaterEqual(verifes, 10)


class CartesKPIParServiceTests(TestCase):
    """Isolation par service, modes couleur/image/mixte, copie sans liaison et R2."""

    MDP = "MotDePasseHmd!2026"

    @staticmethod
    def _png(nom, couleur=(37, 99, 235)):
        """Génère une vraie image PNG >= 64x64 pour passer la validation Pillow."""
        from PIL import Image

        buffer = io.BytesIO()
        Image.new("RGB", (128, 128), couleur).save(buffer, format="PNG")
        buffer.seek(0)
        return SimpleUploadedFile(nom, buffer.read(), content_type="image/png")

    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username="admin_kpi", email="admin_kpi@hmd.ci", password=self.MDP
        )
        ProfilUtilisateur.objects.create(user=self.admin, role=ProfilUtilisateur.Role.ADMIN)
        self.service_a = Service.objects.create(code="CLI-A", nom="Clinique A")
        self.service_b = Service.objects.create(code="LAB-B", nom="Laboratoire B")
        self.agent = get_user_model().objects.create_user(username="agent_a", password=self.MDP)
        ProfilUtilisateur.objects.create(
            user=self.agent,
            role=ProfilUtilisateur.Role.AGENT_ACCUEIL,
            service=self.service_a,
        )

    def _editer(self, service, cle, data, fichier=None):
        url = reverse("carte_kpi_editer", args=[service.pk, cle])
        payload = {
            "mode_affichage": CarteKPI.ModeAffichage.COULEUR,
            "couleur_fond": "#2563eb",
            "couleur_texte": "",
            "opacite_voile": "45",
        }
        payload.update(data)
        if fichier is not None:
            payload["image_fond"] = fichier
        self.client.force_login(self.admin)
        return self.client.post(url, payload)

    def test_unicite_service_cle_et_isolation_entre_services(self):
        a = CarteKPI.objects.create(
            service=self.service_a,
            cle=CarteKPI.Cle.PATIENTS,
            couleur_fond="#ff0000",
        )
        b = CarteKPI.objects.create(
            service=self.service_b,
            cle=CarteKPI.Cle.PATIENTS,
            couleur_fond="#00ff00",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CarteKPI.objects.create(service=self.service_a, cle=CarteKPI.Cle.PATIENTS, couleur_fond="#123456")

        self.client.force_login(self.admin)
        rep_a = self.client.get(reverse("tableau_de_bord") + f"?service={self.service_a.pk}")
        self.assertContains(rep_a, "#ff0000")
        self.assertNotContains(rep_a, "#00ff00")
        self.assertContains(rep_a, "CLI-A — Clinique A")

        rep_b = self.client.get(reverse("tableau_de_bord") + f"?service={self.service_b.pk}")
        self.assertContains(rep_b, "#00ff00")
        self.assertNotContains(rep_b, "#ff0000")

        # L'écran d'édition affiche clairement le service ciblé.
        page = self.client.get(reverse("carte_kpi_liste", args=[self.service_a.pk]))
        self.assertContains(page, "Service ciblé : <strong class=\"text-white\">CLI-A — Clinique A</strong>")
        self.assertNotContains(page, "Service ciblé : <strong class=\"text-white\">LAB-B — Laboratoire B</strong>")

    def test_compte_monoservice_ne_peut_pas_voir_un_autre_design(self):
        CarteKPI.objects.create(service=self.service_a, cle=CarteKPI.Cle.PATIENTS, couleur_fond="#ff0000")
        CarteKPI.objects.create(service=self.service_b, cle=CarteKPI.Cle.PATIENTS, couleur_fond="#00ff00")
        self.client.force_login(self.agent)
        rep = self.client.get(reverse("tableau_de_bord") + f"?service={self.service_b.pk}")
        self.assertContains(rep, "#ff0000")
        self.assertNotContains(rep, "#00ff00")

    def test_modes_couleur_image_mixte_et_voile_de_contraste(self):
        cle = CarteKPI.Cle.PATIENTS
        # COULEUR sur fond clair -> texte automatique sombre (lisibilité).
        rep = self._editer(self.service_a, cle, {"couleur_fond": "#ffffff"})
        self.assertEqual(rep.status_code, 302)
        carte = CarteKPI.objects.get(service=self.service_a, cle=cle)
        self.assertIn("background: #ffffff", carte.style_inline)
        self.assertIn("#0f172a", carte.style_inline)

        # IMAGE sans fichier -> refus.
        self._editer(self.service_a, cle, {"mode_affichage": CarteKPI.ModeAffichage.IMAGE})
        carte.refresh_from_db()
        self.assertEqual(carte.mode_affichage, CarteKPI.ModeAffichage.COULEUR)

        # IMAGE avec fichier + voile de contraste.
        self._editer(
            self.service_a,
            cle,
            {"mode_affichage": CarteKPI.ModeAffichage.IMAGE, "opacite_voile": "70"},
            fichier=self._png("kpi_a.png", (10, 20, 30)),
        )
        carte.refresh_from_db()
        self.assertEqual(carte.mode_affichage, CarteKPI.ModeAffichage.IMAGE)
        self.assertIn("rgba(15, 23, 42, 0.70)", carte.style_inline)
        self.assertIn("background-size: cover", carte.style_inline)
        self.assertIn("url('", carte.style_inline)
        self.assertTrue(default_storage.exists(carte.image_fond.name))
        chemin_a = carte.image_fond.name
        self.assertTrue(chemin_a.startswith("kpi/"))

        # MIXTE : conserve la teinte colorée en plus de l'image et du voile.
        self._editer(
            self.service_a,
            cle,
            {"mode_affichage": CarteKPI.ModeAffichage.MIXTE, "couleur_fond": "#123456", "opacite_voile": "55"},
        )
        carte.refresh_from_db()
        self.assertEqual(carte.mode_affichage, CarteKPI.ModeAffichage.MIXTE)
        self.assertIn("rgba(18, 52, 86, 0.45)", carte.style_inline)
        self.assertIn("rgba(15, 23, 42, 0.55)", carte.style_inline)
        # Un changement de mode conserve l'image existante.
        self.assertEqual(carte.image_fond.name, chemin_a)
        self.assertTrue(default_storage.exists(chemin_a))
        # Le remplacement par une nouvelle image supprime bien l'ancien fichier.
        self._editer(
            self.service_a,
            cle,
            {"mode_affichage": CarteKPI.ModeAffichage.MIXTE},
            fichier=self._png("remplacement.png", (200, 10, 10)),
        )
        carte.refresh_from_db()
        self.assertNotEqual(carte.image_fond.name, chemin_a)
        self.assertFalse(default_storage.exists(chemin_a))
        self.assertTrue(default_storage.exists(carte.image_fond.name))

    def test_soumission_invalide_ne_cree_pas_de_configuration(self):
        # Mode IMAGE sans fichier : le formulaire refuse et aucun bloc n'est créé.
        rep = self._editer(self.service_a, CarteKPI.Cle.SERVICES_ACTIFS, {
            "mode_affichage": CarteKPI.ModeAffichage.IMAGE,
            "couleur_fond": "#123456",
        })
        self.assertEqual(rep.status_code, 302)
        self.assertEqual(CarteKPI.objects.filter(service=self.service_a).count(), 0)

    def test_copie_image_physiquement_independante(self):
        cle_src = CarteKPI.Cle.PATIENTS
        cle_dst = CarteKPI.Cle.CONSULTATIONS
        self._editer(
            self.service_a,
            cle_src,
            {"mode_affichage": CarteKPI.ModeAffichage.IMAGE, "couleur_fond": "#224466", "opacite_voile": "60"},
            fichier=self._png("source.png", (12, 34, 56)),
        )
        source = CarteKPI.objects.get(service=self.service_a, cle=cle_src)
        chemin_source = source.image_fond.name
        octets_source = default_storage.open(chemin_source, "rb").read()

        # Copie bloc -> bloc (même service).
        self.client.force_login(self.admin)
        rep = self.client.post(reverse("carte_kpi_copier"), {
            "source_service": self.service_a.pk,
            "source_cle": cle_src,
            "destination_service": self.service_a.pk,
            "destination_cle": cle_dst,
        })
        self.assertEqual(rep.status_code, 302)
        dest_bloc = CarteKPI.objects.get(service=self.service_a, cle=cle_dst)
        self.assertNotEqual(dest_bloc.image_fond.name, chemin_source)
        self.assertEqual(default_storage.open(dest_bloc.image_fond.name, "rb").read(), octets_source)
        self.assertEqual(dest_bloc.opacite_voile, 60)
        self.assertEqual(dest_bloc.mode_affichage, CarteKPI.ModeAffichage.IMAGE)

        # Copie service -> service (autre service, même bloc).
        self.client.post(reverse("carte_kpi_copier"), {
            "source_service": self.service_a.pk,
            "source_cle": cle_src,
            "destination_service": self.service_b.pk,
            "destination_cle": cle_src,
        })
        dest_service = CarteKPI.objects.get(service=self.service_b, cle=cle_src)
        chemin_b = dest_service.image_fond.name
        self.assertNotEqual(chemin_b, chemin_source)
        self.assertNotEqual(chemin_b, dest_bloc.image_fond.name)
        self.assertEqual(default_storage.open(chemin_b, "rb").read(), octets_source)

        # Suppression de la copie : la source et l'autre copie restent intactes.
        self.client.post(reverse("carte_kpi_reinitialiser_bloc", args=[self.service_b.pk, cle_src]))
        self.assertFalse(default_storage.exists(chemin_b))
        self.assertTrue(default_storage.exists(chemin_source))
        self.assertTrue(default_storage.exists(dest_bloc.image_fond.name))

        # Suppression de la source : la copie bloc -> bloc reste intacte.
        self.client.post(reverse("carte_kpi_reinitialiser_bloc", args=[self.service_a.pk, cle_src]))
        self.assertFalse(default_storage.exists(chemin_source))
        self.assertTrue(default_storage.exists(dest_bloc.image_fond.name))
        self.assertEqual(default_storage.open(dest_bloc.image_fond.name, "rb").read(), octets_source)

    def test_copie_service_complet_vers_un_autre_service(self):
        self._editer(
            self.service_a,
            CarteKPI.Cle.PATIENTS,
            {"mode_affichage": CarteKPI.ModeAffichage.IMAGE},
            fichier=self._png("complet.png", (99, 88, 77)),
        )
        from .forms import CopieCarteKPIForm

        self.client.force_login(self.admin)
        rep = self.client.post(reverse("carte_kpi_copier"), {
            "source_service": self.service_a.pk,
            "source_cle": CarteKPI.Cle.PATIENTS,
            "destination_service": self.service_b.pk,
            "destination_cle": CopieCarteKPIForm.TOUS_LES_BLOCS,
        })
        self.assertEqual(rep.status_code, 302)
        # Duplication complète : seuls les blocs personnalisés dans la source sont copiés,
        # les autres restent au style par défaut (alignement exact sur la source).
        self.assertEqual(
            list(CarteKPI.objects.filter(service=self.service_b).values_list("cle", flat=True)),
            [CarteKPI.Cle.PATIENTS],
        )
        source = CarteKPI.objects.get(service=self.service_a, cle=CarteKPI.Cle.PATIENTS)
        copie = CarteKPI.objects.get(service=self.service_b, cle=CarteKPI.Cle.PATIENTS)
        self.assertNotEqual(source.image_fond.name, copie.image_fond.name)
        self.assertEqual(default_storage.open(copie.image_fond.name, "rb").read(), default_storage.open(source.image_fond.name, "rb").read())

    def test_reinitialisation_service_cible_uniquement(self):
        self._editer(
            self.service_a,
            CarteKPI.Cle.PATIENTS,
            {"mode_affichage": CarteKPI.ModeAffichage.IMAGE},
            fichier=self._png("a.png"),
        )
        self._editer(
            self.service_b,
            CarteKPI.Cle.PATIENTS,
            {"mode_affichage": CarteKPI.ModeAffichage.IMAGE},
            fichier=self._png("b.png"),
        )
        fichier_b = CarteKPI.objects.get(service=self.service_b, cle=CarteKPI.Cle.PATIENTS).image_fond.name
        self.client.force_login(self.admin)
        rep = self.client.post(reverse("carte_kpi_reinitialiser_service", args=[self.service_a.pk]))
        self.assertEqual(rep.status_code, 302)
        self.assertEqual(CarteKPI.objects.filter(service=self.service_a).count(), 0)
        self.assertEqual(CarteKPI.objects.filter(service=self.service_b).count(), 1)
        self.assertTrue(default_storage.exists(fichier_b))

    def test_securite_admin_et_fk_modifie_par_en_set_null(self):
        from django.apps import apps
        from django.conf import settings
        from django.db import models as db_models

        champ = CarteKPI._meta.get_field("modifie_par")
        self.assertEqual(champ.remote_field.on_delete, db_models.SET_NULL)
        self.assertTrue(champ.null)
        # L'audit global couvre aussi le nouveau modèle.
        for modele in apps.get_app_config("gestion").get_models():
            for f in modele._meta.get_fields():
                if isinstance(f, (db_models.ForeignKey, db_models.OneToOneField)) and f.remote_field.model._meta.label == settings.AUTH_USER_MODEL:
                    if modele.__name__ not in {"ProfilUtilisateur", "SecuriteAdmin"}:
                        self.assertEqual(f.remote_field.on_delete, db_models.SET_NULL, f"{modele.__name__}.{f.name}")

        self._editer(self.service_a, CarteKPI.Cle.PATIENTS, {"couleur_fond": "#abcdef"})
        carte = CarteKPI.objects.get(service=self.service_a, cle=CarteKPI.Cle.PATIENTS)
        self.assertEqual(carte.modifie_par, self.admin)

        # Un compte sans capacité GERER_APPARENCE ne peut ni lire ni écrire.
        self.client.force_login(self.agent)
        self.assertEqual(self.client.get(reverse("carte_kpi_liste", args=[self.service_a.pk])).status_code, 302)
        self.assertEqual(
            self.client.post(reverse("carte_kpi_editer", args=[self.service_a.pk, CarteKPI.Cle.PATIENTS]), {}).status_code,
            302,
        )
        carte.refresh_from_db()
        self.assertEqual(carte.couleur_fond, "#abcdef")

        # Suppression de l'administrateur : données KPI conservées, FK SET_NULL.
        autre_admin = get_user_model().objects.create_superuser(username="admin_relais", email="r@hmd.ci", password=self.MDP)
        ProfilUtilisateur.objects.create(user=autre_admin, role=ProfilUtilisateur.Role.ADMIN)
        self.client.force_login(autre_admin)
        self.client.post(reverse("utilisateur_delete", args=[self.admin.pk]))
        carte.refresh_from_db()
        self.assertIsNone(carte.modifie_par)
        self.assertEqual(carte.couleur_fond, "#abcdef")

    def test_configuration_r2_activee_par_variables_env(self):
        """Sans variables R2 -> FileSystemStorage ; avec USE_R2_STORAGE -> S3Boto3Storage."""
        base = os.environ.copy()
        base.pop("USE_R2_STORAGE", None)
        code = (
            "import os, django; os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings'); "
            "django.setup(); from django.conf import settings; print(settings.STORAGES['default']['BACKEND'])"
        )
        local = subprocess.run([sys.executable, "-c", code], cwd=os.getcwd(), env=base, capture_output=True, text=True)
        self.assertEqual(local.returncode, 0, local.stderr)
        self.assertIn("FileSystemStorage", local.stdout)

        r2_env = base.copy()
        r2_env.update({
            "USE_R2_STORAGE": "true",
            "R2_BUCKET_NAME": "hmd-media",
            "R2_ENDPOINT_URL": "https://account123.r2.cloudflarestorage.com",
            "R2_ACCESS_KEY_ID": "cle-test",
            "R2_SECRET_ACCESS_KEY": "secret-test",
            "R2_CUSTOM_DOMAIN": "media.hmd-dabou.ci",
        })
        r2 = subprocess.run([sys.executable, "-c", code], cwd=os.getcwd(), env=r2_env, capture_output=True, text=True)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertIn("storages.backends.s3boto3.S3Boto3Storage", r2.stdout)


class ServicesHMDTests(TestCase):
    """Restauration du référentiel des 23 services HMD et sélecteur des comptes."""

    MDP = "MotDePasseHmd!2026"

    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username="admin_services", email="admin_services@hmd.ci", password=self.MDP
        )
        ProfilUtilisateur.objects.create(user=self.admin, role=ProfilUtilisateur.Role.ADMIN)

    def test_migration_0012_precharge_les_23_services_actifs(self):
        from gestion.donnees_hmd import SERVICES_HMD

        codes = [code for code, _, _ in SERVICES_HMD]
        self.assertEqual(len(codes), 23)
        self.assertEqual(len(set(codes)), 23)
        self.assertEqual(Service.objects.filter(code__in=codes).count(), 23)
        self.assertEqual(Service.objects.filter(code__in=codes, actif=True).count(), 23)

    def test_seed_services_hmd_idempotent_sans_ecraser_actif(self):
        from gestion.donnees_hmd import SERVICES_HMD
        from gestion.management.commands.seed_services_hmd import Command

        avant = Service.objects.count()
        call_command("seed_services_hmd", verbosity=0)
        self.assertEqual(Service.objects.count(), avant)

        # Un administrateur désactive un service et en renomme un autre.
        med = Service.objects.get(code="MED-GEN")
        med.actif = False
        med.save(update_fields=["actif"])
        ped = Service.objects.get(code="PED")
        ped.nom = "Pédiatrie temporaire"
        ped.save(update_fields=["nom"])

        call_command("seed_services_hmd", verbosity=0)
        self.assertEqual(Service.objects.count(), avant)
        self.assertEqual(Service.objects.filter(code="MED-GEN").count(), 1)
        med.refresh_from_db()
        ped.refresh_from_db()
        self.assertFalse(med.actif)  # le choix de l'administrateur est conservé
        # Le renommage manuel validé est également conservé (override protégé).
        self.assertEqual(ped.nom, "Pédiatrie temporaire")
        self.assertTrue(ped.nom_personnalise)
        self.assertEqual(Command().help.count("23"), 1)

    def test_selecteur_creation_compte_affiche_les_23_services_actifs(self):
        from gestion.donnees_hmd import SERVICES_HMD

        self.client.force_login(self.admin)
        rep = self.client.get(reverse("utilisateur_create"))
        self.assertEqual(rep.status_code, 200)
        self.assertContains(rep, '<select name="service"')
        for code, nom, _ in SERVICES_HMD:
            self.assertContains(rep, f"{code} — {nom}")
        self.assertContains(rep, '+ Saisir un nouveau service…')
        self.assertContains(rep, 'id="id_service_nouveau"')

        # Un service désactivé disparaît du sélecteur et ne peut plus être choisi.
        ped = Service.objects.get(code="PED")
        ped.actif = False
        ped.save(update_fields=["actif"])
        rep2 = self.client.get(reverse("utilisateur_create"))
        self.assertNotContains(rep2, "PED — Pédiatrie")
        post = self.client.post(reverse("utilisateur_create"), {
            "username": "med_ped",
            "password1": self.MDP,
            "password2": self.MDP,
            "role": ProfilUtilisateur.Role.MEDECIN,
            "service": "PED",
        })
        self.assertEqual(post.status_code, 200)
        self.assertContains(post, "désactivé")
        self.assertFalse(get_user_model().objects.filter(username="med_ped").exists())

        # Rétrocompatibilité : pk numérique accepté pour un service actif, refusé si inactif.
        post_pk = self.client.post(reverse("utilisateur_create"), {
            "username": "med_pk",
            "password1": self.MDP,
            "password2": self.MDP,
            "role": ProfilUtilisateur.Role.MEDECIN,
            "service": str(Service.objects.get(code="MED-GEN").pk),
        })
        self.assertEqual(post_pk.status_code, 302)
        self.assertEqual(get_user_model().objects.get(username="med_pk").profil.service.code, "MED-GEN")
        post_pk_inactif = self.client.post(reverse("utilisateur_create"), {
            "username": "med_pk_inactif",
            "password1": self.MDP,
            "password2": self.MDP,
            "role": ProfilUtilisateur.Role.MEDECIN,
            "service": str(ped.pk),
        })
        self.assertEqual(post_pk_inactif.status_code, 200)
        self.assertFalse(get_user_model().objects.filter(username="med_pk_inactif").exists())

    def test_selection_depuis_liste_et_creation_conditionnelle(self):
        self.client.force_login(self.admin)
        # Choix par nom dans le <select> (valeur = nom du service actif).
        rep = self.client.post(reverse("utilisateur_create"), {
            "username": "choix_select",
            "password1": self.MDP,
            "password2": self.MDP,
            "role": ProfilUtilisateur.Role.MEDECIN,
            "service": "Médecine Générale",
        })
        self.assertEqual(rep.status_code, 302)
        self.assertEqual(get_user_model().objects.get(username="choix_select").profil.service.code, "MED-GEN")

        # Création d'un nouveau service via l'option hybride (droit gerer_services).
        rep2 = self.client.post(reverse("utilisateur_create"), {
            "username": "choix_nouveau",
            "password1": self.MDP,
            "password2": self.MDP,
            "role": ProfilUtilisateur.Role.TECHNICIEN_EXAMEN,
            "service": "__nouveau__",
            "service_nouveau": "IRM & Scanner",
        })
        self.assertEqual(rep2.status_code, 302)
        self.assertEqual(get_user_model().objects.get(username="choix_nouveau").profil.service.nom, "IRM & Scanner")

        # Compte habilité à créer des comptes mais SANS droit de créer des services
        # (rôle statisticien + capacité GERER_COMPTES uniquement).
        capteur = get_user_model().objects.create_user(username="capteur", password=self.MDP)
        ProfilUtilisateur.objects.create(user=capteur, role=ProfilUtilisateur.Role.STATISTICIEN)
        capacite_comptes = Capacite.objects.get(code=CapaciteCode.GERER_COMPTES)
        capteur.profil.capacites.add(capacite_comptes)
        self.client.force_login(capteur)
        page = self.client.get(reverse("utilisateur_create"))
        self.assertContains(page, '<select name="service"')
        self.assertNotContains(page, 'id="id_service_nouveau"')
        self.assertNotContains(page, '<option value="__nouveau__"')
        rep3 = self.client.post(reverse("utilisateur_create"), {
            "username": "sans_droit",
            "password1": self.MDP,
            "password2": self.MDP,
            "role": ProfilUtilisateur.Role.MEDECIN,
            "service": "Service inventé",
        })
        self.assertEqual(rep3.status_code, 200)
        self.assertFalse(Service.objects.filter(nom="Service inventé").exists())
        self.assertFalse(get_user_model().objects.filter(username="sans_droit").exists())

    def test_services_actifs_dans_apparence_kpi_et_repli_si_table_vide(self):
        from .forms import CopieCarteKPIForm

        self.client.force_login(self.admin)
        rep = self.client.get(reverse("apparence_config"))
        self.assertContains(rep, 'id="cartes-kpi"')
        self.assertContains(rep, "MED-GEN — Médecine Générale")
        self.assertNotContains(rep, "Aucun service configuré")

        active = Service.objects.filter(actif=True).first()
        ped = Service.objects.get(code="PED")
        ped.actif = False
        ped.save(update_fields=["actif"])
        kpi = self.client.get(reverse("carte_kpi_liste", args=[active.pk]))
        self.assertContains(kpi, "Service ciblé")
        self.assertNotContains(kpi, "PED — Pédiatrie")
        form_copie = CopieCarteKPIForm()
        self.assertNotIn(ped, form_copie.fields["source_service"].queryset)

        # Repli : table vide -> message d'aide + restauration via l'écran.
        Service.objects.all().delete()
        vide = self.client.get(reverse("apparence_config"))
        self.assertContains(vide, "Aucun service actif en base")
        self.assertContains(vide, "seed_services_hmd")
        restaure = self.client.post(reverse("service_seed_hmd"))
        self.assertEqual(restaure.status_code, 302)
        self.assertEqual(Service.objects.filter(actif=True).count(), 23)

    def test_toggle_actif_conserve_historique_et_admin_persiste_le_champ(self):
        from django.contrib import admin as django_admin

        self.assertIn("actif", django_admin.site._registry[Service].list_editable)
        med = Service.objects.get(code="MED-GEN")
        patient = Patient.objects.create(nom="KOUASSI", prenoms="Awa", service=med)
        self.client.force_login(self.admin)

        rep = self.client.post(reverse("service_toggle_actif", args=[med.pk]))
        self.assertEqual(rep.status_code, 302)
        med.refresh_from_db()
        self.assertFalse(med.actif)
        patient.refresh_from_db()
        self.assertEqual(patient.service_id, med.pk)  # historique conservé

        # La restauration ne réactive pas un service volontairement désactivé.
        self.client.post(reverse("service_seed_hmd"))
        med.refresh_from_db()
        self.assertFalse(med.actif)

        rep2 = self.client.post(reverse("service_toggle_actif", args=[med.pk]))
        self.assertEqual(rep2.status_code, 302)
        med.refresh_from_db()
        self.assertTrue(med.actif)
        self.assertTrue(Patient.objects.filter(pk=patient.pk).exists())

        # Persistance via le Django admin (champ actif éditable).
        self.client.post(reverse("admin:gestion_service_change", args=[med.pk]), {
            "code": "MED-GEN",
            "nom": med.nom,
            "type_service": med.type_service,
            "animation_connexion": med.animation_connexion,
        })
        med.refresh_from_db()
        self.assertFalse(med.actif)  # case décochée = False en base


class ConsultationCodeAccesTests(TestCase):
    """Chiffrement Fernet, vérification du mot de passe admin, expiration et audit."""

    MDP_ADMIN = "MotDePasseAdmin!2026"
    CODE_CIBLE = "CodeCibleHmd!2026"

    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username="admin_codes", email="admin_codes@hmd.ci", password=self.MDP_ADMIN
        )
        ProfilUtilisateur.objects.create(user=self.admin, role=ProfilUtilisateur.Role.ADMIN)
        self.cible = get_user_model().objects.create_user(
            username="agent_code", password=self.CODE_CIBLE
        )
        ProfilUtilisateur.objects.create(user=self.cible, role=ProfilUtilisateur.Role.AGENT_ACCUEIL)
        from .securite_admin import definir_secret_compte
        definir_secret_compte(self.cible, self.CODE_CIBLE, acteur=self.admin)
        self.url_reveler = reverse("compte_code_reveler", args=[self.cible.pk])
        self.url_masquer = reverse("compte_code_masquer", args=[self.cible.pk])

    def test_stockage_chiffre_sans_clair_dans_postgres_ni_audit(self):
        from .crypto_codes import chiffrer_code, dechiffrer_code
        from .securite_admin import _CLE_SESSION_RECAP, enregistrer_recapitulatif_session, consommer_recapitulatif_session

        # Le hash Django d'authentification est conservé, jamais le clair.
        self.assertNotEqual(self.cible.password, self.CODE_CIBLE)
        self.assertTrue(check_password(self.CODE_CIBLE, self.cible.password))

        secret = SecretCompte.objects.get(user=self.cible)
        self.assertNotIn(self.CODE_CIBLE, secret.code_acces_chiffre)
        self.assertTrue(secret.code_acces_chiffre.startswith("gAAAAA"))
        self.assertEqual(secret.lire_code(), self.CODE_CIBLE)

        # La trace MODIFICATION ne contient aucun secret.
        trace = JournalConsultationCode.objects.get(
            action=JournalConsultationCode.Action.MODIFICATION,
            admin=self.admin, compte_cible=self.cible,
        )
        self.assertNotIn(self.CODE_CIBLE, str(trace))
        for operation in HistoriqueOperation.objects.all():
            self.assertNotIn(self.CODE_CIBLE, operation.details)

        # Le récapitulatif « une seule fois » est chiffré avant écriture en session.
        from django.test import RequestFactory
        from django.contrib.sessions.backends.db import SessionStore
        req = RequestFactory().get("/")
        req.session = SessionStore()
        enregistrer_recapitulatif_session(req, {"secret": self.CODE_CIBLE, "mot_de_passe": self.MDP_ADMIN})
        brut_session = str(req.session[_CLE_SESSION_RECAP])
        self.assertNotIn(self.CODE_CIBLE, brut_session)
        self.assertNotIn(self.MDP_ADMIN, brut_session)
        recap = consommer_recapitulatif_session(req)
        self.assertEqual(recap["secret"], self.CODE_CIBLE)
        self.assertEqual(recap["mot_de_passe"], self.MDP_ADMIN)
        self.assertIsNone(consommer_recapitulatif_session(req))

        # Clé configurable par SECRET_CODE_FERNET_KEY sans valeur en dur.
        with self.settings(SECRET_CODE_FERNET_KEY="phrase-secrete-de-test-hmd"):
            jeton = chiffrer_code(self.CODE_CIBLE)
            self.assertNotIn(self.CODE_CIBLE, jeton)
            self.assertEqual(dechiffrer_code(jeton), self.CODE_CIBLE)

    def test_refus_si_mauvais_mot_de_passe_admin(self):
        self.client.force_login(self.admin)
        rep = self.client.post(self.url_reveler, {"mot_de_passe": "MauvaisMotDePasse!"})
        self.assertEqual(rep.status_code, 403)
        data = rep.json()
        self.assertNotIn("code", data)
        self.assertNotIn(self.CODE_CIBLE, rep.content.decode("utf-8"))

        trace = JournalConsultationCode.objects.latest("date_consultation")
        self.assertEqual(trace.action, JournalConsultationCode.Action.ECHEC_MDP)
        self.assertEqual(trace.admin, self.admin)
        self.assertEqual(trace.compte_cible, self.cible)
        self.assertEqual(trace.adresse_ip, "127.0.0.1")
        self.assertNotIn(self.CODE_CIBLE, str(trace))

    def test_revelation_si_bon_mot_de_passe_admin(self):
        self.client.force_login(self.admin)
        liste = self.client.get(reverse("utilisateur_list"))
        self.assertEqual(liste.status_code, 200)
        self.assertContains(liste, "••••••••")
        self.assertNotContains(liste, self.CODE_CIBLE)
        self.assertContains(liste, reverse("compte_code_reveler", args=[self.cible.pk]))
        self.assertContains(liste, reverse("journal_consultation_codes"))

        rep = self.client.post(
            self.url_reveler,
            {"mot_de_passe": self.MDP_ADMIN},
            HTTP_X_FORWARDED_FOR="203.0.113.10, 10.0.0.1",
            HTTP_USER_AGENT="Mozilla/5.0 " + "X" * 400,
        )
        self.assertEqual(rep.status_code, 200)
        data = rep.json()
        self.assertEqual(data["code"], self.CODE_CIBLE)
        self.assertTrue(data["a_code"])
        self.assertEqual(data["compte"], self.cible.username)
        self.assertEqual(data["expire_dans"], 45)
        self.assertIn("no-store", rep.get("Cache-Control", ""))

        trace = JournalConsultationCode.objects.latest("date_consultation")
        self.assertEqual(trace.action, JournalConsultationCode.Action.REVELATION)
        self.assertEqual(trace.admin, self.admin)
        self.assertEqual(trace.compte_cible, self.cible)
        self.assertEqual(trace.adresse_ip, "203.0.113.10")
        self.assertEqual(len(trace.user_agent), 255)
        self.assertNotIn(self.CODE_CIBLE, str(trace))

    def test_rendu_bouton_et_modale_sans_conflit_daisyui(self):
        """Le bouton « Afficher » et la modale sont rendus une seule fois, hors conflit CSS daisyUI.

        Régression : la classe Bootstrap `.modal` est redéfinie par daisyUI
        (opacity:0 / pointer-events:none / display:grid) et son `.modal-content`
        interceptait les clics même à l'état fermé. La modale utilise donc une
        classe dédiée `#modalCodeAcces.hmd-code-modal`, un `hidden` initial et
        une délégation d'événements indépendante de `window.bootstrap`.
        """
        self.client.force_login(self.admin)
        html = self.client.get(reverse("utilisateur_list")).content.decode("utf-8")

        # Un bouton par ligne, avec les URLs de révélation / masquage et le masque par défaut.
        self.assertGreaterEqual(html.count('class="btn btn-sm btn-outline-warning ms-1 js-code-afficher"'), 2)
        self.assertIn(f'data-reveler="{reverse("compte_code_reveler", args=[self.cible.pk])}"', html)
        self.assertIn(f'data-masquer="{reverse("compte_code_masquer", args=[self.cible.pk])}"', html)
        self.assertIn("••••••••", html)
        self.assertNotIn(self.CODE_CIBLE, html)

        # IDs uniques (modale hors boucle), jeton CSRF présent, aucune classe `.modal`.
        self.assertEqual(html.count('id="modalCodeAcces"'), 1)
        self.assertEqual(html.count('id="formCodeAcces"'), 1)
        self.assertEqual(html.count('id="inputMdpAdmin"'), 1)
        self.assertIn('class="hmd-code-modal" id="modalCodeAcces"', html)
        self.assertIn("hidden>", html)
        self.assertNotIn('class="modal fade"', html)
        self.assertIn('name="csrfmiddlewaretoken"', html)

        # Script autonome : délégation, re-masquage à expiration et appel POST .../masquer/.
        self.assertIn("document.addEventListener('click'", html)
        self.assertIn("hmd-ouvert", html)
        self.assertIn("demarrerCompteARebours", html)
        self.assertIn("getAttribute('data-masquer')", html)
        self.assertNotIn("window.bootstrap", html)

    def test_expiration_et_masquage_cote_serveur(self):
        from .securite_admin import (
            _CLE_SESSION_REVELATION,
            verifier_autorisation_revelation,
        )

        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(self.url_reveler, {"mot_de_passe": self.MDP_ADMIN}).status_code, 200)
        self.assertTrue(verifier_autorisation_revelation(self.client.session, self.admin, self.cible))

        # Masquer révoque la fenêtre côté serveur.
        self.assertEqual(self.client.post(self.url_masquer).status_code, 200)
        self.assertFalse(verifier_autorisation_revelation(self.client.session, self.admin, self.cible))

        # Fenêtre expirée : une nouvelle confirmation est obligatoire.
        self.assertEqual(self.client.post(self.url_reveler, {"mot_de_passe": self.MDP_ADMIN}).status_code, 200)
        session = self.client.session
        autorisation = session[_CLE_SESSION_REVELATION]
        autorisation["expire"] = time.time() - 1
        session[_CLE_SESSION_REVELATION] = autorisation
        session.save()
        self.assertFalse(verifier_autorisation_revelation(self.client.session, self.admin, self.cible))
        rep = self.client.post(self.url_reveler, {"mot_de_passe": ""})
        self.assertEqual(rep.status_code, 403)
        self.assertNotIn("code", rep.json())

    def test_journal_lecture_seule_et_acces_admin_uniquement(self):
        from django.contrib import admin as django_admin

        qs = JournalConsultationCode.objects.all()
        self.assertGreaterEqual(qs.count(), 1)
        self.assertFalse(django_admin.site._registry[JournalConsultationCode].has_add_permission(None))
        self.assertFalse(django_admin.site._registry[JournalConsultationCode].has_change_permission(None, qs.first()))
        self.assertFalse(django_admin.site._registry[JournalConsultationCode].has_delete_permission(None, qs.first()))
        self.assertFalse(django_admin.site._registry[SecretCompte].has_change_permission(None, SecretCompte.objects.first()))

        # Non-admin : ni révélation ni lecture du journal.
        self.client.force_login(self.cible)
        self.assertEqual(self.client.post(self.url_reveler, {"mot_de_passe": self.CODE_CIBLE}).status_code, 403)
        self.assertEqual(self.client.post(self.url_masquer).status_code, 403)
        self.assertEqual(self.client.get(reverse("journal_consultation_codes")).status_code, 403)

        # Admin : page lecture seule, aucun secret affiché.
        self.client.force_login(self.admin)
        page = self.client.get(reverse("journal_consultation_codes"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "MODIFICATION")
        self.assertNotContains(page, self.CODE_CIBLE)
        self.assertContains(page, "ECHEC_MDP", status_code=200)  # filtre disponible

    def test_codes_chiffres_a_creation_et_reinitialisation(self):
        nouveau_mdp = "NouveauCodeCompte!2026"
        self.client.force_login(self.admin)
        rep = self.client.post(reverse("utilisateur_create"), {
            "username": "nouveau_compte_code",
            "password1": nouveau_mdp,
            "password2": nouveau_mdp,
            "role": ProfilUtilisateur.Role.MEDECIN,
            "service": "MED-GEN",
        })
        self.assertEqual(rep.status_code, 302)
        compte = get_user_model().objects.get(username="nouveau_compte_code")
        secret = SecretCompte.objects.get(user=compte)
        self.assertNotIn(nouveau_mdp, secret.code_acces_chiffre)
        self.assertEqual(secret.lire_code(), nouveau_mdp)
        self.assertTrue(JournalConsultationCode.objects.filter(
            action=JournalConsultationCode.Action.MODIFICATION, compte_cible=compte
        ).exists())

        # Voie B : réinitialisation par un superutilisateur → code chiffré mis à jour.
        self.client.force_login(self.admin)
        rep2 = self.client.post(reverse("utilisateur_reinitialiser_mot_de_passe", args=[compte.pk]), {
            "password1": "", "password2": "", "reponse_secours": "", "question_secrete": "",
        })
        self.assertEqual(rep2.status_code, 302)
        secret.refresh_from_db()
        self.assertTrue(secret.lire_code())
        self.assertNotEqual(secret.lire_code(), nouveau_mdp)
        self.assertNotIn(secret.lire_code(), secret.code_acces_chiffre)
        self.assertEqual(JournalConsultationCode.objects.filter(
            action=JournalConsultationCode.Action.MODIFICATION, compte_cible=compte
        ).count(), 2)


class ModaleMotDePasseProtegeeTests(TestCase):
    """Volet 1 : modale MDP protégée comme « Afficher », nettoyage `{# ... #}` et audit."""

    MDP_ADMIN = "MotDePasseAdmin!2026"
    ANCIEN_MDP = "AncienMotDePasse!2026"
    NOUVEAU_MDP = "NouveauMotDePasse!2026"

    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username="admin_mdp_modal", email="admin_mdp@hmd.ci", password=self.MDP_ADMIN
        )
        ProfilUtilisateur.objects.create(user=self.admin, role=ProfilUtilisateur.Role.ADMIN)
        self.cible = get_user_model().objects.create_user(
            username="agent_mdp_cible", password=self.ANCIEN_MDP
        )
        ProfilUtilisateur.objects.create(
            user=self.cible, role=ProfilUtilisateur.Role.MEDECIN
        )
        from .securite_admin import definir_secret_compte
        definir_secret_compte(self.cible, self.ANCIEN_MDP, acteur=self.admin)
        self.url_mdp = reverse("compte_mdp_reinitialiser", args=[self.cible.pk])

    def test_absence_commentaires_django_et_modale_autonome(self):
        self.client.force_login(self.admin)
        rep = self.client.get(reverse("utilisateur_list"))
        self.assertEqual(rep.status_code, 200)
        html = rep.content.decode("utf-8")

        # Aucun commentaire de template non fermé ni balise `{#` rendue dans le HTML.
        self.assertNotIn("{# ", html)
        self.assertNotIn("{#", html)

        # Bouton « Afficher » conservé à l'identique (non-régression).
        self.assertIn('class="btn btn-sm btn-outline-warning ms-1 js-code-afficher"', html)

        # Bouton MDP et modale autonome hors boucle, sans classe `.modal` ni window.bootstrap.
        self.assertIn("js-mdp-bouton", html)
        self.assertIn(f'data-mdp="{self.url_mdp}"', html)
        self.assertEqual(html.count('id="modalMdp"'), 1)
        self.assertEqual(html.count('id="formMdp"'), 1)
        self.assertEqual(html.count('id="inputMdpAdminModif"'), 1)
        self.assertIn('class="hmd-code-modal" id="modalMdp"', html)
        self.assertNotIn('class="modal fade"', html)
        self.assertNotIn('class="modal"', html)
        self.assertNotIn("window.bootstrap", html)
        self.assertIn('name="csrfmiddlewaretoken"', html)
        self.assertIn("document.addEventListener('click'", html)

    def test_masquage_ui_et_refus_serveur_pour_non_admin(self):
        # Un gestionnaire de comptes non-admin (ni staff ni rôle admin) accède à la liste,
        # mais ne voit pas les boutons MDP et reçoit 403 s'il appelle l'endpoint.
        cap_comptes = Capacite.objects.get(code=CapaciteCode.GERER_COMPTES)
        gestionnaire = get_user_model().objects.create_user(
            username="gestionnaire_comptes", password="Gestionnaire!2026"
        )
        profil = ProfilUtilisateur.objects.create(
            user=gestionnaire, role=ProfilUtilisateur.Role.MEDECIN
        )
        profil.capacites.add(cap_comptes)

        self.client.force_login(gestionnaire)
        page = self.client.get(reverse("utilisateur_list"))
        self.assertEqual(page.status_code, 200)
        self.assertNotIn('class="btn btn-sm btn-outline-warning js-mdp-bouton"', page.content.decode("utf-8"))
        self.assertNotIn("data-mdp=", page.content.decode("utf-8"))

        avant = JournalConsultationCode.objects.count()
        rep = self.client.post(
            self.url_mdp,
            {"mot_de_passe_admin": "Gestionnaire!2026", "nouveau_mot_de_passe": self.NOUVEAU_MDP},
            HTTP_USER_AGENT="AgentTest/1.0",
        )
        self.assertEqual(rep.status_code, 403)
        self.assertIn("erreur", rep.json())
        self.assertNotIn("mot_de_passe", rep.json())
        self.assertNotIn("Gestionnaire!2026", rep.content.decode("utf-8"))

        trace = JournalConsultationCode.objects.latest("date_consultation")
        self.assertEqual(JournalConsultationCode.objects.count(), avant + 1)
        self.assertEqual(trace.action, JournalConsultationCode.Action.ECHEC_MDP)
        self.assertEqual(trace.admin, gestionnaire)
        self.assertEqual(trace.compte_cible, self.cible)
        self.assertEqual(trace.user_agent, "AgentTest/1.0")
        self.cible.refresh_from_db()
        self.assertTrue(check_password(self.ANCIEN_MDP, self.cible.password))

    def test_mauvais_mot_de_passe_admin_403_echec_mdp_sans_modification(self):
        self.client.force_login(self.admin)
        nb_modif_avant = JournalConsultationCode.objects.filter(
            action=JournalConsultationCode.Action.MODIFICATION, compte_cible=self.cible
        ).count()

        rep = self.client.post(
            self.url_mdp,
            {"mot_de_passe_admin": "MauvaisMotDePasseAdmin!", "nouveau_mot_de_passe": self.NOUVEAU_MDP},
            HTTP_X_FORWARDED_FOR="198.51.100.77, 10.0.0.2",
            HTTP_USER_AGENT="Mozilla/5.0 " + "Z" * 300,
        )
        self.assertEqual(rep.status_code, 403)
        data = rep.json()
        self.assertIn("erreur", data)
        self.assertTrue(data["erreur"])
        self.assertNotIn("mot_de_passe", data)
        corps = rep.content.decode("utf-8")
        self.assertNotIn(self.NOUVEAU_MDP, corps)
        self.assertNotIn("MauvaisMotDePasseAdmin!", corps)
        self.assertIn("no-store", rep.get("Cache-Control", ""))

        # Aucune modification effective.
        self.cible.refresh_from_db()
        self.assertTrue(check_password(self.ANCIEN_MDP, self.cible.password))
        self.assertFalse(check_password(self.NOUVEAU_MDP, self.cible.password))
        secret = SecretCompte.objects.get(user=self.cible)
        self.assertEqual(secret.lire_code(), self.ANCIEN_MDP)
        self.assertEqual(
            JournalConsultationCode.objects.filter(
                action=JournalConsultationCode.Action.MODIFICATION, compte_cible=self.cible
            ).count(),
            nb_modif_avant,
        )

        # Trace ECHEC_MDP complète (admin, compte_cible, IP, user_agent tronqué à 255) et sans secret.
        trace = JournalConsultationCode.objects.latest("date_consultation")
        self.assertEqual(trace.action, JournalConsultationCode.Action.ECHEC_MDP)
        self.assertEqual(trace.admin, self.admin)
        self.assertEqual(trace.compte_cible, self.cible)
        self.assertEqual(trace.adresse_ip, "198.51.100.77")
        self.assertEqual(len(trace.user_agent), 255)
        self.assertNotIn("MauvaisMotDePasseAdmin!", str(trace))
        for op in HistoriqueOperation.objects.all():
            self.assertNotIn(self.NOUVEAU_MDP, op.details)

    def test_csrf_obligatoire_avec_client_verifiant_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)

        # Sans jeton CSRF : rejet par le middleware (403), aucun changement ni trace MODIFICATION.
        nb_traces = JournalConsultationCode.objects.count()
        rep = client.post(self.url_mdp, {
            "mot_de_passe_admin": self.MDP_ADMIN,
            "nouveau_mot_de_passe": self.NOUVEAU_MDP,
        })
        self.assertEqual(rep.status_code, 403)
        self.assertEqual(JournalConsultationCode.objects.count(), nb_traces)
        self.cible.refresh_from_db()
        self.assertTrue(check_password(self.ANCIEN_MDP, self.cible.password))

        # Avec jeton CSRF valide : succès.
        client.get(reverse("utilisateur_list"))
        jeton = client.cookies["csrftoken"].value
        rep_ok = client.post(
            self.url_mdp,
            {
                "csrfmiddlewaretoken": jeton,
                "mot_de_passe_admin": self.MDP_ADMIN,
                "nouveau_mot_de_passe": self.NOUVEAU_MDP,
            },
            HTTP_X_CSRFTOKEN=jeton,
        )
        self.assertEqual(rep_ok.status_code, 200)
        self.cible.refresh_from_db()
        self.assertTrue(check_password(self.NOUVEAU_MDP, self.cible.password))

    def test_succes_met_a_jour_mot_de_passe_secret_compte_et_trace_modification(self):
        self.client.force_login(self.admin)
        rep = self.client.post(
            self.url_mdp,
            {"mot_de_passe_admin": self.MDP_ADMIN, "nouveau_mot_de_passe": self.NOUVEAU_MDP},
            HTTP_X_FORWARDED_FOR="203.0.113.55, 172.16.0.1",
            HTTP_USER_AGENT="Mozilla/5.0 " + "Y" * 300,
        )
        self.assertEqual(rep.status_code, 200)
        data = rep.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["mot_de_passe"], self.NOUVEAU_MDP)
        self.assertEqual(data["compte"], self.cible.username)
        self.assertIn("no-store", rep.get("Cache-Control", ""))

        # Hash Django et code chiffré synchronisés.
        self.cible.refresh_from_db()
        self.assertTrue(check_password(self.NOUVEAU_MDP, self.cible.password))
        self.assertFalse(check_password(self.ANCIEN_MDP, self.cible.password))
        secret = SecretCompte.objects.get(user=self.cible)
        self.assertEqual(secret.lire_code(), self.NOUVEAU_MDP)
        self.assertNotIn(self.NOUVEAU_MDP, secret.code_acces_chiffre)

        # Trace MODIFICATION avec admin, compte_cible, IP et user_agent.
        trace = JournalConsultationCode.objects.filter(
            action=JournalConsultationCode.Action.MODIFICATION,
            admin=self.admin,
            compte_cible=self.cible,
        ).latest("date_consultation")
        self.assertEqual(trace.adresse_ip, "203.0.113.55")
        self.assertEqual(len(trace.user_agent), 255)
        self.assertNotIn(self.NOUVEAU_MDP, str(trace))
        for op in HistoriqueOperation.objects.all():
            self.assertNotIn(self.NOUVEAU_MDP, op.details)
            self.assertNotIn(self.MDP_ADMIN, op.details)

        # Le bouton « Afficher » révèle désormais le nouveau mot de passe chiffré.
        rep_rev = self.client.post(
            reverse("compte_code_reveler", args=[self.cible.pk]),
            {"mot_de_passe": self.MDP_ADMIN},
        )
        self.assertEqual(rep_rev.status_code, 200)
        self.assertEqual(rep_rev.json()["code"], self.NOUVEAU_MDP)

    def test_generation_automatique_si_nouveau_mot_de_passe_vide(self):
        self.client.force_login(self.admin)
        rep = self.client.post(self.url_mdp, {
            "mot_de_passe_admin": self.MDP_ADMIN,
            "nouveau_mot_de_passe": "",
        })
        self.assertEqual(rep.status_code, 200)
        genere = rep.json()["mot_de_passe"]
        self.assertTrue(genere)
        self.cible.refresh_from_db()
        self.assertTrue(check_password(genere, self.cible.password))
        self.assertEqual(SecretCompte.objects.get(user=self.cible).lire_code(), genere)

    def test_get_non_autorise_sur_endpoint_mdp(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url_mdp).status_code, 405)


class RenommageServiceDurableTests(TestCase):
    """Volet 2 : renommage durable des services sans doublon ni rupture de FK."""

    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username="admin_services", password="AdminServices!2026"
        )
        ProfilUtilisateur.objects.create(user=self.admin, role=ProfilUtilisateur.Role.ADMIN)
        self.service = Service.objects.get(code="CARDIO")
        self.autre_service = Service.objects.get(code="MED-GEN")
        self.compte = get_user_model().objects.create_user(
            username="medecin_cardio", password="Medecin!2026"
        )
        self.profil = ProfilUtilisateur.objects.create(
            user=self.compte, role=ProfilUtilisateur.Role.MEDECIN, service=self.service
        )
        self.patient = Patient.objects.create(
            nom="KOUASSI", prenoms="Jean", service=self.service, cree_par=self.compte
        )
        self.nb_services_avant = Service.objects.count()

    def test_renommage_conserve_fk_et_survit_a_la_synchronisation_hmd(self):
        self.client.force_login(self.admin)
        rep = self.client.post(reverse("service_update", args=[self.service.pk]), {
            "code": self.service.code,
            "nom": "Cardiologie Interventionnelle",
            "type_service": self.service.type_service,
            "actif": "on",
            "animation_connexion": self.service.animation_connexion,
        })
        self.assertEqual(rep.status_code, 302)

        # Aucun doublon créé : même PK, même code, liaisons intactes.
        self.assertEqual(Service.objects.count(), self.nb_services_avant)
        self.assertEqual(Service.objects.filter(nom="Cardiologie Interventionnelle").count(), 1)
        self.service.refresh_from_db()
        self.assertEqual(self.service.code, "CARDIO")
        self.assertEqual(self.service.nom, "Cardiologie Interventionnelle")
        self.assertTrue(self.service.nom_personnalise)
        self.profil.refresh_from_db()
        self.patient.refresh_from_db()
        self.assertEqual(self.profil.service_id, self.service.pk)
        self.assertEqual(self.patient.service_id, self.service.pk)
        self.assertEqual(self.profil.service.nom, "Cardiologie Interventionnelle")

        # La synchronisation HMD (fonction, commande et bouton UI) n'écrase pas le renommage.
        crees, _ = synchroniser_services_hmd()
        self.assertEqual(crees, 0)
        call_command("seed_services_hmd", verbosity=0)
        self.assertEqual(self.client.post(reverse("service_seed_hmd")).status_code, 302)

        self.service.refresh_from_db()
        self.assertEqual(self.service.nom, "Cardiologie Interventionnelle")
        self.assertTrue(self.service.nom_personnalise)
        self.assertEqual(Service.objects.filter(code="CARDIO").count(), 1)
        self.assertEqual(Service.objects.count(), self.nb_services_avant)

        # Le badge UI « Nom personnalisé » est visible sur la liste des services.
        page = self.client.get(reverse("service_list"))
        self.assertContains(page, "Nom personnalisé")

    def test_restauration_nom_officiel_et_levee_automatique_protection(self):
        # Renommage manuel puis saisie à nouveau du nom officiel via le formulaire.
        self.service.nom = "Cardio Sud"
        self.service.save()
        self.assertTrue(self.service.nom_personnalise)

        form = ServiceForm(data={
            "code": self.service.code,
            "nom": "Cardiologie",
            "type_service": self.service.type_service,
            "actif": True,
            "animation_connexion": self.service.animation_connexion,
        }, instance=self.service)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.service.refresh_from_db()
        self.assertFalse(self.service.nom_personnalise)
        synchroniser_services_hmd()
        self.service.refresh_from_db()
        self.assertEqual(self.service.nom, "Cardiologie")

        # Le bouton « Nom officiel » rétablit aussi le nom officiel et lève la protection.
        self.service.nom = "Cardio Est"
        self.service.save(update_fields=["nom"])
        self.assertTrue(self.service.nom_personnalise)
        self.client.force_login(self.admin)
        rep = self.client.post(reverse("service_nom_officiel", args=[self.service.pk]))
        self.assertEqual(rep.status_code, 302)
        self.service.refresh_from_db()
        self.assertEqual(self.service.nom, "Cardiologie")
        self.assertFalse(self.service.nom_personnalise)

    def test_anti_doublon_de_nom_de_service(self):
        # Refus via formulaire (casse différente incluse).
        form = ServiceForm(data={
            "code": self.service.code,
            "nom": "médecine générale",
            "type_service": self.service.type_service,
            "actif": True,
        }, instance=self.service)
        self.assertFalse(form.is_valid())
        self.assertIn("nom", form.errors)

        # Refus via clean() du modèle et endpoint HTTP.
        doublon = Service(code="AUTRE", nom="  Médecine Générale  ")
        with self.assertRaises(ValidationError):
            doublon.full_clean()

        self.client.force_login(self.admin)
        rep = self.client.post(reverse("service_update", args=[self.service.pk]), {
            "code": self.service.code,
            "nom": self.autre_service.nom,
            "type_service": self.service.type_service,
            "actif": "on",
        })
        self.assertEqual(rep.status_code, 200)  # formulaire ré-affiché avec erreur
        self.assertEqual(Service.objects.count(), self.nb_services_avant)
        self.assertEqual(Service.objects.filter(nom=self.autre_service.nom).count(), 1)


class RepriseDossierPatientTests(TestCase):
    """Volet 3 : capacité CREER_DOSSIER_PATIENT, parité du formulaire, reprise carnet et doublons."""

    def setUp(self):
        self.service_a = Service.objects.get(code="MED-GEN")
        self.service_b = Service.objects.get(code="CARDIO")
        self.admin = get_user_model().objects.create_superuser(
            username="admin_reprise", password="AdminReprise!2026"
        )
        ProfilUtilisateur.objects.create(user=self.admin, role=ProfilUtilisateur.Role.ADMIN)

        self.agent_accueil = get_user_model().objects.create_user(
            username="accueil_reprise", password="Accueil!2026"
        )
        ProfilUtilisateur.objects.create(
            user=self.agent_accueil,
            role=ProfilUtilisateur.Role.AGENT_ACCUEIL,
            service=self.service_a,
        )
        self.medecin_simple = get_user_model().objects.create_user(
            username="medecin_sans_cap", password="Medecin!2026"
        )
        ProfilUtilisateur.objects.create(
            user=self.medecin_simple, role=ProfilUtilisateur.Role.MEDECIN, service=self.service_b
        )
        self.medecin_reprise = get_user_model().objects.create_user(
            username="medecin_avec_cap", password="Medecin!2026"
        )
        self.profil_med_reprise = ProfilUtilisateur.objects.create(
            user=self.medecin_reprise, role=ProfilUtilisateur.Role.MEDECIN, service=self.service_b
        )
        self.cap_reprise = Capacite.objects.get(code=CapaciteCode.CREER_DOSSIER_PATIENT)
        self.profil_med_reprise.capacites.add(self.cap_reprise)

    def _donnees_reprise(self, numero, **extra):
        donnees = {
            "identifiant_interne": numero,
            "nom": "NGUESSAN",
            "prenoms": "Aya",
            "sexe": Patient.Sexe.FEMININ,
            "date_naissance": "",
            "age_approx": "28",
            "telephone": "0708091011",
            "adresse": "Dabou",
            "type_couverture": "",
            "statut_dossier": Patient.StatutDossier.ACTIF,
            "service": str(self.service_b.pk),
        }
        donnees.update(extra)
        return donnees

    def test_migration_seed_capacite_cases_a_cocher_et_badges(self):
        self.assertIsNotNone(self.cap_reprise)
        self.assertEqual(self.cap_reprise.get_code_display(), "Enregistrer un ancien dossier patient (reprise carnet papier)")

        self.client.force_login(self.admin)
        url_modif = reverse("utilisateur_update", args=[self.profil_med_reprise.pk])
        html = self.client.get(url_modif).content.decode("utf-8")
        self.assertRegex(html, rf'name="capacites" value="{self.cap_reprise.pk}"[^>]*checked')

        # La case à cocher (décochée par défaut) pilote l'ajout puis le retrait de la capacité en base.
        profil_sans = ProfilUtilisateur.objects.get(user=self.medecin_simple)
        url_sans = reverse("utilisateur_update", args=[profil_sans.pk])
        html_avant = self.client.get(url_sans).content.decode("utf-8")
        self.assertNotRegex(html_avant, rf'name="capacites" value="{self.cap_reprise.pk}"[^>]*checked')
        rep = self.client.post(url_sans, {
            "role": ProfilUtilisateur.Role.MEDECIN,
            "service": self.service_b.nom,
            "is_active": "on",
            "capacites": [str(self.cap_reprise.pk)],
        })
        self.assertEqual(rep.status_code, 302)
        self.assertTrue(profil_sans.capacites.filter(code=CapaciteCode.CREER_DOSSIER_PATIENT).exists())

        # Badge affiché dans la ligne du compte sur /utilisateurs/.
        html_liste = self.client.get(reverse("utilisateur_list")).content.decode("utf-8")
        ligne = [m.split("</tr>")[0] for m in html_liste.split("<tr>") if ">medecin_sans_cap<" in m][0]
        self.assertIn("Enregistrer un ancien dossier patient", ligne)

    def test_parite_exacte_des_champs_formulaire_accueil_et_reprise(self):
        self.assertEqual(list(PatientForm().fields), list(PatientRepriseForm().fields))
        self.assertNotIn("numero_piece", PatientRepriseForm().fields)

        # Même comparaison sur le HTML réellement rendu pour un profil Accueil et un profil reprise.
        self.client.force_login(self.agent_accueil)
        html_accueil = self.client.get(reverse("patient_create")).content.decode("utf-8")
        self.client.force_login(self.medecin_reprise)
        html_reprise = self.client.get(reverse("patient_reprise_create")).content.decode("utf-8")

        def noms_champs(html):
            noms = re.findall(r'name="([^"]+)"', html)
            return sorted(n for n in noms if n != "csrfmiddlewaretoken" and not n.endswith("_nouveau"))

        self.assertEqual(noms_champs(html_accueil), noms_champs(html_reprise))

    def test_non_accueil_sans_capacite_refuse_sur_reprise_et_accueil(self):
        self.client.force_login(self.medecin_simple)
        self.assertEqual(self.client.get(reverse("patient_reprise_create")).status_code, 403)
        rep = self.client.post(reverse("patient_reprise_create"), self._donnees_reprise("77001/26"))
        self.assertEqual(rep.status_code, 403)
        # Saisie Accueil automatique également interdite à un non-Accueil sans capacité.
        self.assertEqual(self.client.get(reverse("patient_create")).status_code, 403)
        self.assertFalse(Patient.objects.filter(nom="NGUESSAN").exists())

    def test_non_accueil_avec_capacite_numero_manuel_obligatoire_jamais_genere(self):
        self.client.force_login(self.medecin_reprise)

        # La route /patients/nouveau/ redirige vers la reprise : jamais de numéro auto pour ce compte.
        redir = self.client.get(reverse("patient_create"))
        self.assertEqual(redir.status_code, 302)
        self.assertEqual(redir.url, reverse("patient_reprise_create"))

        page = self.client.get(reverse("patient_reprise_create"))
        self.assertEqual(page.status_code, 200)
        self.assertTrue(page.context["mode_reprise"])

        # POST sans numéro : refusé, aucun dossier créé, séquence automatique intacte.
        nb_patients = Patient.objects.count()
        seq_avant = SequenceDossier.objects.filter(prefixe=SEQUENCE_ACCUEIL_AUTO).first()
        dernier_avant = seq_avant.dernier_numero if seq_avant else 0

        rep_vide = self.client.post(reverse("patient_reprise_create"), self._donnees_reprise("   "))
        self.assertEqual(rep_vide.status_code, 200)
        self.assertEqual(Patient.objects.count(), nb_patients)
        self.assertContains(rep_vide, "obligatoire")

        rep_blanc = self.client.post(reverse("patient_reprise_create"), self._donnees_reprise(""))
        self.assertEqual(rep_blanc.status_code, 200)
        self.assertEqual(Patient.objects.count(), nb_patients)

        # POST avec numéro manuscrit du carnet : enregistré tel quel, origine REPRISE_CARNET.
        rep_ok = self.client.post(reverse("patient_reprise_create"), self._donnees_reprise("carnet-0042/25"))
        self.assertEqual(rep_ok.status_code, 302, getattr(rep_ok, "context", None) and rep_ok.context["form"].errors)
        p = Patient.objects.get(identifiant_interne="CARNET-0042/25")
        self.assertEqual(rep_ok.url, reverse("patient_detail", args=[p.pk]))
        self.assertEqual(p.origine, Patient.OrigineDossier.REPRISE_CARNET)
        self.assertEqual(p.service_id, self.service_b.pk)  # cloisonnement service imposé
        self.assertEqual(p.cree_par, self.medecin_reprise)
        self.assertEqual(p.modifie_par, self.medecin_reprise)
        self.assertEqual(p.age_approx, 28)
        self.assertIsNone(p.date_naissance)

        # La séquence automatique n'a pas été incrémentée par la reprise.
        seq_apres = SequenceDossier.objects.filter(prefixe=SEQUENCE_ACCUEIL_AUTO).first()
        self.assertEqual(seq_apres.dernier_numero if seq_apres else 0, dernier_avant)

        # Traçabilité service/agent dans l'historique.
        trace = HistoriqueOperation.objects.filter(action="reprise_dossier_patient", objet_id=str(p.pk)).latest("id")
        self.assertIn(self.service_b.code, trace.details)
        self.assertIn(self.medecin_reprise.username, trace.details)
        self.assertEqual(trace.acteur, self.medecin_reprise)

        # Immutabilité du numéro du carnet après création (même par POST forgé).
        rep_modif = self.client.post(reverse("patient_update", args=[p.pk]), self._donnees_reprise("99999/99", nom="NouveauNom"))
        self.assertEqual(rep_modif.status_code, 302)
        p.refresh_from_db()
        self.assertEqual(p.identifiant_interne, "CARNET-0042/25")
        self.assertEqual(p.nom, "NOUVEAUNOM")

        # Le modèle refuse également une reprise sans numéro en création directe.
        with self.assertRaises(ValidationError):
            Patient.objects.create(
                nom="SANSNUM", prenoms="Test", origine=Patient.OrigineDossier.REPRISE_CARNET, service=self.service_b
            )

    def test_anti_doublon_numero_bloquant_avec_lien_vers_fiche(self):
        existant = Patient.objects.create(
            identifiant_interne="0042/26", nom="YAPI", prenoms="Paul", service=self.service_b, cree_par=self.admin
        )
        self.client.force_login(self.medecin_reprise)
        nb = Patient.objects.count()

        rep = self.client.post(reverse("patient_reprise_create"), self._donnees_reprise("0042/26"))
        self.assertEqual(rep.status_code, 200)  # refusé sans redirection
        self.assertEqual(Patient.objects.count(), nb)
        self.assertContains(rep, "Ce numéro de dossier existe déjà")
        self.assertContains(rep, f'href="{reverse("patient_detail", args=[existant.pk])}"')

        # Doublon d'un autre service : toujours bloquant, sans exposer de lien non autorisé.
        autre_svc = Patient.objects.create(
            identifiant_interne="0088/26", nom="BAMBA", prenoms="Sira", service=self.service_a, cree_par=self.admin
        )
        nb = Patient.objects.count()
        rep2 = self.client.post(reverse("patient_reprise_create"), self._donnees_reprise("0088/26"))
        self.assertEqual(rep2.status_code, 200)
        self.assertEqual(Patient.objects.count(), nb)
        self.assertContains(rep2, "Ce numéro de dossier existe déjà")
        self.assertNotContains(rep2, f'href="{reverse("patient_detail", args=[autre_svc.pk])}"')

        # Pour un admin, le lien vers la fiche existante d'un autre service est affiché.
        self.client.force_login(self.admin)
        rep3 = self.client.post(reverse("patient_reprise_create"), self._donnees_reprise("0088/26"))
        self.assertEqual(rep3.status_code, 200)
        self.assertContains(rep3, f'href="{reverse("patient_detail", args=[autre_svc.pk])}"')

    def test_alerte_doublon_nom_ou_telephone_non_bloquante_avec_lien(self):
        existant = Patient.objects.create(
            identifiant_interne="0010/26", nom="DIALLO", prenoms="Awa",
            telephone="0700112233", service=self.service_b, cree_par=self.admin,
        )
        self.client.force_login(self.medecin_reprise)
        lien_fiche = f'href="{reverse("patient_detail", args=[existant.pk])}"'

        # Même nom seul (téléphone différent) : formulaire valide + alerte calculée avec lien.
        form_nom = PatientRepriseForm(
            data=self._donnees_reprise("0011/26", nom="diallo", telephone="0799999999"),
            user=self.medecin_reprise,
        )
        self.assertTrue(form_nom.is_valid(), form_nom.errors)
        self.assertEqual([d["patient"] for d in form_nom.doublons_potentials], [existant])
        self.assertIn("même nom", form_nom.doublons_potentials[0]["motifs"])

        # Même téléphone seul (nom différent) : alerte aussi calculée.
        form_tel = PatientRepriseForm(
            data=self._donnees_reprise("0011/26", nom="KOUADIO", telephone="0700112233"),
            user=self.medecin_reprise,
        )
        self.assertTrue(form_tel.is_valid(), form_tel.errors)
        self.assertEqual([d["patient"] for d in form_tel.doublons_potentials], [existant])
        self.assertIn("même téléphone", form_tel.doublons_potentials[0]["motifs"])

        # L'alerte et le lien sont rendus dans le template (POST re-soumis avec un autre champ invalide).
        rep_alerte = self.client.post(
            reverse("patient_reprise_create"),
            self._donnees_reprise("", nom="DIALLO", telephone="0700112233"),
        )
        self.assertEqual(rep_alerte.status_code, 200)
        self.assertContains(rep_alerte, "un dossier correspondant existe peut-être déjà")
        self.assertContains(rep_alerte, lien_fiche)

        # Non-bloquant : un numéro de carnet distinct aboutit à la création malgré nom/téléphone identiques.
        rep_ok = self.client.post(
            reverse("patient_reprise_create"),
            self._donnees_reprise("0013/26", nom="DIALLO", telephone="0700112233"),
        )
        self.assertEqual(rep_ok.status_code, 302, rep_ok.context["form"].errors if rep_ok.context else None)
        self.assertTrue(Patient.objects.filter(identifiant_interne="0013/26").exists())

        # L'alerte existe aussi à l'Accueil (même comportement sur PatientForm).
        self.client.force_login(self.agent_accueil)
        rep_accueil = self.client.post(
            reverse("patient_create"),
            {
                "nom": "DIALLO", "prenoms": "Awa", "sexe": "F", "telephone": "0700112233",
                "date_naissance": "", "age_approx": "31", "identifiant_interne": "",
            },
        )
        self.assertEqual(rep_accueil.status_code, 302)  # numéro auto : aucun doublon de numéro

    def test_accueil_peut_reprendre_et_receptionne_numero_manuel(self):
        self.client.force_login(self.agent_accueil)
        rep = self.client.post(reverse("patient_reprise_create"), {
            "identifiant_interne": "0099/24",
            "nom": "FALL", "prenoms": "Mariam", "sexe": "F",
            "date_naissance": "", "age_approx": "51",
        })
        self.assertEqual(rep.status_code, 302, rep.context["form"].errors if rep.context else None)
        p = Patient.objects.get(identifiant_interne="0099/24")
        self.assertEqual(p.origine, Patient.OrigineDossier.REPRISE_CARNET)
        self.assertEqual(p.service, self.service_a)


class NumerotationDossierTests(TestCase):
    """Volet 4 : format XXXXX/AA, séquences séparées, calage et immutabilité."""

    def setUp(self):
        self.annee = timezone.localdate().year
        self.annee_2 = self.annee % 100
        self.service = Service.objects.get(code="MED-GEN")
        self.admin = get_user_model().objects.create_superuser(
            username="admin_num", password="AdminNum!2026"
        )
        ProfilUtilisateur.objects.create(user=self.admin, role=ProfilUtilisateur.Role.ADMIN)
        self.agent = get_user_model().objects.create_user(
            username="agent_num", password="AgentNum!2026"
        )
        ProfilUtilisateur.objects.create(
            user=self.agent, role=ProfilUtilisateur.Role.AGENT_ACCUEIL, service=self.service
        )

    def test_format_xxxxx_aa_via_creation_accueil(self):
        self.client.force_login(self.agent)
        rep = self.client.post(reverse("patient_create"), {
            "nom": "KONE", "prenoms": "Ibrahim", "sexe": "M", "age_approx": "30", "date_naissance": "",
        })
        self.assertEqual(rep.status_code, 302)
        p = Patient.objects.get(nom="KONE")
        self.assertRegex(p.identifiant_interne, r"^\d{5}/\d{2}$")
        self.assertTrue(p.identifiant_interne.endswith(f"/{self.annee_2:02d}"))
        self.assertFalse(p.identifiant_interne.startswith("1-"))
        self.assertEqual(p.origine, Patient.OrigineDossier.ACCUEIL_AUTO)

    def test_sequences_separees_reprise_n_alimente_pas_accueil_et_ignore_ses_numero(self):
        # Reprises manuscrites : n'incrémentent jamais la séquence automatique.
        SequenceDossier.objects.filter(prefixe=SEQUENCE_ACCUEIL_AUTO).delete()
        for num in ("0500/" + f"{self.annee_2:02d}", "0600/" + f"{self.annee_2:02d}"):
            Patient.objects.create(
                identifiant_interne=num, nom="MANUEL", prenoms="Carnet",
                origine=Patient.OrigineDossier.REPRISE_CARNET, service=self.service,
            )
        self.assertFalse(
            SequenceDossier.objects.filter(prefixe=SEQUENCE_ACCUEIL_AUTO, dernier_numero__gt=0).exists()
        )

        # Le prochain numéro Accueil ignore les numéros manuscrits hauts (retombe à 00001).
        p1 = Patient.objects.create(nom="AUTO", prenoms="Un", service=self.service)
        self.assertEqual(p1.identifiant_interne, format_numero_dossier(1, self.annee))
        p2 = Patient.objects.create(nom="AUTO", prenoms="Deux", service=self.service)
        self.assertEqual(p2.identifiant_interne, format_numero_dossier(2, self.annee))

        # Une reprise avec un numéro déjà dans la plage automatique provoque un simple saut anti-collision.
        Patient.objects.create(
            identifiant_interne=format_numero_dossier(3, self.annee), nom="CHOC", prenoms="Carnet",
            origine=Patient.OrigineDossier.REPRISE_CARNET, service=self.service,
        )
        seq = SequenceDossier.objects.get(prefixe=SEQUENCE_ACCUEIL_AUTO, annee=self.annee)
        compteur_avant = seq.dernier_numero
        p3 = Patient.objects.create(nom="AUTO", prenoms="Trois", service=self.service)
        self.assertEqual(p3.identifiant_interne, format_numero_dossier(4, self.annee))
        seq.refresh_from_db()
        self.assertEqual(seq.dernier_numero, 4)
        self.assertGreater(seq.dernier_numero, compteur_avant)

    def test_immutabilite_numero_apres_creation(self):
        p = Patient.objects.create(nom="FIXE", prenoms="Num", service=self.service)
        original = p.identifiant_interne
        p.identifiant_interne = "99999/99"
        p.save()
        p.refresh_from_db()
        self.assertEqual(p.identifiant_interne, original)

    def test_collision_concurrente_a_l_insertion_regenere_un_numero_libre(self):
        from unittest.mock import patch

        occupe = format_numero_dossier(1, self.annee)
        Patient.objects.create(identifiant_interne=occupe, nom="PRIS", prenoms="X", service=self.service)
        libre = format_numero_dossier(2, self.annee)

        # Simule un candidat pris entre la génération et l'INSERT (course concurrente).
        with patch("gestion.models.generer_numero_dossier", side_effect=[occupe, libre]) as mock_gen:
            p = Patient(nom="CONCOURANT", prenoms="Test", service=self.service)
            p.save()
        self.assertEqual(mock_gen.call_count, 2)
        self.assertEqual(p.identifiant_interne, libre)

    def test_calage_numero_reserve_admin_validation_et_anti_collision(self):
        url_calage = reverse("numerotation_calage")
        self.client.force_login(self.agent)
        self.assertEqual(self.client.get(url_calage).status_code, 403)
        self.assertEqual(self.client.post(url_calage, {"dernier_numero": "00150/26"}).status_code, 403)

        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url_calage).status_code, 200)

        annee_txt = f"{self.annee_2:02d}"
        # Formats invalides rejetés.
        for brut in ("1-00150/26", "00150-26", "150/" + annee_txt, "00150/2", "AB150/" + annee_txt, "00000/" + annee_txt):
            rep = self.client.post(url_calage, {"dernier_numero": brut})
            self.assertEqual(rep.status_code, 200)
            self.assertTrue(rep.context["form"].errors, f"Format accepté à tort : {brut}")

        # Année future refusée (99 → 2099).
        rep_futur = self.client.post(url_calage, {"dernier_numero": "00150/99"})
        self.assertEqual(rep_futur.status_code, 200)
        self.assertIn("dernier_numero", rep_futur.context["form"].errors)

        # Calage valide : la séquence est alignée et le prochain numéro Accueil suit le calage.
        rep_ok = self.client.post(url_calage, {"dernier_numero": f"00150/{annee_txt}"})
        self.assertEqual(rep_ok.status_code, 302)
        seq = SequenceDossier.objects.get(prefixe=SEQUENCE_ACCUEIL_AUTO, annee=self.annee)
        self.assertEqual(seq.dernier_numero, 150)
        suivant = generer_numero_dossier(annee=self.annee)
        self.assertEqual(suivant, f"00151/{annee_txt}")
        Patient.objects.create(identifiant_interne=suivant, nom="APRESCAL", prenoms="Un", service=self.service)

        # Anti-collision : impossible de caler en dessous du dernier numéro auto attribué.
        rep_retour = self.client.post(url_calage, {"dernier_numero": f"00150/{annee_txt}"})
        self.assertEqual(rep_retour.status_code, 200)
        self.assertIn("Anti-collision", str(rep_retour.context["form"].errors["dernier_numero"]))
        seq.refresh_from_db()
        self.assertEqual(seq.dernier_numero, 151)

        # Calage supérieur autorisé même si des numéros de reprise carnet existent plus bas.
        Patient.objects.create(
            identifiant_interne=f"00999/{annee_txt}", nom="CARNETHAUT", prenoms="X",
            origine=Patient.OrigineDossier.REPRISE_CARNET, service=self.service,
        )
        rep_haut = self.client.post(url_calage, {"dernier_numero": f"00200/{annee_txt}"})
        self.assertEqual(rep_haut.status_code, 302)
        seq.refresh_from_db()
        self.assertEqual(seq.dernier_numero, 200)
        # Prochain Accueil = 00201 (n'est pas influencé par le numéro manuel 00999).
        self.assertEqual(generer_numero_dossier(annee=self.annee), f"00201/{annee_txt}")


class DateNaissanceAgeEtPieceTests(TestCase):
    """Volet 5 : date_naissance facultative, âge auto/serveur et retrait « Numéro de pièce »."""

    def setUp(self):
        self.service = Service.objects.get(code="MED-GEN")
        self.agent = get_user_model().objects.create_user(
            username="agent_age", password="AgentAge!2026"
        )
        ProfilUtilisateur.objects.create(
            user=self.agent, role=ProfilUtilisateur.Role.AGENT_ACCUEIL, service=self.service
        )
        self.admin = get_user_model().objects.create_superuser(
            username="admin_age", password="AdminAge!2026"
        )
        ProfilUtilisateur.objects.create(user=self.admin, role=ProfilUtilisateur.Role.ADMIN)

    def test_date_naissance_facultative_age_saisi_directement(self):
        self.client.force_login(self.agent)
        rep = self.client.post(reverse("patient_create"), {
            "nom": "SANOGO", "prenoms": "Aminata", "sexe": "F",
            "date_naissance": "", "age_approx": "34",
        })
        self.assertEqual(rep.status_code, 302, rep.context["form"].errors if rep.context else None)
        p = Patient.objects.get(nom="SANOGO")
        self.assertIsNone(p.date_naissance)
        self.assertEqual(p.age_approx, 34)
        self.assertEqual(p.age, 34)

    def test_age_recalcule_cote_serveur_si_date_fournie(self):
        aujourd_hui = timezone.localdate()
        # Anniversaire déjà passé cette année : âge exact connu.
        naissance = aujourd_hui.replace(year=aujourd_hui.year - 25) - timedelta(days=10)
        age_attendu = calculer_age(naissance)
        self.assertEqual(age_attendu, 25)

        self.client.force_login(self.agent)
        # Même si l'utilisateur force une valeur différente dans le champ caché/JS, le serveur recalcule.
        rep = self.client.post(reverse("patient_create"), {
            "nom": "KEITA", "prenoms": "Mamadou", "sexe": "M",
            "date_naissance": naissance.isoformat(), "age_approx": "99",
        })
        self.assertEqual(rep.status_code, 302, rep.context["form"].errors if rep.context else None)
        p = Patient.objects.get(nom="KEITA")
        self.assertEqual(p.date_naissance, naissance)
        self.assertEqual(p.age_approx, age_attendu)
        self.assertEqual(p.age, age_attendu)

        # Modification avec nouvelle date : recalcul également appliqué.
        nouvelle_date = (aujourd_hui - timedelta(days=365 * 10 + 20)).isoformat()
        rep2 = self.client.post(reverse("patient_update", args=[p.pk]), {
            "nom": "KEITA", "prenoms": "Mamadou", "sexe": "M",
            "date_naissance": nouvelle_date, "age_approx": "12",
        })
        self.assertEqual(rep2.status_code, 302, rep2.context["form"].errors if rep2.context else None)
        p.refresh_from_db()
        self.assertEqual(p.age_approx, calculer_age(p.date_naissance))

    def test_validations_age_superieur_130_et_date_future(self):
        self.client.force_login(self.agent)
        rep_age = self.client.post(reverse("patient_create"), {
            "nom": "AGEHAUT", "prenoms": "Test", "date_naissance": "", "age_approx": "150",
        })
        self.assertEqual(rep_age.status_code, 200)
        self.assertFalse(Patient.objects.filter(nom="AGEHAUT").exists())

        demain = (timezone.localdate() + timedelta(days=5)).isoformat()
        rep_date = self.client.post(reverse("patient_create"), {
            "nom": "DATEFUTURE", "prenoms": "Test", "date_naissance": demain, "age_approx": "",
        })
        self.assertEqual(rep_date.status_code, 200)
        self.assertFalse(Patient.objects.filter(nom="DATEFUTURE").exists())

    def test_retrait_numero_piece_des_formulaires_templates_et_colonne_nullable_conservee(self):
        self.assertNotIn("numero_piece", PatientForm().fields)
        self.assertNotIn("numero_piece", PatientRepriseForm().fields)
        champ = Patient._meta.get_field("numero_piece")
        self.assertTrue(champ.null)

        self.client.force_login(self.admin)
        for url in (
            reverse("patient_create"),
            reverse("patient_reprise_create"),
        ):
            html = self.client.get(url).content.decode("utf-8")
            self.assertNotIn("numero_piece", html)
            self.assertNotIn("Numéro de pièce", html)
            self.assertNotIn("Numéro de pièce (optionnel)", html)

        # La colonne existe toujours en base et conserve les valeurs historiques.
        ancien = Patient.objects.create(
            nom="ANCIEN", prenoms="Piece", service=self.service, numero_piece="CNI-123456"
        )
        self.assertIsNone(ancien.date_naissance)
        ancien.refresh_from_db()
        self.assertEqual(ancien.numero_piece, "CNI-123456")

        html_detail = self.client.get(reverse("patient_detail", args=[ancien.pk])).content.decode("utf-8")
        self.assertNotIn("N° de pièce", html_detail)
        self.assertNotIn("CNI-123456", html_detail)

        # POST forgé avec numero_piece : ignoré par le formulaire (colonnes historiques non écrasées).
        self.client.force_login(self.agent)
        rep = self.client.post(reverse("patient_create"), {
            "nom": "FORGE", "prenoms": "Piece", "age_approx": "20", "date_naissance": "",
            "numero_piece": "NE-DOIT-PAS-ETRE-PRIS",
        })
        self.assertEqual(rep.status_code, 302)
        self.assertIsNone(Patient.objects.get(nom="FORGE").numero_piece)

    def test_script_js_calcul_age_present_et_branche_au_champ_date(self):
        self.client.force_login(self.agent)
        html = self.client.get(reverse("patient_create")).content.decode("utf-8")
        self.assertIn('id="id_date_naissance"', html)
        self.assertIn('id="id_age_approx"', html)
        self.assertIn("function synchroniserAge()", html)
        self.assertIn("dateInput.addEventListener('input', synchroniserAge)", html)
        self.assertIn("ageInput.readOnly = true", html)
        self.assertIn("ageInput.readOnly = false", html)


class ReferentielSIGDIISTests(TestCase):
    """Référentiel SIG-DIIS : chargement automatique, idempotence et page /statistiques/sig/."""

    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username="admin_sig", email="admin_sig@hmd.ci", password="AdminSig!2026"
        )
        ProfilUtilisateur.objects.create(user=self.admin, role=ProfilUtilisateur.Role.ADMIN)

    def test_referentiel_deja_charge_par_migrate_sans_appel_manuel(self):
        # La base de test est créée uniquement par `migrate` : la migration 0016 et/ou
        # le hook post_migrate doivent avoir peuplé le référentiel sans commande manuelle.
        self.assertEqual(TableauSIG.objects.count(), len(TABLEAUX_SIG))
        self.assertEqual(TableauSIG.objects.count(), 88)
        self.assertEqual(IndicateurStatistique.objects.count(), 65)
        self.assertEqual(Service.objects.count(), 23)
        self.assertEqual(set(TableauSIG.objects.values_list("section", flat=True)),
                         {code for code, _ in TableauSIG.Section.choices})

    def test_charger_donnees_hmd_idempotent_depuis_table_vide(self):
        # Repart d'un état vide pour vérifier la création puis l'absence stricte de doublons.
        IndicateurStatistique.objects.all().delete()
        TableauSIG.objects.all().delete()

        sortie1 = io.StringIO()
        call_command("charger_donnees_hmd", verbosity=0, stdout=sortie1)
        self.assertEqual(TableauSIG.objects.count(), 88)
        self.assertEqual(IndicateurStatistique.objects.count(), 65)
        self.assertEqual(Service.objects.count(), 23)
        tableaux_pks = dict(TableauSIG.objects.values_list("code", "pk"))
        indicateurs_pks = sorted(IndicateurStatistique.objects.values_list("service_id", "code"))
        self.assertEqual(TableauSIG.objects.get(code="1").section, "I")
        self.assertEqual(TableauSIG.objects.get(code="80").section, "VIII")
        self.assertIsNotNone(TableauSIG.objects.get(code="82").service_cible)

        # Deuxième exécution : aucune création, aucun PK modifié, aucun doublon.
        sortie2 = io.StringIO()
        call_command("charger_donnees_hmd", verbosity=0, stdout=sortie2)
        self.assertIn("0 créés, 88 déjà présents", sortie2.getvalue())
        self.assertIn("Indicateurs : 0 créés", sortie2.getvalue())
        self.assertEqual(TableauSIG.objects.count(), 88)
        self.assertEqual(IndicateurStatistique.objects.count(), 65)
        self.assertEqual(Service.objects.count(), 23)
        self.assertEqual(dict(TableauSIG.objects.values_list("code", "pk")), tableaux_pks)
        self.assertEqual(sorted(IndicateurStatistique.objects.values_list("service_id", "code")), indicateurs_pks)

    def test_chargement_idempotent_preserve_renommage_service(self):
        cardio = Service.objects.get(code="CARDIO")
        cardio.nom = "Cardiologie Interventionnelle"
        cardio.save()
        self.assertTrue(cardio.nom_personnalise)

        call_command("charger_donnees_hmd", verbosity=0, stdout=io.StringIO())
        cardio.refresh_from_db()
        self.assertEqual(cardio.nom, "Cardiologie Interventionnelle")
        self.assertTrue(cardio.nom_personnalise)
        self.assertEqual(Service.objects.filter(code="CARDIO").count(), 1)

    def test_hook_post_migrate_non_bloquant_si_base_indisponible(self):
        # Une erreur DB pendant le hook est journalisée, jamais propagée.
        with patch("gestion.signaux.charger_referentiel_hmd", side_effect=OperationalError("DB indisponible")):
            charger_referentiel_apres_migration(sender=GestionConfig, using="default")
        self.assertEqual(TableauSIG.objects.count(), 88)

        # Le hook ignore les autres applications et les autres alias de base.
        with patch("gestion.signaux.charger_referentiel_hmd") as mock_charger:
            charger_referentiel_apres_migration(sender=object, using="default")
            charger_referentiel_apres_migration(sender=GestionConfig, using="autre")
            mock_charger.assert_not_called()

    def test_page_plan_sig_affiche_tableaux_8_parties_et_boutons(self):
        self.client.force_login(self.admin)
        rep = self.client.get(reverse("sig_tableaux"))
        self.assertEqual(rep.status_code, 200)
        html = rep.content.decode("utf-8")

        self.assertContains(rep, "88 tableaux")
        self.assertContains(rep, "en 8 parties")
        self.assertNotContains(rep, "0 tableaux")
        self.assertNotContains(rep, "Aucun tableau pour cette partie")
        self.assertNotContains(rep, "manage.py charger_donnees_hmd")

        # Les 8 parties du rapport sont toutes rendues, avec des tableaux de début et de fin.
        for _, libelle in TableauSIG.Section.choices:
            self.assertIn(libelle, html)
        for code in ("1", "10a", "39", "67", "72", "82"):
            self.assertIn(f">T{code}<", html)
        self.assertEqual(rep.context["total_tableaux"], 88)
        self.assertEqual(len(rep.context["groupes"]), 8)

        # Boutons « Bilan » et « Indicateurs » présents et accessibles.
        self.assertContains(rep, f'href="{reverse("bilan_statistique")}"')
        self.assertContains(rep, f'href="{reverse("indicateur_list")}"')
        self.assertContains(rep, f'href="{reverse("indicateur_list")}?tableau=1"')
        self.assertEqual(self.client.get(reverse("bilan_statistique")).status_code, 200)
        self.assertEqual(self.client.get(reverse("indicateur_list")).status_code, 200)

        # Filtre par partie : seuls les tableaux de la section demandée sont affichés.
        rep_iv = self.client.get(reverse("sig_tableaux"), {"section": "IV"})
        self.assertEqual(rep_iv.status_code, 200)
        self.assertEqual(len(rep_iv.context["groupes"]), 1)
        self.assertContains(rep_iv, "IV. Hospitalisations")
        self.assertNotContains(rep_iv, ">T82<")


class GrillesPilotesSIGTests(TestCase):
    """Moteur JSON pivot + rendu/saisie cellule par cellule + cloisonnement SIG-DIIS.

    Pilotes testés : T1 (consultations curatives, services MED-GEN / PED / ...),
    T3 (CPN, service MATERNITE), T13a (état nutritionnel, service PED).
    """

    @classmethod
    def setUpTestData(cls):
        cls.med_gen = Service.objects.get(code="MED-GEN")
        cls.maternite = Service.objects.get(code="MATERNITE")
        cls.ped = Service.objects.get(code="PED")

    def setUp(self):
        User = get_user_model()
        self.user_med = User.objects.create_user(username="svc_med", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=self.user_med, role=ProfilUtilisateur.Role.MEDECIN, service=self.med_gen
        )
        self.user_mat = User.objects.create_user(username="svc_mat", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=self.user_mat, role=ProfilUtilisateur.Role.MEDECIN, service=self.maternite
        )
        self.user_ped = User.objects.create_user(username="svc_ped", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=self.user_ped, role=ProfilUtilisateur.Role.MEDECIN, service=self.ped
        )
        self.user_stat = User.objects.create_user(username="stat_sig", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=self.user_stat, role=ProfilUtilisateur.Role.STATISTICIEN, service=None
        )
        self.admin = User.objects.create_superuser(
            username="admin_pilotes", email="adminp@hmd.ci", password="SigTest!2026"
        )
        ProfilUtilisateur.objects.create(user=self.admin, role=ProfilUtilisateur.Role.ADMIN)

    def _post_cellule(self, client, code, **payload):
        base = {"annee": 2026, "mois": 5, "ligne": "L2", "colonne": "C2", "valeur": "10"}
        base.update(payload)
        return client.post(
            reverse("sig_cellule_sauvegarder", args=[code]),
            data=json.dumps(base),
            content_type="application/json",
        )

    # ---------------- 1. Structure JSON pivot et compilation ----------------

    def test_structure_pilotes_fidelite_grilles_officielles(self):
        from .grilles_sig import PILOTES_SIG, compiler_grille, est_pilote_sig

        # Les 44 grilles officielles T1–T35 + T37 + T38 + T68 sont ouvertes ;
        # les 44 autres codes du référentiel restent hors périmètre (dont T36).
        pilotes_attendus = {
            "1", "2", "3", "4", "5", "6", "7", "8", "9",
            "10a", "10b", "11a", "11b", "12", "13a", "13b", "14", "15",
            "16", "17", "18", "19", "20", "21a", "21b", "22", "23", "24",
            "25", "26", "27", "28", "29", "30a", "30b", "30c", "31", "32",
            "33", "34", "35", "37", "38", "68",
        }
        self.assertEqual(set(PILOTES_SIG), pilotes_attendus)
        self.assertTrue(est_pilote_sig("1"))
        self.assertTrue(est_pilote_sig("2"))
        self.assertTrue(est_pilote_sig("37"))
        self.assertTrue(est_pilote_sig("38"))
        self.assertTrue(est_pilote_sig("68"))
        self.assertFalse(est_pilote_sig("36"))
        self.assertFalse(est_pilote_sig("82"))
        self.assertIsNotNone(compiler_grille("37"))
        self.assertIsNotNone(compiler_grille("38"))
        self.assertIsNotNone(compiler_grille("68"))
        self.assertIsNone(compiler_grille("36"))
        self.assertIsNone(compiler_grille("82"))

        # --- T1 : 9 colonnes, 1 ligne d'en-tête, 50 lignes de corps dont 10 bandeaux ---
        g1 = compiler_grille("1")
        self.assertEqual(g1["nb_colonnes"], 9)
        self.assertEqual(len(g1["entetes"]), 1)
        self.assertEqual(len(g1["lignes"]), 50)
        self.assertEqual(
            [h["texte"] for h in g1["entetes"][0]],
            ["Activités par service", "0-4 ans", "5-9 ans", "10-14 ans", "15-19 ans",
             "20-24 ans", "25-49 ans", "50 ans et +", "Total"],
        )
        bandeaux = [l for l in g1["lignes"] if l[0].get("sous_type") == "section"]
        self.assertEqual(len(bandeaux), 10)
        self.assertEqual(bandeaux[0][0]["texte"], "Médecine Générale")
        self.assertEqual(bandeaux[1][0]["texte"], "Pédiatrie")
        for b in bandeaux:
            self.assertEqual(len(b), 1)
            self.assertEqual(b[0]["colspan"], 9)
            self.assertIn("cat-row", b[0]["cls"])
        # Aucune ligne Total général en bas de T1 : la dernière ligne est une rubrique.
        self.assertEqual(g1["lignes"][-1][0]["type"], "libelle")
        self.assertEqual(g1["lignes"][-1][-1]["type"], "calcul")

        # Pédiatrie L7..L10 : C5..C8 bloquées (16 au total), C9 calculée sl excluant les blk.
        self.assertEqual(len(g1["bloquees"]), 16)
        for r in range(7, 11):
            for c in range(5, 9):
                self.assertIn((f"L{r}", f"C{c}"), g1["bloquees"])
            for c in range(2, 5):
                self.assertIn((f"L{r}", f"C{c}"), g1["saisissables"])
            self.assertIn((f"L{r}", "C9"), g1["calculees"])
            self.assertNotIn((f"L{r}", "C9"), g1["bloquees"])
            f = g1["calculees"][(f"L{r}", "C9")]["formule"]
            self.assertEqual(f["mode"], "sl")
            self.assertEqual(len(f["sources"]), 3)  # uniquement C2, C3, C4

        # --- T3 : 2 colonnes, 8 lignes, Total CPN 1 sc, pas de Total général ---
        g3 = compiler_grille("3")
        self.assertEqual(g3["nb_colonnes"], 2)
        self.assertEqual(len(g3["entetes"]), 1)
        self.assertEqual(len(g3["lignes"]), 8)
        self.assertEqual(g3["lignes"][2][0]["texte"], "Total CPN 1")
        self.assertIn("total-row", g3["lignes"][2][0]["cls"])
        self.assertEqual(len(g3["saisissables"]), 7)
        self.assertEqual(len(g3["calculees"]), 1)
        f3 = g3["calculees"][("L3", "C2")]["formule"]
        self.assertEqual(f3["mode"], "sc")
        self.assertEqual(f3["sources"], [("L1", "C2"), ("L2", "C2")])
        self.assertEqual(len(g3["bloquees"]), 0)

        # --- T13a : 22 colonnes, 2 lignes d'en-tête imbriquées, blk exacts ---
        g13 = compiler_grille("13a")
        self.assertEqual(g13["nb_colonnes"], 22)
        self.assertEqual(len(g13["entetes"]), 2)
        ent1 = g13["entetes"][0]
        self.assertEqual(len(ent1), 13)  # Indicateurs + 9 tranches + F.E. + F.A. + Total
        self.assertEqual(ent1[0]["texte"], "Indicateurs")
        self.assertEqual(ent1[0]["rowspan"], 2)
        tranches = [c for c in ent1 if c["colspan"] == 2]
        self.assertEqual(len(tranches), 9)
        self.assertEqual(tranches[0]["texte"], "0-5 mois")
        self.assertEqual(tranches[-1]["texte"], "25 ans et +")
        for c in ent1[-3:]:
            self.assertEqual(c["rowspan"], 2)
            self.assertEqual(c["colspan"], 1)
        self.assertEqual([c["texte"] for c in ent1[-3:]], ["F.E.", "F.A.", "Total"])
        ent2 = g13["entetes"][1]
        self.assertEqual(len(ent2), 18)
        self.assertEqual([c["texte"] for c in ent2], ["M", "F"] * 9)

        self.assertEqual(len(g13["lignes"]), 7)
        self.assertEqual(len(g13["calculees"]), 6)
        self.assertEqual(len(g13["bloquees"]), 19)
        # Sur L1..L3 : 20 sources saisissables (C2..C21) ; sur L4..L6 : 18 sources (les 2 blk C2,C3 exclus).
        for r in (1, 2, 3):
            self.assertEqual(len(g13["calculees"][(f"L{r}", "C22")]["formule"]["sources"]), 20)
        for r in (4, 5, 6):
            self.assertIn((f"L{r}", "C2"), g13["bloquees"])
            self.assertIn((f"L{r}", "C3"), g13["bloquees"])
            self.assertIn((f"L{r}", "C22"), g13["calculees"])
            sources_r = g13["calculees"][(f"L{r}", "C22")]["formule"]["sources"]
            self.assertEqual(len(sources_r), 18)
            self.assertNotIn((f"L{r}", "C2"), sources_r)
            self.assertNotIn((f"L{r}", "C3"), sources_r)
        # Retard de croissance (L7) : Total C22 bloqué (pas calculé).
        self.assertIn(("L7", "C22"), g13["bloquees"])
        self.assertNotIn(("L7", "C22"), g13["calculees"])
        self.assertEqual(sum(1 for k in g13["saisissables"] if k[0] == "L7"), 8)

        # Invariants communs : clés uniques, ensembles disjoints, couverture de largeur.
        for g in (g1, g3, g13):
            cles = list(g["saisissables"].values())
            self.assertEqual(len(cles), len(set(cles)))
            s_saisie = set(g["saisissables"])
            self.assertFalse(s_saisie & set(g["calculees"]))
            self.assertFalse(s_saisie & set(g["bloquees"]))
            self.assertFalse(set(g["calculees"]) & set(g["bloquees"]))
            for lig in g["lignes"]:
                self.assertEqual(sum(c["colspan"] for c in lig), g["nb_colonnes"])
            # Aucune source de formule ne pointe vers une calculée ou une bloquée.
            for cell_calc in g["calculees"].values():
                for src in cell_calc["formule"]["sources"]:
                    self.assertIn(src, g["saisissables"])

    def test_validation_pivot_refuse_les_incoherences(self):
        from .grilles_sig import GRILLES_SIG, compiler_spec_pivot

        def expect_valueerror(mutateur):
            spec = copy.deepcopy(GRILLES_SIG["3"])
            mutateur(spec)
            with self.assertRaises(ValueError):
                compiler_spec_pivot(spec)

        # Chevauchement d'en-tête.
        expect_valueerror(lambda s: s["fusions"][0].update({"colspan": 2}))
        # Trou d'en-tête (colspan réduit sans cellule de remplacement).
        expect_valueerror(lambda s: s["fusions"].pop())
        # Clé de ligne dupliquée.
        expect_valueerror(lambda s: s["lignes"][1].update({"cle": s["lignes"][0]["cle"]}))
        # Colonne cible inconnue.
        expect_valueerror(lambda s: s["cellules_calculees"][0].update({"colonne": "inconnue"}))
        # Formule inconnue.
        expect_valueerror(lambda s: s["cellules_calculees"][0].update({"formule": "moyenne"}))
        # Case à la fois bloquée et calculée.
        expect_valueerror(lambda s: s["lignes"][2].update({"colonnes_bloquees": ["nombre"]}))
        # Service attribué manquant.
        expect_valueerror(lambda s: s.update({"services_attribues": []}))
        # Clé obligatoire absente.
        expect_valueerror(lambda s: s.pop("cellules_calculees"))
        # Plage de colonnes sl vide / inversée.
        spec_t1 = copy.deepcopy(GRILLES_SIG["1"])
        spec_t1["cellules_calculees"][0]["colonne_debut"] = "50_plus"
        spec_t1["cellules_calculees"][0]["colonne_fin"] = "0_4"
        with self.assertRaises(ValueError):
            compiler_spec_pivot(spec_t1)

        # Une formule dms/to/somme ne peut jamais pomper dans une cellule calculée.
        spec_ratio = {
            "code_tableau": "T-RATIO",
            "titre": "Test ratios",
            "section": "I",
            "services_attribues": ["MED-GEN"],
            "colonnes": [
                {"cle": "libelle", "libelle": "L", "position": 1},
                {"cle": "a", "libelle": "A", "position": 2},
                {"cle": "b", "libelle": "B", "position": 3},
            ],
            "fusions": [
                {"ligne": 1, "colonne": 1, "rowspan": 1, "colspan": 1, "texte": "L"},
                {"ligne": 1, "colonne": 2, "rowspan": 1, "colspan": 1, "texte": "A"},
                {"ligne": 1, "colonne": 3, "rowspan": 1, "colspan": 1, "texte": "B"},
            ],
            "lignes": [
                {"cle": "l1", "libelle": "Saisie", "type": "S"},
                {"cle": "l2", "libelle": "Sous-total", "type": "T"},
                {"cle": "l3", "libelle": "Ratio", "type": "T"},
            ],
            "cellules_calculees": [
                {"ligne": "l2", "colonne": "b", "formule": "somme",
                 "sources": [{"ligne": "l1", "colonne": "a"}, {"ligne": "l1", "colonne": "b"}]},
                {"ligne": "l3", "colonne": "b", "formule": "dms",
                 "sources": [{"ligne": "l1", "colonne": "a"}, {"ligne": "l2", "colonne": "b"}]},
            ],
        }
        with self.assertRaises(ValueError):
            compiler_spec_pivot(spec_ratio)

    def test_calculer_valeurs_exclut_blk_dms_to_et_jours_mois(self):
        from gestion import grilles_sig as mod

        # 1) T1 Pédiatrie : même si l'appelant fournit par erreur une valeur sur une case blk, elle est ignorée.
        valeurs = {
            ("L7", "C2"): Decimal("2"),
            ("L7", "C3"): Decimal("3"),
            ("L7", "C4"): Decimal("4"),
            ("L7", "C5"): Decimal("999"),  # case blk : doit être ignorée
            ("L7", "C8"): Decimal("888"),  # case blk : doit être ignorée
        }
        res = mod.calculer_valeurs("1", valeurs, jours_mois=31)
        self.assertEqual(res[("L7", "C9")], Decimal("9.00"))
        self.assertEqual(ValeurCelluleSIG.objects.count(), 0)  # jamais persisté

        # 2) dms et to via un mini-tableau injecté temporairement dans le cache moteur.
        mini = {
            "code_tableau": "TO-DMS",
            "titre": "Test DMS et TO",
            "section": "IV",
            "services_attribues": ["HOSP-MED"],
            "colonnes": [
                {"cle": "libelle", "libelle": "L", "position": 1},
                {"cle": "a", "libelle": "A", "position": 2},
                {"cle": "b", "libelle": "B", "position": 3},
            ],
            "fusions": [
                {"ligne": 1, "colonne": 1, "rowspan": 1, "colspan": 1, "texte": "L"},
                {"ligne": 1, "colonne": 2, "rowspan": 1, "colspan": 1, "texte": "A"},
                {"ligne": 1, "colonne": 3, "rowspan": 1, "colspan": 1, "texte": "B"},
            ],
            "lignes": [
                {"cle": "l1", "libelle": "Jours et sorties", "type": "S"},
                {"cle": "l2", "libelle": "DMS", "type": "T", "colonnes_bloquees": ["a"]},
                {"cle": "l3", "libelle": "TO", "type": "T", "colonnes_bloquees": ["a"]},
            ],
            "cellules_calculees": [
                {"ligne": "l2", "colonne": "b", "formule": "dms",
                 "sources": [{"ligne": "l1", "colonne": "a"}, {"ligne": "l1", "colonne": "b"}]},
                {"ligne": "l3", "colonne": "b", "formule": "to",
                 "sources": [{"ligne": "l1", "colonne": "a"}, {"ligne": "l1", "colonne": "b"}]},
            ],
        }
        compilee = mod.compiler_spec_pivot(mini)
        with patch.dict(mod._CACHE_COMPILE, {"TO-DMS": compilee}):
            v = {("L1", "C2"): Decimal("300"), ("L1", "C3"): Decimal("60")}
            r_defaut = mod.calculer_valeurs("TO-DMS", v)
            self.assertEqual(r_defaut[("L2", "C3")], Decimal("5.00"))   # DMS = 300 / 60
            self.assertEqual(r_defaut[("L3", "C3")], Decimal("16.67"))  # 300/(60*30)*100
            r_31 = mod.calculer_valeurs("TO-DMS", v, jours_mois=31)
            self.assertEqual(r_31[("L3", "C3")], Decimal("16.13"))      # 300/(60*31)*100
            # Dénominateur nul -> None (jamais de division par zéro ni valeur stockée).
            r_zero = mod.calculer_valeurs("TO-DMS", {("L1", "C2"): Decimal("10")}, jours_mois=28)
            self.assertIsNone(r_zero[("L2", "C3")])
            self.assertIsNone(r_zero[("L3", "C3")])

    # ---------------- 2. Cloisonnement UI et contrôle serveur GET/POST ----------------

    def test_liste_sig_cloisonnee_par_services_attribues(self):
        self.client.force_login(self.user_med)
        r = self.client.get(reverse("sig_tableaux"))
        self.assertEqual(r.status_code, 200)
        html = r.content.decode("utf-8")
        self.assertIn(">T1<", html)     # pilote attribué à MED-GEN
        self.assertNotIn(">T3<", html)  # T3 réservé à MATERNITE
        self.assertNotIn(">T13a<", html)
        self.assertLess(r.context["total_tableaux"], 88)
        self.assertFalse(r.context["vue_globale"])

        # PED est attribué à T1 (services_attribues multi-services) ET à T13a, mais pas à T3.
        self.client.force_login(self.user_ped)
        html_ped = self.client.get(reverse("sig_tableaux")).content.decode("utf-8")
        self.assertIn(">T1<", html_ped)
        self.assertIn(">T13a<", html_ped)
        self.assertNotIn(">T3<", html_ped)

        # MATERNITE ne voit pas T1 (non listé dans ses services_attribues) ni T13a.
        self.client.force_login(self.user_mat)
        html_mat = self.client.get(reverse("sig_tableaux")).content.decode("utf-8")
        self.assertIn(">T3<", html_mat)
        self.assertNotIn(">T1<", html_mat)
        self.assertNotIn(">T13a<", html_mat)

        # Le statisticien et l'admin voient les 88 tableaux mais seuls les pilotes ont un lien d'ouverture.
        self.client.force_login(self.user_stat)
        r_stat = self.client.get(reverse("sig_tableaux"))
        self.assertEqual(r_stat.context["total_tableaux"], 88)
        html_stat = r_stat.content.decode("utf-8")
        self.assertIn(">T1<", html_stat)
        self.assertIn(">T3<", html_stat)
        self.assertIn(">T13a<", html_stat)
        self.assertIn(">T82<", html_stat)
        self.assertIn(reverse("sig_tableau_detail", args=["1"]), html_stat)
        self.assertIn(reverse("sig_tableau_detail", args=["2"]), html_stat)
        self.assertIn(reverse("sig_tableau_detail", args=["33"]), html_stat)
        self.assertIn(reverse("sig_tableau_detail", args=["37"]), html_stat)
        self.assertIn(reverse("sig_tableau_detail", args=["38"]), html_stat)
        self.assertIn(reverse("sig_tableau_detail", args=["68"]), html_stat)
        for hors_pilote in ("36", "39", "82"):
            self.assertNotIn(reverse("sig_tableau_detail", args=[hors_pilote]), html_stat)
        self.assertIn("Non encore ouvert", html_stat)

    def test_get_detail_cloisonne_et_tableaux_non_pilotes_refuses(self):
        url_t1 = reverse("sig_tableau_detail", args=["1"])
        # Anonyme -> redirection connexion.
        self.assertEqual(self.client.get(url_t1).status_code, 302)

        # Compte MED-GEN : T1 OK, T3 / T13a / non-pilote -> 403, filtre autre service -> 403.
        self.client.force_login(self.user_med)
        r_ok = self.client.get(url_t1)
        self.assertEqual(r_ok.status_code, 200)
        self.assertTemplateUsed(r_ok, "gestion/sig_tableau.html")
        self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=["3"])).status_code, 403)
        self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=["13a"])).status_code, 403)
        self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=["34"])).status_code, 403)
        # T2 et T38 sont des pilotes de MED-GEN ; T37/T68 sont ouverts mais
        # attribués à DENTAIRE/MATERNITE, donc refusés à MED-GEN comme les non-pilotes.
        self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=["2"])).status_code, 200)
        self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=["38"])).status_code, 200)
        for hors_pilote in ("36", "37", "39", "68", "82"):
            self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=[hors_pilote])).status_code, 403)
        self.assertEqual(self.client.get(url_t1 + "?service=MATERNITE").status_code, 403)
        self.assertEqual(self.client.get(url_t1 + f"?service={self.maternite.pk}").status_code, 403)
        self.assertEqual(self.client.get(url_t1 + "?service=MED-GEN").status_code, 200)

        # PED ouvre T1 (attribué) et T13a, pas T3.
        self.client.force_login(self.user_ped)
        self.assertEqual(self.client.get(url_t1).status_code, 200)
        self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=["13a"])).status_code, 200)
        self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=["3"])).status_code, 403)

        # Statisticien / admin ouvrent tous les pilotes, mais pas les non-pilotes.
        for u in (self.user_stat, self.admin):
            self.client.force_login(u)
            for code in ("1", "2", "3", "13a", "33", "34", "35", "37", "38", "68"):
                self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=[code])).status_code, 200)
            for hors_pilote in ("36", "39", "82"):
                self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=[hors_pilote])).status_code, 403)

    def test_post_cloisonnement_verbes_http_et_csrf(self):
        url_save_t1 = reverse("sig_cellule_sauvegarder", args=["1"])
        # Anonyme : login_required en tête -> 302 (pas 405).
        self.assertEqual(self.client.get(url_save_t1).status_code, 302)
        self.assertEqual(self.client.post(url_save_t1, data={}, content_type="application/json").status_code, 302)

        self.client.force_login(self.user_med)
        # Utilisateur authentifié en GET -> 405.
        self.assertEqual(self.client.get(url_save_t1).status_code, 405)

        # POST cross-tableau -> 403.
        self.assertEqual(self._post_cellule(self.client, "3").status_code, 403)
        self.assertEqual(self._post_cellule(self.client, "13a").status_code, 403)
        self.assertEqual(self._post_cellule(self.client, "37").status_code, 403)
        self.assertEqual(self._post_cellule(self.client, "68").status_code, 403)
        # T2 est pilote de MED-GEN ; un tableau non pilote du même service reste refusé.
        for hors_pilote in ("36", "39", "82"):
            self.assertEqual(self._post_cellule(self.client, hors_pilote).status_code, 403)

        # POST cross-service explicite (code ou pk) -> 403 et rien en base.
        self.assertEqual(self._post_cellule(self.client, "1", service="MATERNITE").status_code, 403)
        self.assertEqual(self._post_cellule(self.client, "1", service=self.maternite.pk).status_code, 403)
        self.assertEqual(self._post_cellule(self.client, "1", service_id="MATERNITE").status_code, 403)
        self.assertEqual(ValeurCelluleSIG.objects.count(), 0)

        # Sans `service` explicite, le compte service est automatiquement verrouillé sur le sien.
        r_auto = self._post_cellule(self.client, "1")
        self.assertEqual(r_auto.status_code, 200)
        self.assertEqual(ValeurCelluleSIG.objects.get().service, self.med_gen)

        # JSON malformé -> 400.
        r_bad_json = self.client.post(
            url_save_t1, data="{invalide", content_type="application/json"
        )
        self.assertEqual(r_bad_json.status_code, 400)

        # CSRF strict : sans jeton 403, avec jeton 200.
        client_csrf = Client(enforce_csrf_checks=True)
        client_csrf.force_login(self.user_med)
        r_sans = client_csrf.post(
            url_save_t1,
            data=json.dumps({"ligne": "L2", "colonne": "C3", "valeur": "5", "annee": 2026, "mois": 5}),
            content_type="application/json",
        )
        self.assertEqual(r_sans.status_code, 403)
        r_page = client_csrf.get(url_save_t1.replace("/cellule/", "/"))
        self.assertEqual(r_page.status_code, 200)
        token = client_csrf.cookies["csrftoken"].value
        r_avec = client_csrf.post(
            url_save_t1,
            data=json.dumps({"ligne": "L2", "colonne": "C3", "valeur": "5", "annee": 2026, "mois": 5}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(r_avec.status_code, 200)

    # ---------------- 3. Persistance, blocages, arrondis et rendu HTML ----------------

    def test_persistance_par_periode_arrondi_format_et_totaux_non_stockes(self):
        self.client.force_login(self.user_med)
        # Valeur entière 100 : ne doit jamais être tronquée en "1".
        r100 = self._post_cellule(self.client, "1", ligne="L2", colonne="C2", valeur="100")
        self.assertEqual(r100.status_code, 200)
        j100 = r100.json()
        self.assertEqual(j100["valeur"], "100")
        self.assertEqual(j100["totaux"]["L2.C9"], "100")
        self.assertEqual(ValeurCelluleSIG.objects.get().valeur, Decimal("100.00"))

        # Aucune cellule calculée n'est enregistrée en base (uniquement C2).
        self.assertEqual(ValeurCelluleSIG.objects.count(), 1)
        self.assertFalse(ValeurCelluleSIG.objects.filter(colonne="C9").exists())

        # Mise à jour de la même clé métier : update_or_create -> toujours 1 ligne.
        r_arr = self._post_cellule(self.client, "1", ligne="L2", colonne="C2", valeur="10.256")
        self.assertEqual(r_arr.status_code, 200)
        self.assertEqual(r_arr.json()["valeur"], "10.26")
        self.assertEqual(ValeurCelluleSIG.objects.count(), 1)

        # Même case, mois différent -> nouvelle ligne distincte.
        self._post_cellule(self.client, "1", ligne="L2", colonne="C2", valeur="20.00", mois=6)
        self.assertEqual(ValeurCelluleSIG.objects.count(), 2)

        # Rechargement GET de la page en mai 2026 : valeur persistée visible dans l'input.
        r_get = self.client.get(reverse("sig_tableau_detail", args=["1"]), {"annee": 2026, "mois": 5})
        self.assertEqual(r_get.status_code, 200)
        self.assertContains(r_get, 'value="10.26"')
        # La page GET ne crée aucune valeur calculée en base.
        self.assertEqual(ValeurCelluleSIG.objects.count(), 2)

        # Valeur vide -> suppression de la ligne de la période uniquement.
        r_del = self._post_cellule(self.client, "1", ligne="L2", colonne="C2", valeur="", mois=5)
        self.assertEqual(r_del.status_code, 200)
        self.assertEqual(r_del.json()["valeur"], "")
        self.assertEqual(ValeurCelluleSIG.objects.count(), 1)
        self.assertEqual(ValeurCelluleSIG.objects.get().mois, 6)

    def test_saisie_interdite_sur_calculees_bloquees_et_inconnues(self):
        self.client.force_login(self.user_med)
        # T1 : Total de ligne (L2.C9), blk Pédiatrie (L7.C5, L7.C8), libellé (L1.C1), hors grille.
        for lig, col in (("L2", "C9"), ("L7", "C5"), ("L7", "C8"), ("L1", "C1"), ("L99", "C2"), ("L2", "C99")):
            r = self._post_cellule(self.client, "1", ligne=lig, colonne=col)
            self.assertEqual(r.status_code, 400, f"{lig}.{col} aurait dû être refusé")
        self.assertEqual(ValeurCelluleSIG.objects.count(), 0)

        # Statisticien : mêmes interdictions structurelles sur T3 et T13a.
        self.client.force_login(self.user_stat)
        for code, lig, col in (
            ("3", "L3", "C2"),    # Total CPN 1 (calculé sc)
            ("13a", "L1", "C22"), # Total ligne (calculé sl)
            ("13a", "L4", "C2"),  # blk 0-5 mois MAM
            ("13a", "L5", "C3"),  # blk 0-5 mois Surpoids
            ("13a", "L7", "C22"), # blk Total retard de croissance (pas une calculée !)
        ):
            r = self._post_cellule(self.client, code, ligne=lig, colonne=col, service="PED")
            self.assertEqual(r.status_code, 400, f"T{code} {lig}.{col} aurait dû être refusé")
        self.assertEqual(ValeurCelluleSIG.objects.count(), 0)

    def test_rendu_html_grille_fidele_sans_input_sur_calculees_ou_bloquees(self):
        self.client.force_login(self.user_ped)
        html13 = self.client.get(reverse("sig_tableau_detail", args=["13a"])).content.decode("utf-8")
        self.assertIn('rowspan="2"', html13)
        self.assertIn('colspan="2"', html13)
        self.assertRegex(html13, r'<td[^>]*data-bloque="L4\.C2"[^>]*>\s*</td>')
        self.assertRegex(html13, r'<td[^>]*data-bloque="L7\.C22"[^>]*>\s*</td>')
        self.assertRegex(html13, r'<td[^>]*data-total="L1\.C22"[^>]*>[^<]*</td>')
        # Exactement 122 inputs de saisie pour T13a (pas un de plus, pas un de moins).
        self.assertEqual(html13.count('class="form-control form-control-sm sig-input"'), 122)

        self.client.force_login(self.user_med)
        html1 = self.client.get(reverse("sig_tableau_detail", args=["1"])).content.decode("utf-8")
        self.assertIn('<tr class="cat-row">', html1)
        self.assertIn('colspan="9"', html1)
        self.assertEqual(html1.count('class="form-control form-control-sm sig-input"'), 264)

        # T3 en MATERNITE : 7 saisies, 1 calculée Total CPN 1, classe total-row.
        self.client.force_login(self.user_mat)
        html3 = self.client.get(reverse("sig_tableau_detail", args=["3"])).content.decode("utf-8")
        self.assertEqual(html3.count('class="form-control form-control-sm sig-input"'), 7)
        self.assertRegex(html3, r'<td[^>]*data-total="L3\.C2"[^>]*>[^<]*</td>')
        self.assertIn("total-row", html3)

    # ---------------- 4. Consolidation multi-services et correction statisticien ----------------

    def test_consolidation_isolation_service_et_correction_tracee(self):
        t1 = TableauSIG.objects.get(code="1")
        # 1) MED-GEN saisit 10 en L2.C3 (mois 5, 2026).
        self.client.force_login(self.user_med)
        r1 = self._post_cellule(self.client, "1", ligne="L2", colonne="C3", valeur="10")
        self.assertEqual(r1.status_code, 200)

        # 2) PED (attribué à T1) saisit 20 sur la même case et la même période.
        self.client.force_login(self.user_ped)
        r2 = self._post_cellule(self.client, "1", ligne="L2", colonne="C3", valeur="20")
        self.assertEqual(r2.status_code, 200)

        # 3) MATERNITE (non listé dans services_attribues de T1) ne peut pas écrire sur T1.
        self.client.force_login(self.user_mat)
        self.assertEqual(self._post_cellule(self.client, "1", ligne="L2", colonne="C3", valeur="99").status_code, 403)

        # 4) Le compte MED-GEN voit SA valeur (10), pas la consolidation (30) ni la valeur PED.
        self.client.force_login(self.user_med)
        r_med = self.client.get(reverse("sig_tableau_detail", args=["1"]), {"annee": 2026, "mois": 5})
        cell_l2c3 = next(
            c for c in r_med.context["grille"]["lignes"][1] if (c["ligne"], c["colonne"]) == ("L2", "C3")
        )
        self.assertEqual(cell_l2c3["valeur"], "10")
        # Et ses totaux calculés ne portent que sur son périmètre (L2.C9 = 10).
        c9_l2 = next(c for c in r_med.context["grille"]["lignes"][1] if c["type"] == "calcul" and c["colonne"] == "C9")
        self.assertEqual(c9_l2["valeur"], "10")
        # Même en tentant d'injecter service_filtre dans le POST, la réponse reste cloisonnée à MED-GEN.
        r_fuite = self._post_cellule(
            self.client, "1", ligne="L2", colonne="C2", valeur="1", service_filtre="PED"
        )
        self.assertEqual(r_fuite.status_code, 200)
        self.assertEqual(r_fuite.json()["consolide_tous_services"], r_fuite.json()["consolide"])

        # 5) Le statisticien voit la consolidation (30) sans filtre, avec le détail par service.
        self.client.force_login(self.user_stat)
        r_consol = self.client.get(reverse("sig_tableau_detail", args=["1"]), {"annee": 2026, "mois": 5})
        ligne2 = r_consol.context["grille"]["lignes"][1]
        c3 = next(c for c in ligne2 if (c["ligne"], c["colonne"]) == ("L2", "C3"))
        self.assertEqual(c3["valeur"], "30")
        self.assertEqual({d["service_code"] for d in c3["details"]}, {"MED-GEN", "PED"})

        # Le statisticien peut corriger le service MATERNITE (non attribué à la saisie directe) : droit global de correction.
        r_corr_mat = self._post_cellule(
            self.client, "1", ligne="L2", colonne="C3", valeur="5", service="MATERNITE"
        )
        self.assertEqual(r_corr_mat.status_code, 200)
        self.assertEqual(r_corr_mat.json()["consolide"], "35")  # 10 + 20 + 5 tous services
        self.assertEqual(len(r_corr_mat.json()["details"]), 3)

        # 6) Correction tracée du statisticien sur la donnée MED-GEN, filtrée sur MED-GEN.
        r_corr = self._post_cellule(
            self.client, "1", ligne="L2", colonne="C3", valeur="25",
            service="MED-GEN", service_filtre="MED-GEN"
        )
        self.assertEqual(r_corr.status_code, 200)
        j = r_corr.json()
        self.assertEqual(j["valeur"], "25")
        self.assertEqual(j["consolide"], "25")               # périmètre filtré MED-GEN
        self.assertEqual(j["consolide_tous_services"], "50") # consolidation tous services (25+20+5)
        self.assertEqual(j["totaux"]["L2.C9"], "26")         # total ligne L2 MED-GEN = C2 (1) + C3 (25)
        self.assertIn("stat_sig", j["trace"]["modifie_par"])
        self.assertTrue(j["trace"]["date_modification"])

        # Une seule ligne MED-GEN (mise à jour, pas doublon) et modifie_par = statisticien.
        qs_med = ValeurCelluleSIG.objects.filter(
            tableau=t1, service=self.med_gen, ligne="L2", colonne="C3", annee=2026, mois=5
        )
        self.assertEqual(qs_med.count(), 1)
        self.assertEqual(qs_med.get().valeur, Decimal("25.00"))
        self.assertEqual(qs_med.get().modifie_par, self.user_stat)

        # Journal d'audit HistoriqueOperation alimenté (qui, quoi, ancienne -> nouvelle valeur).
        logs = HistoriqueOperation.objects.filter(action="saisie_cellule_sig", acteur=self.user_stat)
        self.assertTrue(logs.exists())
        self.assertTrue(any("MED-GEN" in l.details and "25" in l.details for l in logs))

        # 7) Traçabilité visible au rechargement par le statisticien (filtre service) et par le service MED-GEN.
        r_stat_med = self.client.get(
            reverse("sig_tableau_detail", args=["1"]), {"annee": 2026, "mois": 5, "service": "MED-GEN"}
        )
        self.assertIn("stat_sig", r_stat_med.content.decode("utf-8"))

        self.client.force_login(self.user_med)
        r_apres = self.client.get(reverse("sig_tableau_detail", args=["1"]), {"annee": 2026, "mois": 5})
        self.assertIn('value="25"', r_apres.content.decode("utf-8"))
        self.assertIn("stat_sig", r_apres.context["trace"]["modifie_par"])

        # 8) Vue globale sans service cible et sans service de profil -> refus explicite 403 (pas de repli muet).
        self.client.force_login(self.user_stat)
        r_sans_cible = self._post_cellule(self.client, "1", service="")
        self.assertEqual(r_sans_cible.status_code, 403)


class GrillesT33T35EtLibellesTests(TestCase):
    """Mini-lot T33–T35 + surcharges de libellés (affichage uniquement)."""

    @classmethod
    def setUpTestData(cls):
        cls.med_gen = Service.objects.get(code="MED-GEN")
        cls.urgences = Service.objects.get(code="URGENCES")

    def setUp(self):
        User = get_user_model()
        self.user_med = User.objects.create_user(username="stat_t33_med", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=self.user_med, role=ProfilUtilisateur.Role.MEDECIN, service=self.med_gen
        )
        self.user_stat = User.objects.create_user(username="stat_t33_stat", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=self.user_stat, role=ProfilUtilisateur.Role.STATISTICIEN, service=None
        )

    def test_t33_t34_t35_structure_et_calcul(self):
        from .grilles_sig import (
            GRILLES_SIG, PILOTES_SIG, calculer_valeurs, compiler_grille, compiler_spec_pivot,
        )

        self.assertTrue({"33", "34", "35", "37", "38", "68"}.issubset(set(PILOTES_SIG)))
        self.assertNotIn("36", PILOTES_SIG)
        self.assertNotIn("82", PILOTES_SIG)
        # Toutes les grilles activées compilent sans assouplissement du moteur.
        for code in PILOTES_SIG:
            compiler_spec_pivot(GRILLES_SIG[code])
            self.assertIsNotNone(compiler_grille(code))

        # T33 : 9 colonnes, 4 syndromes, Total et Référés saisis (non calculés).
        g33 = compiler_grille("33")
        self.assertEqual(g33["nb_colonnes"], 9)
        self.assertEqual(g33["nb_lignes"], 4)
        self.assertEqual(len(g33["saisissables"]), 32)
        self.assertEqual(len(g33["calculees"]), 0)
        self.assertEqual(g33["services_attribues"], ["MED-GEN"])

        # T34 : 8 colonnes, 3 rubriques « survivants », aucun total inventé.
        g34 = compiler_grille("34")
        self.assertEqual(g34["nb_colonnes"], 8)
        self.assertEqual(g34["nb_lignes"], 3)
        self.assertEqual(len(g34["saisissables"]), 21)
        self.assertEqual(len(g34["calculees"]), 0)
        self.assertEqual(g34["services_attribues"], ["URGENCES"])

        # T35 : 19 colonnes, en-tête 2 niveaux M/F, 10 familles + 71 rubriques CIM,
        # 2 totaux calculés par rubrique (71 × 2 = 142), cas référés saisis.
        g35 = compiler_grille("35")
        self.assertEqual(g35["nb_colonnes"], 19)
        self.assertEqual(g35["nb_lignes_entete"], 2)
        self.assertEqual(g35["nb_lignes"], 81)
        self.assertEqual(len(g35["saisissables"]), 1136)
        self.assertEqual(len(g35["calculees"]), 142)
        self.assertEqual(g35["services_attribues"], ["MED-GEN"])
        self.assertEqual([c["texte"] for c in g35["entetes"][1]], ["M", "F"] * 9)
        sommes = calculer_valeurs("35", {
            ("L2", "C2"): Decimal("2"), ("L2", "C3"): Decimal("3"),
            ("L2", "C4"): Decimal("1"), ("L2", "C16"): Decimal("99"),  # Total M ignoré
            ("L2", "C18"): Decimal("5"),  # Référés M hors total
        })
        self.assertEqual(sommes[("L2", "C16")], Decimal("3.00"))  # M : 2 + 1
        self.assertEqual(sommes[("L2", "C17")], Decimal("3.00"))  # F : 3

    def test_surcharges_affichage_sans_mutation_du_pivot(self):
        from .grilles_sig import GRILLES_SIG, calculer_valeurs, compiler_grille
        from .models import SurchargeLibelleSIG
        from .services.sig_libelles import appliquer_surcharges_libelles

        avant_t35 = copy.deepcopy(GRILLES_SIG["35"])
        avant_t33 = copy.deepcopy(GRILLES_SIG["33"])
        cle_coords_avant = dict(compiler_grille("35")["cle_coords"])

        surcharges = [
            ("35", "titre_complet", "",
             "Tableau 35 : Maladies non infectieuses (ventilation M/F)"),
            ("35", "colonne", "libelle", "Code CIM / Maladie"),
            ("35", "note", "", "Note personnalisée pour le service médical."),
            ("33", "colonne", "0_28j", "0-28 jours"),
            ("33", "colonne", "total", "Total (reporté)"),
        ]
        creees = []
        for code, cible, cle, texte in surcharges:
            creees.append(SurchargeLibelleSIG.objects.create(
                code_tableau=code, cible=cible, cle_element=cle,
                libelle_personnalise=texte, actif=True, modifie_par=self.user_stat,
            ))

        sur_t35 = appliquer_surcharges_libelles("35", GRILLES_SIG["35"])
        self.assertEqual(sur_t35["titre_complet"], surcharges[0][3])
        self.assertEqual(sur_t35["note"], surcharges[2][3])
        self.assertEqual(sur_t35["colonnes"][0]["libelle"], "Code CIM / Maladie")
        self.assertEqual(sur_t35["fusions"][0]["texte"], "Code CIM / Maladie")
        # Le cache et le moteur restent strictement inchangés.
        self.assertEqual(GRILLES_SIG["35"], avant_t35)
        self.assertEqual(compiler_grille("35")["cle_coords"], cle_coords_avant)
        self.assertEqual(calculer_valeurs("35", {("L2", "C2"): Decimal("2")})[("L2", "C16")], Decimal("2.00"))

        sur_t33 = appliquer_surcharges_libelles("33", GRILLES_SIG["33"])
        self.assertEqual(sur_t33["fusions"][1]["texte"], "0-28 jours")
        self.assertEqual(sur_t33["fusions"][7]["texte"], "Total (reporté)")
        self.assertEqual(GRILLES_SIG["33"], avant_t33)

        # Désactivation : retour immédiat au libellé officiel, historique conservé.
        SurchargeLibelleSIG.objects.filter(code_tableau="35").update(actif=False)
        sur_t35_off = appliquer_surcharges_libelles("35", GRILLES_SIG["35"])
        self.assertEqual(sur_t35_off["titre_complet"], avant_t35["titre_complet"])
        self.assertEqual(sur_t35_off["fusions"][0]["texte"], "CIM / Maladies")
        self.assertEqual(SurchargeLibelleSIG.objects.count(), len(surcharges))

    def test_seed_dry_run_et_acces_edition_libelles(self):
        from .models import SurchargeLibelleSIG

        sortie = io.StringIO()
        call_command("seed_libelles_sig", stdout=sortie)
        self.assertIn("[dry-run]", sortie.getvalue())
        self.assertIn("T35 / colonne / libelle", sortie.getvalue())
        self.assertEqual(SurchargeLibelleSIG.objects.count(), 0)

        for code in ("33", "34", "35"):
            self.client.force_login(self.user_stat)
            rep = self.client.get(reverse("sig_libelles_edit", args=[code]))
            self.assertEqual(rep.status_code, 200)
            self.assertEqual(rep.context["code"], code)
            self.client.force_login(self.user_med)
            self.assertEqual(
                self.client.get(reverse("sig_libelles_edit", args=[code])).status_code, 403
            )

    def test_detail_rendu_cloisonne_et_surcharge_visible(self):
        from .grilles_sig import compiler_grille
        from .models import SurchargeLibelleSIG

        self.client.force_login(self.user_med)
        for code in ("33", "35"):
            rep = self.client.get(reverse("sig_tableau_detail", args=[code]))
            self.assertEqual(rep.status_code, 200)
            html = rep.content.decode("utf-8")
            self.assertEqual(
                html.count('class="form-control form-control-sm sig-input"'),
                len(compiler_grille(code)["saisissables"]),
            )
        self.assertEqual(
            self.client.get(reverse("sig_tableau_detail", args=["34"])).status_code, 403
        )

        from gestion.donnees_hmd import synchroniser_services_hmd
        synchroniser_services_hmd()
        user_urg = get_user_model().objects.create_user(username="stat_t33_urg", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=user_urg, role=ProfilUtilisateur.Role.MEDECIN,
            service=Service.objects.get(code="URGENCES"),
        )
        self.client.force_login(user_urg)
        rep34 = self.client.get(reverse("sig_tableau_detail", args=["34"]))
        self.assertEqual(rep34.status_code, 200)
        self.assertEqual(
            rep34.content.decode("utf-8").count('class="form-control form-control-sm sig-input"'),
            len(compiler_grille("34")["saisissables"]),
        )
        self.assertEqual(
            self.client.get(reverse("sig_tableau_detail", args=["33"])).status_code, 403
        )

        # Surcharge active : visible dans le rendu du statisticien sans altérer le pivot.
        SurchargeLibelleSIG.objects.create(
            code_tableau="35", cible="titre_complet", cle_element="",
            libelle_personnalise="Titre personnalisé T35", actif=True,
            modifie_par=self.user_stat,
        )
        self.client.force_login(self.user_stat)
        rep35 = self.client.get(reverse("sig_tableau_detail", args=["35"]))
        self.assertEqual(rep35.status_code, 200)
        self.assertContains(rep35, "Titre personnalisé T35")


class AjoutsStructurauxSIGTests(TestCase):
    """Colonnes et lignes personnalisées ordonnées, sans décalage des saisies."""

    @classmethod
    def setUpTestData(cls):
        cls.med_gen = Service.objects.get(code="MED-GEN")

    def setUp(self):
        User = get_user_model()
        self.user_med = User.objects.create_user(username="struct_med", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=self.user_med, role=ProfilUtilisateur.Role.MEDECIN, service=self.med_gen
        )
        self.user_stat = User.objects.create_user(username="struct_stat", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=self.user_stat, role=ProfilUtilisateur.Role.STATISTICIEN, service=None
        )
        self.json_avant = open(
            os.path.join(os.path.dirname(__file__), "data", "grilles_sig_pilotes.json"),
            "rb",
        ).read()

    def _post_cellule(self, code, **payload):
        donnees = {"annee": 2026, "mois": 5}
        donnees.update(payload)
        return self.client.post(
            reverse("sig_cellule_sauvegarder", args=[code]),
            data=json.dumps(donnees),
            content_type="application/json",
        )

    def _ajouter(self, code, genre, cle, libelle, position="fin", reference="", **extra):
        donnees = {
            "action": "ajouter", "genre": genre, "cle": cle, "libelle": libelle,
            "type": extra.pop("type", "saisie"),
            "position": position, "reference": reference,
        }
        donnees.update(extra)
        return self.client.post(reverse("sig_structure_edit", args=[code]), donnees)

    def test_insertion_au_milieu_sans_decalage_des_saisies(self):
        from .grilles_sig import GRILLES_SIG, compiler_grille
        from .models import AjoutColonneSIG, AjoutLigneSIG
        from .services.sig_grille_perso import construire_spec_effective

        avant = copy.deepcopy(GRILLES_SIG["1"])
        coords_avant = dict(compiler_grille("1")["cle_coords"])
        cle_a = "medecine_generale_r1__0_4"
        cle_b = "medecine_generale_r1__5_9"
        cle_total = "medecine_generale_r1__total"

        self.client.force_login(self.user_med)
        self.assertEqual(self._post_cellule("1", cle=cle_a, valeur="7").status_code, 200)
        self.assertEqual(self._post_cellule("1", cle=cle_b, valeur="11").status_code, 200)
        rep = self._post_cellule("1", cle=cle_a, valeur="7")
        self.assertEqual(rep.json()["totaux_par_cle"][cle_total], "18")

        self.client.force_login(self.user_stat)
        # Colonne insérée entre 0-4 et 5-9 ; ligne insérée au milieu du corps.
        self.assertEqual(
            self._ajouter("1", "colonne", "col_perso", "Observation", "avant", "5_9").status_code, 302
        )
        self.assertEqual(
            self._ajouter("1", "ligne", "lig_perso", "Rubrique perso", "apres", "medecine_generale_r1").status_code,
            302,
        )
        contexte = construire_spec_effective("1")
        cles_colonnes = [c["cle"] for c in contexte["spec"]["colonnes"]]
        self.assertLess(cles_colonnes.index("0_4"), cles_colonnes.index("col_perso"))
        self.assertLess(cles_colonnes.index("col_perso"), cles_colonnes.index("5_9"))
        # Les coordonnées de 5_9 ont été décalées, mais la clé logique est inchangée.
        self.assertNotEqual(contexte["coord_par_cle"][cle_b], ("L2", "C3"))

        self.client.force_login(self.user_med)
        html = self.client.get(reverse("sig_tableau_detail", args=["1"]), {"annee": 2026, "mois": 5}).content.decode("utf-8")
        self.assertRegex(html, r'<input[^>]*value="7"[^>]*data-cle="' + cle_a + r'"')
        self.assertRegex(html, r'<input[^>]*value="11"[^>]*data-cle="' + cle_b + r'"')
        rep_new = self._post_cellule("1", cle="medecine_generale_r1__col_perso", valeur="5")
        self.assertEqual(rep_new.status_code, 200)
        self.assertEqual(rep_new.json()["totaux_par_cle"][cle_total], "23")

        # Désactivation : les valeurs initiales restent intactes et le total revient à 18.
        col = AjoutColonneSIG.objects.get(code_tableau="1", cle="col_perso")
        lig = AjoutLigneSIG.objects.get(code_tableau="1", cle="lig_perso")
        for objet in (col, lig):
            self.client.force_login(self.user_stat)
            self.assertEqual(
                self.client.post(reverse("sig_structure_edit", args=["1"]), {
                    "action": "desactiver", "genre": "colonne" if objet == col else "ligne",
                    "pk": objet.pk,
                }).status_code,
                302,
            )
        self.client.force_login(self.user_med)
        rep_off = self._post_cellule("1", cle=cle_a, valeur="7")
        self.assertEqual(rep_off.json()["totaux_par_cle"][cle_total], "18")
        self.assertEqual(rep_off.json()["valeur_affichee"], "7")
        html_off = self.client.get(reverse("sig_tableau_detail", args=["1"]), {"annee": 2026, "mois": 5}).content.decode("utf-8")
        self.assertRegex(html_off, r'<input[^>]*value="11"[^>]*data-cle="' + cle_b + r'"')

        # Pivot de référence et fichier JSON strictement inchangés.
        self.assertEqual(GRILLES_SIG["1"], avant)
        self.assertEqual(compiler_grille("1")["cle_coords"], coords_avant)
        self.assertEqual(
            open(os.path.join(os.path.dirname(__file__), "data", "grilles_sig_pilotes.json"), "rb").read(),
            self.json_avant,
        )

    def test_coherence_multi_entetes_types_et_collisions_rejetees(self):
        from .grilles_sig import GRILLES_SIG, compiler_spec_pivot, valider_spec_pivot
        from .services.sig_grille_perso import construire_spec_effective

        avant_35 = copy.deepcopy(GRILLES_SIG["35"])
        avant_3 = copy.deepcopy(GRILLES_SIG["3"])
        self.client.force_login(self.user_stat)
        # T35 : en-têtes M/F sur 2 niveaux, insertion au milieu d'une colonne M.
        self.assertEqual(
            self._ajouter("35", "colonne", "col_suivi", "Suivi", "avant", "5_9_m").status_code, 302
        )
        self.assertEqual(
            self._ajouter("35", "ligne", "sec_perso", "Section ajoutée", "debut", "", type="section", inclure_dans_totaux="").status_code,
            302,
        )
        contexte = construire_spec_effective("35")
        spec = contexte["spec"]
        valider_spec_pivot(spec)
        grille = compiler_spec_pivot(spec)
        self.assertEqual(grille["nb_colonnes"], len(spec["colonnes"]))
        self.assertEqual(grille["nb_lignes_entete"], 2)
        # Couverture rectangulaire complète des fusions d'en-tête (aucun trou / chevauchement).
        occ = set()
        for f in spec["fusions"]:
            for dr in range(f["rowspan"]):
                for dc in range(f["colspan"]):
                    case = (f["ligne"] + dr, f["colonne"] + dc)
                    self.assertNotIn(case, occ)
                    occ.add(case)
        self.assertEqual(
            occ,
            {(r, c) for r in range(1, grille["nb_lignes_entete"] + 1) for c in range(1, grille["nb_colonnes"] + 1)},
        )

        # Clé collisionnant avec le pivot : refus sans création.
        avant_col = contexte["spec"]["colonnes"]
        self.assertEqual(self._ajouter("35", "colonne", "libelle", "Doublon").status_code, 302)
        from .models import AjoutColonneSIG
        self.assertFalse(AjoutColonneSIG.objects.filter(code_tableau="35", cle="libelle").exists())
        self.assertEqual(construire_spec_effective("35")["spec"]["colonnes"], avant_col)

        # Types calcul / bloque / total / inclure_dans_totaux=False compilent tous.
        from .models import AjoutLigneSIG
        AjoutLigneSIG.objects.create(
            code_tableau="3", cle="lig_calcul", libelle="Sous-total perso",
            type="calcul", ordre=2, inclure_dans_totaux=False, actif=True,
        )
        AjoutColonneSIG.objects.create(
            code_tableau="3", cle="col_bloque", libelle="Bloqué",
            type="bloque", ordre=2, inclure_dans_totaux=False, actif=True,
        )
        contexte3 = construire_spec_effective("3")
        valider_spec_pivot(contexte3["spec"])
        grille3 = compiler_spec_pivot(contexte3["spec"])
        self.assertTrue(grille3["calculees"])
        self.assertEqual(GRILLES_SIG["35"], avant_35)
        self.assertEqual(GRILLES_SIG["3"], avant_3)

    def test_ui_statisticien_permissions_et_positionnement(self):
        from .models import AjoutColonneSIG

        self.client.force_login(self.user_med)
        self.assertEqual(self.client.get(reverse("sig_structure_edit", args=["1"])).status_code, 403)
        self.assertEqual(self._ajouter("1", "colonne", "col_x", "X").status_code, 403)

        self.client.force_login(self.user_stat)
        rep = self.client.get(reverse("sig_structure_edit", args=["1"]))
        self.assertEqual(rep.status_code, 200)
        self.assertContains(rep, "col_observation")
        self.assertEqual(self.client.get(reverse("sig_structure_edit", args=["82"])).status_code, 404)

        self.assertEqual(self._ajouter("1", "colonne", "col_a", "A", "avant", "10_14").status_code, 302)
        col = AjoutColonneSIG.objects.get(code_tableau="1", cle="col_a")
        self.assertEqual(
            self.client.post(reverse("sig_structure_edit", args=["1"]), {
                "action": "positionner", "genre": "colonne", "pk": col.pk,
                "position": "apres", "reference": "0_4",
            }).status_code, 302,
        )
        from .services.sig_grille_perso import construire_spec_effective
        cles = [c["cle"] for c in construire_spec_effective("1")["spec"]["colonnes"]]
        self.assertLess(cles.index("0_4"), cles.index("col_a"))
        self.assertLess(cles.index("col_a"), cles.index("5_9"))
        self.assertEqual(
            self.client.post(reverse("sig_structure_edit", args=["1"]), {
                "action": "modifier", "genre": "colonne", "pk": col.pk,
                "libelle": "A modifiée", "type": "calcul", "inclure_dans_totaux": "",
            }).status_code, 302,
        )
        col.refresh_from_db()
        self.assertEqual(col.libelle, "A modifiée")
        self.assertEqual(col.type, "calcul")
        self.assertFalse(col.inclure_dans_totaux)
        self.assertEqual(
            self.client.post(reverse("sig_structure_edit", args=["1"]), {
                "action": "supprimer", "genre": "colonne", "pk": col.pk,
            }).status_code, 302,
        )
        self.assertFalse(AjoutColonneSIG.objects.filter(pk=col.pk).exists())

    def test_non_regression_pilotes_t37_t38_t68_et_exclusions_restantes(self):
        from .grilles_sig import GRILLES_SIG, PILOTES_SIG, calculer_valeurs, compiler_grille
        from .models import TableauSIG
        from .services.sig_grille_perso import (
            calculer_totaux_effectifs, cle_cellule, construire_spec_effective,
        )
        from .views import _totaux_grille_effective

        self.assertTrue(
            {"1", "3", "13a", "31", "32", "33", "34", "35", "37", "38", "68"}.issubset(set(PILOTES_SIG))
        )
        for code in ("36", "39", "82"):
            self.assertNotIn(code, PILOTES_SIG)
            self.assertIsNone(construire_spec_effective(code))
        self.assertIsNotNone(construire_spec_effective("37"))
        self.assertIsNotNone(construire_spec_effective("38"))
        self.assertIsNotNone(construire_spec_effective("68"))
        self.client.force_login(self.user_stat)
        for code in ("37", "38", "68"):
            self.assertEqual(self.client.get(reverse("sig_structure_edit", args=[code])).status_code, 200)
        for code in ("36", "39", "82"):
            self.assertEqual(self.client.get(reverse("sig_structure_edit", args=[code])).status_code, 404)

        for code in PILOTES_SIG:
            contexte = construire_spec_effective(code)
            self.assertFalse(contexte["a_ajouts"])
            grille = compiler_grille(code)
            self.assertEqual(contexte["grille"]["saisissables"], grille["saisissables"])
            valeurs = {coord: Decimal("3") for coord in grille["saisissables"]}
            par_cle = {contexte["cle_par_coord"][coord]: val for coord, val in valeurs.items()}
            attendu = calculer_valeurs(code, valeurs)
            obtenu = _totaux_grille_effective(contexte, par_cle, jours_mois=30)
            for coord, cell in grille["calculees"].items():
                cle = cle_cellule(cell["cle_ligne"], cell["cle_colonne"])
                self.assertEqual(obtenu.get(cle), attendu.get(coord), f"T{code} / {coord}")
            if grille["calculees"]:
                self.assertEqual(
                    calculer_totaux_effectifs(contexte["grille"], par_cle, jours_mois=30),
                    obtenu,
                )


class GrillesT37T68Tests(TestCase):
    """Activation ciblée de T37 (cabinet dentaire) et T68 (décès maternel/néonatal).

    Ces deux tableaux servaient de bornes de pages lors de la préparation OCR
    (`RECOUPEMENT_OCR.md`) ; leur structure HTML officielle est complète et
    validée par le moteur pivot inchangé.
    """

    @classmethod
    def setUpTestData(cls):
        cls.dentaire = Service.objects.get(code="DENTAIRE")
        cls.maternite = Service.objects.get(code="MATERNITE")

    def setUp(self):
        User = get_user_model()
        self.user_dent = User.objects.create_user(username="sig_t37_dent", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=self.user_dent, role=ProfilUtilisateur.Role.MEDECIN, service=self.dentaire
        )
        self.user_mat = User.objects.create_user(username="sig_t68_mat", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=self.user_mat, role=ProfilUtilisateur.Role.MEDECIN, service=self.maternite
        )
        self.user_stat = User.objects.create_user(username="sig_t37_t68_stat", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=self.user_stat, role=ProfilUtilisateur.Role.STATISTICIEN, service=None
        )

    @staticmethod
    def _post_cellule(client, code, ligne=None, colonne=None, valeur="4"):
        from .grilles_sig import compiler_grille

        grille = compiler_grille(code)
        coord = next(iter(grille["saisissables"])) if grille else ("L2", "C2")
        return client.post(
            reverse("sig_cellule_sauvegarder", args=[code]),
            data=json.dumps({
                "ligne": ligne or coord[0],
                "colonne": colonne or coord[1],
                "valeur": valeur,
                "annee": 2026,
                "mois": 5,
            }),
            content_type="application/json",
        )

    def test_t37_structure_fidele_au_formulaire_dentaire(self):
        from .grilles_sig import calculer_valeurs, compiler_grille

        g = compiler_grille("37")
        self.assertEqual(g["nb_colonnes"], 12)  # colonne pivot « Type d'acte » + 11 actes
        self.assertEqual(g["nb_lignes"], 1)
        self.assertEqual(len(g["saisissables"]), 11)
        self.assertEqual(len(g["calculees"]), 0)
        self.assertEqual(len(g["bloquees"]), 0)
        self.assertEqual(g["services_attribues"], ["DENTAIRE"])
        self.assertEqual(
            [h["texte"] for h in g["entetes"][0]],
            ["Type d'acte", "OP", "Détart", "OC", "TR", "TP", "Extraction",
             "TC", "Prothèse", "ODF", "Fluor", "Autres"],
        )
        # Aucun total inventé : le calcul ne renvoie aucune cellule.
        self.assertEqual(
            calculer_valeurs("37", {coord: Decimal("2") for coord in g["saisissables"]}),
            {},
        )

    def test_t68_structure_blocages_et_total_maternel(self):
        from .grilles_sig import calculer_valeurs, compiler_grille

        g = compiler_grille("68")
        self.assertEqual(g["nb_colonnes"], 7)
        self.assertEqual(g["nb_lignes"], 3)
        self.assertEqual(len(g["saisissables"]), 7)
        self.assertEqual(len(g["calculees"]), 1)
        self.assertEqual(len(g["bloquees"]), 10)
        self.assertEqual(g["services_attribues"], ["MATERNITE"])
        self.assertEqual(
            [h["texte"] for h in g["entetes"][0]],
            ["Indicateurs", "8-14", "15-19", "20-24", "25-49", "50+", "TOTAL"],
        )
        self.assertIn(("L1", "C7"), g["calculees"])
        for ligne in ("L2", "L3"):
            for col in ("C2", "C3", "C4", "C5", "C6"):
                self.assertIn((ligne, col), g["bloquees"])
            self.assertIn((ligne, "C7"), g["saisissables"])
        # TOTAL maternel = somme des 5 tranches d'âge disjointes.
        r = calculer_valeurs("68", {
            ("L1", "C2"): Decimal("2"), ("L1", "C3"): Decimal("3"),
            ("L1", "C4"): Decimal("1"), ("L1", "C5"): Decimal("4"),
            ("L1", "C6"): Decimal("1"),
        })
        self.assertEqual(r[("L1", "C7")], Decimal("11"))

    def test_cloisonnement_services_t37_t68(self):
        # DENTAIRE : T37 ouvert, T68 et non-pilotes refusés en GET comme en POST.
        self.client.force_login(self.user_dent)
        self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=["37"])).status_code, 200)
        self.assertEqual(self._post_cellule(self.client, "37").status_code, 200)
        for code in ("68", "38", "36", "82"):
            self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=[code])).status_code, 403)
            self.assertEqual(self._post_cellule(self.client, code).status_code, 403)

        # MATERNITE : T68 ouvert, T37/T38 et non-pilotes refusés.
        self.client.force_login(self.user_mat)
        self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=["68"])).status_code, 200)
        self.assertEqual(
            self._post_cellule(self.client, "68", ligne="L2", colonne="C7").status_code,
            200,
        )
        for code in ("37", "38", "36", "82"):
            self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=[code])).status_code, 403)
            self.assertEqual(self._post_cellule(self.client, code).status_code, 403)

        # Statisticien : vue globale sur les tableaux actifs, hors périmètre refusé.
        self.client.force_login(self.user_stat)
        for code in ("37", "38", "68"):
            self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=[code])).status_code, 200)
        self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=["82"])).status_code, 403)


class GrillesT38Tests(TestCase):
    """Activation ciblée de T38 (prise en charge de malades diabétiques).

    Structure PDF P31 (9 lignes × 2 colonnes) retenue après audit T36/T38 ;
    le HTML condense ces 9 rubriques en 5 lignes et T36 reste exclu dans
    attente d'arbitrage DIIS sur son libellé tronqué « Nombre de D ».
    """

    @classmethod
    def setUpTestData(cls):
        cls.med_gen = Service.objects.get(code="MED-GEN")
        cls.dentaire = Service.objects.get(code="DENTAIRE")

    def setUp(self):
        User = get_user_model()
        self.user_med = User.objects.create_user(username="sig_t38_med", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=self.user_med, role=ProfilUtilisateur.Role.MEDECIN, service=self.med_gen
        )
        self.user_dent = User.objects.create_user(username="sig_t38_dent", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=self.user_dent, role=ProfilUtilisateur.Role.MEDECIN, service=self.dentaire
        )
        self.user_stat = User.objects.create_user(username="sig_t38_stat", password="SigTest!2026")
        ProfilUtilisateur.objects.create(
            user=self.user_stat, role=ProfilUtilisateur.Role.STATISTICIEN, service=None
        )

    @staticmethod
    def _post_cellule(client, ligne="L1", colonne="C2", valeur="4", **extra):
        payload = {
            "ligne": ligne, "colonne": colonne, "valeur": valeur,
            "annee": 2026, "mois": 5,
        }
        payload.update(extra)
        return client.post(
            reverse("sig_cellule_sauvegarder", args=["38"]),
            data=json.dumps(payload),
            content_type="application/json",
        )

    def test_t38_structure_pdf_9_lignes_2_colonnes(self):
        from .grilles_sig import calculer_valeurs, compiler_grille

        g = compiler_grille("38")
        self.assertEqual(g["nb_colonnes"], 2)
        self.assertEqual(g["nb_lignes"], 9)
        self.assertEqual(len(g["saisissables"]), 9)
        self.assertEqual(len(g["calculees"]), 0)
        self.assertEqual(len(g["bloquees"]), 0)
        self.assertEqual(g["services_attribues"], ["MED-GEN"])
        self.assertEqual([h["texte"] for h in g["entetes"][0]], ["Indicateurs", "Nombre"])
        self.assertEqual(
            [c["texte"] for lig in g["lignes"] for c in lig
             if isinstance(c, dict) and c.get("sous_type") == "ligne"],
            [
                "Cas de diabète de type 1",
                "Cas de diabète de type 2",
                "Diabétiques atteints d'HTA",
                "Diabétiques obèses",
                "Cas de diabète hospitalisés pour pied diabétique",
                "Cas de diabète hospitalisés pour Coma Acidocétosique",
                "Cas de diabète hospitalisés pour Coma Hypoglycémique",
                "Cas de diabète hospitalisés pour Accident Cardio Vasculaire",
                "Cas de diabète hospitalisés pour Coronaropathie",
            ],
        )
        # Aucune ligne Total, aucune formule : le moteur ne calcule rien.
        self.assertEqual(
            calculer_valeurs("38", {coord: Decimal("3") for coord in g["saisissables"]}),
            {},
        )

    def test_cloisonnement_services_t38_get_et_post(self):
        from .models import ValeurCelluleSIG

        # MED-GEN : T38 ouvert en lecture et en écriture, enregistré sur son service.
        self.client.force_login(self.user_med)
        self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=["38"])).status_code, 200)
        self.assertEqual(self._post_cellule(self.client).status_code, 200)
        val = ValeurCelluleSIG.objects.get()
        self.assertEqual(val.service, self.med_gen)
        self.assertEqual(val.valeur, Decimal("4"))
        # T36 reste exclu (arbitrage DIIS) ; T37/T68 et hors périmètre refusés.
        for code in ("36", "37", "68", "82"):
            self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=[code])).status_code, 403)

        # DENTAIRE : T37 ouvert, T38 refusé en GET comme en POST.
        self.client.force_login(self.user_dent)
        self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=["37"])).status_code, 200)
        self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=["38"])).status_code, 403)
        self.assertEqual(self._post_cellule(self.client).status_code, 403)
        self.assertEqual(ValeurCelluleSIG.objects.count(), 1)

        # Statisticien : vue globale, saisie autorisée avec service cible explicite
        # (refus explicite sans cible, conformément à la règle transversale SIG).
        self.client.force_login(self.user_stat)
        self.assertEqual(self.client.get(reverse("sig_tableau_detail", args=["38"])).status_code, 200)
        self.assertEqual(self._post_cellule(self.client, service="").status_code, 403)
        r_stat = self._post_cellule(
            self.client, ligne="L2", valeur="7", service="MED-GEN"
        )
        self.assertEqual(r_stat.status_code, 200)
        self.assertIn("sig_t38_stat", r_stat.json()["trace"]["modifie_par"])
        self.assertEqual(
            ValeurCelluleSIG.objects.filter(service=self.med_gen).count(), 2
        )
        # Correction de la même cellule sans doublon.
        self.assertEqual(
            self._post_cellule(self.client, valeur="9", service="MED-GEN").status_code, 200
        )
        self.assertEqual(ValeurCelluleSIG.objects.filter(service=self.med_gen).count(), 2)


