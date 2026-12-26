"""Commande conservée uniquement pour compatibilité des anciens scripts de déploiement.

Depuis la première installation autonome, le premier administrateur HMD est créé
directement depuis l'application (/premiere-installation/), SANS variable
d'environnement ni mot de passe exposé dans la configuration du service.

Cette commande ne crée plus rien : elle affiche un avertissement et ne bloque
jamais un déploiement (code de sortie 0).
"""

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "(Déprécié) Utiliser /premiere-installation/ pour créer le premier administrateur."

    def handle(self, *args, **options):
        self.stdout.write(
            self.style.WARNING(
                "creer_superadmin_env est déprécié : les variables DJANGO_SUPERUSER_* "
                "ne sont plus utilisées. Ouvrez /premiere-installation/ sur le site "
                "pour créer le premier compte administrateur, puis retirez cette "
                "commande du Build Command."
            )
        )
