"""Données initiales : capacités granulaires, images (vides = fallback) et animations.

Migration idempotente : elle ne modifie jamais les comptes, dossiers ou images
déjà configurés par l'administrateur.
"""

from django.db import migrations

from gestion.permissions import AnimationConnexion, CapaciteCode


CAPACITES = [
    (
        CapaciteCode.OUVRIR_DOSSIER_PATIENT,
        "Ouvrir / rechercher tout dossier patient existant (lecture)",
        "Permet à un compte clinique ou de service de consulter un dossier déjà créé "
        "à l'accueil sans renvoyer le patient pour une ressaisie.",
    ),
    (
        CapaciteCode.MODIFIER_DOSSIER_PATIENT,
        "Modifier un dossier patient appartenant à un autre service",
        "Autorise la mise à jour administrative d'un dossier hors du service rattaché.",
    ),
    (
        CapaciteCode.ACCES_MULTI_SERVICES,
        "Consulter consultations, examens et statistiques de tous les services",
        "Accès transversal en lecture aux données cloisonnées par service.",
    ),
    (
        CapaciteCode.RETRAIT_RESULTAT,
        "Rechercher et clôturer un résultat par code unique (accueil)",
        "Autorise le retrait d'un résultat PDF par code, hors rôle agent d'accueil.",
    ),
    (
        CapaciteCode.SAISIR_STATS_MULTI_SERVICES,
        "Saisir des statistiques pour tous les services",
        "Autorise la compilation / correction des données de tous les services.",
    ),
    (
        CapaciteCode.GERER_INDICATEURS,
        "Créer / gérer les indicateurs statistiques",
        "Équivalent de la capacité du statisticien pour les indicateurs.",
    ),
    (
        CapaciteCode.GERER_RAPPORTS,
        "Générer / enregistrer des rapports statistiques",
        "Équivalent de la capacité du statisticien pour les rapports.",
    ),
    (
        CapaciteCode.GERER_SERVICES,
        "Gérer les services de l'hôpital",
        "Création, modification et activation des services.",
    ),
    (
        CapaciteCode.GERER_COMPTES,
        "Gérer les comptes et les capacités",
        "Création, modification, activation et attribution de capacités.",
    ),
    (
        CapaciteCode.GERER_APPARENCE,
        "Gérer les images et animations de l'application",
        "Téléversement / réinitialisation des images et choix des animations.",
    ),
]

# Animations recommandées par service (les autres héritent du défaut global).
ANIMATIONS_RECOMMANDEES = {
    "ADMIN": AnimationConnexion.FONDU_DISCRET,
    "LABO": AnimationConnexion.SPINNER_MEDICAL,
    "IMAGERIE": AnimationConnexion.BARRE_PROGRESSION,
    "BLOC": AnimationConnexion.PULSE_LOGO,
    "URGENCES": AnimationConnexion.PULSE_LOGO,
}


def seed_donnees(apps, schema_editor):
    Capacite = apps.get_model("gestion", "Capacite")
    ImageApplication = apps.get_model("gestion", "ImageApplication")
    ConfigurationApparence = apps.get_model("gestion", "ConfigurationApparence")
    Service = apps.get_model("gestion", "Service")

    for code, libelle, description in CAPACITES:
        Capacite.objects.get_or_create(
            code=code,
            defaults={"libelle": libelle, "description": description},
        )

    # Les modèles historiques n'exposent pas les classes TextChoices : on utilise les clés literals.
    for cle in ("banniere_connexion", "accueil_comptes_services", "logo_application"):
        ImageApplication.objects.get_or_create(cle=cle, defaults={"fichier": ""})

    ConfigurationApparence.objects.get_or_create(
        pk=1,
        defaults={"animation_defaut": AnimationConnexion.FONDU_DISCRET, "delai_overlay_ms": 350},
    )

    # N'applique les animations recommandées qu'aux services encore sur « heriter ».
    for code, animation in ANIMATIONS_RECOMMANDEES.items():
        Service.objects.filter(code=code, animation_connexion=AnimationConnexion.HERITER).update(
            animation_connexion=animation
        )


def unseed_donnees(apps, schema_editor):
    """Retour arrière : ne supprime que les lignes de référentiel_seed."""
    Capacite = apps.get_model("gestion", "Capacite")
    ImageApplication = apps.get_model("gestion", "ImageApplication")
    Service = apps.get_model("gestion", "Service")
    Service.objects.update(animation_connexion=AnimationConnexion.HERITER)
    ImageApplication.objects.filter(fichier="").delete()
    Capacite.objects.filter(code__in=[c[0] for c in CAPACITES]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("gestion", "0006_capacite_configurationapparence_and_more"),
    ]

    operations = [
        migrations.RunPython(seed_donnees, unseed_donnees),
    ]
