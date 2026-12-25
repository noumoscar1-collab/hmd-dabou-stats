import os
from django.core.management import call_command

def build():
    call_command('collectstatic', interactive=False)
    call_command('migrate', interactive=False)

if __name__ == '__main__':
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    import django
    django.setup()
    build()
