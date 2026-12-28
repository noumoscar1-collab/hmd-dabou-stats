import os
from django.core.management import call_command

def build():
    call_command('collectstatic', interactive=False)
    call_command('migrate', interactive=False)
    # Idempotent : garantit les 23 services, les 88 tableaux SIG-DIIS et les
    # indicateurs de base (déjà amortis par la migration 0016 / post_migrate).
    call_command('charger_donnees_hmd', interactive=False)

if __name__ == '__main__':
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    import django
    django.setup()
    build()
