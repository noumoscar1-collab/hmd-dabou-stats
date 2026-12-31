"""Surcharges de libellés pour les grilles SIG-DIIS (affichage uniquement).

Ce module applique les libellés personnalisés saisis par le Statisticien sur une
COPIE de la spécification pivot d'un tableau. Il ne modifie jamais :
- le JSON de référence (`gestion/data/grilles_sig_pilotes.json`) ;
- le cache compilé en mémoire (`grilles_sig.GRILLES_SIG` / `_CACHE_COMPILE`) ;
- les clés techniques (codes de colonnes/lignes, formules S/sc/sl/blk).

Le moteur de calcul (`compiler_spec_pivot`, `calculer_valeurs`) continue donc de
travailler sur les clés stables ; seules les chaînes affichées sont remplacées.
"""

from __future__ import annotations

import copy


# Cibles "globales" (pas de clé d'élément) : elles correspondent à un champ
# de premier niveau de la spec pivot.
_CIBLES_GLOBALES = {"titre", "titre_complet", "note"}


def appliquer_surcharges_libelles(code_tableau, spec):
    """Retourne une copie de `spec` avec les surcharges actives appliquées.

    - `spec` (dict) n'est JAMAIS mutée (protection du cache JSON).
    - Seuls les enregistrements actifs sont pris en compte.
    - Les clés techniques (`cle`, formules, types, blocages) restent intactes.
    """
    if not spec:
        return spec

    from gestion.models import SurchargeLibelleSIG

    code = str(code_tableau)
    surcharges = list(
        SurchargeLibelleSIG.objects.filter(code_tableau=code, actif=True).only(
            "cible", "cle_element", "libelle_personnalise"
        )
    )
    if not surcharges:
        # Aucune surcharge : on renvoie quand même une copie pour que l'appelant
        # puisse manipuler l'objet sans risque de toucher le cache.
        return copy.deepcopy(spec)

    resultat = copy.deepcopy(spec)

    for surcharge in surcharges:
        texte = surcharge.libelle_personnalise
        if texte is None:
            continue
        texte = str(texte)

        # 1) Champs globaux du tableau (titre / titre_complet / note).
        if surcharge.cible in _CIBLES_GLOBALES:
            resultat[surcharge.cible] = texte
            continue

        cle = (surcharge.cle_element or "").strip()
        if not cle:
            continue

        # 2) Libellé d'une colonne (clé stable = colonne["cle"]).
        if surcharge.cible == "colonne":
            ancien = None
            for colonne in resultat.get("colonnes", []) or []:
                if colonne.get("cle") == cle:
                    ancien = colonne.get("libelle")
                    colonne["libelle"] = texte
                    break
            # Les en-têtes affichés proviennent des fusions (compiler_spec_pivot
            # copie fusion["texte"]). On remplace aussi le texte de fusion qui
            # correspondait exactement à l'ancien libellé de colonne.
            if ancien is not None:
                for fusion in resultat.get("fusions", []) or []:
                    if fusion.get("zone") == "entete" and str(fusion.get("texte")) == str(ancien):
                        fusion["texte"] = texte
            continue

        # 3) Libellé d'une ligne (clé stable = ligne["cle"]).
        if surcharge.cible == "ligne":
            for ligne in resultat.get("lignes", []) or []:
                if ligne.get("cle") == cle:
                    ligne["libelle"] = texte
                    break

    return resultat


def lister_elements_libelles(spec):
    """Retourne la liste structurée des éléments surchargeables d'une spec.

    Utilisé par l'écran d'édition pour afficher le libellé officiel (lecture
    seule) à côté du champ de personnalisation. Ne dépend pas de la base.
    """
    elements = []
    if not spec:
        return elements

    for cible in ("titre", "titre_complet", "note"):
        elements.append({
            "cible": cible,
            "cle_element": "",
            "libelle_officiel": str(spec.get(cible) or ""),
        })

    for colonne in spec.get("colonnes", []) or []:
        elements.append({
            "cible": "colonne",
            "cle_element": str(colonne.get("cle") or ""),
            "libelle_officiel": str(colonne.get("libelle") or ""),
        })

    for ligne in spec.get("lignes", []) or []:
        elements.append({
            "cible": "ligne",
            "cle_element": str(ligne.get("cle") or ""),
            "libelle_officiel": str(ligne.get("libelle") or ""),
        })

    return elements


def exporter_surcharges_actives(code_tableau=None):
    """Retourne les surcharges actives (queryset) pour export/preview."""
    from gestion.models import SurchargeLibelleSIG

    qs = SurchargeLibelleSIG.objects.filter(actif=True).select_related("modifie_par").order_by(
        "code_tableau", "cible", "cle_element"
    )
    if code_tableau:
        qs = qs.filter(code_tableau=str(code_tableau))
    return qs
