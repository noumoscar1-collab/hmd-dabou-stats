#!/usr/bin/env python
"""Utilitaire de ligne de commande Django pour le projet HMD."""
import os
import sys


def main():
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Django n'est pas installé. Activez l'environnement virtuel .venv "
            "et installez les dépendances (requirements.txt)."
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
