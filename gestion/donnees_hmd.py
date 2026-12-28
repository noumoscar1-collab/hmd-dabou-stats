"""Référentiel canonique des 23 services de l'Hôpital Méthodiste de Dabou (HMD).

Cette liste est la source unique utilisée par :
- la commande `manage.py seed_services_hmd`,
- la commande `manage.py charger_donnees_hmd`,
- la migration de données 0012 (exécutée automatiquement par `manage.py migrate` sur Render),
- l'écran « Services de l'hôpital » (bouton de restauration).

Chaque entrée est un triplet (code, nom, type_service).
"""

from .models import Service

SERVICES_HMD = [
    ("MED-GEN", "Médecine Générale", "consultation"),
    ("PED", "Pédiatrie", "consultation"),
    ("CHIR", "Chirurgie Générale", "consultation"),
    ("GYNECO", "Gynécologie-Obstétrique", "consultation"),
    ("DENTAIRE", "Cabinet Dentaire", "consultation"),
    ("CARDIO", "Cardiologie", "consultation"),
    ("URGENCES", "Urgences", "consultation"),
    ("RHUMATO", "Rhumatologie", "consultation"),
    ("DERMATO", "Dermatologie", "consultation"),
    ("KINE", "Kinésithérapie / Rééducation", "consultation"),
    ("HEPATO", "Hépato-Gastro-Entérologie", "consultation"),
    ("ORL", "ORL", "consultation"),
    ("HEMODIALYSE", "Hémodialyse", "consultation"),
    ("OPHTALMO", "Ophtalmologie", "consultation"),
    ("HOSP-MED", "Hospitalisation Médecine", "hospitalisation"),
    ("HOSP-CHIR", "Hospitalisation Chirurgie", "hospitalisation"),
    ("HOSP-GYNE", "Hospitalisation Gynéco-Obstétrique", "hospitalisation"),
    ("HOSP-PED", "Hospitalisation Pédiatrie", "hospitalisation"),
    ("LABO", "Laboratoire", "plateau_technique"),
    ("IMAGERIE", "Imagerie / Radiologie", "plateau_technique"),
    ("BLOC", "Bloc opératoire", "plateau_technique"),
    ("MATERNITE", "Suivi mère-enfant / Maternité", "consultation"),
    ("ADMIN", "Administration / Statistiques", "administration"),
]


def synchroniser_services_hmd(modele=None):
    """Insère ou met à jour les 23 services HMD sans doublons.

    - `modele` : modèle historique fourni par une migration (`apps.get_model(...)`)
      ou `Service` par défaut pour les commandes/vues applicatives.
    - Idempotent : un service déjà présent n'est pas recréé (son `code` est unique).
    - Le champ `actif` n'est jamais écrasé : la désactivation décidée par un
      administrateur est conservée lors des restaurations suivantes.
    - Un renommage manuel validé (`nom_personnalise=True`) est préservé : la
      synchronisation ne réécrit jamais silencieusement le nom choisi par l'admin.
    - Retourne `(nb_crees, nb_mis_a_jour)`.
    """
    modele = modele or Service
    crees = 0
    mis_a_jour = 0
    for code, nom, type_service in SERVICES_HMD:
        # Étape 1 : création avec les valeurs par défaut si le code est absent.
        objet, cree = modele.objects.get_or_create(
            code=code,
            defaults={"nom": nom, "type_service": type_service, "actif": True},
        )
        if cree:
            crees += 1
            continue
        # Étape 2 : le service existe ; on aligne le type sans toucher à `actif`
        # ni au nom personnalisé validé manuellement par l'administrateur.
        champs_a_maj = []
        nom_protege = bool(getattr(objet, "nom_personnalise", False))
        if objet.nom != nom and not nom_protege:
            objet.nom = nom
            champs_a_maj.append("nom")
        if objet.type_service != type_service:
            objet.type_service = type_service
            champs_a_maj.append("type_service")
        if champs_a_maj:
            objet.save(update_fields=champs_a_maj)
            mis_a_jour += 1
    return crees, mis_a_jour
