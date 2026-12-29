"""Construit le fichier JSON pivot des grilles pilotes SIG-DIIS (T1, T3, T13a).

Source lisible directement : `Rapport Mensuel de l'Hôpital Général (SIG - DIIS).html`
(52 tables HTML propres). Recoupement ponctuel avec le PDF officiel scanné DIIS
(août 2020, `Plan du Rapport Mensuel...pdf`) pour les libellés complets et la note.

Usage (depuis la racine du projet Django) :
    .venv/Scripts/python.exe construire_grilles_pilotes.py [chemin_html_sig]

Le fichier produit est `gestion/data/grilles_sig_pilotes.json` : seul ce JSON est
versionné et chargé à l'exécution par `gestion/grilles_sig.py` (le HTML externe
n'est pas requis en production).
"""

from __future__ import annotations

import html
import json
import os
import pathlib
import re
import sys
import unicodedata
from html.parser import HTMLParser

BASE_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from gestion.referentiel_sig import TABLEAUX_SIG  # noqa: E402

HTML_DEFAUT = pathlib.Path(
    r"C:\Users\noumk\Downloads\Rapport Mensuel de l'Hôpital Général (SIG - DIIS).html"
)
SORTIE_JSON = BASE_DIR / "gestion" / "data" / "grilles_sig_pilotes.json"


def slugify(texte: str) -> str:
    """Transforme un libellé en identifiant court stable (clé symbolique)."""
    sans_accents = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-zA-Z0-9]+", "_", sans_accents).strip("_").lower()
    return re.sub(r"_+", "_", s)


class ParseurTableHTML(HTMLParser):
    """Extrait `<thead>` et `<tbody>` en conservant `rowspan`, `colspan` et classes."""

    def __init__(self, brut: str):
        super().__init__(convert_charrefs=True)
        self.lignes_body = []
        self.lignes_head = []
        self._ligne = None
        self._cellule = None
        self._cls_ligne = ""
        self._dans_thead = False
        self.feed(brut)
        self.close()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "thead":
            self._dans_thead = True
        elif tag == "tr":
            self._ligne = []
            self._cls_ligne = a.get("class", "") or ""
        elif tag in ("th", "td") and self._ligne is not None:
            self._cellule = {
                "tag": tag,
                "cs": int(a.get("colspan", 1) or 1),
                "rs": int(a.get("rowspan", 1) or 1),
                "cls": a.get("class", "") or "",
                "txt": "",
            }
        elif tag == "br" and self._cellule is not None:
            self._cellule["txt"] += " "

    def handle_data(self, data):
        if self._cellule is not None:
            self._cellule["txt"] += data

    def handle_endtag(self, tag):
        if tag in ("th", "td") and self._cellule is not None:
            txt = html.unescape(re.sub(r"\s+", " ", self._cellule["txt"])).strip()
            self._cellule["txt"] = txt
            self._ligne.append(self._cellule)
            self._cellule = None
        elif tag == "tr" and self._ligne is not None:
            cible = self.lignes_head if self._dans_thead else self.lignes_body
            cible.append((self._cls_ligne, self._ligne))
            self._ligne = None
        elif tag == "thead":
            self._dans_thead = False


def analyser_entetes(lignes_head):
    """Place les cellules `<th>` sur le rectangle d'en-tête (ligne, colonne 1-based).

    Retourne `(fusions, chemins_colonnes, nb_colonnes)` où `chemins_colonnes[c]`
    est la liste des textes d'en-tête couvrant la colonne `c` (1..nb_colonnes).
    """
    occupe = {}
    fusions = []
    for r_idx, (_cls_tr, cells) in enumerate(lignes_head, start=1):
        c = 1
        for cell in cells:
            while (r_idx, c) in occupe:
                c += 1
            for dr in range(cell["rs"]):
                for dc in range(cell["cs"]):
                    pos = (r_idx + dr, c + dc)
                    if pos in occupe:
                        raise ValueError(f"Chevauchement d'en-tête en {pos}")
                    occupe[pos] = cell["txt"]
            fusions.append({
                "zone": "entete",
                "ligne": r_idx,
                "colonne": c,
                "rowspan": cell["rs"],
                "colspan": cell["cs"],
                "texte": cell["txt"],
                "type": "entete",
                "cls": cell["cls"],
            })
            c += cell["cs"]
    nb_lignes = max(r for r, _ in occupe)
    nb_cols = max(cc for _, cc in occupe)
    for r in range(1, nb_lignes + 1):
        for cc in range(1, nb_cols + 1):
            if (r, cc) not in occupe:
                raise ValueError(f"Trou dans l'en-tête en ({r}, {cc})")
    chemins = []
    for cc in range(1, nb_cols + 1):
        chemins.append([occupe[(r, cc)] for r in range(1, nb_lignes + 1)])
    return fusions, chemins, nb_cols


def _blks_ligne(row_cells, nb_cols):
    """Positions 1-based (indices de colonnes de grille) des cellules `class=blk`."""
    positions = []
    c = 1
    for cell in row_cells:
        if "blk" in cell["cls"].split():
            for dc in range(cell["cs"]):
                positions.append(c + dc)
        c += cell["cs"]
    if c - 1 != nb_cols:
        raise ValueError(f"Largeur de ligne inattendue : {c - 1} != {nb_cols}")
    return positions


def construire_t1(brut, meta):
    fusions, chemins, nb_cols = analyser_entetes(brut.lignes_head)
    if nb_cols != 9:
        raise ValueError(f"T1 attendu à 9 colonnes, trouvé {nb_cols}")
    cles_cols = ["libelle", "0_4", "5_9", "10_14", "15_19", "20_24", "25_49", "50_plus", "total"]
    colonnes = [
        {"cle": cle, "libelle": chemins[i][-1] if i else chemins[0][0], "position": i + 1}
        for i, cle in enumerate(cles_cols)
    ]
    lignes, calculees = [], []
    section_cle, section_libelle = None, None
    rub_idx = 0
    for cls_tr, cells in brut.lignes_body:
        if "cat-row" in cls_tr.split():
            section_libelle = cells[0]["txt"]
            section_cle = slugify(section_libelle)
            rub_idx = 0
            lignes.append({
                "cle": section_cle,
                "libelle": section_libelle,
                "type": "SECTION",
                "classe_html": "cat-row",
                "colspan_libelle": nb_cols,
                "colonnes_bloquees": [],
            })
            continue
        rub_idx += 1
        if section_cle is None:
            raise ValueError("Rubrique T1 hors section")
        blks_pos = _blks_ligne(cells, nb_cols)
        libelle = cells[0]["txt"]
        cle_ligne = f"{section_cle}_r{rub_idx}"
        ligne = {
            "cle": cle_ligne,
            "libelle": libelle,
            "type": "S",
            "classe_html": "",
            "parent": section_cle,
            "colonnes_bloquees": [cles_cols[p - 1] for p in blks_pos],
        }
        lignes.append(ligne)
        calculees.append({
            "ligne": cle_ligne,
            "colonne": "total",
            "formule": "sl",
            "colonne_debut": "0_4",
            "colonne_fin": "50_plus",
        })
    return {
        "code_tableau": meta[0],
        "titre": meta[3],
        "titre_complet": f"Tableau {meta[0]} : {meta[3]}",
        "section": meta[1],
        "sous_section": meta[2],
        "unite": "nombre",
        "note": "Noter par service le nombre de consultations, consultants, cas référés d'une autre "
                "structure, cas référés vers une autre structure au cours du mois. "
                "Les cases grisées (Pédiatrie : 15 ans et plus) sont bloquées et exclues des totaux.",
        "services_attribues": [
            "MED-GEN", "PED", "GYNECO", "ORL", "CHIR", "OPHTALMO", "DERMATO", "DENTAIRE", "URGENCES",
        ],
        "colonnes": colonnes,
        "fusions": fusions,
        "lignes": lignes,
        "cellules_calculees": calculees,
    }


def construire_t3(brut, meta):
    fusions, chemins, nb_cols = analyser_entetes(brut.lignes_head)
    if nb_cols != 2:
        raise ValueError(f"T3 attendu à 2 colonnes, trouvé {nb_cols}")
    colonnes = [
        {"cle": "libelle", "libelle": "Femmes enceintes reçues", "position": 1},
        {"cle": "nombre", "libelle": "Nombre", "position": 2},
    ]
    cles = [
        "cpn1_1er_trimestre",
        "cpn1_autre_trimestre",
        "total_cpn1",
        "cpn2",
        "cpn3",
        "cpn4_9e_mois",
        "cpn4_autre_trimestre",
        "cpn5_et_plus",
    ]
    if len(brut.lignes_body) != len(cles):
        raise ValueError("Nombre de lignes T3 inattendu")
    lignes = []
    for i, ((cls_tr, cells), cle) in enumerate(zip(brut.lignes_body, cles)):
        est_total = "total-row" in cls_tr.split()
        if est_total != (i == 2):
            raise ValueError(f"Position inattendue de Total CPN 1 (ligne {i + 1})")
        lignes.append({
            "cle": cle,
            "libelle": cells[0]["txt"],
            "type": "T" if est_total else "S",
            "classe_html": "total-row" if est_total else "",
            "colonnes_bloquees": [],
        })
    calculees = [{
        "ligne": "total_cpn1",
        "colonne": "nombre",
        "formule": "sc",
        "ligne_debut": "cpn1_1er_trimestre",
        "ligne_fin": "cpn1_autre_trimestre",
    }]
    return {
        "code_tableau": meta[0],
        "titre": meta[3],
        "titre_complet": f"Tableau {meta[0]} : Consultations Prénatales",
        "section": meta[1],
        "sous_section": meta[2],
        "unite": "femmes",
        "note": "Noter le nombre de consultations prénatales de 1er, 2ème, 3ème, 4ème, 5ème rang et plus. "
                "Ne renseigner que si des séances de CPN ont été réalisées dans l'établissement au cours du mois.",
        "services_attribues": ["MATERNITE"],
        "colonnes": colonnes,
        "fusions": fusions,
        "lignes": lignes,
        "cellules_calculees": calculees,
    }


def construire_t13a(brut, meta):
    fusions, chemins, nb_cols = analyser_entetes(brut.lignes_head)
    if nb_cols != 22:
        raise ValueError(f"T13a attendu à 22 colonnes, trouvé {nb_cols}")
    cles_cols = ["libelle"]
    libelles_cols = ["Indicateurs"]
    groupes = [
        "0_5", "6_11", "12_23", "24_59", "5_9", "10_14", "15_19", "20_24", "25_plus",
    ]
    for g, (chem) in zip(groupes, [chemins[i] for i in range(1, 19, 2)]):
        cles_cols.append(f"{g}_m")
        libelles_cols.append(f"{chem[0]} — M")
        cles_cols.append(f"{g}_f")
        libelles_cols.append(f"{chem[0]} — F")
    cles_cols += ["fe", "fa", "total"]
    libelles_cols += ["F.E.", "F.A.", "Total"]
    if len(cles_cols) != nb_cols:
        raise ValueError("Erreur de construction des clés de colonnes T13a")
    colonnes = [
        {"cle": cle, "libelle": libelles_cols[i], "position": i + 1}
        for i, cle in enumerate(cles_cols)
    ]
    cles_lignes = [
        "evaluation_nutritionnelle",
        "mas_sans_complication",
        "mas_avec_complication",
        "mam",
        "surpoids",
        "obesite",
        "retard_croissance",
    ]
    if len(brut.lignes_body) != len(cles_lignes):
        raise ValueError("Nombre de lignes T13a inattendu")
    lignes, calculees = [], []
    for i, ((cls_tr, cells), cle) in enumerate(zip(brut.lignes_body, cles_lignes)):
        blks_pos = _blks_ligne(cells, nb_cols)
        # Libellé complet officiel (PDF p.9) pour la 1re ligne ; HTML pour les autres.
        libelle = (
            "Nombre de personnes ayant bénéficié d'une évaluation nutritionnelle "
            "(prise poids et taille)" if i == 0 else cells[0]["txt"]
        )
        blks_cles = [cles_cols[p - 1] for p in blks_pos]
        lignes.append({
            "cle": cle,
            "libelle": libelle,
            "type": "S",
            "classe_html": "",
            "colonnes_bloquees": blks_cles,
        })
        # Total de ligne (colonne 22) : jamais calculé quand la case est grisée (Retard de croissance).
        if "total" not in blks_cles:
            calculees.append({
                "ligne": cle,
                "colonne": "total",
                "formule": "sl",
                "colonne_debut": "0_5_m",
                "colonne_fin": "fa",
            })
    return {
        "code_tableau": meta[0],
        "titre": meta[3],
        "titre_complet": f"Tableau {meta[0]} : État nutritionnel",
        "section": meta[1],
        "sous_section": meta[2],
        "unite": "personnes",
        "note": "Les PVVIH sont compris dans ce tableau. F.E. = Femme Enceinte, F.A. = Femme Allaitante. "
                "Les cases grisées (0-5 mois pour MAM, surpoids, obésité ; 5 ans et plus / F.E. / F.A. / Total "
                "pour le retard de croissance) sont bloquées.",
        "services_attribues": ["PED"],
        "colonnes": colonnes,
        "fusions": fusions,
        "lignes": lignes,
        "cellules_calculees": calculees,
    }


def main():
    chemin_html = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else HTML_DEFAUT
    txt = chemin_html.read_text(encoding="utf-8")
    tables = re.findall(r"<table\b.*?</table>", txt, flags=re.S | re.I)
    if len(tables) < 15:
        raise SystemExit(f"HTML SIG inattendu : {len(tables)} tables trouvées")

    metas = {m[0]: m for m in TABLEAUX_SIG}
    t1 = construire_t1(ParseurTableHTML(tables[0]), metas["1"])     # TBL#1 = Tableau 1
    t3 = construire_t3(ParseurTableHTML(tables[2]), metas["3"])     # TBL#3 = Tableau 3
    t13a = construire_t13a(ParseurTableHTML(tables[14]), metas["13a"])  # TBL#15 = Tableau 13a

    doc = {
        "version_schema": "1.0",
        "source": "Rapport Mensuel de l'Hôpital Général (SIG - DIIS).html (tables 1, 3, 15) "
                  "recoupé avec le Plan du Rapport Mensuel PDF officiel scanné (DIIS, août 2020).",
        "tableaux": [t1, t3, t13a],
    }
    SORTIE_JSON.parent.mkdir(parents=True, exist_ok=True)
    SORTIE_JSON.write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"OK -> {SORTIE_JSON} ({len(doc['tableaux'])} tableaux pilotes)")

    # Export CSV pivot plat complémentaire (une ligne par cellule de corps).
    import csv

    from gestion.grilles_sig import compiler_spec_pivot

    chemin_csv = SORTIE_JSON.with_suffix(".csv")
    entetes_csv = [
        "code_tableau", "titre", "section", "services_attribues",
        "ligne", "cle_ligne", "libelle_ligne", "type_ligne",
        "colonne", "cle_colonne", "entete_hierarchique",
        "statut", "formule", "sources", "colspan", "rowspan",
    ]
    nb_lignes_csv = 0
    with chemin_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(entetes_csv)
        for t in doc["tableaux"]:
            grille = compiler_spec_pivot(t)
            for ligne_cells in grille["lignes"]:
                for cell in ligne_cells:
                    # Chemin complet d'en-tête pour cette colonne physique (ex. « 0-5 mois > M »).
                    c_pos = cell["c"]
                    chaine_h = []
                    for ligne_h in grille["entetes"]:
                        col_cursor = 1
                        for h in ligne_h:
                            if col_cursor <= c_pos < col_cursor + h["colspan"]:
                                chaine_h.append(h["texte"])
                                break
                            col_cursor += h["colspan"]
                    entete_h = " > ".join(chaine_h)
                    statut = {
                        "saisie": "S",
                        "calcul": "T",
                        "bloque": "B",
                        "libelle": "L",
                    }[cell["type"]]
                    if cell["type"] == "libelle" and cell.get("sous_type") == "section":
                        statut = "SEC"
                    formule = cell.get("formule", {}).get("mode", "") if cell["type"] == "calcul" else ""
                    sources = "+".join(f"{l}.{c}" for l, c in cell.get("formule", {}).get("sources", ())) if formule else ""
                    writer.writerow([
                        grille["code"],
                        grille["titre"],
                        grille["section"],
                        "|".join(grille["services_attribues"]),
                        cell["ligne"],
                        cell.get("cle_ligne", ""),
                        cell.get("texte", "") if cell["type"] == "libelle" else ligne_cells[0].get("texte", ""),
                        "SECTION" if statut == "SEC" else t["lignes"][cell["r"] - 1]["type"],
                        cell["colonne"],
                        cell.get("cle_colonne", grille["colonnes"][cell["c"] - 1]["cle"]),
                        entete_h,
                        statut,
                        formule,
                        sources,
                        cell["colspan"],
                        cell["rowspan"],
                    ])
                    nb_lignes_csv += 1
    print(f"OK -> {chemin_csv} ({nb_lignes_csv} lignes CSV pivot)")


if __name__ == "__main__":
    main()
