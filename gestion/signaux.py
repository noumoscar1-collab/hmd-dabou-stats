"""Hooks de déploiement : garantissent le référentiel SIG-DIIS après `migrate`.

Sur Render, le Build Command exécute `collectstatic` puis `migrate`, sans appel
explicite à `charger_donnees_hmd`. Ce hook `post_migrate` (couplé à la migration
de données 0016) peuple donc automatiquement les 88 tableaux SIG-DIIS et les
indicateurs de base, de manière idempotente et non bloquante.
"""

import logging

from django.db import DatabaseError
from django.db.models.signals import post_migrate
from django.dispatch import receiver

from .referentiel_sig import charger_referentiel_hmd

logger = logging.getLogger(__name__)


@receiver(post_migrate)
def charger_referentiel_apres_migration(sender, using="default", **kwargs):
    """Recharge le référentiel HMD après migration, sans jamais bloquer le démarrage.

    - Uniquement pour l'application `gestion` et la base par défaut.
    - Idempotent : `get_or_create` sur des colonnes uniques en base.
    - Sécurisé : une base momentanément indisponible est journalisée en warning
      et laisse `migrate` / le démarrage se poursuivre.
    """
    if getattr(sender, "name", None) != "gestion" or using != "default":
        return
    try:
        charger_referentiel_hmd()
    except DatabaseError as exc:
        logger.warning("Chargement du référentiel SIG-DIIS ignoré (base indisponible) : %s", exc)
