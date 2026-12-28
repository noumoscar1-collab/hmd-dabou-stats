"""Migration de données : peuple le référentiel SIG-DIIS automatiquement.

Sur Render, `migrate` est la seule commande de base exécutée au déploiement ;
sans cette migration (et le hook `post_migrate`), `/statistiques/sig/` affichait
« 0 tableaux » en production. Le chargement est idempotent et non destructif :
les renommages de services, les statuts actif/inactif et les indicateurs
existant sont préservés.
"""

import logging

from django.db import DatabaseError, migrations

from gestion.referentiel_sig import charger_referentiel_hmd

logger = logging.getLogger(__name__)


def seed_referentiel_sig(apps, schema_editor):
    """Charge services, 88 tableaux SIG-DIIS et indicateurs avec les modèles historiques."""
    modeles = (
        apps.get_model("gestion", "Service"),
        apps.get_model("gestion", "TableauSIG"),
        apps.get_model("gestion", "IndicateurStatistique"),
    )
    try:
        charger_referentiel_hmd(modeles)
    except DatabaseError as exc:
        # Sécurité : ne jamais bloquer un déploiement si la base est momentanément indisponible.
        logger.warning("Référentiel SIG-DIIS non chargé pendant la migration 0016 : %s", exc)


def ne_rien_supprimer(apps, schema_editor):
    """Rétrogradation non destructive : le référentiel et les saisies sont conservés."""
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("gestion", "0015_seed_capacite_creer_dossier_patient"),
    ]

    operations = [
        migrations.RunPython(seed_referentiel_sig, ne_rien_supprimer),
    ]
