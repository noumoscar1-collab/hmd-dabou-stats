"""Activation incrémentale de T38 dans `gestion/data/grilles_sig_pilotes.json`.

Source retenue (formulaire officiel scanné P31, vérifié par OCR haute résolution
et recoupé avec `gestion/data/RECOUPEMENT_OCR.md`, `recoupement_ocr_preparation.json`
et le HTML officiel) :
- T38 « Activités de prise en charge de malades diabétiques » (service MED-GEN,
  section III) : 2 colonnes (`Nouveaux Cas de diabète` | `Nombre` sur le PDF)
  et 9 lignes de données, sans ligne Total, sans case grisée et sans formule.

Écarts PDF / HTML arbitrés lors de l'audit T36/T38 :
- le PDF place « Nouveaux Cas de diabète » en en-tête de la colonne gauche et
  détaille 9 lignes de données ; le HTML utilise « Indicateurs » en en-tête et
  condense les 9 rubriques en 5 lignes séparées par « / ».
- La structure PDF (9 lignes × 2 colonnes) est retenue pour la saisie ;
  l'en-tête pivot « Indicateurs » suit la convention des autres grilles
  (T5, T68). Les 9 libellés reprennent le PDF avec orthographe normalisée.
- T36 reste strictement exclu : la troncature « Nombre de D » nécessite un
  arbitrage DIIS sur le libellé complet.

Règles :
- seule la spec T38 est écrite ; les 43 grilles déjà activées sont vérifiées par
  empreinte canonique avant/après écriture ;
- validation + compilation strictes via `valider_spec_pivot`/`compiler_spec_pivot`,
  sans modification du moteur ni de la logique d'ajouts structurels.

Usage (depuis la racine du projet Django) :
    .venv/Scripts/python.exe construire_grilles_t38.py
"""

from __future__ import annotations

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
CODE = "38"


def empreinte(spec):
    """Empreinte canonique d'une spec (comparaison avant/après sans formatage)."""
    brut = json.dumps(spec, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(brut.encode("utf-8")).hexdigest()


def construire_t38():
    """T38 — Activités de prise en charge de malades diabétiques (PDF P31, 9 × 2)."""
    entetes = ["Indicateurs", "Nombre"]
    cles = ["libelle", "nombre"]
    colonnes = [
        {"cle": cle, "libelle": texte, "position": i}
        for i, (cle, texte) in enumerate(zip(cles, entetes), start=1)
    ]
    fusions = [{
        "zone": "entete", "ligne": 1, "colonne": i, "rowspan": 1, "colspan": 1,
        "texte": texte, "type": "entete", "cls": "",
    } for i, texte in enumerate(entetes, start=1)]
    # 9 rubriques distinctes du formulaire PDF : le HTML les condense en 5 lignes.
    rubriques = [
        ("cas_diabete_type_1", "Cas de diabète de type 1"),
        ("cas_diabete_type_2", "Cas de diabète de type 2"),
        ("diabetiques_atteints_hta", "Diabétiques atteints d'HTA"),
        ("diabetiques_obeses", "Diabétiques obèses"),
        ("hospitalises_pied_diabetique", "Cas de diabète hospitalisés pour pied diabétique"),
        ("hospitalises_coma_acidocetosique", "Cas de diabète hospitalisés pour Coma Acidocétosique"),
        ("hospitalises_coma_hypoglycemique", "Cas de diabète hospitalisés pour Coma Hypoglycémique"),
        ("hospitalises_accident_cardio_vasculaire",
         "Cas de diabète hospitalisés pour Accident Cardio Vasculaire"),
        ("hospitalises_coronaropathie", "Cas de diabète hospitalisés pour Coronaropathie"),
    ]
    lignes = [{
        "cle": cle,
        "libelle": libelle,
        "type": "S",
        "classe_html": "",
        "colonnes_bloquees": [],
    } for cle, libelle in rubriques]
    return {
        "code_tableau": CODE,
        "titre": "Activités de prise en charge de malades diabétiques",
        "titre_complet": "Tableau 38 : Activités de prise en charge de malades diabétiques",
        "section": "III",
        "sous_section": "",
        "unite": "cas",
        "note": "Noter au cours du mois le nombre de cas de diabète de type 1 et de type 2, les "
                "diabétiques atteints d'HTA ou obèses, ainsi que les diabétiques hospitalisés pour "
                "pied diabétique, coma acidocétosique, coma hypoglycémique, accident cardio-vasculaire "
                "ou coronaropathie. Le formulaire PDF détaille 9 lignes et ne comporte ni ligne Total, "
                "ni case grisée, ni formule : toutes les cases « Nombre » sont saisissables. L'en-tête "
                "« Indicateurs » est retenu selon la convention pivot (le PDF libelle cette colonne "
                "« Nouveaux Cas de diabète » ; le HTML condense les 9 rubriques en 5 lignes).",
        "services_attribues": ["MED-GEN"],
        "colonnes": colonnes,
        "fusions": fusions,
        "lignes": lignes,
        "cellules_calculees": [],
    }


def main():
    brut = json.loads(CHEMIN_JSON.read_text(encoding="utf-8"))
    avant = {t["code_tableau"]: empreinte(t) for t in brut["tableaux"]}
    # T36 reste en attente d'arbitrage DIIS ; aucun autre code hors périmètre ne doit apparaître.
    assert "36" not in avant, "T36 présent : abort (arbitrage DIIS requis)"
    assert "82" not in avant, "Grille hors périmètre présente : abort"

    spec = construire_t38()
    valider_spec_pivot(spec)
    compilee = compiler_spec_pivot(spec)
    print(f"T{spec['code_tableau']} : {compilee['nb_colonnes']} colonnes, "
          f"{compilee['nb_lignes']} lignes, {len(compilee['saisissables'])} saisies, "
          f"{len(compilee['calculees'])} calculées, {len(compilee['bloquees'])} bloquées")

    # Écriture minimale : on ne remplace que le bloc T38 en fin de liste, sans
    # réindentation ni reformatage des 43 grilles déjà activées.
    texte = CHEMIN_JSON.read_text(encoding="utf-8")
    fin = texte.rfind("\n  ]\n}")
    if fin < 0:
        raise RuntimeError("Impossible de localiser la fin de la liste 'tableaux' dans le JSON.")
    avant_fermeture = texte[:fin]
    # Idempotence : retirer le bloc T38 s'il est déjà présent en fin de liste.
    debut_bloc = avant_fermeture.rfind('    {\n      "code_tableau": "' + CODE + '"')
    if debut_bloc >= 0:
        avant_fermeture = avant_fermeture[:debut_bloc].rstrip().rstrip(",")

    bloc_new = ",\n" + "\n".join(
        "    " + lig for lig in json.dumps(spec, ensure_ascii=False, indent=2).splitlines()
    )
    texte_final = avant_fermeture + bloc_new + texte[fin:]

    # Contrôle final : JSON valide, aucune grille hors lot altérée.
    verif = json.loads(texte_final)
    apres = {t["code_tableau"]: empreinte(t) for t in verif["tableaux"]}
    modifies = [c for c, h in avant.items() if c != CODE and apres.get(c) != h]
    assert not modifies, f"Grilles hors lot modifiées : {modifies}"
    assert CODE in apres

    CHEMIN_JSON.write_text(texte_final, encoding="utf-8", newline="\n")
    print(f"OK : {len(set(avant) - {CODE})} grilles hors lot inchangées, "
          f"T{CODE} écrite ({len(apres)} au total).")


if __name__ == "__main__":
    main()
