"""Charge les données de référence de l'Hôpital Méthodiste de Dabou.

Inclut :
- les services de l'établissement,
- les indicateurs de base personnalisables par service,
- le référentiel complet des 82 tableaux du Rapport Mensuel de l'Hôpital Général
  (SIG - DIIS, version Août 2020, République de Côte d'Ivoire).
"""

from django.core.management.base import BaseCommand

from gestion.models import IndicateurStatistique, Service, TableauSIG

SERVICES = [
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

INDICATEURS_COMMUNS = [
    ("CONSULTANTS", "Nombre de consultants", "nombre", "patients"),
    ("CONSULTATIONS", "Nombre de consultations", "nombre", "consultations"),
]
INDICATEURS_HOSPIT = [
    ("LITS", "Nombre de lits", "nombre", "lits"),
    ("JOURNEES", "Journées d'hospitalisation", "nombre", "journées"),
    ("ADMISSIONS", "Admissions", "nombre", "admissions"),
    ("DMS", "Durée moyenne de séjour (DMS)", "moyenne", "jours"),
    ("TO", "Taux d'occupation (TO)", "taux", "%"),
]
INDICATEURS_LABO = [
    ("EXAMENS", "Total examens réalisés", "nombre", "examens"),
    ("HEMATO", "Hématologie", "nombre", "examens"),
    ("BIO", "Biologie", "nombre", "examens"),
    ("BACTERIO", "Bactériologie", "nombre", "examens"),
    ("PARASITO", "Parasitologie", "nombre", "examens"),
    ("IMMUNO", "Immunologie", "nombre", "examens"),
]
INDICATEURS_IMAGERIE = [
    ("TOTAL", "Total examens imagerie", "nombre", "examens"),
    ("ECHO", "Échographies", "nombre", "examens"),
    ("RADIO_OS", "Radiographie osseuse", "nombre", "examens"),
    ("RADIO_PULM", "Radiographie pulmonaire", "nombre", "examens"),
    ("SCANNER", "Scanner", "nombre", "examens"),
]
INDICATEURS_BLOC = [
    ("TOTAL", "Total interventions", "nombre", "interventions"),
]
INDICATEURS_MAT = [
    ("CPN1", "CPN1", "nombre", "femmes"),
    ("CPN4", "CPN4", "nombre", "femmes"),
    ("ACCOUCHEMENTS", "Accouchements assistés", "nombre", "accouchements"),
    ("CESARIENNES", "Césariennes", "nombre", "actes"),
    ("NAISSANCES_VIVANTES", "Naissances vivantes", "nombre", "naissances"),
]

# (code, section, sous_section, titre, code_service_cible)
TABLEAUX_SIG = [
    # I. ACTIVITÉS — I.1 Consultations et soins
    ("1", "I", "I.1. Activités de consultations et de soins", "Activités de consultations curatives", "MED-GEN"),
    ("2", "I", "I.1. Activités de consultations et de soins", "Activités de soins infirmiers", "MED-GEN"),
    # I.2 Suivi de la mère et de l'enfant
    ("3", "I", "I.2.1. Consultations prénatales", "Consultations prénatales", "MATERNITE"),
    ("4", "I", "I.2.1. Consultations prénatales", "Dépistage des grossesses à risque", "MATERNITE"),
    ("5", "I", "I.2.1. Consultations prénatales", "Prévention au cours de la grossesse", "MATERNITE"),
    ("6", "I", "I.2.2. Accouchements et consultations postnatales", "Lieu d'accouchement", "MATERNITE"),
    ("7", "I", "I.2.2. Accouchements et consultations postnatales", "Statut vaccinal au VAT à l'accouchement", "MATERNITE"),
    ("8", "I", "I.2.2. Accouchements et consultations postnatales", "Issue de la grossesse", "MATERNITE"),
    ("9", "I", "I.2.2. Accouchements et consultations postnatales", "Évacuation des mères et des nouveau-nés / Complications obstétricales", "MATERNITE"),
    ("10a", "I", "I.2.2. Accouchements et consultations postnatales", "Déclaration de naissance en salle d'accouchement", "MATERNITE"),
    ("10b", "I", "I.2.2. Accouchements et consultations postnatales", "Consultations postnatales", "MATERNITE"),
    ("11a", "I", "I.2.3. Distribution de MILDA et Vitamine A", "Distribution de MILDA aux enfants", "PED"),
    ("11b", "I", "I.2.3. Distribution de MILDA et Vitamine A", "Déclaration de naissance en séance de vaccination", "PED"),
    ("12", "I", "I.2.3. Distribution de MILDA et Vitamine A", "Supplémentation en vitamine A et déparasitage des enfants de moins de 5 ans", "PED"),
    ("13a", "I", "I.2.4. Évaluation nutritionnelle et malnutrition", "État nutritionnel", "PED"),
    ("13b", "I", "I.2.4. Évaluation nutritionnelle et malnutrition", "Prise en charge de la malnutrition aiguë", "PED"),
    # I.3 Lutte contre le VIH/Sida
    ("14", "I", "I.3. Lutte contre le VIH/Sida", "Conseils et dépistage (hormis PTME)", "MED-GEN"),
    ("15", "I", "I.3. Lutte contre le VIH/Sida", "Conseils et dépistage VIH chez la population à haut risque", "MED-GEN"),
    ("16", "I", "I.3. Lutte contre le VIH/Sida", "Dépistage du VIH chez les patients présentant une IST", "MED-GEN"),
    ("17", "I", "I.3. Lutte contre le VIH/Sida", "Conseil et dépistage en CPN, maternité et postnatal (PTME)", "MATERNITE"),
    ("18", "I", "I.3. Lutte contre le VIH/Sida", "Suivi des mères et des enfants nés de mères séropositives au VIH", "MATERNITE"),
    ("19", "I", "I.3. Lutte contre le VIH/Sida", "Dépistage du VIH chez les enfants nés de mère séropositive", "PED"),
    ("20", "I", "I.3. Lutte contre le VIH/Sida", "Soins au PVVIH — Nouveaux patients enregistrés et patients suivis", "MED-GEN"),
    ("21a", "I", "I.3. Lutte contre le VIH/Sida", "Suivi biologique des PVVIH", "LABO"),
    ("21b", "I", "I.3. Lutte contre le VIH/Sida", "Suivi des patients stables et soins différenciés", "MED-GEN"),
    ("22", "I", "I.3. Lutte contre le VIH/Sida", "Évaluation nutritionnelle des PVVIH", "MED-GEN"),
    ("23", "I", "I.3. Lutte contre le VIH/Sida", "Patients sous traitement ARV", "MED-GEN"),
    ("24", "I", "I.3. Lutte contre le VIH/Sida", "Soins préventifs / Coïnfection TB/VIH", "MED-GEN"),
    ("25", "I", "I.3. Lutte contre le VIH/Sida", "Accident d'exposition au sang (AES) / Prophylaxie pré-exposition (PrEP)", "URGENCES"),
    ("26", "I", "I.3. Lutte contre le VIH/Sida", "Patients absents, perdus de vue ou décédés sous ARV", "MED-GEN"),
    ("27", "I", "I.3. Lutte contre le VIH/Sida", "Suivi de cohorte (12 mois)", "MED-GEN"),
    # I.4 CCC
    ("28", "I", "I.4. Communication pour le Changement de Comportement (CCC)", "CCC", "ADMIN"),
    # I.5 Cancer du col de l'utérus
    ("29", "I", "I.5. Dépistage du cancer du col de l'utérus", "Dépistage du cancer du col de l'utérus par l'IVA", "GYNECO"),
    # I.6 Planification familiale
    ("30a", "I", "I.6. Planification familiale", "Contraception moderne", "GYNECO"),
    ("30b", "I", "I.6. Planification familiale", "Autres indicateurs d'activités en PF", "GYNECO"),
    ("30c", "I", "I.6. Planification familiale", "Gestion de stock de contraceptifs", "GYNECO"),
    # II. MORBIDITÉ
    ("31", "II", "", "Maladies infectieuses (Consultations C, Hospitalisés H, Référés)", "MED-GEN"),
    ("32", "II", "", "Maladies néonatales et congénitales", "HOSP-PED"),
    ("33", "II", "", "Infections sexuellement transmissibles", "MED-GEN"),
    ("34", "II", "", "Violences basées sur le genre", "URGENCES"),
    ("35", "II", "", "Maladies non infectieuses et facteurs de risque cardiovasculaire", "MED-GEN"),
    ("36", "II", "", "Affections bucco-dentaires", "DENTAIRE"),
    ("37", "II", "", "Traitements réalisés au cabinet dentaire", "DENTAIRE"),
    # III. DIABÈTE
    ("38", "III", "", "Activités de prise en charge de malades diabétiques", "MED-GEN"),
    # IV. HOSPITALISATIONS (4 tableaux par service : activité, admission, sortie, transfusion)
    ("39", "IV", "IV.1. Médecine", "Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO)", "HOSP-MED"),
    ("40", "IV", "IV.1. Médecine", "Mode d'admission", "HOSP-MED"),
    ("41", "IV", "IV.1. Médecine", "Mode de sortie (domicile, décès, mutations, contre avis médical)", "HOSP-MED"),
    ("42", "IV", "IV.1. Médecine", "Transfusion sanguine", "HOSP-MED"),
    ("43", "IV", "IV.2. Gynécologie-Obstétrique", "Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO)", "HOSP-GYNE"),
    ("44", "IV", "IV.2. Gynécologie-Obstétrique", "Mode d'admission", "HOSP-GYNE"),
    ("45", "IV", "IV.2. Gynécologie-Obstétrique", "Mode de sortie (domicile, décès, mutations, contre avis médical)", "HOSP-GYNE"),
    ("46", "IV", "IV.2. Gynécologie-Obstétrique", "Transfusion sanguine", "HOSP-GYNE"),
    ("47", "IV", "IV.3. Pédiatrie", "Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO)", "HOSP-PED"),
    ("48", "IV", "IV.3. Pédiatrie", "Mode d'admission", "HOSP-PED"),
    ("49", "IV", "IV.3. Pédiatrie", "Mode de sortie (domicile, décès, mutations, contre avis médical)", "HOSP-PED"),
    ("50", "IV", "IV.3. Pédiatrie", "Transfusion sanguine", "HOSP-PED"),
    ("51", "IV", "IV.4. Chirurgie", "Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO)", "HOSP-CHIR"),
    ("52", "IV", "IV.4. Chirurgie", "Mode d'admission", "HOSP-CHIR"),
    ("53", "IV", "IV.4. Chirurgie", "Mode de sortie (domicile, décès, mutations, contre avis médical)", "HOSP-CHIR"),
    ("54", "IV", "IV.4. Chirurgie", "Transfusion sanguine", "HOSP-CHIR"),
    ("55", "IV", "IV.5. ORL", "Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO)", "ORL"),
    ("56", "IV", "IV.5. ORL", "Mode d'admission", "ORL"),
    ("57", "IV", "IV.5. ORL", "Mode de sortie (domicile, décès, mutations, contre avis médical)", "ORL"),
    ("58", "IV", "IV.5. ORL", "Transfusion sanguine", "ORL"),
    ("59", "IV", "IV.6. Dermatologie", "Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO)", "DERMATO"),
    ("60", "IV", "IV.6. Dermatologie", "Mode d'admission", "DERMATO"),
    ("61", "IV", "IV.6. Dermatologie", "Mode de sortie (domicile, décès, mutations, contre avis médical)", "DERMATO"),
    ("62", "IV", "IV.6. Dermatologie", "Transfusion sanguine", "DERMATO"),
    ("63", "IV", "IV.7. Ophtalmologie", "Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO)", "OPHTALMO"),
    ("64", "IV", "IV.7. Ophtalmologie", "Mode d'admission", "OPHTALMO"),
    ("65", "IV", "IV.7. Ophtalmologie", "Mode de sortie (domicile, décès, mutations, contre avis médical)", "OPHTALMO"),
    ("66", "IV", "IV.7. Ophtalmologie", "Transfusion sanguine", "OPHTALMO"),
    # V. MORTALITÉ
    ("67", "V", "", "Causes des décès enregistrés (par tranche d'âge et sexe M/F)", "ADMIN"),
    ("68", "V", "", "Décès maternel et néonatal", "MATERNITE"),
    ("69", "V", "", "Décès liés aux maladies néonatales et congénitales (P07–Q89)", "HOSP-PED"),
    # VI. TESTS RAPIDES
    ("70", "VI", "", "Diagnostics biologiques du paludisme (TDR)", "LABO"),
    ("71", "VI", "", "Réalisation des tests du VIH (niveau poste)", "LABO"),
    # VII. ÉQUIPEMENTS TECHNIQUES
    ("72", "VII", "VII.1. Bloc opératoire", "Type d'interventions chirurgicales", "BLOC"),
    ("73", "VII", "VII.1. Bloc opératoire", "Nombre total de kits (K)", "BLOC"),
    ("74", "VII", "VII.2. Laboratoire", "Examens par spécialité & nombre de B", "LABO"),
    ("75", "VII", "VII.2. Laboratoire", "Gouttes épaisses (GE) paludisme", "LABO"),
    ("76", "VII", "VII.2. Laboratoire", "Diagnostics confirmés (PCR, RPR, Trypanosomiase, Onchocercose, Bilharzioses, Tuberculose, Méningite, Filariose)", "LABO"),
    ("77", "VII", "VII.2. Laboratoire", "Tests VIH laboratoire", "LABO"),
    ("78", "VII", "VII.3. Radiologie", "Examens de radiologie / imagerie (osseuse, pulmonaire, ASP, échographies, autres)", "IMAGERIE"),
    # VIII. GESTION
    ("79", "VIII", "VIII.1. Gestion des produits sanguins", "Produits sanguins (commandés, reçus, distribués)", "ADMIN"),
    ("80", "VIII", "VIII.2. Gestion des finances", "Prestations et recettes (Gratuit, CMU, CMU+, Indigents, Part structure)", "ADMIN"),
    ("81", "VIII", "VIII.2. Gestion des finances", "État des ressources (Montant FCFA)", "ADMIN"),
    ("82", "VIII", "VIII.2. Gestion des finances", "Nature des dépenses (BGE, Ressources propres, Total)", "ADMIN"),
]


class Command(BaseCommand):
    help = "Charge les services, indicateurs de base et les tableaux du rapport SIG-DIIS de l'HMD."

    def handle(self, *args, **options):
        created_services = 0
        services = {}
        for code, nom, type_s in SERVICES:
            obj, created = Service.objects.get_or_create(
                code=code, defaults={"nom": nom, "type_service": type_s}
            )
            services[code] = obj
            if created:
                created_services += 1
        self.stdout.write(self.style.SUCCESS(
            f"Services : {created_services} créés, {len(SERVICES) - created_services} déjà présents."
        ))

        created_tableaux = 0
        for ordre, (code, section, sous_section, titre, service_code) in enumerate(TABLEAUX_SIG, start=1):
            _, created = TableauSIG.objects.get_or_create(
                code=code,
                defaults={
                    "ordre": ordre,
                    "section": section,
                    "sous_section": sous_section,
                    "titre": titre,
                    "service_cible": services.get(service_code),
                },
            )
            if created:
                created_tableaux += 1
        self.stdout.write(self.style.SUCCESS(
            f"Tableaux SIG-DIIS : {created_tableaux} créés, {len(TABLEAUX_SIG) - created_tableaux} déjà présents."
        ))

        def ensure(service_code, indicateurs):
            service = services.get(service_code)
            if not service:
                return 0
            n = 0
            for code, lib, typ, unite in indicateurs:
                _, created = IndicateurStatistique.objects.get_or_create(
                    service=service, code=code,
                    defaults={"libelle": lib, "type_calcul": typ, "unite": unite}
                )
                if created:
                    n += 1
            return n

        total = 0
        for code, *_ in SERVICES:
            if code.startswith("HOSP-"):
                total += ensure(code, INDICATEURS_HOSPIT)
            elif code == "LABO":
                total += ensure(code, INDICATEURS_LABO)
            elif code == "IMAGERIE":
                total += ensure(code, INDICATEURS_IMAGERIE)
            elif code == "BLOC":
                total += ensure(code, INDICATEURS_BLOC)
            elif code == "MATERNITE":
                total += ensure(code, INDICATEURS_MAT)
            elif code not in ("ADMIN",):
                total += ensure(code, INDICATEURS_COMMUNS)
        self.stdout.write(self.style.SUCCESS(f"Indicateurs : {total} créés."))
