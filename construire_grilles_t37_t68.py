"""Activation incrémentale de T37 et T68 dans `gestion/data/grilles_sig_pilotes.json`.

Sources retenues (HTML officiel `Rapport Mensuel de l'Hôpital Général (SIG - DIIS).html`,
tables 41 et 43 ; recoupement avec `gestion/referentiel_sig.py` et `RECOUPEMENT_OCR.md`) :
- T37 (Traitements réalisés au cabinet dentaire, service DENTAIRE) : tableau à 11
  colonnes d'actes et une seule ligne de saisie. Aucun total, aucune ventilation
  d'âge, aucune case grisée dans la source.
- T68 (Décès maternel et néonatal, service MATERNITE) : tableau à 7 colonnes
  (Indicateurs, 8-14, 15-19, 20-24, 25-49, 50+, TOTAL) et 3 lignes. Les tranches
  d'âge sont grisées (`blk colspan=5`) sur les deux lignes de décès néonatal :
  seul leur TOTAL reste saisissable. Le TOTAL des décès maternels est calculé par
  somme des tranches disjointes (`sl`).

Conventions pivot documentées (aucune invention de donnée) :
- T37 : le formulaire source n'a pas de colonne de libellé ni de libellé de ligne.
  Une colonne `libelle` ("Type d'acte") et un libellé de ligne ("Nombre d'actes
  réalisés") sont ajoutés uniquement pour respecter le schéma pivot commun ; les
  11 intitulés d'actes sont conservés textuellement (y compris l'abréviation
  « Détart »).
- T68 : les intitulés, les tranches et les blocages reprennent exactement le HTML.

Pourquoi T37/T68 étaient exclus jusqu'ici : ils servaient uniquement de bornes de
pages lors de la préparation OCR (`RECOUPEMENT_OCR.md`, P31 et P47), pas d'une
incompatibilité du moteur pivot. Leur structure HTML est complète et valide.

Règles :
- seules les 2 specifications du lot sont écrites ; les 41 grilles déjà activées
  sont vérifiées par empreinte canonique avant/après écriture ;
- T38 ayant été activé séparément par `construire_grilles_t38.py`, les 44 autres
  codes du référentiel (dont T36, T39–T67, T69–T82) restent exclus ;
- validation + compilation strictes via `valider_spec_pivot`/`compiler_spec_pivot`.

Usage (depuis la racine du projet Django) :
    .venv/Scripts/python.exe construire_grilles_t37_t68.py
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import pathlib
import sys

import django

BASE_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from gestion.grilles_sig import compiler_spec_pivot, valider_spec_pivot  # noqa: E402

CHEMIN_JSON = BASE_DIR / "gestion" / "data" / "grilles_sig_pilotes.json"
LOT = ("37", "68")


def empreinte(spec):
    """Empreinte canonique d'une spec (comparaison avant/après sans formatage)."""
    brut = json.dumps(spec, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(brut.encode("utf-8")).hexdigest()


def construire_t37():
    """T37 — Traitements réalisés au cabinet dentaire (fidèle au tableau HTML 41)."""
    entetes = [
        "Type d'acte", "OP", "Détart", "OC", "TR", "TP", "Extraction",
        "TC", "Prothèse", "ODF", "Fluor", "Autres",
    ]
    cles = [
        "libelle", "op", "detart", "oc", "tr", "tp", "extraction",
        "tc", "prothese", "odf", "fluor", "autres",
    ]
    colonnes = [
        {"cle": cle, "libelle": texte, "position": i}
        for i, (cle, texte) in enumerate(zip(cles, entetes), start=1)
    ]
    fusions = [{
        "zone": "entete", "ligne": 1, "colonne": i, "rowspan": 1, "colspan": 1,
        "texte": texte, "type": "entete", "cls": "",
    } for i, texte in enumerate(entetes, start=1)]
    return {
        "code_tableau": "37",
        "titre": "Traitements réalisés au cabinet dentaire",
        "titre_complet": "Tableau 37 : Traitements réalisés au cabinet dentaire",
        "section": "II",
        "sous_section": "",
        "unite": "actes",
        "note": "Noter au cours du mois le nombre d'actes réalisés par type : OP, Détart, OC, TR, TP, "
                "Extraction, TC, Prothèse, ODF, Fluor, Autres. Le formulaire source est une ligne "
                "d'en-tête d'actes sans total ni tranche d'âge : aucune somme n'est calculée. La "
                "colonne « Type d'acte » et le libellé de ligne sont ajoutés pour le schéma pivot.",
        "services_attribues": ["DENTAIRE"],
        "colonnes": colonnes,
        "fusions": fusions,
        "lignes": [{
            "cle": "traitements_cabinet_dentaire",
            "libelle": "Nombre d'actes réalisés",
            "type": "S",
            "classe_html": "",
            "colonnes_bloquees": [],
        }],
        "cellules_calculees": [],
    }


def construire_t68():
    """T68 — Décès maternel et néonatal (fidèle au tableau HTML 43)."""
    entetes = ["Indicateurs", "8-14", "15-19", "20-24", "25-49", "50+", "TOTAL"]
    cles = ["libelle", "8_14", "15_19", "20_24", "25_49", "50_plus", "total"]
    colonnes = [
        {"cle": cle, "libelle": texte, "position": i}
        for i, (cle, texte) in enumerate(zip(cles, entetes), start=1)
    ]
    fusions = [{
        "zone": "entete", "ligne": 1, "colonne": i, "rowspan": 1, "colspan": 1,
        "texte": texte, "type": "entete", "cls": "",
    } for i, texte in enumerate(entetes, start=1)]
    tranches = ["8_14", "15_19", "20_24", "25_49", "50_plus"]
    lignes = [
        {
            "cle": "deces_maternels",
            "libelle": "Décès maternels",
            "type": "S",
            "classe_html": "",
            "colonnes_bloquees": [],
        },
        {
            "cle": "deces_neonatal_precoce_0_7_jours",
            "libelle": "Décès néonatal Précoce (0 à 7 jours)",
            "type": "S",
            "classe_html": "",
            "colonnes_bloquees": tranches,
        },
        {
            "cle": "deces_neonatal_tardif_8_28_jours",
            "libelle": "Décès néonatal tardif (8 à 28 jours)",
            "type": "S",
            "classe_html": "",
            "colonnes_bloquees": tranches,
        },
    ]
    # Tranches d'âge disjointes : le TOTAL maternel est la somme des 5 colonnes.
    # Pour les décès néonataux, les tranches d'âge sont bloquées et le TOTAL est saisi.
    calculees = [{
        "ligne": "deces_maternels",
        "colonne": "total",
        "formule": "sl",
        "colonne_debut": "8_14",
        "colonne_fin": "50_plus",
    }]
    return {
        "code_tableau": "68",
        "titre": "Décès maternel et néonatal",
        "titre_complet": "Tableau 68 : Décès maternel et Néonatal",
        "section": "V",
        "sous_section": "",
        "unite": "décès",
        "note": "Noter au cours du mois les décès maternels par tranche d'âge (8-14, 15-19, 20-24, "
                "25-49, 50+) et les décès néonataux précoces (0 à 7 jours) et tardifs (8 à 28 jours). "
                "Les tranches d'âge ne s'appliquent pas aux décès néonataux (cases grisées) : seul "
                "leur TOTAL est saisi. Le TOTAL des décès maternels somme les tranches disjointes.",
        "services_attribues": ["MATERNITE"],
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
    # Les codes encore hors périmètre ne doivent pas apparaître par accident.
    assert not (codes_avant & {"36", "39", "82"}), "Grille hors périmètre présente : abort"
    # Ce builder réécrit la fin du JSON : refuser les lots activés après T68.
    assert "38" not in codes_avant, "Lot postérieur T38 présent : abort (JSON non réécrit)"

    nouveaux = [construire_t37(), construire_t68()]
    for spec in nouveaux:
        valider_spec_pivot(spec)
        compilee = compiler_spec_pivot(spec)
        print(f"T{spec['code_tableau']} : {compilee['nb_colonnes']} colonnes, "
              f"{compilee['nb_lignes']} lignes, {len(compilee['saisissables'])} saisies, "
              f"{len(compilee['calculees'])} calculées, {len(compilee['bloquees'])} bloquées")

    # Écriture minimale : on ne remplace que les 2 blocs du lot en fin de liste,
    # sans réindentation ni reformatage des 41 grilles déjà activées.
    texte = CHEMIN_JSON.read_text(encoding="utf-8")
    fin = texte.rfind("\n  ]\n}")
    if fin < 0:
        raise RuntimeError("Impossible de localiser la fin de la liste 'tableaux' dans le JSON.")
    avant_fermeture = texte[:fin]
    # Idempotence : si le lot est déjà présent en fin de liste, on le retire avant
    # de réécrire les 2 specs (sans toucher aux autres grilles).
    for code in reversed(LOT):
        debut_bloc = avant_fermeture.rfind('    {\n      "code_tableau": "' + code + '"')
        if debut_bloc >= 0:
            avant_fermeture = avant_fermeture[:debut_bloc].rstrip().rstrip(",")

    bloc_new = "".join(
        ",\n" + "\n".join("    " + lig for lig in json.dumps(
            spec, ensure_ascii=False, indent=2
        ).splitlines())
        for spec in nouveaux
    )
    texte_final = avant_fermeture + bloc_new + texte[fin:]

    # Contrôle final : JSON valide, aucune grille hors lot altérée.
    verif = json.loads(texte_final)
    apres = {t["code_tableau"]: empreinte(t) for t in verif["tableaux"]}
    modifies = [c for c, h in avant.items() if c not in LOT and apres.get(c) != h]
    assert not modifies, f"Grilles hors lot modifiées : {modifies}"
    assert all(code in apres for code in LOT)

    CHEMIN_JSON.write_text(texte_final, encoding="utf-8", newline="\n")
    nb_hors_lot = len(set(avant) - set(LOT))
    print(f"OK : {nb_hors_lot} grilles hors lot inchangées, "
          f"{len(nouveaux)} specs du lot écrites ({len(apres)} au total).")


if __name__ == "__main__":
    main()
