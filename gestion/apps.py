from django.apps import AppConfig


class GestionConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'gestion'
    verbose_name = 'Gestion hospitalière HMD'

    def ready(self):
        # Branche le chargement idempotent du référentiel SIG-DIIS après `migrate`.
        from . import signaux  # noqa: F401
