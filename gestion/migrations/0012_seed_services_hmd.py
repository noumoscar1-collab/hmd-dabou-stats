"""Migration de données : garantit la présence des 23 services HMD après `migrate`.

Sur un déploiement Render neuf, la base PostgreSQL ne contient aucun service :
cette migration restaure le référentiel automatiquement (idempotent), sans toucher
aux services existants ni à leur statut actif/inactif, et sans supprimer d'historique.
"""

from django.db import migrations

from gestion.donnees_hmd import synchroniser_services_hmd


def seed_services(apps, schema_editor):
    """Utilise le modèle historique pour rester compatible avec l'état de la base à 0012."""
    service_historique = apps.get_model("gestion", "Service")
    synchroniser_services_hmd(service_historique)


def ne_rien_supprimer(apps, schema_editor):
    """Rétrogradation non destructive : les services et leur historique sont conservés."""
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("gestion", "0011_cartekpi"),
    ]

    operations = [
        migrations.RunPython(seed_services, ne_rien_supprimer),
    ]
