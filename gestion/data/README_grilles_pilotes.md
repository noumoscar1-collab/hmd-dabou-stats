# Grilles officielles SIG-DIIS — Schéma pivot, inventaire des sources et pilotes

> **Note d'état** : la campagne d'activation a porté le périmètre à **44 grilles**
> (T1–T35, T37, T38 et T68). T37/T68 et T38 sont construits de façon incrémentale
> par `construire_grilles_t37_t68.py` et `construire_grilles_t38.py` ; les 44 autres
> codes du référentiel restent hors périmètre (dont T36, en attente d'arbitrage DIIS,
> T39–T67 et T69–T82). Les sections ci-dessous décrivent le schéma pivot et le
> travail initial sur les 3 pilotes.

Ce dossier contient la représentation **pivot** des grilles officielles SIG-DIIS et son moteur.
Conformément à l'approche par étapes validée, on ne traduit **pas** les 88 tableaux en une seule passe aveugle :
seuls **3 tableaux pilotes** sont actuellement mappés, testés et ouverts à la saisie (**T1**, **T3**, **T13a**).

## 1. Inventaire des fichiers sources trouvés sur le poste

Aucun dossier nommé `tableaux` n'existe sur le poste et **aucun lecteur `E:\`** n'est monté (seul `C:\` est présent).

| Emplacement | Fichier | Format | Contenu et lisibilité | Limites pour le mapping |
|---|---|---|---|---|
| `C:\RAP HMD\Sources\` | `Plan du Rapport Mensuel de l'hôpital Méthodiste de Dabou.pdf` | **PDF scanné** (49,4 Mo, 55 pages, images sans couche texte native) | Document officiel complet (DIIS, août 2020) : plan de rapport et grilles | Non lisible directement en texte ; nécessite OCR (utilisé **ponctuellement** pour recouper T1 p.3-4, T3 p.5, T13a p.9) |
| `C:\RAP HMD\Sources\` | `Analyse_2024.xlsx` | **XLSX** (14 onglets, 13 tables structurées `Tableau3..30`) | Tableaux de synthèse annuelle (`Indicateurs/Pathologies`, `Valeurs`, `%`, `Total`) et analyse | Ce ne sont **pas** les grilles mensuelles officielles de saisie ; contient **3 liens externes cassés** vers `E:\SIG_B1_Février.xlsx`, `E:\SIG_B1_T1.xlsx`, `E:\SIG_C1_Annuel.xlsm` (feuilles `'Pages 3-4'` citées par des `VLOOKUP`) |
| `C:\RAP HMD\Sources\` | `MON RAPPORT BILAN POUR 2025.pptx` | **PPTX** (88 diapositives) | Présentation de bilan annuel (graphiques, indicateurs) | Pas les grilles officielles de saisie |
| `C:\Users\noumk\Downloads\` | `Rapport Mensuel de l'Hôpital Général (SIG - DIIS).html` | **HTML UTF-8** (97,6 Ko) | **Lisible directement** : 52 balises `<table class="sig-table">`, 374 `<tr>`, classes propres `cat-row` (sur `<tr>`, `<td colspan>`), `total-row` (sur `<tr>`), `blk` (sur `<td>`) | Structure officielle **incomplète** : T35, T39–T67, T72–T77 absents en `<table>` ; T36/T38/T69–T71/T78–T82 fusionnés dans une même table (codes joints par `/` ou `,`) |
| `C:\Users\noumk\Downloads\` | `Rapport Mensuel de l'Hôpital Général (SIG - DIIS).pdf` | **PDF natif** (235,8 Ko, 26 pages, couche texte) | Export PDF du HTML ci-dessus | Mêmes omissions que le HTML |
| `C:\Users\noumk\Downloads\` | `statistiques_clinique_20261217.xlsx` (+ `(1)` à `(5)`, `20261218.xlsx` : 8 fichiers XLSX) et `statistiques_clinique_20261217.csv` | **XLSX** / **CSV** (`;`) | Exports de l'application HMD (statistiques cliniques) | Ce ne sont pas les structures officielles DIIS |
| `C:\RAP HMD\Docs\` | `01_dictionnaire_et_mapping.md` et `01_dictionnaire_et_mapping - Copie.md` | **Markdown** | Dictionnaire de données provisoire et gabarit de mapping (§7) | Document de travail, pas une source structurée de grilles |
| `C:\RAP HMD\RPHMGPT\` | `Rapport et conception d'application.html` (+ dossier `_files`) | **HTML** (page web enregistrée) | Export d'une page de conception d'application | Hors source officielle de grilles SIG |

**Conséquence de conception :**
- Le **HTML officiel** sert de source structurée primaire (exactitude des `rowspan`/`colspan`, `cat-row`, `total-row`, `blk`), **recoupée** avec l'OCR du PDF scanné officiel pour les libellés longs, notes de bas de page et tranches.
- Le PDF scanné complet ne sert plus qu'à une **vérification ponctuelle** d'un tableau donné, jamais à une extraction aveugle globale.

## 2. Schéma pivot proposé (JSON et CSV)

### 2.1 Fichiers livrés

| Fichier | Rôle |
|---|---|
| `gestion/data/grilles_sig_pilotes.json` | Données pivot **versionnées**, chargées par `gestion/grilles_sig.py` (seule source exécution des grilles ouvertes) |
| `gestion/data/grilles_sig_pilotes.schema.json` | **Schéma JSON** formel (JSON Schema draft 2020-12) décrivant les types et champs obligatoires |
| `gestion/data/grilles_sig_pilotes.csv` | Export **CSV pivot plat** (`;`, UTF-8 BOM lisible par Excel) équivalent, 1 ligne par cellule de corps (540 lignes) |
| `construire_grilles_pilotes.py` | Générateur reproductible : extrait T1/T3/T13a du HTML officiel, applique les recoupements PDF et produit le JSON + le CSV |
| `gestion/grilles_sig.py` | Validation stricte (`valider_spec_pivot`), compilation HTML (`compiler_spec_pivot` / `compiler_grille`) et calcul (`calculer_valeurs`) |

### 2.2 Structure JSON (par tableau dans `tableaux[]`)

Champs demandés, tous présents et obligatoires :

| Champ | Type | Description |
|---|---|---|
| `code_tableau` | `string` | Code officiel (`"1"`, `"3"`, `"13a"`), identique à `TableauSIG.code` |
| `titre` | `string` | Intitulé officiel du tableau |
| `titre_complet` | `string` | Libellé complet affiché (ex. `Tableau 13a : État nutritionnel`) |
| `section` | `string` | Partie officielle (`"I"` à `"VIII"`) |
| `sous_section` | `string` | Sous-partie officielle (ex. `I.2.1. Consultations prénatales`) |
| `note` | `string` | Consignes officielles de remplissage et définitions des sigles (F.E., F.A., etc.) |
| `services_attribues` | `string[]` | Codes `Service` autorisés à **consulter et saisir directement** ce tableau (ex. `["MATERNITE"]` pour T3, `["PED"]` pour T13a). Le statisticien/admin n'est pas limité par cette liste (il consolide et corrige tout service actif). |
| `colonnes` | `object[]` | Colonnes feuilles dans l'ordre (`position` 1-based, `cle` symbolique unique comme `0_4`, `0_5_m`, `nombre`, `libelle`, `total`) |
| `lignes` | `object[]` | Lignes du corps dans l'ordre : `cle` (unique), `libelle`, `type` (`S` = ligne de saisie hors calcul/blocage, `T` = ligne de totaux 100 % calculée/bloquée, `SECTION` = bandeau `cat-row`), `classe_html` (`total-row`, etc.), `colspan_libelle`, `rowspan_libelle`, `colonnes_bloquees` (liste explicite des clés de colonnes `blk` de cette ligne), `parent` (clé du bandeau parent pour T1) |
| `fusions` | `object[]` | Cellules d'en-tête fusionnées : `{ zone: "entete", ligne, colonne, rowspan, colspan, texte, type: "entete", cls }` (`ligne` et `colonne` **1-based**). Elles couvrent exactement une fois tout le rectangle d'en-tête, sans trou ni chevauchement. |
| `cellules_calculees` | `object[]` | Cellules en lecture seule : `{ ligne: <cle_ligne>, colonne: <cle_colonne>, formule: "sl"\|"sc"\|"somme"\|"dms"\|"to", colonne_debut?, colonne_fin?, ligne_debut?, ligne_fin?, sources?: [{ligne, colonne}], diviseur? }` |

Exemple extrait (T3, `Total CPN 1`) :

```json
{
  "code_tableau": "3",
  "titre": "Consultations prénatales",
  "section": "I",
  "services_attribues": ["MATERNITE"],
  "colonnes": [
    {"cle": "libelle", "libelle": "Femmes enceintes reçues", "position": 1},
    {"cle": "nombre", "libelle": "Nombre", "position": 2}
  ],
  "lignes": [
    {"cle": "cpn1_1er_trimestre", "libelle": "CPN1 au cours du 1er trimestre de la grossesse", "type": "S"},
    {"cle": "cpn1_autre_trimestre", "libelle": "CPN1 autre trimestre de la grossesse", "type": "S"},
    {"cle": "total_cpn1", "libelle": "Total CPN 1", "type": "T", "classe_html": "total-row"}
  ],
  "fusions": [
    {"zone": "entete", "ligne": 1, "colonne": 1, "rowspan": 1, "colspan": 1, "texte": "Femmes enceintes reçues", "type": "entete", "cls": ""},
    {"zone": "entete", "ligne": 1, "colonne": 2, "rowspan": 1, "colspan": 1, "texte": "Nombre", "type": "entete", "cls": ""}
  ],
  "cellules_calculees": [
    {"ligne": "total_cpn1", "colonne": "nombre", "formule": "sc", "ligne_debut": "cpn1_1er_trimestre", "ligne_fin": "cpn1_autre_trimestre"}
  ]
}
```

### 2.3 Statuts des cases et équivalent CSV pivot

Le CSV (`grilles_sig_pilotes.csv`, séparateur `;`) représente chaque cellule du corps sur une ligne :

`code_tableau ; titre ; section ; services_attribues ; ligne ; cle_ligne ; libelle_ligne ; type_ligne ; colonne ; cle_colonne ; entete_hierarchique ; statut ; formule ; sources ; colspan ; rowspan`

- `ligne` / `colonne` : coordonnées physiques de grille (`L1`…, `C1`…) — ce sont ces chaînes qui sont stockées en base.
- `entete_hierarchique` : chemin complet des en-têtes imbriqués (ex. `0-5 mois > M`, `Total`, `Activités par service`).
- `type_ligne` : type déclaré de la ligne dans le JSON (`S`, `T`, `SECTION`).
- `statut` (statut **de la case**) :
  - `SEC` : bandeau de section fusionné (`cat-row`, `colspan = nb_colonnes`), aucune saisie ;
  - `L` : cellule de libellé (texte de la ligne), aucune saisie ;
  - `S` : **case saisissable** (seule à être persistée) ;
  - `T` : **case calculée** (formule `sl` somme de ligne, `sc` somme de colonne, `somme`, `dms` durée moyenne de séjour, `to` taux d'occupation) — lecture seule, jamais stockée ;
  - `B` : **case bloquée / grisée** (`blk` officiel) — aucun `<input>`, refus `400` au serveur, **exclue** des totaux.
- `sources` : liste explicite des coordonnées sources `Lx.Cy` (uniquement des cases `S`).

Exemples (lignes du CSV pour T13a) :

```text
code_tableau;ligne;colonne;entete_hierarchique;statut;formule;sources
13a;L1;C2;Indicateurs > 0-5 mois > M;S;;
13a;L1;C22;Indicateurs > Total;T;sl;L1.C2+L1.C3+...+L1.C21
13a;L4;C2;Indicateurs > 0-5 mois > M;B;;
13a;L7;C22;Indicateurs > Total;B;;          (Total grisé en L7 : B et non T !)
```

## 3. Moteur, règles garanties et cloisonnement

### 3.1 Validation et calcul (`gestion/grilles_sig.py`)

Chargement au démarrage de `grilles_sig_pilotes.json`. Toute incohérence lève immédiatement une `ValueError` explicite :

1. Couverture exacte des en-têtes par `fusions` (`rowspan`/`colspan`) et couverture exacte de la largeur `nb_colonnes` par chaque ligne du corps : aucun trou, aucun chevauchement.
2. Unicité de toutes les `cle` de lignes, de colonnes et des clés symboliques de cases `saisissables` (`<cle_ligne>__<cle_colonne>`).
3. Disjointe stricte des ensembles de coordonnées `saisissables`, `calculees` et `bloquees`.
4. Une ligne `type="T"` ne peut contenir aucune case non calculée et non bloquée.
5. Toute formule (`sl`, `sc`, `somme`, `dms`, `to`) ne résout ses `sources` qu'à partir de `saisissables` : impossible de compter une `blk` ou de sommer une autre sous-ligne déjà calculée (pas de double comptage).
6. `calculer_valeurs(code, valeurs, jours_mois=None)` :
   - `sl` / `sc` / `somme` : somme des valeurs `Decimal` des sources, arrondie à 2 décimales (`ROUND_HALF_UP`), `0` par défaut ;
   - `dms` = numérateur / dénominateur (`None` si dénominateur nul) ;
   - `to` = (jours d'hospitalisation / (lits × jours du mois)) × 100 (`jours_mois` passé par la vue = nombre réel de jours du mois via `calendar.monthrange`, sinon diviseur de la formule ou 30 ; `None` si dénominateur nul).
   - Retourne un dictionnaire de `Decimal` : **aucun total n'est écrit en base**.

### 3.2 Persistance

Modèle `gestion.models.ValeurCelluleSIG` (migration `0017_valeur_cellule_sig`) :

- Clé unique : `(tableau, service, ligne, colonne, annee, mois)` + contrainte partielle pour les saisies annuelles (`mois IS NULL`).
- Champs : `valeur` (`Decimal(14,2)`), `modifie_par` (FK User), `date_modification` (`auto_now`).
- Valeur vide envoyée en POST (`""` ou `null`) → **suppression** de la ligne de cette période et journalisation `suppression_cellule_sig`.
- Chaque création/mise à jour écrit une entrée `HistoriqueOperation` (`action="saisie_cellule_sig"`, `acteur`, `objet_id`, `details` contenant tableau, service, période, coordonnée, ancienne valeur → nouvelle valeur, username).

### 3.3 Routes et contrôle serveur (`gestion/views.py`, `gestion/permissions.py`)

| Route | Méthodes | Règles serveur |
|---|---|---|
| `/statistiques/sig/` (`sig_tableaux`) | GET | Global (statisticien/admin/superuser/capacité multi-services) : les 88 tableaux, 8 sections, boutons Bilan / Indicateurs. Non global : **uniquement** les tableaux de son service (`services_attribues` pour les pilotes, `service_cible`/indicateurs pour les non-pilotes affichés « Non encore ouvert »). Lien d'ouverture affiché uniquement pour les pilotes. |
| `/statistiques/sig/<code>/` (`sig_tableau_detail`) | GET | Anonyme → `302` login. Non-pilote → **`403`**. Non global hors `services_attribues` → **`403`**. Non global passant `?service=<autre>` (code ou pk) → **`403`**. Global sans `?service=` → consolidation tous services ; global avec `?service=<code|pk>` → valeurs de ce service. |
| `/statistiques/sig/<code>/cellule/` (`sig_cellule_sauvegarder`) | POST uniquement | `@login_required` externe à `@require_POST` : anonyme GET → `302`, authentifié GET → `405`. CSRF obligatoire (jeton cookie/header Django). Non-pilote ou non attribué → **`403`**. JSON malformé, coordonnée `calculee` / `bloquee` / libellé / inconnue, valeur non numérique, mois hors 1..12 → **`400`**. Compte non global envoyant `service` (ou `service_id`) ≠ son service → **`403`**. Global sans `service` explicite et sans service rattaché au profil → **`403`**. Aucune fuite inter-services dans la réponse (`totaux` et `consolide` calculés sur le périmètre affiché, jamais en global non filtré pour un compte de service). |

## 4. Détail des 3 tableaux pilotes validés

### T1 — `Activités de consultations curatives` (section I, `I.1.`)
- **9 colonnes** : `Activités par service`, `0-4 ans`, `5-9 ans`, `10-14 ans`, `15-19 ans`, `20-24 ans`, `25-49 ans`, `50 ans et +`, `Total`.
- **50 lignes de corps** : 10 bandeaux `cat-row` fusionnés sur 9 colonnes (`Médecine Générale`, `Pédiatrie`, `Gynécologie-obstétrique`, `ORL`, `Chirurgie`, `Ophtalmologie`, `Dermatologie`, `Cabinet Dentaire`, `Urgences`, `Autres services`) + 4 rubriques par service (`Nombre de consultants`, `Nombre de consultations`, `Nombre de référés d'une autre structure sanitaire reçus`, `Nombre de référés vers une autre structure sanitaire` — libellé Pédiatrie `Nombre de cas référés vers une autre structure sanitaire`). **Pas de Total général.**
- `blk` : uniquement Pédiatrie (L7–L10) colonnes C5..C8 (`15-19 ans` à `50 ans et +`, 16 cases). La colonne `Total` (C9) reste calculée (`sl` sur C2..C8, donc 3 cases `S` en Pédiatrie).
- `services_attribues` : `MED-GEN`, `PED`, `GYNECO`, `ORL`, `CHIR`, `OPHTALMO`, `DERMATO`, `DENTAIRE`, `URGENCES` (codes existants en base ; modifiable dans le JSON).
- 264 cases saisissables, 40 calculées, 16 bloquées.

### T3 — `Consultations prénatales` (section I, `I.2.1.`)
- **2 colonnes** : `Femmes enceintes reçues`, `Nombre`.
- **8 lignes** : `CPN1 au cours du 1er trimestre...` (L1), `CPN1 autre trimestre...` (L2), **`Total CPN 1` (L3, `total-row`, `sc` sur L1..L2)**, `CPN2` (L4), `CPN3` (L5), `CPN4 au 9ème mois de la grossesse` (L6), `CPN4 autre trimestre...` (L7), `CPN5 et plus` (L8). **Pas de Total général.**
- Note PDF officielle ajoutée (absente du HTML) : « Noter le nombre de consultations prénatales de 1er, 2ème, 3ème, 4ème, 5ème rang et plus… ».
- `services_attribues` : `["MATERNITE"]`. 7 cases saisissables, 1 calculée, 0 bloquée.

### T13a — `État nutritionnel` (section I, `I.2.4.`)
- **22 colonnes** sur **2 lignes d'en-tête** : `Indicateurs` (`rowspan=2`, C1) ; 9 groupes `colspan=2` (`0-5 mois` à `25 ans et +`, C2..C19) avec sous-lignes `M`/`F` ; `F.E.` (`rowspan=2`, C20), `F.A.` (`rowspan=2`, C21), `Total` (`rowspan=2`, C22).
- **7 lignes** : évaluation nutritionnelle (L1, libellé complet PDF), MAS sans complication (L2), MAS avec complication (L3), MAM (L4), Surpoids (L5), Obésité (L6), Retard de croissance (L7).
- `blk` : C2–C3 sur L4, L5, L6 (0–5 mois non concernés) ; C10–C22 sur L7 (13 cases individuelles : 5 ans et +, F.E., F.A. **et Total C22 qui est donc bloqué et non calculé en L7**).
- `sl` sur C22 (`0_5_m` à `fa`) pour L1..L6 uniquement. Note officielle : « Les PVVIH sont compris dans ce tableau / F.E. = Femme Enceinte, F.A. = Femme Allaitante. »
- `services_attribues` : `["PED"]`. 122 cases saisissables, 6 calculées, 19 bloquées.

## 5. Régénérer et tester

```powershell
# Depuis C:\RAP HMD\HMD_APP (pas besoin du HTML externe en production : seul le JSON versionné est lu)
# Extracteur historique T1/T3/T13a : écriture refusée sur le JSON des 41 grilles sans --sortie ou --force.
.venv\Scripts\python.exe construire_grilles_pilotes.py "C:\Users\noumk\Downloads\Rapport Mensuel de l'Hôpital Général (SIG - DIIS).html" --sortie grilles_initiaux.json

# Ajout incrémental des lots T33-T35, T37/T68 puis T38 (préservent les autres grilles par empreinte)
.venv\Scripts\python.exe construire_grilles_t33_t35.py
.venv\Scripts\python.exe construire_grilles_t37_t68.py
.venv\Scripts\python.exe construire_grilles_t38.py

# Migrations et tests
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.venv\Scripts\python.exe manage.py test gestion.tests.ReferentielSIGDIISTests gestion.tests.GrillesPilotesSIGTests
.venv\Scripts\python.exe manage.py test
```

## 6. Comment ajouter un tableau après validation des pilotes

1. Vérifier d'abord sa structure exacte dans le HTML officiel **et** dans la page correspondante du PDF scanné (OCR ponctuel de la page uniquement) — notamment pour les tableaux absents/fusionnés dans le HTML.
2. Produire son bloc pivot respectant le schéma ci-dessus (idéalement via un constructeur dédié dans `construire_grilles_pilotes.py`), en listant explicitement `services_attribues` et les `colonnes_bloquees` relevées sur le PDF officiel.
3. L'ajouter au tableau `tableaux` du JSON puis relancer `manage.py test gestion.tests.GrillesPilotesSIGTests` (et ajouter un test de structure pour ce nouveau tableau). Dès que son `code_tableau` figure dans le JSON, il est automatiquement compilé, visible comme ouvrable pour ses services attribués et protégé par les mêmes contrôles serveur.
