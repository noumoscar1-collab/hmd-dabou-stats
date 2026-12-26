"""Utilitaires de copie physique de fichiers média (jamais de partage de référence).

Une copie d'image doit être totalement indépendante : on lit les octets de la
source via `default_storage` puis on écrit un NOUVEAU fichier sous un chemin
UUID unique. Ainsi supprimer ou remplacer une image d'un côté n'affecte jamais
l'autre, que le stockage soit local (FileSystemStorage) ou Cloudflare R2/S3
(S3Boto3Storage).
"""

import uuid
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

EXTENSIONS_IMAGE_AUTORISEES = {".jpg", ".jpeg", ".png", ".webp"}


def dupliquer_fichier_image(fichier_source, dossier="kpi_copies"):
    """Copie physiquement une image et renvoie le nouveau chemin de stockage.

    Renvoie "" si la source est absente ou introuvable dans le stockage.
    """
    nom_source = getattr(fichier_source, "name", "")
    if not nom_source or not default_storage.exists(nom_source):
        return ""

    ext = Path(nom_source).suffix.lower()
    if ext not in EXTENSIONS_IMAGE_AUTORISEES:
        ext = ".png"

    with default_storage.open(nom_source, "rb") as source:
        donnees = source.read()

    nouveau_chemin = f"{dossier}/{uuid.uuid4().hex}{ext}"
    nouveau = default_storage.save(nouveau_chemin, ContentFile(donnees))
    if nouveau == nom_source:
        raise RuntimeError("Copie refusée : le chemin généré est identique à la source.")
    return nouveau


def supprimer_fichier_stocke(nom_fichier):
    """Supprime un fichier du stockage par défaut sans lever d'erreur s'il est absent."""
    if not nom_fichier:
        return False
    try:
        if default_storage.exists(nom_fichier):
            default_storage.delete(nom_fichier)
            return True
    except Exception:
        # Un fichier déjà absent (ou supprimé par un autre processus) ne doit
        # jamais bloquer la mise à jour de la configuration.
        return False
    return False
