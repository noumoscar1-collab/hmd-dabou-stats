"""Fusion contrôlée des colonnes/lignes personnalisées dans les grilles SIG-DIIS.

Ce service est le seul point d'entrée pour obtenir la grille *effective* d'un
tableau pilote (pivot officiel + surcharges de libellés + ajouts ordonnés du
Statisticien). Il respecte strictement :

- `gestion/data/grilles_sig_pilotes.json` n'est jamais écrit ;
- `valider_spec_pivot`, `compiler_spec_pivot` et `calculer_valeurs` ne sont pas
  modifiés : toute collision géométrique (chevauchement de fusions, trou,
  cellule doublement calculée/blaquée) est détectée par ces mêmes invariants ;
- les clés techniques stables (`<cle_ligne>__<cle_colonne>`) sont la direction
  des valeurs saisies dans `ValeurCelluleSIG.cle_cellule`, de sorte qu'une
  insertion au début, au milieu ou à la fin ne décale aucune donnée ;
- sans ajout actif, la spec effective est strictement identique au pivot officiel
  (aucune régression sur T1–T35).
"""

from __future__ import annotations

import copy
import re
from decimal import Decimal

_CLE_VALIDE = re.compile(r"^[a-z][a-z0-9_]*$")
_POSITIONS = {"debut", "fin", "avant", "apres"}

# Correspondance entre le type métier d'une ligne personnalisée et le type du pivot.
_TYPE_LIGNE_PIVOT = {
    "saisie": "S",
    "calcul": "T",
    "total": "T",
    "section": "SECTION",
    "bloque": "S",
}


def cle_cellule(ligne_cle, colonne_cle):
    """Clé logique stable d'une case, indépendante de sa position affichée."""
    return f"{ligne_cle}__{colonne_cle}"


def valider_cle(cle):
    """Valide une clé stable : ASCII minuscule, chiffres/underscores, sans '__'."""
    cle = str(cle or "").strip()
    if not _CLE_VALIDE.match(cle) or "__" in cle:
        raise ValueError(
            "Clé invalide : utiliser des minuscules, chiffres ou underscores simples "
            "(sans '__' ni caractères accentués), par exemple 'col_observation'."
        )
    return cle


def _modele(genre):
    """Retourne (classe du modèle, nom du champ libellé) pour 'colonne' ou 'ligne'."""
    from gestion.models import AjoutColonneSIG, AjoutLigneSIG

    if genre == "colonne":
        return AjoutColonneSIG, "libelle"
    if genre == "ligne":
        return AjoutLigneSIG, "libelle"
    raise ValueError(f"Genre d'ajout inconnu : {genre!r}.")


def _cles_base(code, genre):
    """Clés de colonnes ou de lignes du pivot officiel, dans leur ordre d'origine."""
    from gestion.grilles_sig import GRILLES_SIG

    spec = GRILLES_SIG.get(str(code))
    if spec is None:
        raise ValueError(f"Le tableau T{code} n'est pas un pilote ouvert.")
    cle = "colonnes" if genre == "colonne" else "lignes"
    return [str(el["cle"]) for el in spec[cle]]


def _ordonner_cles(code, genre, ajouts):
    """Positions finales des clés (base + ajouts actifs) d'après `ordre`.

    `ordre` est une position 1-based dans la liste finale des éléments actifs.
    Comme les ajouts sont traités par `ordre` croissant, les insérer à l'index
    `ordre - 1` préserve exactement l'ordre demandé.
    """
    resultat = list(_cles_base(code, genre))
    connues = set(resultat)
    # La colonne 1 du pivot est toujours la colonne de libellé : une colonne
    # personnalisée ne peut jamais la précéder (début = avant les données).
    index_min = 1 if genre == "colonne" else 0
    for ajout in sorted(ajouts, key=lambda a: (a.ordre, a.pk or 0)):
        if ajout.cle in connues:
            raise ValueError(f"Clé d'ajout dupliquée : {ajout.cle!r}.")
        connues.add(ajout.cle)
        index = max(index_min, min(int(ajout.ordre) - 1, len(resultat)))
        resultat.insert(index, ajout.cle)
    return resultat


def normaliser_ordres(code, genre):
    """Renumérote densément les `ordre` (1..N) sans changer l'ordre relatif."""
    modele, _ = _modele(genre)
    code = str(code)
    ajouts = list(modele.objects.filter(code_tableau=code).order_by("ordre", "id"))
    actifs = [a for a in ajouts if a.actif]
    positions = {cle: idx + 1 for idx, cle in enumerate(_ordonner_cles(code, genre, actifs))}
    for ajout in actifs:
        nouvel_ordre = positions[ajout.cle]
        if ajout.ordre != nouvel_ordre:
            ajout.ordre = nouvel_ordre
            ajout.save(update_fields=["ordre", "mis_a_jour_le"])
    # Les ajouts inactifs reçoivent des positions à la suite pour éviter tout ordre dupliqué.
    dernier = len(positions) + 1
    for ajout in ajouts:
        if not ajout.actif:
            ajout.ordre = dernier
            ajout.save(update_fields=["ordre", "mis_a_jour_le"])
            dernier += 1


def verifier_nouvelle_cle(code, genre, cle, pk_exclu=None):
    """Rejette toute clé collisionnant avec le pivot ou un ajout existant."""
    cle = valider_cle(cle)
    if cle in _cles_base(code, genre):
        raise ValueError(f"La clé {cle!r} est déjà utilisée par la grille officielle.")
    modele, _ = _modele(genre)
    qs = modele.objects.filter(code_tableau=str(code), cle=cle)
    if pk_exclu is not None:
        qs = qs.exclude(pk=pk_exclu)
    if qs.exists():
        raise ValueError(f"La clé {cle!r} est déjà utilisée par un ajout personnalisé.")
    return cle


def elements_ordonnables(code, genre):
    """Liste des éléments sélectionnables comme ancre de positionnement (UI)."""
    from gestion.models import AjoutColonneSIG, AjoutLigneSIG

    code = str(code)
    cle = "colonnes" if genre == "colonne" else "lignes"
    from gestion.grilles_sig import GRILLES_SIG

    spec = GRILLES_SIG.get(code)
    if spec is None:
        return []
    modele = AjoutColonneSIG if genre == "colonne" else AjoutLigneSIG
    perso = {a.cle: a for a in modele.objects.filter(code_tableau=code, actif=True)}
    elements = []
    for base in spec[cle]:
        c = str(base["cle"])
        ajout = perso.get(c)
        elements.append({
            "cle": c,
            "libelle": ajout.libelle if ajout else str(base.get("libelle") or c),
            "est_personnalise": ajout is not None,
            "pk": ajout.pk if ajout else None,
            "type": ajout.type if ajout else "officiel",
            "actif": True,
        })
    for ajout in perso.values():
        if ajout.cle not in {e["cle"] for e in elements}:
            elements.append({
                "cle": ajout.cle, "libelle": ajout.libelle, "est_personnalise": True,
                "pk": ajout.pk, "type": ajout.type, "actif": True,
            })
    return elements


def positionner_ajout(ajout, reference_cle="", position="fin"):
    """Calcule et normalise l'ordre de `ajout` (avant/après une ancre, début ou fin).

    L'instance `ajout` peut être non encore enregistrée (création) ; les autres
    ajouts actifs sont mis à jour en base. L'appelant se charge de `ajout.save()`.
    """
    if position not in _POSITIONS:
        raise ValueError("Position invalide (debut, fin, avant ou apres attendu).")
    code = str(ajout.code_tableau)
    genre = "colonne" if ajout.__class__.__name__ == "AjoutColonneSIG" else "ligne"
    cle_cible = valider_cle(ajout.cle)

    modele, _ = _modele(genre)
    actifs = list(modele.objects.filter(code_tableau=code, actif=True).exclude(pk=ajout.pk))
    ordre_courant = _ordonner_cles(code, genre, actifs)
    if cle_cible in ordre_courant:
        ordre_courant.remove(cle_cible)

    if position in ("avant", "apres"):
        ancre = str(reference_cle or "").strip()
        if not ancre or ancre not in ordre_courant:
            raise ValueError(f"Ancre de positionnement inconnue : {ancre or '(vide)'}.")
        index = ordre_courant.index(ancre) + (0 if position == "avant" else 1)
    elif position == "debut":
        # Pour une colonne, le début est la première colonne de données (après le libellé).
        index = 1 if genre == "colonne" else 0
    else:
        index = len(ordre_courant)

    ordre_courant.insert(index, cle_cible)
    par_cle = {a.cle: a for a in actifs}
    par_cle[cle_cible] = ajout
    for idx, cle in enumerate(ordre_courant, start=1):
        if cle not in par_cle:
            continue
        obj = par_cle[cle]
        if obj is ajout:
            obj.ordre = idx
        elif obj.ordre != idx:
            obj.ordre = idx
            obj.save(update_fields=["ordre", "mis_a_jour_le"])
    return ajout.ordre


# ---------------------------------------------------------------------------
# Fusion pivot + surcharges + ajouts actifs
# ---------------------------------------------------------------------------

def _fusionner_colonnes(spec, colonnes):
    """Insère les colonnes personnalisées en réindexant les fusions d'en-tête.

    Les fusions d'origine qui englobaient une position d'insertion sont élargies
    (`colspan + 1`) : les en-têtes à plusieurs niveaux restent donc couverts sans
    trou ni empilement. Une cellule d'en-tête propre est créée pour chaque
    nouvelle colonne sur les lignes d'en-tête non déjà occupées.
    """
    code = spec["code_tableau"]
    base_cols = spec["colonnes"]
    pos_ancienne = {c["cle"]: c["position"] for c in base_cols}
    ordre_final = _ordonner_cles(code, "colonne", colonnes)
    pos_nouvelle = {cle: idx + 1 for idx, cle in enumerate(ordre_final)}
    # Les fusions utilisent des positions 1-based : on convertit ancienne -> nouvelle.
    decalage_col = {pos_ancienne[cle]: pos_nouvelle[cle] for cle in pos_ancienne}
    par_cle = {c.cle: c for c in colonnes}

    spec["colonnes"] = [
        {"cle": cle, "libelle": par_cle[cle].libelle if cle in par_cle else base_cols[pos_ancienne[cle] - 1]["libelle"],
         "position": idx}
        for idx, cle in enumerate(ordre_final, start=1)
    ]

    nb_lig_entete = max(f["ligne"] + f["rowspan"] - 1 for f in spec["fusions"])
    fusions = []
    for f in spec["fusions"]:
        debut = decalage_col[f["colonne"]]
        fin = decalage_col[f["colonne"] + f["colspan"] - 1]
        fusions.append({**f, "colonne": debut, "colspan": fin - debut + 1})

    occ = {
        (f["ligne"] + dr, f["colonne"] + dc)
        for f in fusions
        for dr in range(f["rowspan"])
        for dc in range(f["colspan"])
    }
    for col in colonnes:
        p = pos_nouvelle[col.cle]
        r = 1
        while r <= nb_lig_entete:
            if (r, p) in occ:
                r += 1
                continue
            fin_r = r
            while fin_r + 1 <= nb_lig_entete and (fin_r + 1, p) not in occ:
                fin_r += 1
            fusions.append({
                "zone": "entete", "ligne": r, "colonne": p,
                "rowspan": fin_r - r + 1, "colspan": 1,
                "texte": col.libelle, "type": "entete", "cls": "sig-col-perso",
            })
            occ.update((rr, p) for rr in range(r, fin_r + 1))
            r = fin_r + 1
    fusions.sort(key=lambda f: (f["ligne"], f["colonne"]))
    spec["fusions"] = fusions
    return pos_nouvelle


def _fusionner_lignes(spec, lignes, ancien_nb_col):
    """Insère les lignes personnalisées dans le corps, sans modifier les clés de base."""
    code = spec["code_tableau"]
    base_lignes = spec["lignes"]
    ordre_final = _ordonner_cles(code, "ligne", lignes)
    nouveau_nb_col = len(spec["colonnes"])
    pos_nouvelle = {cle: idx + 1 for idx, cle in enumerate(ordre_final)}
    par_base = {l["cle"]: l for l in base_lignes}
    par_perso = {l.cle: l for l in lignes}

    lignes_finales = []
    for cle in ordre_final:
        if cle in par_base:
            ligne = copy.deepcopy(par_base[cle])
            if ligne["type"] == "SECTION" and ligne.get("colspan_libelle") == ancien_nb_col:
                ligne["colspan_libelle"] = nouveau_nb_col
            lignes_finales.append(ligne)
            continue
        ajout = par_perso[cle]
        type_pivot = _TYPE_LIGNE_PIVOT[ajout.type]
        cls = {
            "section": "cat-row",
            "total": "total-row",
            "calcul": "total-row",
            "bloque": "sig-ligne-bloquee",
            "saisie": "sig-ligne-perso",
        }[ajout.type]
        lignes_finales.append({
            "cle": ajout.cle,
            "libelle": ajout.libelle,
            "type": type_pivot,
            "classe_html": cls,
            "colspan_libelle": nouveau_nb_col if type_pivot == "SECTION" else 1,
            "rowspan_libelle": 1,
            "colonnes_bloquees": [],
        })
    spec["lignes"] = lignes_finales
    return pos_nouvelle


def _normaliser_cellules(spec, base_spec, colonnes, lignes, pos_nouv_col, pos_nouv_lig):
    """Recalcule blocages et formules de façon déterministe et sans collision.

    Chaque case (hors libellé et bandeau SECTION) est classée en BLOQUE, CALCUL
    ou SAISIE. Les formules `sl`/`sc` du pivot sont converties en `somme` à
    sources explicites afin que l'option `inclure_dans_totaux` des ajouts soit
    respectée sans toucher au moteur de calcul.
    """
    col_perso = {c.cle: c for c in colonnes}
    lig_perso = {l.cle: l for l in lignes}
    cle_col_libelle = spec["colonnes"][0]["cle"]
    colonnes_donnees = [c["cle"] for c in spec["colonnes"] if c["cle"] != cle_col_libelle]
    lignes_donnees = [l["cle"] for l in spec["lignes"] if l["type"] != "SECTION"]

    type_col = {c: (col_perso[c].type if c in col_perso else "base") for c in colonnes_donnees}
    inclure_col = {c: (col_perso[c].inclure_dans_totaux if c in col_perso else True) for c in colonnes_donnees}
    type_lig = {l: (lig_perso[l].type if l in lig_perso else spec["lignes"][pos_nouv_lig[l] - 1]["type"])
                for l in lignes_donnees}
    inclure_lig = {l: (lig_perso[l].inclure_dans_totaux if l in lig_perso else True) for l in lignes_donnees}

    bloque_base = {
        (l["cle"], b)
        for l in base_spec["lignes"]
        for b in l.get("colonnes_bloquees", [])
    }
    # Cibles calculées du pivot : une colonne de total (ex. T1) est calculée
    # sans que sa ligne soit de type « T » ; ces cases doivent rester calculées
    # après fusion pour ne pas devenir des saisies ou des sources de formule.
    cibles_base = {(c["ligne"], c["colonne"]) for c in base_spec["cellules_calculees"]}

    def bloquer(l, c):
        """Marque une case comme bloquée sans doublon dans `colonnes_bloquees`."""
        ligne = next(ln for ln in spec["lignes"] if ln["cle"] == l)
        if c not in ligne["colonnes_bloquees"]:
            ligne["colonnes_bloquees"].append(c)

    def est_bloque(l, c):
        tl, tc = type_lig[l], type_col[c]
        if tc == "bloque" or tl == "bloque" or (l, c) in bloque_base:
            return True
        # Intersection ligne de total et colonne calculée : bloquée (pas de cycle).
        if tl in ("T", "total", "calcul") and tc == "calcul":
            return True
        return False

    def est_calcul(l, c):
        if est_bloque(l, c):
            return False
        return (
            (l, c) in cibles_base
            or type_lig[l] in ("T", "total", "calcul")
            or type_col[c] == "calcul"
        )

    def est_saisie(l, c):
        return not est_bloque(l, c) and not est_calcul(l, c)

    # 1) Blocages explicites par ligne (remplacent et étendent `colonnes_bloquees`).
    for ligne in spec["lignes"]:
        cle_l = ligne["cle"]
        if ligne["type"] == "SECTION":
            ligne["colonnes_bloquees"] = []
            continue
        ligne["colonnes_bloquees"] = [c for c in colonnes_donnees if est_bloque(cle_l, c)]

    # 2) Conversion des formules du pivot en sources explicites.
    calculees = []
    for calc in base_spec["cellules_calculees"]:
        l, c = calc["ligne"], calc["colonne"]
        if est_bloque(l, c) or not est_calcul(l, c):
            continue
        mode = calc["formule"]
        if mode == "sl":
            debut = pos_nouv_col[calc.get("colonne_debut") or base_spec["colonnes"][1]["cle"]]
            fin = pos_nouv_col[calc.get("colonne_fin") or base_spec["colonnes"][-1]["cle"]]
            sources = [
                {"ligne": l, "colonne": c2}
                for c2 in colonnes_donnees
                if debut <= pos_nouv_col[c2] <= fin and est_saisie(l, c2) and inclure_col[c2]
            ]
            calculees.append({"ligne": l, "colonne": c, "formule": "somme", "sources": sources})
        elif mode == "sc":
            ld = calc.get("ligne_debut") or base_spec["lignes"][0]["cle"]
            lf = calc.get("ligne_fin") or base_spec["lignes"][-1]["cle"]
            debut = pos_nouv_lig[ld]
            fin = pos_nouv_lig[lf]
            sources = [
                {"ligne": l2, "colonne": c}
                for l2 in lignes_donnees
                if debut <= pos_nouv_lig[l2] <= fin and est_saisie(l2, c) and inclure_lig[l2]
            ]
            calculees.append({"ligne": l, "colonne": c, "formule": "somme", "sources": sources})
        else:
            # somme / dms / to : sources déjà exprimées en clés stables, mais
            # filtrées si un ajout a rendu une source bloquée ou exclue des totaux.
            norme = copy.deepcopy(calc)
            norme["sources"] = [
                s for s in norme["sources"]
                if est_saisie(s["ligne"], s["colonne"])
                and inclure_lig.get(s["ligne"], True)
                and inclure_col.get(s["colonne"], True)
            ]
            calculees.append(norme)
        min_sources = 2 if mode in ("dms", "to") else 1
        if len(calculees[-1]["sources"]) < min_sources:
            bloquer(l, c)
            calculees.pop()

    cibles = {(c["ligne"], c["colonne"]) for c in calculees}

    # 3) Formules générées pour les lignes/colonnes calculées ou total ajoutées.
    for l in lignes_donnees:
        for c in colonnes_donnees:
            if (l, c) in cibles or not est_calcul(l, c):
                continue
            if type_lig[l] in ("T", "total", "calcul"):
                sources = [
                    {"ligne": l, "colonne": c2}
                    for c2 in colonnes_donnees
                    if est_saisie(l, c2) and inclure_col[c2]
                ]
            else:
                sources = [
                    {"ligne": l2, "colonne": c}
                    for l2 in lignes_donnees
                    if est_saisie(l2, c) and inclure_lig[l2]
                ]
            if sources:
                calculees.append({"ligne": l, "colonne": c, "formule": "somme", "sources": sources})
                cibles.add((l, c))
            else:
                # Aucune source éligible : on corrige en cellule bloquée plutôt
                # que de laisser une formule vide ou un chevauchement.
                bloquer(l, c)

    # Dernière sécurité : aucune cible ne doit jamais figurer dans les blocages,
    # ni contenir une source devenue bloquée / calculée entre-temps.
    calculees = [
        c for c in calculees
        if c["colonne"] not in next(ln for ln in spec["lignes"] if ln["cle"] == c["ligne"])["colonnes_bloquees"]
        and all(
            est_saisie(s["ligne"], s["colonne"])
            and inclure_lig.get(s["ligne"], True)
            and inclure_col.get(s["colonne"], True)
            for s in c.get("sources", [])
        )
    ]
    spec["cellules_calculees"] = calculees


def construire_spec_effective(code, appliquer_libelles=True):
    """Retourne le contexte complet de la grille effective (ou None si non pilote).

    Dictionnaire retourné : `spec`, `a_ajouts`, `grille`, `cle_par_coord` et
    `coord_par_cle`. Toute incohérence géométrique lève `ValueError` avant
    retour, sans jamais altérer `GRILLES_SIG` ni le JSON de référence.
    """
    from gestion.grilles_sig import GRILLES_SIG, compiler_spec_pivot, valider_spec_pivot
    from gestion.services.sig_libelles import appliquer_surcharges_libelles
    from gestion.models import AjoutColonneSIG, AjoutLigneSIG

    code = str(code)
    base = GRILLES_SIG.get(code)
    if base is None:
        return None

    spec = appliquer_surcharges_libelles(code, base) if appliquer_libelles else copy.deepcopy(base)
    colonnes = list(AjoutColonneSIG.objects.filter(code_tableau=code, actif=True))
    lignes = list(AjoutLigneSIG.objects.filter(code_tableau=code, actif=True))
    a_ajouts = bool(colonnes or lignes)

    if a_ajouts:
        for c in colonnes:
            verifier_nouvelle_cle(code, "colonne", c.cle, pk_exclu=c.pk)
        for l in lignes:
            verifier_nouvelle_cle(code, "ligne", l.cle, pk_exclu=l.pk)

        ancien_nb_col = len(spec["colonnes"])
        pos_nouv_col = _fusionner_colonnes(spec, colonnes)
        pos_nouv_lig = _fusionner_lignes(spec, lignes, ancien_nb_col)
        _normaliser_cellules(spec, base, colonnes, lignes, pos_nouv_col, pos_nouv_lig)
        # Validation stricte (couverture rectangulaire, unicité, formules sources).
        valider_spec_pivot(spec)

    grille = compiler_spec_pivot(spec)
    cle_par_coord = {coord: cle for coord, cle in grille["saisissables"].items()}
    return {
        "spec": spec,
        "a_ajouts": a_ajouts,
        "grille": grille,
        "cle_par_coord": cle_par_coord,
        "coord_par_cle": {cle: coord for coord, cle in cle_par_coord.items()},
    }


def calculer_totaux_effectifs(grille, valeurs_par_cle, jours_mois=None):
    """Calcule les cases en lecture seule d'une grille fusionnée.

    Reproduit exactement les règles de `grilles_sig.calculer_valeurs` (sl/sc/somme,
    dms, to avec jours du mois) en lisant les valeurs par clé stable. Le moteur
    d'origine reste inchangé et reste utilisé pour les grilles sans ajout.
    """
    from gestion.grilles_sig import _arrondi, _to_decimal

    valeurs_par_cle = valeurs_par_cle or {}
    jours_arg = Decimal(str(jours_mois)) if jours_mois else None
    resultat = {}
    for coord, cell in grille["calculees"].items():
        cle = cle_cellule(cell["cle_ligne"], cell["cle_colonne"])
        formule = cell["formule"]
        mode, sources = formule["mode"], formule["sources"]
        vals = [
            _to_decimal(valeurs_par_cle.get(grille["saisissables"].get(src)))
            for src in sources
        ]
        if mode in ("sl", "sc", "somme"):
            resultat[cle] = _arrondi(sum(vals, Decimal("0")))
        elif mode == "dms" and len(sources) == 2:
            resultat[cle] = _arrondi(vals[0] / vals[1]) if vals[1] else None
        elif mode == "to" and len(sources) == 2:
            div = jours_arg or formule["diviseur"] or Decimal("30")
            denom = vals[1] * div
            resultat[cle] = _arrondi(vals[0] / denom * Decimal("100")) if denom else None
        else:
            resultat[cle] = None
    return resultat
