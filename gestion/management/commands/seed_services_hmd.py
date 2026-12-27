"""Restaure les 23 services de l'HMD de façon idempotente (SQLite / PostgreSQL)."""

from django.core.management.base import BaseCommand

from gestion.donnees_hmd import SERVICES_HMD, synchroniser_services_hmd
from gestion.models import Service


class Command(BaseCommand):
    help = (
        "Insère ou met à jour les 23 services de l'Hôpital Méthodiste de Dabou "
        "sans doublons et sans modifier le statut actif/inactif choisi par l'administrateur."
    )

    def handle(self, *args, **options):
        crees, mis_a_jour = synchroniser_services_hmd()
        actifs = Service.objects.filter(actif=True).count()
        inactifs = Service.objects.filter(actif=False).count()
        self.stdout.write(self.style.SUCCESS(
            f"Services HMD : {len(SERVICES_HMD)} référencés | "
            f"{crees} créé(s), {mis_a_jour} mis à jour | "
            f"{actifs} actif(s), {inactifs} inactif(s)."
        ))
        self.stdout.write(
            "Astuce : relancez cette commande à tout moment sur Render ; "
            "elle ne supprime aucun service ni historique."
        )
