"""
Commande de gestion : crée un superutilisateur Django à partir de variables d'environnement.

Usage (local / Render Shell / build command) :
    python manage.py creer_superadmin_env

Variables d'environnement lues :
    - DJANGO_SUPERUSER_USERNAME
    - DJANGO_SUPERUSER_EMAIL
    - DJANGO_SUPERUSER_PASSWORD

Sécurité :
    - ne crée rien si l'utilisateur existe déjà (idempotent) ;
    - ne fait rien si les variables sont absentes/incomplètes (pas d'erreur bloquante) ;
    - n'affiche JAMAIS le mot de passe dans les logs.
"""

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Crée le superutilisateur initial depuis les variables d'environnement (idempotent)."

    def handle(self, *args, **options):
        username = (os.environ.get("DJANGO_SUPERUSER_USERNAME") or "").strip()
        email = (os.environ.get("DJANGO_SUPERUSER_EMAIL") or "").strip()
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD") or ""

        # Garde-fou : on ne tente la création que si les 3 variables sont fournies.
        if not username or not email or not password:
            self.stdout.write(
                self.style.WARNING(
                    "creer_superadmin_env: variables DJANGO_SUPERUSER_USERNAME/EMAIL/PASSWORD "
                    "absentes ou incomplètes — aucune création."
                )
            )
            return

        User = get_user_model()
        if User.objects.filter(username=username).exists():
            self.stdout.write(self.style.NOTICE(f"creer_superadmin_env: '{username}' existe déjà — aucune action."))
            return

        # Création du superutilisateur (mot de passe hashé par Django).
        User.objects.create_superuser(username=username, email=email, password=password)
        self.stdout.write(self.style.SUCCESS(f"creer_superadmin_env: superutilisateur '{username}' créé."))
