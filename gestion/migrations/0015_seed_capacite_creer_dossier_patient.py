"""Seed idempotent de la capacité CREER_DOSSIER_PATIENT (reprise d'ancien patient).

Nécessaire sur les bases existantes déjà passées en migration 0007 : sans cette
migration, la capacité serait absente de `Capacite` et n'apparaîtrait ni dans les
cases à cocher de `/utilisateurs/<pk>/modifier/` ni dans les badges.
"""

from django.db import migrations

CODE_CAPACITE = "creer_dossier_patient"
LIBELLE = "Enregistrer un ancien dossier patient (reprise carnet papier)"
DESCRIPTION = (
    "Autorise un compte non-Accueil à enregistrer un ancien dossier patient en reprenant "
    "le formulaire complet de l'Accueil, avec saisie manuelle obligatoire du numéro "
    "du carnet papier (jamais généré automatiquement)."
)


def seed_capacite_reprise(apps, schema_editor):
    Capacite = apps.get_model("gestion", "Capacite")
    Capacite.objects.get_or_create(
        code=CODE_CAPACITE,
        defaults={"libelle": LIBELLE, "description": DESCRIPTION},
    )


def retirer_capacite_reprise(apps, schema_editor):
    Capacite = apps.get_model("gestion", "Capacite")
    Capacite.objects.filter(code=CODE_CAPACITE).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("gestion", "0014_patient_origine_service_nom_personnalise_and_more"),
    ]

    operations = [
        migrations.RunPython(seed_capacite_reprise, retirer_capacite_reprise),
    ]
