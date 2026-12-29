"""Moteur des grilles officielles SIG-DIIS (pilotes validés issus du schéma pivot JSON).

Périmètre actuel (approche par étapes validée) :
- seuls les tableaux pilotes définis dans `gestion/data/grilles_sig_pilotes.json`
  sont compilés et ouverts à la saisie (actuellement T1, T3 et T13a) ;
- chaque pilote est décrit en JSON pivot : `code_tableau`, `titre`, `section`,
  `services_attribues`, `lignes`, `colonnes`, `fusions`, `cellules_calculees`
  (schéma JSON et documentation dans `gestion/data/`).

Règles garanties par validation et compilation :
- couverture rectangulaire exacte des en-têtes (`rowspan` / `colspan`) et du corps,
  sans chevauchement ni trou ;
- clés de lignes, de colonnes et de cellules saisissables (`S`) uniques ;
- cases bloquées (`blk`, grisées) : jamais saisissables, jamais stockées et
  automatiquement exclues des sommes de ligne (`sl`) et de colonne (`sc`) ;
- cellules calculées (sous-totaux, totaux, DMS, TO) : lecture seule, jamais stockées,
  et leurs formules ne puisent que dans des cases saisissables (`S`), jamais dans
  d'autres cellules calculées ni dans des cases bloquées (aucun double comptage).
"""

from __future__ import annotations

import copy
import json
import pathlib
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

CHEMIN_JSON_PILOTES = pathlib.Path(__file__).resolve().parent / "data" / "grilles_sig_pilotes.json"

_TYPES_LIGNES = {"S", "T", "SECTION"}
_FORMULES = {"sl", "sc", "somme", "dms", "to"}
_CLES_REQUISES = (
    "code_tableau", "titre", "section", "services_attribues",
    "lignes", "colonnes", "fusions", "cellules_calculees",
)


# ---------------------------------------------------------------------------
# Utilitaires historiques conservés pour compatibilité de code externe éventuel
# ---------------------------------------------------------------------------

def H(texte, colspan=1, rowspan=1, cls=""):
    """Cellule d'en-tête (éventuellement fusionnée)."""
    return {"type": "entete", "texte": texte, "colspan": colspan, "rowspan": rowspan, "cls": cls}


def L(texte, colspan=1, rowspan=1, cls="", titre=""):
    """Cellule de libellé (éventuellement fusionnée)."""
    return {"type": "libelle", "texte": texte, "colspan": colspan, "rowspan": rowspan, "cls": cls, "titre": titre}


def S(cle, colspan=1, rowspan=1):
    """Case de donnée saisissable."""
    return {"type": "saisie", "cle": cle, "colspan": colspan, "rowspan": rowspan}


def T(mode, *args, colspan=1, rowspan=1):
    """Case calculée en lecture seule."""
    return {"type": "calcul", "mode": mode, "args": args, "colspan": colspan, "rowspan": rowspan}


# ---------------------------------------------------------------------------
# Validation du schéma pivot (échoue tôt avec un message explicite en français)
# ---------------------------------------------------------------------------

def _est_entier_positif(v, minimum=1):
    return isinstance(v, int) and not isinstance(v, bool) and v >= minimum


def valider_spec_pivot(spec):
    """Valide un dictionnaire pivot JSON et retourne une copie normalisée.

    Lève `ValueError` dès qu'une règle structurelle n'est pas respectée :
    clés obligatoires manquantes, colonnes/lignes dupliquées, fusions qui se
    chevauchent ou laissent un trou dans l'en-tête, cases bloquées inconnues,
    formules inconnues ou ciblant une case inexistante / bloquée.
    """
    if not isinstance(spec, dict):
        raise ValueError("Spécification pivot invalide : objet JSON attendu.")
    manquantes = [k for k in _CLES_REQUISES if k not in spec]
    if manquantes:
        raise ValueError(f"Clés obligatoires manquantes dans le pivot : {', '.join(manquantes)}")

    code = spec["code_tableau"]
    if not isinstance(code, str) or not code.strip():
        raise ValueError("code_tableau doit être une chaîne non vide.")
    code = code.strip()
    if not isinstance(spec.get("titre"), str) or not spec["titre"].strip():
        raise ValueError(f"{code} : titre obligatoire non vide.")
    if not isinstance(spec.get("section"), str) or not spec["section"].strip():
        raise ValueError(f"{code} : section obligatoire non vide.")

    services = spec["services_attribues"]
    if not isinstance(services, list) or not services or not all(
        isinstance(s, str) and s.strip() for s in services
    ):
        raise ValueError(f"{code} : services_attribues doit être une liste non vide de codes service.")
    services_norm = list(dict.fromkeys(s.strip() for s in services))

    # Colonnes feuilles dans l'ordre de la grille (colonne 1 = libellé).
    cols_brut = spec["colonnes"]
    if not isinstance(cols_brut, list) or len(cols_brut) < 2:
        raise ValueError(f"{code} : au moins 2 colonnes (libellé + données) sont requises.")
    colonnes_norm = []
    pos_col_par_cle = {}
    for i, c in enumerate(cols_brut, start=1):
        if not isinstance(c, dict) or not isinstance(c.get("cle"), str) or not c["cle"].strip():
            raise ValueError(f"{code} : chaque colonne doit avoir une clé 'cle' non vide.")
        cle_c = c["cle"].strip()
        if cle_c in pos_col_par_cle:
            raise ValueError(f"{code} : clé de colonne dupliquée {cle_c!r}.")
        pos_col_par_cle[cle_c] = i
        colonnes_norm.append({"cle": cle_c, "libelle": str(c.get("libelle", "")), "position": i})
    nb_cols = len(colonnes_norm)
    cle_col_libelle = colonnes_norm[0]["cle"]

    def _pos_colonne(valeur, contexte):
        """Normalise une référence de colonne (clé ou position entière) vers sa clé."""
        if isinstance(valeur, int) and not isinstance(valeur, bool):
            if not 1 <= valeur <= nb_cols:
                raise ValueError(f"{code} : position de colonne hors bornes ({valeur}) {contexte}.")
            return colonnes_norm[valeur - 1]["cle"]
        if isinstance(valeur, str) and valeur in pos_col_par_cle:
            return valeur
        raise ValueError(f"{code} : colonne inconnue {valeur!r} {contexte}.")

    # Fusions d'en-têtes : couverture exacte du rectangle sans chevauchement.
    fusions_brut = spec["fusions"]
    if not isinstance(fusions_brut, list) or not fusions_brut:
        raise ValueError(f"{code} : 'fusions' doit lister les cellules d'en-tête (non vide).")
    occ_h = set()
    fusions_norm = []
    max_lig_h = 0
    for f in fusions_brut:
        if not isinstance(f, dict):
            raise ValueError(f"{code} : fusion invalide (objet attendu).")
        zone = f.get("zone", "entete")
        if zone != "entete":
            raise ValueError(f"{code} : seules les fusions de zone 'entete' sont supportées ({zone!r}).")
        if f.get("type", "entete") != "entete":
            raise ValueError(f"{code} : seules les fusions de type 'entete' sont supportées.")
        lig, col = f.get("ligne"), f.get("colonne")
        rs, cs = f.get("rowspan", 1), f.get("colspan", 1)
        if not (_est_entier_positif(lig) and _est_entier_positif(col)
                and _est_entier_positif(rs) and _est_entier_positif(cs)):
            raise ValueError(f"{code} : ligne, colonne, rowspan et colspan d'en-tête doivent être >= 1.")
        if col + cs - 1 > nb_cols:
            raise ValueError(f"{code} : fusion d'en-tête dépassant la largeur ({col}+{cs}-1 > {nb_cols}).")
        for dr in range(rs):
            for dc in range(cs):
                coord = (lig + dr, col + dc)
                if coord in occ_h:
                    raise ValueError(f"{code} : chevauchement de fusion d'en-tête en {coord}.")
                occ_h.add(coord)
        max_lig_h = max(max_lig_h, lig + rs - 1)
        fusions_norm.append({
            "zone": "entete",
            "ligne": lig,
            "colonne": col,
            "rowspan": rs,
            "colspan": cs,
            "texte": str(f.get("texte", "")),
            "type": "entete",
            "cls": str(f.get("cls", "") or ""),
        })
    for r in range(1, max_lig_h + 1):
        for c in range(1, nb_cols + 1):
            if (r, c) not in occ_h:
                raise ValueError(f"{code} : trou dans la couverture des en-têtes en ligne {r}, colonne {c}.")

    # Lignes du corps.
    lignes_brut = spec["lignes"]
    if not isinstance(lignes_brut, list) or not lignes_brut:
        raise ValueError(f"{code} : 'lignes' doit être une liste non vide.")
    cles_lignes = set()
    pos_ligne_par_cle = {}
    lignes_norm = []
    for i, l in enumerate(lignes_brut, start=1):
        if not isinstance(l, dict) or not isinstance(l.get("cle"), str) or not l["cle"].strip():
            raise ValueError(f"{code} : chaque ligne doit avoir une clé 'cle' non vide.")
        cle_l = l["cle"].strip()
        if cle_l in cles_lignes:
            raise ValueError(f"{code} : clé de ligne dupliquée {cle_l!r}.")
        cles_lignes.add(cle_l)
        pos_ligne_par_cle[cle_l] = i
        type_l = l.get("type")
        if type_l not in _TYPES_LIGNES:
            raise ValueError(f"{code} : type de ligne invalide {type_l!r} (S, T ou SECTION attendu).")

        cs_lib = l.get("colspan_libelle", nb_cols if type_l == "SECTION" else 1)
        rs_lib = l.get("rowspan_libelle", 1)
        if not _est_entier_positif(cs_lib) or not _est_entier_positif(rs_lib):
            raise ValueError(f"{code} : colspan_libelle / rowspan_libelle invalides sur {cle_l!r}.")
        if cs_lib > nb_cols:
            raise ValueError(f"{code} : colspan_libelle dépasse la largeur sur {cle_l!r}.")

        blks_brut = l.get("colonnes_bloquees", []) or []
        if not isinstance(blks_brut, list):
            raise ValueError(f"{code} : colonnes_bloquees doit être une liste sur {cle_l!r}.")
        blks_norm = []
        for b in blks_brut:
            cle_b = _pos_colonne(b, f"(colonnes_bloquees de {cle_l})")
            if cle_b == cle_col_libelle:
                raise ValueError(f"{code} : la colonne de libellé ne peut pas être bloquée ({cle_l}).")
            if cle_b in blks_norm:
                raise ValueError(f"{code} : colonne bloquée dupliquée {cle_b!r} sur {cle_l}.")
            blks_norm.append(cle_b)
        if type_l == "SECTION" and blks_norm:
            raise ValueError(f"{code} : une ligne SECTION ne porte pas de colonnes_bloquees ({cle_l}).")

        lignes_norm.append({
            "cle": cle_l,
            "libelle": str(l.get("libelle", "")),
            "type": type_l,
            "classe_html": str(l.get("classe_html", "") or ""),
            "colspan_libelle": cs_lib,
            "rowspan_libelle": rs_lib,
            "colonnes_bloquees": blks_norm,
            **({"parent": l["parent"]} if isinstance(l.get("parent"), str) else {}),
        })

    # Cellules calculées.
    calcs_brut = spec["cellules_calculees"]
    if not isinstance(calcs_brut, list):
        raise ValueError(f"{code} : cellules_calculees doit être une liste.")
    ligne_par_cle = {l["cle"]: l for l in lignes_norm}
    cibles_vues = set()
    calcs_norm = []
    for calc in calcs_brut:
        if not isinstance(calc, dict):
            raise ValueError(f"{code} : entrée cellules_calculees invalide.")
        cle_l, cle_c = calc.get("ligne"), calc.get("colonne")
        if cle_l not in ligne_par_cle:
            raise ValueError(f"{code} : ligne cible inconnue {cle_l!r} dans cellules_calculees.")
        if ligne_par_cle[cle_l]["type"] == "SECTION":
            raise ValueError(f"{code} : impossible de calculer une cellule sur un bandeau SECTION ({cle_l}).")
        cle_c = _pos_colonne(cle_c, f"(cible {cle_l})")
        if cle_c == cle_col_libelle:
            raise ValueError(f"{code} : la colonne de libellé ne peut pas être calculée ({cle_l}).")
        if cle_c in ligne_par_cle[cle_l]["colonnes_bloquees"]:
            raise ValueError(f"{code} : cellule à la fois bloquée et calculée ({cle_l}.{cle_c}).")
        if (cle_l, cle_c) in cibles_vues:
            raise ValueError(f"{code} : cellule calculée définie en double ({cle_l}.{cle_c}).")
        cibles_vues.add((cle_l, cle_c))

        formule = calc.get("formule")
        if formule not in _FORMULES:
            raise ValueError(f"{code} : formule inconnue {formule!r} (attendu : {sorted(_FORMULES)}).")
        norm_c = {"ligne": cle_l, "colonne": cle_c, "formule": formule}
        if calc.get("cls"):
            norm_c["cls"] = str(calc["cls"])

        if formule == "sl":
            cd = _pos_colonne(calc["colonne_debut"], f"(colonne_debut de {cle_l})") if calc.get("colonne_debut") is not None else colonnes_norm[1]["cle"]
            cf = _pos_colonne(calc["colonne_fin"], f"(colonne_fin de {cle_l})") if calc.get("colonne_fin") is not None else colonnes_norm[-1]["cle"]
            if pos_col_par_cle[cd] < 2 or pos_col_par_cle[cd] > pos_col_par_cle[cf]:
                raise ValueError(f"{code} : plage colonnes sl invalide sur {cle_l} ({cd}..{cf}).")
            norm_c["colonne_debut"] = cd
            norm_c["colonne_fin"] = cf
        elif formule == "sc":
            ld = calc.get("ligne_debut")
            lf = calc.get("ligne_fin")
            if ld is not None and ld not in pos_ligne_par_cle:
                raise ValueError(f"{code} : ligne_debut inconnue {ld!r} (sc sur {cle_l}).")
            if lf is not None and lf not in pos_ligne_par_cle:
                raise ValueError(f"{code} : ligne_fin inconnue {lf!r} (sc sur {cle_l}).")
            r1 = pos_ligne_par_cle[ld] if ld is not None else 1
            r2 = pos_ligne_par_cle[lf] if lf is not None else len(lignes_norm)
            if r1 > r2:
                raise ValueError(f"{code} : plage de lignes sc inversée sur {cle_l} ({ld}..{lf}).")
            if ld is not None:
                norm_c["ligne_debut"] = ld
            if lf is not None:
                norm_c["ligne_fin"] = lf
        elif formule in ("somme", "dms", "to"):
            sources = calc.get("sources")
            min_src = 2 if formule in ("dms", "to") else 1
            max_src = 2 if formule in ("dms", "to") else None
            if not isinstance(sources, list) or len(sources) < min_src or (max_src and len(sources) > max_src):
                raise ValueError(f"{code} : sources invalides pour {formule} sur {cle_l}.{cle_c} ({min_src}{'..'+str(max_src) if max_src else '+'} attendue(s)).")
            sources_norm = []
            for s in sources:
                if not isinstance(s, dict):
                    raise ValueError(f"{code} : source de calcul invalide (objet attendu).")
                sl_c, sc_c = s.get("ligne"), s.get("colonne")
                if sl_c not in ligne_par_cle or ligne_par_cle[sl_c]["type"] == "SECTION":
                    raise ValueError(f"{code} : ligne source inconnue ou bandeau {sl_c!r} (dans {cle_l}.{cle_c}).")
                sc_c = _pos_colonne(sc_c, f"(source de {cle_l}.{cle_c})")
                if sc_c == cle_col_libelle:
                    raise ValueError(f"{code} : colonne de libellé utilisée comme source ({cle_l}.{cle_c}).")
                sources_norm.append({"ligne": sl_c, "colonne": sc_c})
            norm_c["sources"] = sources_norm
            if formule == "to" and calc.get("diviseur") is not None:
                try:
                    div = Decimal(str(calc["diviseur"]))
                    if div <= 0:
                        raise InvalidOperation
                except (InvalidOperation, ValueError):
                    raise ValueError(f"{code} : diviseur TO invalide ({calc['diviseur']!r}).")
                norm_c["diviseur"] = str(div)
        calcs_norm.append(norm_c)

    return {
        "code_tableau": code,
        "titre": spec["titre"].strip(),
        "titre_complet": str(spec.get("titre_complet") or f"Tableau {code} : {spec['titre'].strip()}"),
        "section": spec["section"].strip(),
        "sous_section": str(spec.get("sous_section", "") or ""),
        "unite": str(spec.get("unite", "") or ""),
        "note": str(spec.get("note", "") or ""),
        "services_attribues": services_norm,
        "colonnes": colonnes_norm,
        "fusions": fusions_norm,
        "lignes": lignes_norm,
        "cellules_calculees": calcs_norm,
    }


# ---------------------------------------------------------------------------
# Compilation pivot -> structure HTML rendue (lignes, colonnes, coordonnées)
# ---------------------------------------------------------------------------

def _poser(occ, nb_cols, r, c, colspan, rowspan, payload, contexte):
    """Vérifie l'absence de chevauchement/dépassement puis marque les cases occupées."""
    if c < 1 or c + colspan - 1 > nb_cols:
        raise ValueError(f"{contexte} : cellule hors largeur de grille en (L{r}, C{c}) colspan={colspan}.")
    for dr in range(rowspan):
        for dc in range(colspan):
            pos = (r + dr, c + dc)
            if pos in occ:
                raise ValueError(f"{contexte} : chevauchement de cellule en {pos}.")
            occ.add(pos)


def compiler_spec_pivot(spec):
    """Valide puis compile une spécification pivot JSON en grille prête à rendre.

    Structure retournée compatible avec les consommateurs Django du projet :
    `entetes` (liste de lignes de `<th>`), `lignes` (liste de lignes de cellules
    `libelle` / `saisie` / `calcul` / `bloque` avec `ligne`="Lr" et `colonne`="Cc"),
    `saisissables` (dict coord -> clé symbolique unique), `calculees` (dict coord ->
    cellule calculée avec `formule`), `bloquees` (dict coord -> cellule bloquée),
    `cle_coords` (dict clé symbolique -> coord).
    """
    s = valider_spec_pivot(spec)
    code = s["code_tableau"]
    nb_cols = len(s["colonnes"])
    colonnes = [
        dict(c, colonne=f"C{c['position']}") for c in s["colonnes"]
    ]
    pos_col_par_cle = {c["cle"]: c["position"] for c in colonnes}
    pos_ligne_par_cle = {l["cle"]: i for i, l in enumerate(s["lignes"], start=1)}

    # En-têtes : placement tel quel à partir des fusions validées.
    nb_lig_entete = max(f["ligne"] + f["rowspan"] - 1 for f in s["fusions"])
    entetes = [[] for _ in range(nb_lig_entete)]
    for f in s["fusions"]:
        entetes[f["ligne"] - 1].append({
            "type": "entete",
            "texte": f["texte"],
            "colspan": f["colspan"],
            "rowspan": f["rowspan"],
            "cls": f["cls"],
            "ligne": f"E{f['ligne']}",
            "colonne": f"C{f['colonne']}",
            "r": f["ligne"],
            "c": f["colonne"],
        })
    for row in entetes:
        row.sort(key=lambda cell: cell["c"])

    # Corps : placement ligne par ligne en suivant la grille physique.
    occ = set()
    lignes_compilees = []
    saisissables = {}
    cle_coords = {}
    calculees = {}
    bloquees = {}
    calcs_par_cle = {(c["ligne"], c["colonne"]): c for c in s["cellules_calculees"]}

    for r, lspec in enumerate(s["lignes"], start=1):
        ligne_out = []
        type_l = lspec["type"]
        if type_l == "SECTION":
            cs = lspec["colspan_libelle"]
            rs = lspec["rowspan_libelle"]
            c_lib = next((c for c in range(1, nb_cols + 1) if (r, c) not in occ), 1)
            cls = ("cat-row " + lspec["classe_html"]).strip()
            cell_lib = {
                "type": "libelle",
                "sous_type": "section",
                "texte": lspec["libelle"],
                "colspan": cs,
                "rowspan": rs,
                "cls": cls or "cat-row",
                "ligne": f"L{r}",
                "colonne": f"C{c_lib}",
                "r": r,
                "c": c_lib,
                "cle_ligne": lspec["cle"],
            }
            _poser(occ, nb_cols, r, c_lib, cs, rs, cell_lib, code)
            ligne_out.append(cell_lib)
        else:
            lib_pose = False
            pos = 1
            while pos <= nb_cols:
                if (r, pos) in occ:
                    pos += 1
                    continue
                if not lib_pose:
                    cs = lspec["colspan_libelle"]
                    rs = lspec["rowspan_libelle"]
                    cell_lib = {
                        "type": "libelle",
                        "sous_type": "ligne",
                        "texte": lspec["libelle"],
                        "colspan": cs,
                        "rowspan": rs,
                        "cls": lspec["classe_html"],
                        "ligne": f"L{r}",
                        "colonne": f"C{pos}",
                        "r": r,
                        "c": pos,
                        "cle_ligne": lspec["cle"],
                    }
                    _poser(occ, nb_cols, r, pos, cs, rs, cell_lib, code)
                    ligne_out.append(cell_lib)
                    lib_pose = True
                    pos += cs
                    continue

                col_cle = colonnes[pos - 1]["cle"]
                coord = (f"L{r}", f"C{pos}")
                base = {
                    "colspan": 1,
                    "rowspan": 1,
                    "ligne": f"L{r}",
                    "colonne": f"C{pos}",
                    "r": r,
                    "c": pos,
                    "cle_ligne": lspec["cle"],
                    "cle_colonne": col_cle,
                    "texte": "",
                }
                if col_cle in lspec["colonnes_bloquees"]:
                    cell = dict(base, type="bloque", cls="blk")
                    bloquees[coord] = cell
                elif (lspec["cle"], col_cle) in calcs_par_cle:
                    calc_spec = calcs_par_cle[(lspec["cle"], col_cle)]
                    cell = dict(
                        base,
                        type="calcul",
                        mode=calc_spec["formule"],
                        args=(),
                        cls=calc_spec.get("cls", "table-light fw-semibold"),
                    )
                    calculees[coord] = cell
                    # Stocke la définition pivot pour la 2e passe de résolution.
                    cell["_calc_spec"] = calc_spec
                elif type_l == "T":
                    raise ValueError(
                        f"{code} : la ligne de totaux {lspec['cle']!r} comporte une case ni calculée "
                        f"ni bloquée en colonne {col_cle!r}."
                    )
                else:
                    cle_saisie = f"{lspec['cle']}__{col_cle}"
                    if cle_saisie in cle_coords:
                        raise ValueError(f"{code} : clé de saisie dupliquée {cle_saisie!r}.")
                    cell = dict(base, type="saisie", cle=cle_saisie, cls="", coord=coord)
                    saisissables[coord] = cle_saisie
                    cle_coords[cle_saisie] = coord
                _poser(occ, nb_cols, r, pos, 1, 1, cell, code)
                ligne_out.append(cell)
                pos += 1

        if not all((r, c) in occ for c in range(1, nb_cols + 1)):
            raise ValueError(f"{code} : la ligne {lspec['cle']!r} ne couvre pas toute la largeur.")
        lignes_compilees.append(ligne_out)

    # Résolution des formules : sources = EXCLUSIVEMENT des cases `saisissables`.
    for coord, cell in calculees.items():
        cspec = cell.pop("_calc_spec")
        mode = cspec["formule"]
        sources = []
        diviseur = None
        args = ()
        if mode == "sl":
            c1 = pos_col_par_cle[cspec["colonne_debut"]]
            c2 = pos_col_par_cle[cspec["colonne_fin"]]
            sources = sorted(
                (sc for sc in saisissables
                 if sc[0] == f"L{cell['r']}" and c1 <= int(sc[1][1:]) <= c2 and sc != coord),
                key=lambda x: int(x[1][1:]),
            )
            args = (c1, c2)
        elif mode == "sc":
            r1 = pos_ligne_par_cle[cspec["ligne_debut"]] if cspec.get("ligne_debut") else 1
            r2 = pos_ligne_par_cle[cspec["ligne_fin"]] if cspec.get("ligne_fin") else len(s["lignes"])
            sources = sorted(
                (sc for sc in saisissables
                 if sc[1] == f"C{cell['c']}" and r1 <= int(sc[0][1:]) <= r2 and sc != coord),
                key=lambda x: int(x[0][1:]),
            )
            args = (r1, r2)
        elif mode == "somme":
            for sref in cspec["sources"]:
                scoord = (f"L{pos_ligne_par_cle[sref['ligne']]}", f"C{pos_col_par_cle[sref['colonne']]}")
                if scoord not in saisissables:
                    raise ValueError(
                        f"{code} : source {sref} de 'somme' n'est pas une case saisissable (calculée ou bloquée ?)."
                    )
                if scoord == coord:
                    raise ValueError(f"{code} : auto-référence interdite dans 'somme' en {coord}.")
                sources.append(scoord)
            args = tuple(sources)
        elif mode in ("dms", "to"):
            for sref in cspec["sources"]:
                scoord = (f"L{pos_ligne_par_cle[sref['ligne']]}", f"C{pos_col_par_cle[sref['colonne']]}")
                if scoord not in saisissables:
                    raise ValueError(
                        f"{code} : source {sref} de '{mode}' n'est pas une case saisissable."
                    )
                sources.append(scoord)
            args = tuple(sources)
            if mode == "to":
                diviseur = Decimal(str(cspec.get("diviseur") or 30))

        if mode in ("sl", "sc", "somme") and not sources:
            raise ValueError(f"{code} : formule {mode} sans aucune case saisissable source en {coord}.")

        cell["args"] = args
        cell["formule"] = {"mode": mode, "sources": sources, "diviseur": diviseur}

    return {
        "code": code,
        "titre": s["titre"],
        "titre_complet": s["titre_complet"],
        "section": s["section"],
        "sous_section": s["sous_section"],
        "note": s["note"],
        "unite": s["unite"],
        "services_attribues": list(s["services_attribues"]),
        "colonnes": colonnes,
        "nb_colonnes": nb_cols,
        "nb_lignes": len(s["lignes"]),
        "nb_lignes_entete": nb_lig_entete,
        "entetes": entetes,
        "lignes": lignes_compilees,
        "saisissables": saisissables,
        "cle_coords": cle_coords,
        "calculees": calculees,
        "bloquees": bloquees,
        "est_pilote": True,
    }


# ---------------------------------------------------------------------------
# Chargement au démarrage des pilotes validés (seule source de grilles ouvertes)
# ---------------------------------------------------------------------------

def _charger_pilotes_depuis_json(chemin=CHEMIN_JSON_PILOTES):
    try:
        brut = json.loads(pathlib.Path(chemin).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"Impossible de lire le JSON des grilles pilotes ({chemin}) : {exc}") from exc
    tableaux = brut.get("tableaux") if isinstance(brut, dict) else None
    if not isinstance(tableaux, list) or not tableaux:
        raise RuntimeError("Le fichier JSON des grilles pilotes ne contient aucun tableau.")
    specs = {}
    for item in tableaux:
        grille_test = compiler_spec_pivot(item)  # valide et vérifie la compilabilité
        cle_code = grille_test["code"]
        if cle_code in specs:
            raise RuntimeError(f"Code tableau pilote dupliqué dans le JSON : {cle_code}")
        specs[cle_code] = valider_spec_pivot(item)
    return specs


# `GRILLES_SIG` contient désormais les spécifications pivot validées des pilotes.
GRILLES_SIG = _charger_pilotes_depuis_json()
_CACHE_COMPILE = {code: compiler_spec_pivot(spec) for code, spec in GRILLES_SIG.items()}
PILOTES_SIG = tuple(GRILLES_SIG.keys())


def codes_pilotes_sig():
    """Codes des tableaux actuellement mappés et ouverts à la saisie."""
    return tuple(PILOTES_SIG)


def est_pilote_sig(code):
    """Vrai si le code correspond à un tableau pilote mappé et ouvert."""
    return str(code) in GRILLES_SIG


def services_attribues_tableau(code):
    """Codes des services autorisés à renseigner ce tableau pilote (liste vide sinon)."""
    spec = GRILLES_SIG.get(str(code))
    return list(spec["services_attribues"]) if spec else []


def compiler_grille(code):
    """Retourne une copie isolée de la grille compilée du tableau pilote (ou None)."""
    base = _CACHE_COMPILE.get(str(code))
    return copy.deepcopy(base) if base is not None else None


def grille_ou_defaut(code, titre=""):
    """Retourne la grille compilée du pilote (ou None si non mappé, jamais de repli générique)."""
    return compiler_grille(code)


def _to_decimal(valeur):
    if valeur is None or valeur == "":
        return Decimal("0")
    if isinstance(valeur, Decimal):
        return valeur
    return Decimal(str(valeur))


def _arrondi(valeur):
    return valeur.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calculer_valeurs(code, valeurs, jours_mois=None):
    """Calcule les cases en lecture seule (totaux, sous-totaux, DMS, TO).

    `valeurs` : dict[(ligne, colonne)] -> Decimal/nombre (valeurs saisies pour la
    période, consolidées ou filtrées selon l'appelant). Les cases `bloquees` et les
    autres cellules `calculees` n'étant jamais dans `sources`, elles ne sont jamais
    additionnées et ne peuvent pas provoquer de double comptage.

    `jours_mois` : nombre de jours du mois pour le taux d'occupation (`to`).
    Par défaut (`None`), utilise 30 jours (ou le diviseur fixé dans la formule).
    """
    grille = compiler_grille(code)
    if not grille:
        return {}
    valeurs = valeurs or {}
    jours_arg = Decimal(str(jours_mois)) if jours_mois else None
    resultat = {}
    for coord, cell in grille["calculees"].items():
        formule = cell["formule"]
        mode = formule["mode"]
        sources = formule["sources"]
        if mode in ("sl", "sc", "somme"):
            total = sum((_to_decimal(valeurs.get(src)) for src in sources), Decimal("0"))
            resultat[coord] = _arrondi(total)
        elif mode == "dms" and len(sources) == 2:
            num = _to_decimal(valeurs.get(sources[0]))
            den = _to_decimal(valeurs.get(sources[1]))
            resultat[coord] = _arrondi(num / den) if den else None
        elif mode == "to" and len(sources) == 2:
            num = _to_decimal(valeurs.get(sources[0]))
            lits = _to_decimal(valeurs.get(sources[1]))
            div = jours_arg or formule["diviseur"] or Decimal("30")
            denom = lits * div
            resultat[coord] = _arrondi(num / denom * Decimal("100")) if denom else None
        else:
            resultat[coord] = None
    return resultat
