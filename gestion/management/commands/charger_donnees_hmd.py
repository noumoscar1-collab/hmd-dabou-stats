"""Charge les données de référence de l'Hôpital Méthodiste de Dabou.

Inclut de façon idempotente :
- les 23 services de l'établissement,
- les indicateurs de base personnalisables par service,
- le référentiel complet des 82 tableaux du Rapport Mensuel de l'Hôpital Général
  (SIG - DIIS, version Août 2020, République de Côte d'Ivoire).

La logique est partagée avec la migration 0016 et le hook `post_migrate` via
`gestion.referentiel_sig` : `migrate` peuple automatiquement la base en production.
"""

from django.core.management.base import BaseCommand

from gestion.donnees_hmd import SERVICES_HMD
from gestion.referentiel_sig import TABLEAUX_SIG, charger_referentiel_hmd

# Alias conservés pour compatibilité des imports existants.
SERVICES = SERVICES_HMD


class Command(BaseCommand):
    help = "Charge les services, indicateurs de base et les tableaux du rapport SIG-DIIS de l'HMD."

    def handle(self, *args, **options):
        services_crees, tableaux_crees, indicateurs_crees = charger_referentiel_hmd()
        self.stdout.write(self.style.SUCCESS(
            f"Services : {services_crees} créés, {len(SERVICES) - services_crees} déjà présents."
        ))
        self.stdout.write(self.style.SUCCESS(
            f"Tableaux SIG-DIIS : {tableaux_crees} créés, "
            f"{len(TABLEAUX_SIG) - tableaux_crees} déjà présents."
        ))
        self.stdout.write(self.style.SUCCESS(f"Indicateurs : {indicateurs_crees} créés."))
