import uuid
from pathlib import Path

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.templatetags.static import static
from django.utils import timezone

from .crypto_codes import chiffrer_code, dechiffrer_code
from .permissions import AnimationConnexion, CapaciteCode
from .securite_admin import normaliser_secret


# Images de repli (fallback) servies depuis STATIC quand l'administrateur n'a rien téléversé.
IMAGES_PAR_DEFAUT = {
    "banniere_connexion": "images/hopital_dabou.jpeg",
    "accueil_comptes_services": "images/hopital_dabou.jpeg",
    "logo_application": "images/hopital_dabou.jpeg",
}


def upload_image_hmd(instance, filename):
    """Nom de fichier sûr et prédictible : hmd_images/<cle>/<uuid>.<ext>.

    Le nom d'origine n'est jamais utilisé (protection contre les traversées de
    répertoires et les collisions) ; l'extension est validée par le formulaire.
    """
    ext = Path(filename or "").suffix.lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        ext = ".png"
    return f"hmd_images/{instance.cle}/{uuid.uuid4().hex}{ext}"


def generer_code_service(nom):
    """Dérive un code service unique et lisible à partir du nom saisi librement."""
    import re

    base = re.sub(r"[^A-Z0-9]", "", (nom or "").upper())[:12] or "SRV"
    code = base
    suffixe = 2
    while Service.objects.filter(code=code).exists():
        code = f"{base[:10]}_{suffixe}"
        suffixe += 1
    return code


def generer_code_examen():
    """Génère un code unique lisible pour une demande d'examen (unicité garantie en base)."""
    annee = timezone.now().year
    suffixe = uuid.uuid4().hex[:8].upper()
    return f"EXM-{annee}-{suffixe}"


class Service(models.Model):
    """Référentiel des services / unités de l'hôpital."""

    class TypeService(models.TextChoices):
        CONSULTATION = "consultation", "Consultation"
        HOSPITALISATION = "hospitalisation", "Hospitalisation"
        PLATEAU_TECHNIQUE = "plateau_technique", "Plateau technique"
        ADMINISTRATION = "administration", "Administration"
        AUTRE = "autre", "Autre"

    code = models.CharField("Code", max_length=20, unique=True)
    nom = models.CharField("Nom du service", max_length=150)
    nom_personnalise = models.BooleanField(
        "Nom personnalisé (protégé lors des restaurations HMD)",
        default=False,
        help_text="Positionné automatiquement lorsqu'un administrateur renomme un service officiel : "
                  "la synchronisation du référentiel HMD ne réécrit pas ce nom.",
    )
    type_service = models.CharField(
        "Type de service",
        max_length=30,
        choices=TypeService.choices,
        default=TypeService.CONSULTATION,
    )
    actif = models.BooleanField("Actif", default=True)
    animation_connexion = models.CharField(
        "Animation de connexion",
        max_length=30,
        choices=AnimationConnexion.choix_services(),
        default=AnimationConnexion.HERITER,
        help_text="« Hériter » utilise l'animation globale définie dans Apparence & animations.",
    )

    class Meta:
        verbose_name = "Service"
        verbose_name_plural = "Services"
        ordering = ["nom"]

    def __str__(self):
        return f"{self.code} - {self.nom}"

    def clean(self):
        super().clean()
        nom = (self.nom or "").strip()
        self.nom = nom
        if nom and Service.objects.filter(nom__iexact=nom).exclude(pk=self.pk).exists():
            raise ValidationError({"nom": "Ce nom de service est déjà utilisé par un autre service."})

    def save(self, *args, **kwargs):
        # Un renommage manuel d'un service du référentiel HMD est durable : on le
        # marque pour que synchroniser_services_hmd() ne l'écrase pas silencieusement.
        # Rétablir le nom officiel remet le drapeau à False.
        from .donnees_hmd import SERVICES_HMD

        noms_officiels = {code: nom for code, nom, _ in SERVICES_HMD}
        if self.code in noms_officiels:
            self.nom_personnalise = self.nom != noms_officiels[self.code]
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "nom" in update_fields:
            kwargs["update_fields"] = list(update_fields) + ["nom_personnalise"]
        super().save(*args, **kwargs)

    def animation_effective(self):
        """Animation appliquée à ce service (héritage du défaut global si demandé)."""
        if self.animation_connexion != AnimationConnexion.HERITER:
            return self.animation_connexion
        return ConfigurationApparence.obtenir().animation_defaut


class Capacite(models.Model):
    """Capacité additionnelle combinable avec un rôle principal.

    Les rôles historiques restent les droits de base ; une capacité n'ajoute
    que des droits supplémentaires (jamais de retrait), ce qui garantit la
    rétrocompatibilité des comptes existants.
    """

    code = models.CharField("Code", max_length=50, choices=CapaciteCode.choices, unique=True)
    libelle = models.CharField("Libellé", max_length=150, blank=True)
    description = models.TextField("Description", blank=True)

    class Meta:
        verbose_name = "Capacité / permission granulaire"
        verbose_name_plural = "Capacités / permissions granulaires"
        ordering = ["code"]

    def __str__(self):
        return self.get_code_display() or self.code

    def save(self, *args, **kwargs):
        if not self.libelle:
            self.libelle = dict(CapaciteCode.choices).get(self.code, self.code)
        super().save(*args, **kwargs)


class ProfilUtilisateur(models.Model):
    """Rattache un compte utilisateur Django à un rôle et (optionnellement) un service."""

    class Role(models.TextChoices):
        AGENT_ACCUEIL = "agent_accueil", "Agent d'accueil / saisie"
        MEDECIN = "medecin", "Médecin / consultant"
        TECHNICIEN_EXAMEN = "technicien_examen", "Technicien / service d'examen"
        STATISTICIEN = "statisticien", "Statisticien"
        ADMIN = "admin", "Administrateur"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profil",
        verbose_name="Compte utilisateur",
    )
    role = models.CharField("Rôle", max_length=30, choices=Role.choices)
    service = models.ForeignKey(
        Service,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="utilisateurs",
        verbose_name="Service rattaché",
    )
    telephone = models.CharField("Téléphone", max_length=30, blank=True)
    capacites = models.ManyToManyField(
        Capacite,
        blank=True,
        related_name="profils",
        verbose_name="Capacités supplémentaires",
        help_text="Permissions additionnelles combinées au rôle principal (ex. ouvrir un dossier patient existant).",
    )

    class Meta:
        verbose_name = "Profil utilisateur"
        verbose_name_plural = "Profils utilisateurs"
        ordering = ["user__username"]

    def __str__(self):
        service = self.service.code if self.service else "sans service"
        return f"{self.user.username} ({self.get_role_display()} - {service})"


class SecuriteAdmin(models.Model):
    """Données de récupération autonome d'un compte administrateur.

    La question est lisible (choisie librement par l'admin), mais la réponse et
    le code secours ne sont JAMAIS stockés en clair : uniquement des hashes Django.
    Un hash est tourné après chaque usage réussi pour interdire la rejouabilité.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="securite_admin",
        verbose_name="Compte administrateur",
    )
    question_secrete = models.CharField("Question de récupération", max_length=500)
    reponse_hash = models.CharField("Réponse chiffrée (hash)", max_length=128)
    code_secours_hash = models.CharField("Code de secours chiffré (hash)", max_length=128, blank=True)
    date_creation = models.DateTimeField("Date de création", auto_now_add=True)
    date_mise_a_jour = models.DateTimeField("Dernière mise à jour", auto_now=True)
    derniere_utilisation = models.DateTimeField("Dernière utilisation", null=True, blank=True)

    class Meta:
        verbose_name = "Sécurité administrateur"
        verbose_name_plural = "Sécurités administrateur"

    def __str__(self):
        return f"Récupération de {self.user.username}"

    def definir_secret(self, secret):
        """Hash une réponse/code normalisé et met à jour le hash principal."""
        self.reponse_hash = make_password(normaliser_secret(secret))
        self.save(update_fields=["reponse_hash", "date_mise_a_jour"])

    def definir_code_secours(self, code):
        """Hash un code de secours généré (facultatif)."""
        self.code_secours_hash = make_password(normaliser_secret(code))
        self.save(update_fields=["code_secours_hash", "date_mise_a_jour"])

    def verifier(self, proposition):
        """Vérifie la réponse libre OU le code secours via check_password."""
        norm = normaliser_secret(proposition)
        if not norm:
            return False
        if check_password(norm, self.reponse_hash):
            return True
        if self.code_secours_hash and check_password(norm, self.code_secours_hash):
            return True
        return False

    def marquer_utilisation(self):
        self.derniere_utilisation = timezone.now()
        self.save(update_fields=["derniere_utilisation", "date_mise_a_jour"])


class SecretCompte(models.Model):
    """Code d'accès d'un compte, consultable par un admin après vérification.

    - Le mot de passe d'authentification de Django (`auth_user.password`) reste
      un hash irréversible : ce modèle est un registre de référence distinct,
      rempli uniquement à la création ou à la réinitialisation du code.
    - `code_acces_chiffre` contient un jeton Fernet réversible, jamais le texte
      en clair ; la clé vient de `SECRET_CODE_FERNET_KEY` (voir crypto_codes.py).
    - FK en SET_NULL pour conserver la trace chiffrée si un compte est supprimé
      (cohérence avec la règle de conservation des données métier HMD).
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="secret_compte",
        verbose_name="Compte utilisateur",
    )
    code_acces_chiffre = models.TextField("Code d'accès chiffré (Fernet)", blank=True)
    date_creation = models.DateTimeField("Date de création", auto_now_add=True)
    date_maj = models.DateTimeField("Dernière mise à jour", auto_now=True)

    class Meta:
        verbose_name = "Code d'accès chiffré"
        verbose_name_plural = "Codes d'accès chiffrés"

    def __str__(self):
        identifiant = self.user.username if self.user else "compte supprimé"
        return f"Code d'accès de {identifiant} (chiffré)"

    def definir_code(self, code_en_clair):
        """Chiffre puis enregistre le code ; n'écrit jamais le clair dans un log."""
        self.code_acces_chiffre = chiffrer_code(code_en_clair)
        self.save(update_fields=["code_acces_chiffre", "date_maj"])

    def lire_code(self):
        """Déchiffre le code pour un administrateur préalablement authentifié."""
        return dechiffrer_code(self.code_acces_chiffre)


class JournalConsultationCode(models.Model):
    """Audit lecture seule de toute consultation / modification de code d'accès.

    Aucun secret en clair n'est stocké ici : uniquement qui, pour quel compte,
    quelle action, quand, depuis quelle IP et avec quel user_agent (tronqué).
    """

    class Action(models.TextChoices):
        REVELATION = "REVELATION", "Révélation du code"
        MODIFICATION = "MODIFICATION", "Création / modification du code"
        ECHEC_MDP = "ECHEC_MDP", "Échec de vérification du mot de passe admin"

    admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="consultations_codes",
        verbose_name="Administrateur",
    )
    compte_cible = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="codes_consultes",
        verbose_name="Compte ciblé",
    )
    action = models.CharField("Action", max_length=20, choices=Action.choices)
    date_consultation = models.DateTimeField("Date de consultation", auto_now_add=True)
    adresse_ip = models.CharField("Adresse IP", max_length=45, blank=True)
    user_agent = models.CharField("User-Agent", max_length=255, blank=True)

    class Meta:
        verbose_name = "Journal de consultation des codes"
        verbose_name_plural = "Journal de consultation des codes"
        ordering = ["-date_consultation"]

    def __str__(self):
        acteur = self.admin.username if self.admin else "système"
        cible = self.compte_cible.username if self.compte_cible else "?"
        return f"[{self.date_consultation:%Y-%m-%d %H:%M}] {acteur} → {cible} ({self.action})"


SEQUENCE_ACCUEIL_AUTO = "ACCUEIL_AUTO"


class SequenceDossier(models.Model):
    """Compteur séquentiel réservé aux numéros générés automatiquement à l'Accueil.

    Le compteur est isolé par (prefixe, annee) :
    - remise à zéro naturelle chaque année,
    - séparation stricte entre `ACCUEIL_AUTO` (généré) et `REPRISE_CARNET`
      (numéros manuscrits saisis manuellement, qui n'alimentent jamais ce compteur),
    - calage possible par l'administrateur via « Dernier numéro de dossier ».
    """

    prefixe = models.CharField("Série de séquence", max_length=20, default=SEQUENCE_ACCUEIL_AUTO)
    annee = models.PositiveIntegerField("Année")
    dernier_numero = models.PositiveIntegerField("Dernier numéro attribué", default=0)

    class Meta:
        verbose_name = "Séquence de dossier"
        verbose_name_plural = "Séquences de dossiers"
        constraints = [
            models.UniqueConstraint(fields=["prefixe", "annee"], name="unique_sequence_dossier_prefixe_annee"),
        ]

    def __str__(self):
        return f"{self.prefixe} {self.annee}: {self.dernier_numero:05d}/{self.annee % 100:02d}"


def calculer_age(date_naissance, reference=None):
    """Calcule l'âge entier en années à partir d'une date de naissance."""
    if not date_naissance:
        return None
    today = reference or timezone.localdate()
    return max(
        today.year - date_naissance.year
        - ((today.month, today.day) < (date_naissance.month, date_naissance.day)),
        0,
    )


def format_numero_dossier(numero, annee):
    """Format officiel HMD : 5 chiffres + année sur 2 chiffres (ex. 00001/26)."""
    return f"{numero:05d}/{annee % 100:02d}"


def generer_numero_dossier(service=None, annee=None, prefixe=None):
    """Génère un numéro de dossier unique, réservé à la saisie Accueil (`ACCUEIL_AUTO`).

    Format retenu par l'HMD : 00001/26
    - 00001 : compteur séquentiel sur 5 chiffres, remis à zéro chaque année.
    - /26 : année sur 2 chiffres.
    - atomicité : transaction + select_for_update() pour sérialiser les créations concurrentes.
    - séparation : les numéros saisis manuellement (`REPRISE_CARNET`) n'incrémentent
      jamais cette séquence ; un candidat déjà utilisé est simplement sauté (anti-collision).
    - rétrocompatibilité : les anciens numéros (ex. 1-00001/26, MED-GEN-2026-0001)
      ne sont jamais réécrits.
    """
    annee = annee or timezone.now().year
    cle_sequence = (prefixe.strip() if prefixe else SEQUENCE_ACCUEIL_AUTO) or SEQUENCE_ACCUEIL_AUTO

    for _ in range(1000):
        try:
            with transaction.atomic():
                # Verrouillage de la ligne de séquence pour sérialiser les créations concurrentes.
                sequence, _created = SequenceDossier.objects.select_for_update().get_or_create(
                    prefixe=cle_sequence,
                    annee=annee,
                    defaults={"dernier_numero": 0},
                )
                sequence.dernier_numero += 1
                sequence.save(update_fields=["dernier_numero"])
                candidat = format_numero_dossier(sequence.dernier_numero, annee)

                # Anti-collision : un numéro manuscrit identique est sauté sans mélanger les séries.
                if Patient.objects.filter(identifiant_interne=candidat).exists():
                    continue
                return candidat
        except IntegrityError:
            continue

    # Dernier recours (concurrence extrême) : on cherche un numéro numérique libre au-delà du compteur.
    depart = (
        SequenceDossier.objects.filter(prefixe=cle_sequence, annee=annee)
        .values_list("dernier_numero", flat=True)
        .first()
        or 0
    )
    for decalage in range(1, 100000):
        numero = ((depart + decalage - 1) % 99999) + 1
        candidat = format_numero_dossier(numero, annee)
        if not Patient.objects.filter(identifiant_interne=candidat).exists():
            return candidat
    raise ValidationError("Capacité annuelle de numérotation des dossiers atteinte (99 999).")


class Patient(models.Model):
    """Dossier patient (identité minimale + traçabilité, compatible pseudonymisation)."""

    class Sexe(models.TextChoices):
        MASCULIN = "M", "Masculin"
        FEMININ = "F", "Féminin"
        AUTRE = "A", "Autre"
        NON_PRECISE = "X", "Non précisé"

    class StatutDossier(models.TextChoices):
        ACTIF = "actif", "Actif"
        CLOTURE = "cloture", "Clôturé"
        ARCHIVE = "archive", "Archivé"

    class OrigineDossier(models.TextChoices):
        ACCUEIL_AUTO = "accueil_auto", "Accueil (numéro généré)"
        REPRISE_CARNET = "reprise_carnet", "Reprise carnet papier (numéro saisi)"

    # --- Identifiant / code dossier (généré à l'Accueil ou saisi en reprise, immuable) ---
    identifiant_interne = models.CharField(
        "Numéro de dossier",
        max_length=40,
        unique=True,
        blank=True,  # autorisé vide en saisie Accueil : il sera généré automatiquement au save()
        editable=True,
        help_text="Généré automatiquement à l'Accueil (ex. 00001/26) ou saisi depuis le carnet papier. "
                  "Immuable après création.",
    )
    origine = models.CharField(
        "Origine du numéro de dossier",
        max_length=20,
        choices=OrigineDossier.choices,
        default=OrigineDossier.ACCUEIL_AUTO,
    )

    # --- Identité & état civil (nom et prénoms obligatoires) ---
    nom = models.CharField("Nom", max_length=100, blank=False)
    prenoms = models.CharField("Prénoms", max_length=150, blank=False)
    # Champ conservé pour rétrocompatibilité avec les données déjà saisies.
    nom_affichage = models.CharField(
        "Nom d'affichage (ancien champ, optionnel)",
        max_length=120,
        blank=True,
        help_text="Conservé pour compatibilité. Préférer Nom + Prénoms.",
    )
    sexe = models.CharField("Sexe", max_length=1, choices=Sexe.choices, default=Sexe.NON_PRECISE)
    date_naissance = models.DateField("Date de naissance", null=True, blank=True)
    age_approx = models.PositiveIntegerField("Âge approximatif (ans)", null=True, blank=True)

    # --- Coordonnées ---
    telephone = models.CharField("Téléphone", max_length=30, blank=True)
    adresse = models.CharField("Adresse / quartier / ville", max_length=255, blank=True)
    contact_urgence_nom = models.CharField("Personne à contacter (urgence)", max_length=150, blank=True)
    contact_urgence_telephone = models.CharField("Téléphone contact d'urgence", max_length=30, blank=True)

    # --- Couverture / administratif ---
    type_couverture = models.CharField("Type de couverture / assurance", max_length=100, blank=True)
    # Colonne conservée pour les dossiers historiques ; retirée des formulaires HMD.
    numero_piece = models.CharField(
        "Numéro de pièce (ancien champ)", max_length=80, blank=True, null=True
    )
    statut_dossier = models.CharField(
        "Statut du dossier",
        max_length=20,
        choices=StatutDossier.choices,
        default=StatutDossier.ACTIF,
    )

    # --- Traçabilité & cloisonnement ---
    service = models.ForeignKey(
        Service,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="patients",
        verbose_name="Service d'affectation",
    )
    cree_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="patients_crees",
        verbose_name="Créé par",
    )
    modifie_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="patients_modifies",
        verbose_name="Modifié par",
    )
    date_creation = models.DateTimeField("Date d'enregistrement", auto_now_add=True)
    date_modification = models.DateTimeField("Dernière modification", auto_now=True)

    class Meta:
        verbose_name = "Patient"
        verbose_name_plural = "Patients"
        ordering = ["-date_creation"]

    def __str__(self):
        nom = self.nom_complet or self.nom_affichage or "Sans nom"
        return f"{self.identifiant_interne} - {nom}"

    @property
    def nom_complet(self):
        return " ".join(part for part in [self.nom, self.prenoms] if part).strip()

    @property
    def age(self):
        """Âge calculé à partir de la date de naissance, sinon âge saisi directement."""
        if self.date_naissance:
            return calculer_age(self.date_naissance)
        return self.age_approx

    def clean(self):
        super().clean()
        # Normalisation simple des champs texte.
        if self.nom:
            self.nom = self.nom.strip().upper()
        if self.prenoms:
            self.prenoms = self.prenoms.strip().title()
        if self.telephone:
            self.telephone = self.telephone.strip()
        if self.contact_urgence_telephone:
            self.contact_urgence_telephone = self.contact_urgence_telephone.strip()
        if self.identifiant_interne:
            self.identifiant_interne = self.identifiant_interne.strip()

        # Contrôle de cohérence : date de naissance non future.
        if self.date_naissance and self.date_naissance > timezone.localdate():
            raise ValidationError({"date_naissance": "La date de naissance ne peut pas être dans le futur."})

        # Confirmation / recalcul serveur de l'âge dès qu'une date de naissance est fournie.
        if self.date_naissance:
            self.age_approx = calculer_age(self.date_naissance)
        elif self.age_approx is not None and self.age_approx > 130:
            raise ValidationError({"age_approx": "L'âge saisi doit être compris entre 0 et 130 ans."})

        # Une reprise de carnet ne peut jamais recevoir de numéro généré automatiquement.
        if self.origine == self.OrigineDossier.REPRISE_CARNET and not self.identifiant_interne:
            raise ValidationError(
                {"identifiant_interne": "Le numéro du carnet papier est obligatoire pour une reprise de dossier."}
            )

    def save(self, *args, **kwargs):
        # Immutabilité du code dossier : une fois attribué, il ne peut plus être modifié.
        if self.pk:
            ancien = Patient.objects.filter(pk=self.pk).values_list("identifiant_interne", flat=True).first()
            if ancien:
                self.identifiant_interne = ancien

        # Alimente nom_affichage pour compatibilité d'affichage existante.
        if not self.nom_affichage and self.nom_complet:
            self.nom_affichage = self.nom_complet

        # Génération automatique réservée à l'Accueil (jamais pour une reprise carnet).
        # L'attribution du numéro et l'écriture sont atomiques : si une création concurrente
        # vient de prendre le candidat entre-temps, on régénère un numéro libre.
        auto_genere = not self.identifiant_interne and self.origine != self.OrigineDossier.REPRISE_CARNET
        for tentative in range(5):
            if auto_genere or not self.identifiant_interne:
                if self.origine != self.OrigineDossier.REPRISE_CARNET:
                    self.identifiant_interne = generer_numero_dossier(service=self.service)
            try:
                with transaction.atomic():
                    self.full_clean(exclude=None)
                    super().save(*args, **kwargs)
                return
            except IntegrityError:
                if not auto_genere or tentative == 4:
                    raise
                self.identifiant_interne = ""
            except ValidationError as exc:
                erreurs = getattr(exc, "error_dict", {}) or {}
                collision = auto_genere and set(erreurs) <= {"identifiant_interne"} and "identifiant_interne" in erreurs
                if not collision or tentative == 4:
                    raise
                self.identifiant_interne = ""


class Consultation(models.Model):
    """Passage d'un patient dans un service : vérification, diagnostic, prescription."""

    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        EN_COURS = "en_cours", "En cours"
        TERMINEE = "terminee", "Terminée"
        ANNULEE = "annulee", "Annulée"

    patient = models.ForeignKey(
        Patient,
        on_delete=models.PROTECT,
        related_name="consultations",
        verbose_name="Patient",
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.PROTECT,
        related_name="consultations",
        verbose_name="Service de consultation",
    )
    date_consultation = models.DateTimeField("Date de consultation / prise en charge", default=timezone.now)
    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="consultations_enregistrees",
        verbose_name="Agent / médecin",
    )
    modifie_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="consultations_modifiees",
        verbose_name="Modifié par",
    )
    motif = models.CharField("Motif", max_length=255, blank=True)
    informations_verifiees = models.BooleanField(
        "Informations du patient vérifiées",
        default=False,
        help_text="Cocher après vérification des informations du patient.",
    )
    diagnostic = models.TextField("Diagnostic", blank=True)
    prescription = models.TextField("Prescription / ordonnance", blank=True)
    observations = models.TextField("Observations / notes de prise en charge", blank=True)
    statut = models.CharField(
        "Statut",
        max_length=20,
        choices=Statut.choices,
        default=Statut.EN_ATTENTE,
    )
    date_creation = models.DateTimeField("Date d'enregistrement", auto_now_add=True)
    date_modification = models.DateTimeField("Dernière modification", auto_now=True)

    class Meta:
        verbose_name = "Consultation / prise en charge"
        verbose_name_plural = "Consultations / prises en charge"
        ordering = ["-date_consultation"]

    def __str__(self):
        return f"{self.patient.identifiant_interne} - {self.service.code} - {self.date_consultation:%Y-%m-%d %H:%M}"


class DemandeExamen(models.Model):
    """Demande d'examen envoyée par un service demandeur vers un service exécutant."""

    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        EN_COURS = "en_cours", "En cours"
        RESULTAT_DISPONIBLE = "resultat_disponible", "Résultat disponible"
        CLOTUREE = "cloturee", "Clôturée"
        ANNULEE = "annulee", "Annulée"

    code_unique = models.CharField(
        "Code unique",
        max_length=30,
        unique=True,
        default=generer_code_examen,
        editable=False,
    )
    patient = models.ForeignKey(
        Patient,
        on_delete=models.PROTECT,
        related_name="demandes_examens",
        verbose_name="Patient",
    )
    consultation = models.ForeignKey(
        Consultation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="demandes_examens",
        verbose_name="Consultation d'origine",
    )
    service_demandeur = models.ForeignKey(
        Service,
        on_delete=models.PROTECT,
        related_name="demandes_emises",
        verbose_name="Service demandeur",
    )
    service_executant = models.ForeignKey(
        Service,
        on_delete=models.PROTECT,
        related_name="demandes_recues",
        verbose_name="Service exécutant (destinataire)",
    )
    nature_examen = models.CharField("Nature de l'examen demandé", max_length=255)
    renseignements_cliniques = models.TextField("Renseignements / notes", blank=True)
    statut = models.CharField(
        "Statut",
        max_length=30,
        choices=Statut.choices,
        default=Statut.EN_ATTENTE,
    )
    demande_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="demandes_creees",
        verbose_name="Demandé par",
    )
    date_demande = models.DateTimeField("Date de la demande", default=timezone.now)

    class Meta:
        verbose_name = "Demande d'examen"
        verbose_name_plural = "Demandes d'examens"
        ordering = ["-date_demande"]

    def __str__(self):
        return f"{self.code_unique} - {self.patient.identifiant_interne} ({self.nature_examen})"

    @property
    def est_utilise(self):
        return self.resultats.exists()


class ResultatExamen(models.Model):
    """Résultat PDF déposé par le service exécutant, consultable par le service demandeur."""

    demande = models.ForeignKey(
        DemandeExamen,
        on_delete=models.CASCADE,
        related_name="resultats",
        verbose_name="Demande d'examen",
    )
    fichier_pdf = models.FileField("Fichier PDF du résultat", upload_to="resultats/%Y/%m/")
    commentaire = models.CharField("Commentaire", max_length=255, blank=True)
    transmis_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resultats_transmis",
        verbose_name="Transmis par",
    )
    date_transmission = models.DateTimeField("Date de transmission", auto_now_add=True)

    class Meta:
        verbose_name = "Résultat d'examen"
        verbose_name_plural = "Résultats d'examens"
        ordering = ["-date_transmission"]

    def __str__(self):
        return f"Résultat {self.demande.code_unique} ({self.date_transmission:%Y-%m-%d %H:%M})"


class TableauSIG(models.Model):
    """Tableau du Rapport Mensuel de l'Hôpital Général (SIG - DIIS, 82 tableaux).

    Sert de référentiel structuré : chaque service/indicateur peut s'y rattacher
    pour que la compilation du statisticien respecte le plan officiel du ministère.
    """

    class Section(models.TextChoices):
        ACTIVITES = "I", "I. Activités"
        MORBIDITE = "II", "II. Morbidité diagnostiquée en consultations"
        DIABETE = "III", "III. Prise en charge des maladies diabétiques"
        HOSPITALISATIONS = "IV", "IV. Hospitalisations"
        MORTALITE = "V", "V. Mortalité"
        TESTS_RAPIDES = "VI", "VI. Tests rapides de dépistage au niveau poste"
        EQUIPEMENTS = "VII", "VII. Équipements techniques"
        GESTION = "VIII", "VIII. Gestion"

    code = models.CharField("Code du tableau", max_length=10, unique=True, help_text="Ex. 1, 10a, 30c, 82")
    ordre = models.PositiveSmallIntegerField("Ordre", default=0)
    section = models.CharField("Section", max_length=5, choices=Section.choices)
    sous_section = models.CharField("Sous-section", max_length=120, blank=True)
    titre = models.CharField("Titre du tableau", max_length=255)
    description = models.TextField("Description / colonnes", blank=True)
    service_cible = models.ForeignKey(
        Service,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tableaux_sig",
        verbose_name="Service référent",
    )
    actif = models.BooleanField("Actif", default=True)

    class Meta:
        verbose_name = "Tableau SIG-DIIS"
        verbose_name_plural = "Tableaux SIG-DIIS"
        ordering = ["ordre", "code"]

    def __str__(self):
        return f"Tableau {self.code} — {self.titre}"


class IndicateurStatistique(models.Model):
    """Indicateur paramétrable par service (rubrique de saisie personnalisée)."""

    class TypeCalcul(models.TextChoices):
        NOMBRE = "nombre", "Nombre (comptage)"
        SOMME = "somme", "Somme"
        TAUX = "taux", "Taux (%)"
        MOYENNE = "moyenne", "Moyenne"
        AUTRE = "autre", "Autre"

    service = models.ForeignKey(
        Service,
        on_delete=models.CASCADE,
        related_name="indicateurs",
        verbose_name="Service",
    )
    code = models.CharField("Code indicateur", max_length=40)
    libelle = models.CharField("Libellé", max_length=200)
    unite = models.CharField("Unité", max_length=50, blank=True, help_text="Ex: patients, examens, %, jours")
    type_calcul = models.CharField(
        "Type de calcul",
        max_length=20,
        choices=TypeCalcul.choices,
        default=TypeCalcul.NOMBRE,
    )
    tableau_sig = models.ForeignKey(
        TableauSIG,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="indicateurs",
        verbose_name="Tableau SIG-DIIS de référence",
    )
    axe = models.CharField(
        "Tranche / axe (optionnel)",
        max_length=80,
        blank=True,
        help_text="Ex. 0-4 ans, Masculin, Total, C/H… pour préciser la colonne du tableau SIG.",
    )
    description = models.TextField("Description", blank=True)
    actif = models.BooleanField("Actif", default=True)

    class Meta:
        verbose_name = "Indicateur statistique"
        verbose_name_plural = "Indicateurs statistiques"
        ordering = ["service__nom", "code"]
        unique_together = ("service", "code")

    def __str__(self):
        return f"{self.service.code} - {self.libelle}"


class DonneeStatistique(models.Model):
    """Valeur saisie pour un indicateur, un service et une période donnée."""

    class Mois(models.IntegerChoices):
        JANVIER = 1, "Janvier"
        FEVRIER = 2, "Février"
        MARS = 3, "Mars"
        AVRIL = 4, "Avril"
        MAI = 5, "Mai"
        JUIN = 6, "Juin"
        JUILLET = 7, "Juillet"
        AOUT = 8, "Août"
        SEPTEMBRE = 9, "Septembre"
        OCTOBRE = 10, "Octobre"
        NOVEMBRE = 11, "Novembre"
        DECEMBRE = 12, "Décembre"

    class Source(models.TextChoices):
        MANUELLE = "manuelle", "Saisie manuelle"
        AUTOMATIQUE = "automatique", "Calcul automatique"

    indicateur = models.ForeignKey(
        IndicateurStatistique,
        on_delete=models.PROTECT,
        related_name="donnees",
        verbose_name="Indicateur",
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.PROTECT,
        related_name="donnees_statistiques",
        verbose_name="Service",
    )
    annee = models.PositiveIntegerField("Année")
    mois = models.PositiveSmallIntegerField(
        "Mois",
        choices=Mois.choices,
        null=True,
        blank=True,
        help_text="Laisser vide pour une donnée annuelle.",
    )
    valeur = models.DecimalField("Valeur", max_digits=14, decimal_places=2)
    source = models.CharField("Source", max_length=20, choices=Source.choices, default=Source.MANUELLE)
    commentaire = models.CharField("Commentaire", max_length=255, blank=True)
    saisi_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="donnees_saisies",
        verbose_name="Saisi par",
    )
    date_saisie = models.DateTimeField("Date de saisie", auto_now=True)

    class Meta:
        verbose_name = "Donnée statistique"
        verbose_name_plural = "Données statistiques"
        ordering = ["-annee", "-mois", "service__nom", "indicateur__libelle"]
        constraints = [
            models.UniqueConstraint(
                fields=["indicateur", "service", "annee", "mois"],
                name="unique_donnee_statistique_periode",
            )
        ]

    def __str__(self):
        periode = f"{self.get_mois_display()} {self.annee}" if self.mois else str(self.annee)
        return f"{self.service.code} / {self.indicateur.libelle} / {periode} = {self.valeur}"

    @property
    def periode_label(self):
        return f"{self.get_mois_display()} {self.annee}" if self.mois else f"Année {self.annee}"


class ValeurCelluleSIG(models.Model):
    """Valeur saisie directement dans une cellule d'un tableau officiel SIG-DIIS.

    Une cellule est identifiée par sa **clé logique stable** (`cle_cellule`),
    le service auquel la donnée appartient et la période (`annee`, `mois`).
    Les coordonnées (`ligne`, `colonne`) ne servent qu'à la traçabilité : elles
    sont actualisées après une insertion de colonne/ligne sans jamais changer
    l'identité de la saisie. Les cellules calculées (sous-totaux / totaux) ne
    sont jamais stockées : elles sont recalculées à partir des valeurs saisies.
    """

    tableau = models.ForeignKey(
        TableauSIG,
        on_delete=models.CASCADE,
        related_name="valeurs_cellules",
        verbose_name="Tableau SIG-DIIS",
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.CASCADE,
        related_name="valeurs_cellules_sig",
        verbose_name="Service de la donnée",
    )
    ligne = models.CharField("Coordonnée ligne", max_length=30)
    colonne = models.CharField("Coordonnée colonne", max_length=30)
    cle_cellule = models.CharField(
        "Clé stable de la case",
        max_length=160,
        db_index=True,
        help_text="Identité logique `<cle_ligne>__<cle_colonne>`, indépendante de la position affichée.",
    )
    annee = models.PositiveIntegerField("Année")
    mois = models.PositiveSmallIntegerField(
        "Mois", choices=DonneeStatistique.Mois.choices, null=True, blank=True
    )
    valeur = models.DecimalField("Valeur saisie", max_digits=14, decimal_places=2)
    modifie_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cellules_sig_modifiees",
        verbose_name="Dernière modification par",
    )
    date_modification = models.DateTimeField("Date de modification", auto_now=True)

    class Meta:
        verbose_name = "Valeur de cellule SIG-DIIS"
        verbose_name_plural = "Valeurs de cellules SIG-DIIS"
        ordering = ["tableau__ordre", "annee", "mois", "service__nom", "ligne", "colonne"]
        constraints = [
            # Identité logique stable (remplace les anciennes contraintes
            # positionnelles) : une insertion de colonne/ligne au milieu ne
            # déplace jamais la donnée d'une case existante, même si deux cases
            # distinctes partagent momentanément les mêmes coordonnées affichées.
            models.UniqueConstraint(
                fields=["tableau", "service", "cle_cellule", "annee", "mois"],
                name="unique_valeur_cellule_sig_cle_periode",
            ),
            models.UniqueConstraint(
                fields=["tableau", "service", "cle_cellule", "annee"],
                condition=models.Q(mois__isnull=True),
                name="unique_valeur_cellule_sig_cle_annee",
            ),
            models.CheckConstraint(
                check=~models.Q(cle_cellule=""),
                name="cle_cellule_sig_non_vide",
            ),
        ]

    def __str__(self):
        periode = f"{self.get_mois_display()} {self.annee}" if self.mois else str(self.annee)
        return f"T{self.tableau.code} / {self.service.code} / {periode} / {self.ligne}.{self.colonne} = {self.valeur}"


class SurchargeLibelleSIG(models.Model):
    """Surcharge de libellé pour les grilles SIG-DIIS (affichage uniquement).

    Objectif métier : permettre au Statisticien d'adapter les libellés visibles
    (titre, note, colonne, ligne) sans toucher au référentiel JSON officiel ni
    aux clés techniques utilisées par le moteur de calcul (codes colonnes/lignes,
    formules S/sc/sl/blk).

    Règles :
    - on ne stocke que la clé stable de l'élément (`code_tableau`, `cible`,
      `cle_element`) + le texte personnalisé ;
    - `actif=False` permet de réinitialiser sans perdre l'historique ;
    - la fusion se fait à l'affichage sur une COPIE de la spec (jamais le cache).
    """

    class Cible(models.TextChoices):
        TITRE = "titre", "Titre du tableau"
        TITRE_COMPLET = "titre_complet", "Titre complet"
        NOTE = "note", "Note / consigne"
        COLONNE = "colonne", "Libellé de colonne"
        LIGNE = "ligne", "Libellé de ligne"

    code_tableau = models.CharField(
        "Code tableau SIG",
        max_length=10,
        db_index=True,
        help_text="Code officiel du tableau (ex. 22, 23, 31, 30a).",
    )
    cible = models.CharField("Cible du libellé", max_length=20, choices=Cible.choices)
    cle_element = models.CharField(
        "Clé de l'élément",
        max_length=120,
        blank=True,
        help_text="Vide pour titre/titre_complet/note ; sinon clé stable de la colonne ou de la ligne.",
    )
    libelle_personnalise = models.TextField("Libellé personnalisé")
    actif = models.BooleanField("Surcharge active", default=True)
    modifie_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="surcharges_libelles_sig_modifiees",
        verbose_name="Modifié par",
    )
    mis_a_jour_le = models.DateTimeField("Mis à jour le", auto_now=True)

    class Meta:
        verbose_name = "Surcharge de libellé SIG-DIIS"
        verbose_name_plural = "Surcharges de libellés SIG-DIIS"
        ordering = ["code_tableau", "cible", "cle_element"]
        # Contrainte d'unicit? demand?e : une seule surcharge par ?l?ment.
        unique_together = ("code_tableau", "cible", "cle_element")
        constraints = [
            models.UniqueConstraint(
                fields=["code_tableau", "cible", "cle_element"],
                name="uniq_surcharge_libelle_sig",
            ),
        ]

    def __str__(self):
        cible = self.cle_element or self.cible
        etat = "actif" if self.actif else "inactif"
        return f"T{self.code_tableau} / {self.cible} / {cible} ({etat})"


class AjoutColonneSIG(models.Model):
    """Colonne personnalisée ajoutée par le Statisticien à un tableau pilote SIG-DIIS.

    Règles :
    - `cle` est une clé stable (jamais modifiée lors d'un réordonnancement) qui
      identifie la colonne dans les formules et dans la clé des valeurs saisies ;
    - `ordre` donne la position 1-based de la colonne dans la grille affichée ;
    - `actif=False` retire temporairement la colonne sans perdre les données ;
    - `inclure_dans_totaux` pilote l'intégration de la colonne aux totaux.
    """

    class TypeContenu(models.TextChoices):
        SAISIE = "saisie", "Case saisissable"
        CALCUL = "calcul", "Colonne calculée (somme verticale)"
        BLOQUE = "bloque", "Colonne bloquée (grisée)"

    code_tableau = models.CharField(
        "Code tableau SIG",
        max_length=10,
        db_index=True,
        help_text="Code officiel d'un tableau pilote ouvert (ex. 1, 3, 13a).",
    )
    cle = models.CharField(
        "Clé stable",
        max_length=80,
        help_text="Identifiant stable en minuscules/underscores, sans double underscore.",
    )
    libelle = models.CharField("Libellé affiché", max_length=160)
    type = models.CharField("Type de contenu", max_length=10, choices=TypeContenu.choices, default=TypeContenu.SAISIE)
    ordre = models.PositiveIntegerField("Position dans la grille", default=1)
    inclure_dans_totaux = models.BooleanField("Inclure dans les totaux", default=True)
    actif = models.BooleanField("Colonne active", default=True)
    cree_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="colonnes_sig_creees",
        verbose_name="Créée par",
    )
    modifie_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="colonnes_sig_modifiees",
        verbose_name="Modifiée par",
    )
    cree_le = models.DateTimeField("Créée le", auto_now_add=True)
    mis_a_jour_le = models.DateTimeField("Mis à jour le", auto_now=True)

    class Meta:
        verbose_name = "Colonne personnalisée SIG-DIIS"
        verbose_name_plural = "Colonnes personnalisées SIG-DIIS"
        ordering = ["code_tableau", "ordre", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["code_tableau", "cle"],
                name="uniq_ajout_colonne_sig_cle",
            ),
        ]

    def __str__(self):
        etat = "active" if self.actif else "inactive"
        return f"T{self.code_tableau} / colonne {self.cle} / {self.libelle} ({etat})"


class AjoutLigneSIG(models.Model):
    """Ligne personnalisée ajoutée par le Statisticien à un tableau pilote SIG-DIIS.

    `type` reprend la sémantique du pivot : `saisie` (rubrique S), `calcul` /
    `total` (ligne de totaux T), `section` (bandeau SECTION) et `bloque`
    (rubrique entièrement grisée). `ordre` et `cle` ont les mêmes garanties que
    pour `AjoutColonneSIG`.
    """

    class TypeContenu(models.TextChoices):
        SAISIE = "saisie", "Ligne saisissable"
        CALCUL = "calcul", "Ligne calculée"
        TOTAL = "total", "Ligne de total"
        SECTION = "section", "Bandeau de section"
        BLOQUE = "bloque", "Ligne bloquée (grisée)"

    code_tableau = models.CharField(
        "Code tableau SIG",
        max_length=10,
        db_index=True,
        help_text="Code officiel d'un tableau pilote ouvert (ex. 1, 3, 13a).",
    )
    cle = models.CharField(
        "Clé stable",
        max_length=80,
        help_text="Identifiant stable en minuscules/underscores, sans double underscore.",
    )
    libelle = models.CharField("Libellé affiché", max_length=200)
    type = models.CharField("Type de contenu", max_length=10, choices=TypeContenu.choices, default=TypeContenu.SAISIE)
    ordre = models.PositiveIntegerField("Position dans la grille", default=1)
    inclure_dans_totaux = models.BooleanField("Inclure dans les totaux", default=True)
    actif = models.BooleanField("Ligne active", default=True)
    cree_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="lignes_sig_creees",
        verbose_name="Créée par",
    )
    modifie_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="lignes_sig_modifiees",
        verbose_name="Modifiée par",
    )
    cree_le = models.DateTimeField("Créée le", auto_now_add=True)
    mis_a_jour_le = models.DateTimeField("Mis à jour le", auto_now=True)

    class Meta:
        verbose_name = "Ligne personnalisée SIG-DIIS"
        verbose_name_plural = "Lignes personnalisées SIG-DIIS"
        ordering = ["code_tableau", "ordre", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["code_tableau", "cle"],
                name="uniq_ajout_ligne_sig_cle",
            ),
        ]

    def __str__(self):
        etat = "active" if self.actif else "inactive"
        return f"T{self.code_tableau} / ligne {self.cle} / {self.libelle} ({etat})"


class RapportStatistique(models.Model):
    """Rapport/bilan généré (mensuel, annuel ou global)."""

    class TypeRapport(models.TextChoices):
        MENSUEL = "mensuel", "Mensuel"
        ANNUEL = "annuel", "Annuel"
        GLOBAL = "global", "Global (tous services)"

    titre = models.CharField("Titre", max_length=200)
    type_rapport = models.CharField("Type", max_length=20, choices=TypeRapport.choices)
    annee = models.PositiveIntegerField("Année")
    mois = models.PositiveSmallIntegerField("Mois", choices=DonneeStatistique.Mois.choices, null=True, blank=True)
    service = models.ForeignKey(
        Service,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rapports",
        verbose_name="Service (vide = global)",
    )
    genere_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rapports_generes",
        verbose_name="Généré par",
    )
    date_generation = models.DateTimeField("Date de génération", auto_now_add=True)
    commentaire = models.TextField("Commentaire / synthèse", blank=True)

    class Meta:
        verbose_name = "Rapport statistique"
        verbose_name_plural = "Rapports statistiques"
        ordering = ["-date_generation"]

    def __str__(self):
        return f"{self.titre} ({self.annee})"


class HistoriqueOperation(models.Model):
    """Traçabilité des actions importantes."""

    acteur = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="operations",
        verbose_name="Acteur",
    )
    action = models.CharField("Action", max_length=100)
    objet_type = models.CharField("Type d'objet", max_length=80, blank=True)
    objet_id = models.CharField("ID objet", max_length=80, blank=True)
    details = models.TextField("Détails", blank=True)
    date_action = models.DateTimeField("Date", auto_now_add=True)

    class Meta:
        verbose_name = "Historique des opérations"
        verbose_name_plural = "Historique des opérations"
        ordering = ["-date_action"]

    def __str__(self):
        acteur = self.acteur.username if self.acteur else "système"
        return f"[{self.date_action:%Y-%m-%d %H:%M}] {acteur} - {self.action}"


class ImageApplication(models.Model):
    """Images clés de l'application téléversées par l'administrateur.

    Si `fichier` est vide (jamais téléversé ou réinitialisé), l'application
    retombe proprement sur l'image statique définie dans IMAGES_PAR_DEFAUT.
    """

    class Cle(models.TextChoices):
        BANNIERE_CONNEXION = "banniere_connexion", "Bannière / fond de connexion"
        ACCUEIL_COMPTES_SERVICES = "accueil_comptes_services", "Accueil de saisie des comptes de services"
        LOGO_APPLICATION = "logo_application", "Logo / en-tête d'application"

    cle = models.CharField("Emplacement", max_length=40, choices=Cle.choices, unique=True)
    fichier = models.ImageField("Image", upload_to=upload_image_hmd, blank=True, null=True)
    modifie_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="images_modifiees",
        verbose_name="Modifié par",
    )
    date_modification = models.DateTimeField("Dernière modification", auto_now=True)

    class Meta:
        verbose_name = "Image de l'application"
        verbose_name_plural = "Images de l'application"
        ordering = ["cle"]

    def __str__(self):
        return self.get_cle_display() or self.cle

    @property
    def url_affichage(self):
        """URL effective : image téléversée ou fallback statique si absente."""
        if self.fichier and self.fichier.name:
            return self.fichier.url
        return static(IMAGES_PAR_DEFAUT.get(self.cle, "images/hopital_dabou.jpeg"))

    @property
    def est_personnalisee(self):
        return bool(self.fichier and self.fichier.name)


class ConfigurationApparence(models.Model):
    """Réglages globaux d'apparence (singleton, pk=1)."""

    animation_defaut = models.CharField(
        "Animation de connexion par défaut",
        max_length=30,
        choices=AnimationConnexion.choix_globaux(),
        default=AnimationConnexion.FONDU_DISCRET,
    )
    delai_overlay_ms = models.PositiveSmallIntegerField(
        "Durée de l'overlay de chargement (ms)",
        default=350,
        help_text="L'overlay disparaît dès DOMContentLoaded / window.load, au plus tard après ce délai.",
    )

    class Meta:
        verbose_name = "Configuration de l'apparence"
        verbose_name_plural = "Configuration de l'apparence"

    def __str__(self):
        return f"Animation par défaut : {self.get_animation_defaut_display()}"

    @classmethod
    def obtenir(cls):
        """Retourne l'unique ligne de configuration, en la créant au besoin."""
        objet, _ = cls.objects.get_or_create(pk=1)
        return objet


def valider_video_fond(fichier):
    """Valide le format du fond vidéo de connexion (mp4 ou webm uniquement)."""
    ext = Path((getattr(fichier, "name", "") or "")).suffix.lower()
    if ext not in {".mp4", ".webm"}:
        raise ValidationError("Format vidéo non autorisé : utilisez un fichier .mp4 ou .webm.")


class DesignConnexion(models.Model):
    """Design configurable de la page de connexion (géré par l'administrateur).

    L'administrateur contrôle le visuel gauche ET l'ensemble des couleurs/fonds
    de la page (y compris les zones qui seraient normalement blanches).
    Un seul design peut être actif à la fois (garanti dans save()).
    """

    class ModeVisuel(models.TextChoices):
        VIDEO = "video", "Vidéo d'ambiance (.mp4/.webm)"
        IMAGE_TEINTEE = "image_teintee", "Image + teinte colorée"
        COULEUR = "couleur", "Dégradé / couleur unie"

    class TypeFondPage(models.TextChoices):
        COULEUR = "couleur", "Couleur unie"
        IMAGE_TEINTEE = "image_teintee", "Image + teinte colorée"

    nom = models.CharField("Nom du design", max_length=100, unique=True)
    actif = models.BooleanField("Design actif", default=False)

    # --- Média de la colonne gauche (visuel principal) ---
    mode_visuel = models.CharField(
        "Mode visuel (colonne gauche)",
        max_length=20,
        choices=ModeVisuel.choices,
        default=ModeVisuel.COULEUR,
    )
    video_fond = models.FileField(
        "Vidéo de la colonne gauche",
        upload_to="connexion/videos/",
        blank=True,
        null=True,
        validators=[valider_video_fond],
        help_text="Formats acceptés : .mp4 ou .webm (max 15 Mo). Utilisée en mode vidéo.",
    )
    image_gauche = models.ImageField(
        "Image de la colonne gauche",
        upload_to="connexion/images/",
        blank=True,
        null=True,
        help_text="Image optionnelle (JPG/PNG/WEBP, max 15 Mo). Utilisée en mode image teintée.",
    )

    # --- Personnalisation de toute la page (y compris zones blanches) ---
    type_fond_page = models.CharField(
        "Type de fond de la page",
        max_length=20,
        choices=TypeFondPage.choices,
        default=TypeFondPage.COULEUR,
    )
    couleur_fond_page = models.CharField("Couleur de fond de page", max_length=7, default="#f0f9ff")
    image_fond_page = models.ImageField(
        "Image de fond de la page",
        upload_to="connexion/images/",
        blank=True,
        null=True,
        help_text="Image d'arrière-plan plein écran (optionnelle).",
    )
    couleur_teinte_fond = models.CharField("Couleur de teinte (fond/image)", max_length=7, default="#0f766e")
    opacite_teinte = models.PositiveSmallIntegerField(
        "Opacité de la teinte (%)",
        default=45,
        help_text="0 = transparent, 100 = opaque.",
    )

    couleur_carte_formulaire = models.CharField(
        "Couleur de la carte de connexion",
        max_length=7,
        default="#ffffff",
        help_text="Remplace le blanc de la carte.",
    )
    opacite_carte_formulaire = models.PositiveSmallIntegerField(
        "Opacité de la carte (%)",
        default=95,
        help_text="30-100. Permet un effet translucide si une image de fond est active.",
    )
    couleur_entete = models.CharField("Couleur de l'en-tête / barre", max_length=7, default="#0f766e")
    couleur_principale = models.CharField("Couleur principale (bouton, accents)", max_length=7, default="#0284c7")
    couleur_texte_formulaire = models.CharField("Couleur du texte du formulaire", max_length=7, default="#0f172a")

    # Champs historiques conservés pour compatibilité (non affichés en priorité).
    couleur_accent = models.CharField("Couleur d'accent (héritage)", max_length=7, default="#0b7a75", blank=True)
    couleur_panneau = models.CharField("Couleur panneau (héritage)", max_length=7, default="#ffffff", blank=True)

    date_creation = models.DateTimeField("Date de création", auto_now_add=True)
    date_modification = models.DateTimeField("Dernière modification", auto_now=True)

    class Meta:
        verbose_name = "Design de connexion"
        verbose_name_plural = "Designs de connexion"
        ordering = ["-actif", "nom"]

    def __str__(self):
        statut = "actif" if self.actif else "inactif"
        return f"{self.nom} ({statut})"

    def save(self, *args, **kwargs):
        """Garantit qu'un seul design est actif à la fois."""
        # Bornage défensif des opacités.
        self.opacite_teinte = max(0, min(100, int(self.opacite_teinte or 0)))
        self.opacite_carte_formulaire = max(30, min(100, int(self.opacite_carte_formulaire or 95)))
        with transaction.atomic():
            super().save(*args, **kwargs)
            if self.actif:
                DesignConnexion.objects.exclude(pk=self.pk).filter(actif=True).update(actif=False)

    @classmethod
    def actif_ou_defaut(cls):
        """Retourne le design actif, ou un objet de repli (non enregistré) par défaut.

        Repli volontairement sobre (dégradé bleu/émeraude), sans aucun SVG visage/ECG.
        """
        design = cls.objects.filter(actif=True).first()
        if design:
            return design
        return cls(
            nom="Défaut HMD",
            actif=False,
            mode_visuel=cls.ModeVisuel.COULEUR,
            type_fond_page=cls.TypeFondPage.COULEUR,
            couleur_fond_page="#eef7fb",
            couleur_teinte_fond="#0f766e",
            opacite_teinte=35,
            couleur_carte_formulaire="#ffffff",
            opacite_carte_formulaire=96,
            couleur_entete="#0f766e",
            couleur_principale="#0284c7",
            couleur_texte_formulaire="#0f172a",
        )


def upload_image_kpi(instance, filename):
    """Chemin unique par service/bloc/téléversement : kpi/<service>/<cle>/<uuid>.<ext>."""
    ext = Path(filename or "").suffix.lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        ext = ".png"
    return f"kpi/{instance.service_id}/{instance.cle}/{uuid.uuid4().hex}{ext}"


class CarteKPI(models.Model):
    """Apparence personnalisée d'un bloc KPI du tableau de bord, isolée par service.

    Unicité garantie par (service, cle) : modifier le design d'un service ne
    peut jamais écraser celui d'un autre service. Chaque bloc fonctionne en mode
    COULEUR, IMAGE ou MIXTE, avec un voile de contraste pour la lisibilité.
    """

    class Cle(models.TextChoices):
        PATIENTS = "patients", "Patients"
        CONSULTATIONS = "consultations", "Consultations"
        CONSULT_ATTENTE = "consult_attente", "Consult. en attente"
        DEMANDES_EXAMENS = "demandes_examens", "Demandes examens"
        EXAMENS_ATTENTE = "examens_attente", "Examens en attente"
        SERVICES_ACTIFS = "services_actifs", "Services actifs"

    class ModeAffichage(models.TextChoices):
        COULEUR = "couleur", "Couleur unie / dégradé"
        IMAGE = "image", "Image + voile de contraste"
        MIXTE = "mixte", "Image + teinte colorée"

    service = models.ForeignKey(
        Service,
        on_delete=models.CASCADE,
        related_name="cartes_kpi",
        verbose_name="Service ciblé",
    )
    cle = models.CharField("Bloc KPI", max_length=30, choices=Cle.choices)
    mode_affichage = models.CharField(
        "Mode d'affichage",
        max_length=10,
        choices=ModeAffichage.choices,
        default=ModeAffichage.COULEUR,
    )
    couleur_fond = models.CharField("Couleur de fond", max_length=7, default="#2563eb")
    couleur_texte = models.CharField(
        "Couleur du texte (facultative)",
        max_length=7,
        blank=True,
        help_text="Si vide, une couleur à contraste automatique est calculée.",
    )
    image_fond = models.ImageField(
        "Image de fond",
        upload_to=upload_image_kpi,
        blank=True,
        null=True,
        help_text="JPG/PNG/WEBP, max 15 Mo. Utilisée en mode IMAGE ou MIXTE.",
    )
    opacite_voile = models.PositiveSmallIntegerField(
        "Opacité du voile de contraste (%)",
        default=45,
        help_text="0 = transparent, 100 = voile opaque. Améliore la lisibilité du texte sur l'image.",
    )
    modifie_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cartes_kpi_modifiees",
        verbose_name="Modifié par",
    )
    date_modification = models.DateTimeField("Dernière modification", auto_now=True)

    class Meta:
        verbose_name = "Design de carte KPI"
        verbose_name_plural = "Designs de cartes KPI"
        constraints = [
            models.UniqueConstraint(fields=["service", "cle"], name="uniq_carte_kpi_service_cle"),
        ]
        ordering = ["service__code", "cle"]

    def __str__(self):
        return f"{self.service.code} — {self.get_cle_display()} ({self.get_mode_affichage_display()})"

    def save(self, *args, **kwargs):
        # Bornage défensif du voile de contraste.
        self.opacite_voile = max(0, min(100, int(self.opacite_voile or 0)))
        super().save(*args, **kwargs)

    @property
    def couleur_texte_effective(self):
        """Texte lisible : couleur choisie ou calcul par luminance du fond."""
        if self.couleur_texte:
            return self.couleur_texte
        hexa = (self.couleur_fond or "#2563eb").lstrip("#")
        if len(hexa) != 6:
            return "#ffffff"
        try:
            r, g, b = (int(hexa[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            return "#ffffff"
        luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
        return "#0f172a" if luminance > 0.65 else "#ffffff"

    @staticmethod
    def _rgba(couleur_hex, alpha):
        """Convertit une couleur #RRGGBB en rgba(...) pour un calque de teinte."""
        hexa = (couleur_hex or "#2563eb").lstrip("#")
        if len(hexa) != 6:
            return f"rgba(37, 99, 235, {alpha})"
        try:
            r, g, b = (int(hexa[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            return f"rgba(37, 99, 235, {alpha})"
        return f"rgba({r}, {g}, {b}, {alpha})"

    @property
    def style_inline(self):
        """Style CSS de la carte (overlay de contraste + couleur ou image)."""
        fond = self.couleur_fond or "#2563eb"
        texte = self.couleur_texte_effective
        voile = (int(self.opacite_voile or 0)) / 100.0
        image_active = bool(self.image_fond and self.image_fond.name) and self.mode_affichage in {
            self.ModeAffichage.IMAGE,
            self.ModeAffichage.MIXTE,
        }
        styles = [f"color: {texte}"]
        if image_active:
            url = self.image_fond.url
            styles.append(f"background-color: {fond if self.mode_affichage == self.ModeAffichage.MIXTE else '#1e293b'}")
            couches = [f"linear-gradient(rgba(15, 23, 42, {voile:.2f}), rgba(15, 23, 42, {voile:.2f}))"]
            if self.mode_affichage == self.ModeAffichage.MIXTE:
                # Teinte colorée + voile sombre : la couleur choisie reste visible sur l'image.
                couches.append(f"linear-gradient({self._rgba(fond, 0.45)}, {self._rgba(fond, 0.45)})")
            couches.append(f"url('{url}')")
            styles.append("background-image: " + ", ".join(couches))
            styles.append("background-size: cover")
            styles.append("background-position: center")
        else:
            # Mode COULEUR (ou repli si aucune image en mode IMAGE/MIXTE).
            styles.append(f"background: {fond}")
            styles.append(
                "background-image: linear-gradient(135deg, rgba(255, 255, 255, .10), rgba(0, 0, 0, .10))"
            )
        styles.append("text-shadow: 0 1px 3px rgba(0, 0, 0, .35)")
        return "; ".join(styles)
