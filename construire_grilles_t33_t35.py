"""Activation du mini-lot T33–T35 dans `gestion/data/grilles_sig_pilotes.json`.

Sources retenues (conformément au schéma pivot existant) :
- T33 (Infections sexuellement transmissibles) : tableau source à 9 colonnes,
  4 rubriques de syndromes. Les colonnes d'âge sont conservées telles quelles
  (0-28j puis 10-14 à 50+) ; `Total` et `Référés` restent saisissables pour
  éviter une somme additive erronée de tranches qui se recoupent.
- T34 (Violences basées sur le genre) : tableau source à 8 colonnes,
  3 rubriques « Survivants ». Aucun total dans la source : aucun n'est inventé.
- T35 (Maladies non infectieuses et facteurs de risque cardiovasculaire) :
  la source tabulaire détaillée est le formulaire officiel (P28–P30), soit
  7 tranches d'âge ventilées M/F + Total M/F + Cas référés M/F, et les
  rubriques CIM par famille. Le CIM et le libellé sont regroupés dans la
  colonne de libellé unique du pivot (convention T31/T32).

Règles :
- seules les 3 specifications du mini-lot sont ajoutées ; les 38 grilles déjà
  activées sont vérifiées par empreinte canonique avant/après écriture ;
- T37/T68 et T38 ayant été activés séparément par `construire_grilles_t37_t68.py`
  et `construire_grilles_t38.py`, les 44 autres codes hors périmètre (dont T36,
  T39–T67, T69–T82) restent exclus ;
- aucun libellé de commentaire ou d'affichage ambigu n'est bricolé dans le
  JSON : les précisions d'affichage sont proposées dans le seed documenté
  `gestion/data/surcharges_libelles_sig_recommandees.json` et appliquées via
  `SurchargeLibelleSIG` / `appliquer_surcharges_libelles`.

Usage (depuis la racine du projet Django) :
    .venv/Scripts/python.exe construire_grilles_t33_t35.py
"""

from __future__ import annotations

import copy
import hashlib
import json
import pathlib
import sys

import django

BASE_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))
import os
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from gestion.grilles_sig import compiler_spec_pivot, valider_spec_pivot  # noqa: E402

CHEMIN_JSON = BASE_DIR / "gestion" / "data" / "grilles_sig_pilotes.json"


def empreinte(spec):
    """Empreinte canonique d'une spec (comparaison avant/après sans formatage)."""
    brut = json.dumps(spec, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(brut.encode("utf-8")).hexdigest()


def _colonnes_simple(entetes, cle_libelle="libelle"):
    """Construit colonnes + fusions 1 niveau pour un tableau à en-tête simple."""
    colonnes = [
        {"cle": cle_libelle, "libelle": entetes[0], "position": 1},
    ]
    fusions = [
        {"zone": "entete", "ligne": 1, "colonne": 1, "rowspan": 1, "colspan": 1,
         "texte": entetes[0], "type": "entete", "cls": ""},
    ]
    for pos, texte in enumerate(entetes[1:], start=2):
        cle = _cle(texte)
        colonnes.append({"cle": cle, "libelle": texte, "position": pos})
        fusions.append({"zone": "entete", "ligne": 1, "colonne": pos, "rowspan": 1,
                        "colspan": 1, "texte": texte, "type": "entete", "cls": ""})
    return colonnes, fusions


def _cle(texte):
    """Clé technique stable dérivée d'un libellé d'en-tête (ASCII)."""
    import re
    import unicodedata
    base = unicodedata.normalize("NFKD", str(texte))
    base = "".join(c for c in base if not unicodedata.combining(c))
    base = re.sub(r"[^a-z0-9]+", "_", base.lower()).strip("_")
    return base


def construire_t33():
    """T33 — Infections sexuellement transmissibles (fidèle à la source tabulaire)."""
    entetes = [
        "Syndromes / Infections", "0-28j", "10-14", "15-19", "20-24",
        "25-49", "50+", "Total", "Référés",
    ]
    colonnes, fusions = _colonnes_simple(entetes)
    # `0-28j` se recoupe avec les tranches suivantes : Total et Référés sont
    # saisis (aucune formule sl) pour ne pas additionner des périodes qui se
    # chevauchent.
    rubriques = [
        ("ecoulement_uretral_masculin_douleur_prurit",
         "Écoulement urétral masculin / douleur / prurit"),
        ("ecoulement_vaginal_brulure_prurit_odeur",
         "Écoulement vaginal / brûlure / prurit / odeur"),
        ("ulceration_genitale_bubon_douleurs_testiculaires",
         "Ulcération génitale / bubon / Douleurs testiculaires"),
        ("douleurs_abdominales_basses_conjonctivite_nouveau_ne_condylomes",
         "Douleurs abdominales basses / Conjonctivite nouveau-né / Condylomes"),
    ]
    return {
        "code_tableau": "33",
        "titre": "Infections sexuellement transmissibles",
        "titre_complet": "Tableau 33 : Infections sexuellement transmissibles",
        "section": "II",
        "sous_section": "",
        "unite": "cas",
        "note": "Noter au cours du mois, par syndrome ou infection, le nombre de cas par tranche d'âge "
                "selon les colonnes du formulaire (0-28j puis 10-14 à 50+), ainsi que le total et le "
                "nombre de cas référés. Le total et les référés sont reportés tels qu'enregistrés : "
                "les tranches 0-28j et 10-14 à 50+ n'étant pas additives, aucune somme automatique "
                "n'est appliquée.",
        "services_attribues": ["MED-GEN"],
        "colonnes": colonnes,
        "fusions": fusions,
        "lignes": [
            {"cle": cle, "libelle": texte, "type": "S", "classe_html": "",
             "colonnes_bloquees": []}
            for cle, texte in rubriques
        ],
        "cellules_calculees": [],
    }


def construire_t34():
    """T34 — Violences basées sur le genre (fidèle à la source tabulaire)."""
    entetes = [
        "Indicateurs", "0-4", "5-9", "10-14", "15-19", "20-24", "25-49", "50+",
    ]
    colonnes, fusions = _colonnes_simple(entetes)
    rubriques = [
        ("survivants_violences_sexuelles_consultes_72h",
         "Survivants aux violences sexuelles consultés dans les 72h"),
        ("survivants_pris_en_charge_etablissement",
         "Survivants pris en charge dans l'établissement"),
        ("survivants_referes_autre_structure",
         "Survivants référés vers une autre structure"),
    ]
    return {
        "code_tableau": "34",
        "titre": "Violences basées sur le genre",
        "titre_complet": "Tableau 34 : Violences basées sur le genre",
        "section": "II",
        "sous_section": "",
        "unite": "personnes",
        "note": "Noter au cours du mois, par tranche d'âge, le nombre de survivants aux violences "
                "sexuelles consultés dans les 72 heures, le nombre de survivants pris en charge dans "
                "l'établissement et le nombre de survivants référés vers une autre structure. Le "
                "formulaire ne comportant pas de colonne Total, aucun total n'est calculé.",
        "services_attribues": ["URGENCES"],
        "colonnes": colonnes,
        "fusions": fusions,
        "lignes": [
            {"cle": cle, "libelle": texte, "type": "S", "classe_html": "",
             "colonnes_bloquees": []}
            for cle, texte in rubriques
        ],
        "cellules_calculees": [],
    }


# Tranches d'âge du formulaire T35 (7 tranches × M/F, puis Total M/F et Cas référés M/F).
_TRANCHES_T35 = [
    ("0_4", "0-4 ans"),
    ("5_9", "5-9 ans"),
    ("10_14", "10-14 ans"),
    ("15_19", "15-19 ans"),
    ("20_24", "20-24 ans"),
    ("25_49", "25-49 ans"),
    ("50_plus", "50 ans et +"),
]

# Rubriques T35 : (code CIM ou "", libellé, clé stable).
# Les codes et intitulés suivent la liste officielle des rubriques par famille ;
# les lignes sans code dans le formulaire sont conservées sans code inventé.
_RUBRIQUES_T35 = [
    ("Maladies du sang", [
        ("", "Anémie", "anemie"),
        ("D57", "Drépanocytose", "d57_drepanocytose"),
        ("D56", "Thalassémie", "d56_thalassemie"),
    ]),
    ("Maladies endocriniennes", [
        ("R03.0", "HTA sans antécédent de HTA connu chez les adultes, y compris femme enceinte",
         "r03_0_hta_sans_antecedent_adultes"),
        ("", "HTA sans antécédent de HTA connu chez les femmes enceintes (adultes)",
         "hta_sans_antecedent_femmes_enceintes"),
        ("", "HTA avec antécédent de HTA connu chez les adultes, y compris femme enceinte",
         "hta_avec_antecedent_adultes"),
        ("", "HTA avec antécédent de HTA connu chez les femmes enceintes (adultes)",
         "hta_avec_antecedent_femmes_enceintes"),
        ("R73.9", "Hyperglycémie sans antécédents de diabète connu",
         "r73_9_hyperglycemie_sans_antecedents"),
        ("", "Diabète avec antécédent de diabète connu", "diabete_avec_antecedent_connu"),
        ("", "Diabète sans antécédent de diabète connu", "diabete_sans_antecedent_connu"),
        ("O24", "Diabète gestationnel", "o24_diabete_gestationnel"),
        ("E01", "Goitre", "e01_goitre"),
        ("I21", "Infarctus du myocarde", "i21_infarctus_du_myocarde"),
        ("E90", "Autres maladies endocriniennes", "e90_autres_maladies_endocriniennes"),
    ]),
    ("Maladies neurologiques", [
        ("G04", "Encéphalite", "g04_encephalite"),
        ("G64", "Affections des nerfs et racines", "g64_affections_nerfs_racines"),
        ("", "Troubles psychiatriques", "troubles_psychiatriques"),
        ("", "Retard psychomoteurs", "retard_psychomoteurs"),
        ("G40", "Épilepsie", "g40_epilepsie"),
        ("G81", "Hémiplégie", "g81_hemiplegie"),
        ("G82.2", "Paraplégie", "g82_2_paraplegie"),
        ("G82.5", "Tétraplégie", "g82_5_tetraplegie"),
        ("R40.2", "Coma", "r40_2_coma"),
        ("G98", "Autres maladies neurologiques", "g98_autres_maladies_neurologiques"),
    ]),
    ("Maladies cardio-vasculaires", [
        ("I26", "Embolie pulmonaire", "i26_embolie_pulmonaire"),
        ("I51", "Coronaropathies", "i51_coronaropathies"),
        ("I10", "Maladie hypertensive", "i10_maladie_hypertensive"),
        ("I11", "Cardiopathie hypertensive", "i11_cardiopathie_hypertensive"),
        ("I25", "Cardiopathie ischémique", "i25_cardiopathie_ischemique"),
        ("", "Crise cardiaque", "crise_cardiaque"),
        ("I64", "Accident vasculaire cérébral (AVC)", "i64_accident_vasculaire_cerebral"),
        ("I67", "Maladies cérébrovasculaires", "i67_maladies_cerebrovasculaires"),
        ("I98", "Autres maladies cardio-vasculaires", "i98_autres_maladies_cardio_vasculaires"),
    ]),
    ("Maladies des voies respiratoires", [
        ("J45", "Asthme", "j45_asthme"),
        ("J67", "Pneumopathie par hypersensibilité aux poussières organiques",
         "j67_pneumopathie_hypersensibilite_poussieres"),
        ("J96", "Insuffisance respiratoire", "j96_insuffisance_respiratoire"),
        ("J98", "Autres troubles respiratoires", "j98_autres_troubles_respiratoires"),
    ]),
    ("Maladies de l'appareil digestif", [
        ("K30", "Dyspepsie fonctionnelle", "k30_dyspepsie_fonctionnelle"),
        ("K31", "Autres maladies de l'estomac et du duodénum", "k31_estomac_duodenum"),
        ("K64", "Hémorroïdes et thrombose veineuse périanale", "k64_hemorroides_thrombose"),
        ("K74", "Cirrhose du foie", "k74_cirrhose_foie"),
        ("K76", "Autres maladies du foie", "k76_autres_maladies_foie"),
        ("K92", "Autres maladies digestives", "k92_autres_maladies_digestives"),
    ]),
    ("Maladies génito-urinaires", [
        ("N17", "Insuffisance rénale aiguë", "n17_insuffisance_renale_aigue"),
        ("N18", "Maladie rénale chronique", "n18_maladie_renale_chronique"),
        ("N28", "Autres maladies du rein", "n28_autres_maladies_rein"),
        ("N36", "Autres affections de l'urètre", "n36_autres_affections_uretre"),
        ("N43", "Hydrocèle", "n43_hydrocele"),
        ("N44", "Torsion du testicule", "n44_torsion_testicule"),
        ("C61", "Tumeur maligne de la prostate", "c61_tumeur_maligne_prostate"),
        ("N50", "Autres affections des organes génitaux de l'homme",
         "n50_autres_affections_organes_genitaux_homme"),
    ]),
    ("Gynéco-obstétrique", [
        ("N80", "Endométriose", "n80_endometriose"),
        ("N81", "Prolapsus génital", "n81_prolapsus_genital"),
        ("N82", "Fistule appareil génital de la femme", "n82_fistule_appareil_genital"),
        ("N83", "Kystes de l'ovaire", "n83_kystes_ovaire"),
        ("C57", "Cancer génital", "c57_cancer_genital"),
        ("D25", "Fibrome utérin", "d25_fibrome_uterin"),
        ("N60", "Dysplasies mammaires bénignes", "n60_dysplasies_mammaires"),
        ("O00", "Grossesse extra-utérine", "o00_grossesse_extra_uterine"),
        ("O14", "Pré éclampsie", "o14_pre_eclampsie"),
        ("O15", "Éclampsie", "o15_eclampsie"),
    ]),
    ("Traumatismes", [
        ("V99", "Accident de la voie publique", "v99_accident_voie_publique"),
        ("T14", "Autres lésions traumatiques", "t14_autres_lesions_traumatiques"),
    ]),
    ("Maladies diverses", [
        ("T30", "Brûlures", "t30_brulures"),
        ("", "Morsure de serpent", "morsure_de_serpent"),
        ("", "Tentative de suicide", "tentative_de_suicide"),
        ("W69", "Noyade et submersion dans des eaux naturelles", "w69_noyade_eaux_naturelles"),
        ("W67", "Noyade et submersion dans une piscine", "w67_noyade_piscine"),
        ("W65", "Noyade et submersion dans une baignoire", "w65_noyade_baignoire"),
        ("W74", "Noyade et submersion, sans précision", "w74_noyade_sans_precision"),
        ("", "Autres maladies non infectieuses", "autres_maladies_non_infectieuses"),
    ]),
]


def construire_t35():
    """T35 — Maladies non infectieuses et facteurs de risque cardiovasculaire.

    Structure à 2 niveaux d'en-tête (tranche d'âge × M/F), 19 colonnes
    feuilles et une ligne par rubrique CIM regroupée par famille.
    """
    colonnes = [{"cle": "libelle", "libelle": "CIM / Maladies", "position": 1}]
    fusions = [{"zone": "entete", "ligne": 1, "colonne": 1, "rowspan": 2, "colspan": 1,
                "texte": "CIM / Maladies", "type": "entete", "cls": ""}]
    pos = 2
    for prefix, lib_tranche in _TRANCHES_T35:
        fusions.append({"zone": "entete", "ligne": 1, "colonne": pos, "rowspan": 1,
                        "colspan": 2, "texte": lib_tranche, "type": "entete", "cls": ""})
        for sexe, lib_sexe in (("m", "M"), ("f", "F")):
            cle = f"{prefix}_{sexe}"
            colonnes.append({"cle": cle, "libelle": f"{prefix.replace('_', '-')} — {lib_sexe}",
                             "position": pos})
            fusions.append({"zone": "entete", "ligne": 2, "colonne": pos, "rowspan": 1,
                            "colspan": 1, "texte": lib_sexe, "type": "entete", "cls": ""})
            pos += 1

    # Total M/F (calculé) et Cas référés M/F (saisi).
    for prefix, texte_groupe in (("total", "Total"), ("referes", "Cas référés")):
        fusions.append({"zone": "entete", "ligne": 1, "colonne": pos, "rowspan": 1,
                        "colspan": 2, "texte": texte_groupe, "type": "entete", "cls": ""})
        for sexe, lib_sexe in (("m", "M"), ("f", "F")):
            cle = f"{prefix}_{sexe}"
            colonnes.append({"cle": cle, "libelle": f"{texte_groupe} — {lib_sexe}",
                             "position": pos})
            fusions.append({"zone": "entete", "ligne": 2, "colonne": pos, "rowspan": 1,
                            "colspan": 1, "texte": lib_sexe, "type": "entete", "cls": ""})
            pos += 1

    lignes = []
    calculees = []
    for famille, rubriques in _RUBRIQUES_T35:
        lignes.append({
            "cle": _cle(famille),
            "libelle": famille,
            "type": "SECTION",
            "classe_html": "cat-row",
            "colspan_libelle": len(colonnes),
            "colonnes_bloquees": [],
        })
        for code_cim, libelle, cle in rubriques:
            lignes.append({
                "cle": cle,
                "libelle": f"{code_cim} — {libelle}" if code_cim else libelle,
                "type": "S",
                "classe_html": "",
                "colonnes_bloquees": [],
            })
            # Totaux par sexe : `somme` à sources explicites (les colonnes M/F
            # étant entrelacées, `sl` sur une plage positionnelle mélangerait
            # les deux sexes ; le moteur reste inchangé).
            for sexe in ("m", "f"):
                calculees.append({
                    "ligne": cle,
                    "colonne": f"total_{sexe}",
                    "formule": "somme",
                    "sources": [
                        {"ligne": cle, "colonne": f"{prefix}_{sexe}"}
                        for prefix, _ in _TRANCHES_T35
                    ],
                })

    return {
        "code_tableau": "35",
        "titre": "Maladies non infectieuses et facteurs de risque cardiovasculaire",
        "titre_complet": "Tableau 35 : Maladies non infectieuses et facteurs de risque cardiovasculaire",
        "section": "II",
        "sous_section": "",
        "unite": "cas",
        "note": "Noter au cours du mois, pour chaque maladie ou rubrique, le nombre de cas par tranche "
                "d'âge et par sexe (M et F), ainsi que le nombre de cas référés par sexe. Le code CIM "
                "précède le libellé lorsqu'il est indiqué ; les rubriques sans code sont reportées sous "
                "leur intitulé. Les totaux M et F sont calculés automatiquement à partir des tranches "
                "d'âge. La ventilation par sexe et le détail des regroupements sont à valider avec le "
                "service médical.",
        "services_attribues": ["MED-GEN"],
        "colonnes": colonnes,
        "fusions": fusions,
        "lignes": lignes,
        "cellules_calculees": calculees,
    }


def main():
    brut = json.loads(CHEMIN_JSON.read_text(encoding="utf-8"))
    tableaux = brut["tableaux"]
    avant = {t["code_tableau"]: empreinte(t) for t in tableaux}
    codes_avant = set(avant)
    assert not (codes_avant & {"36", "39", "82"}), "Grille hors périmètre présente : abort"
    # Ce builder réécrit la fin du JSON : refuser les lots activés après T35.
    assert not (codes_avant & {"37", "38", "68"}), "Lots postérieurs présents : abort (JSON non réécrit)"

    nouveaux = [construire_t33(), construire_t34(), construire_t35()]
    for spec in nouveaux:
        # Validation + compilation strictes ; aucun assouplissement du moteur.
        valider_spec_pivot(spec)
        compilee = compiler_spec_pivot(spec)
        print(f"T{spec['code_tableau']} : {compilee['nb_colonnes']} colonnes, "
              f"{compilee['nb_lignes']} lignes, {len(compilee['saisissables'])} saisies, "
              f"{len(compilee['calculees'])} calculées, {len(compilee['bloquees'])} bloquées")

    # Écriture minimale : on ne remplace que les 3 objets du mini-lot à la fin
    # du tableau JSON, en conservant le texte exact de toutes les grilles déjà
    # activées (pas de réindentation ni de reformatage des blocs existants).
    texte = CHEMIN_JSON.read_text(encoding="utf-8")
    fin = texte.rfind("\n  ]\n}")
    if fin < 0:
        raise RuntimeError("Impossible de localiser la fin de la liste 'tableaux' dans le JSON.")
    avant_fermeture = texte[:fin]
    # Idempotence : si le mini-lot a déjà été ajouté en fin de liste, on le
    # retire avant de réécrire les 3 specs (sans toucher aux autres grilles).
    debut_lot = avant_fermeture.rfind('    {\n      "code_tableau": "33"')
    if debut_lot >= 0:
        avant_fermeture = avant_fermeture[:debut_lot].rstrip().rstrip(",")

    bloc_new = "".join(
        ",\n" + "\n".join("    " + lig for lig in json.dumps(
            spec, ensure_ascii=False, indent=2
        ).splitlines())
        for spec in nouveaux
    )
    texte_final = avant_fermeture + bloc_new + texte[fin:]

    # Contrôle final : JSON valide, aucune grille hors mini-lot altérée.
    verif = json.loads(texte_final)
    apres = {t["code_tableau"]: empreinte(t) for t in verif["tableaux"]}
    modifies = [c for c, h in avant.items()
                if c not in ("33", "34", "35") and apres.get(c) != h]
    assert not modifies, f"Grilles hors mini-lot modifiées : {modifies}"
    assert all(str(spec["code_tableau"]) in apres for spec in nouveaux)

    CHEMIN_JSON.write_text(texte_final, encoding="utf-8", newline="\n")
    nb_hors_lot = len(set(avant) - {"33", "34", "35"})
    print(f"OK : {nb_hors_lot} grilles hors lot inchangées, "
          f"{len(nouveaux)} specs du mini-lot écrites ({len(apres)} au total).")


if __name__ == "__main__":
    main()
