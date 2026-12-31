# Recoupement OCR — préparation SIG-DIIS (PDF scanné vs HTML partiel vs `TABLEAUX_SIG`)

Livrable de **préparation** : aucune modification du mapping actif, de code applicatif, de base ou de migration.

> **État ultérieur** : T37 et T68, utilisés ici comme bornes de pages, ont depuis été activés
> via `construire_grilles_t37_t68.py`, puis T38 sur la structure PDF P31 (9 lignes × 2 colonnes)
> via `construire_grilles_t38.py` (44 grilles actives au total). T36 reste exclu dans l'attente
> d'un arbitrage DIIS sur son libellé tronqué « Nombre de D ». Le présent document reste le
> relevé historique de préparation OCR.
Sources : `Sources/Plan du Rapport Mensuel de l'hôpital Méthodiste de Dabou.pdf` (référence primaire, P27–P55), 
`Rapport Mensuel de l'Hôpital Général (SIG - DIIS).html` (secondaire, partiel/condensé) et `gestion/referentiel_sig.py`.

## Synthèse

- **46 tableaux** recoupés : 35, 36, 38, 39–67, 69–82 (tri numérique).
- **T37 et T68 exclus de l’extraction** : utilisés uniquement comme bornes de pages (T37 sur P31 entre T36 et T38 ; T68 sur P47 à y≈1566–1964, borne basse stricte de T67 et borne haute de T69).
- Statuts : `structure_confirmee` = 31 ; `a_confirmer_visuellement` = 15 ; `illisible` = 0.
- `pret_pour_mapping_automatique = false` pour les 46 objets.
- OCR ciblé (zones sombres / en-têtes) exécuté et mis en cache hors dépôt ; aucun `read` d’image, uniquement pixels cv2/numpy/PIL et caches OCR texte.

## Cartographie des pages et bornes

| Code | Pages PDF | Borne haute / basse | Statut |
|---|---|---|---|
| T35 | P28, P29, P30 | P28 y≈400 → P30 y≈1450 | a_confirmer_visuellement |
| T36 | P30 | P30 y≈1588 → P30 y≈2910 | structure_confirmee |
| T38 | P31 | P31 y≈1348 → P31 y≈2260 | structure_confirmee |
| T39 | P32, P33 | P32 y≈758 → P33 y≈230 | a_confirmer_visuellement |
| T40 | P32 | P32 y≈1468 → P32 y≈2052 | structure_confirmee |
| T41 | P32 | P32 y≈2052 → P32 y≈2867 | structure_confirmee |
| T42 | P33 | P33 y≈230 → P33 y≈1286 | structure_confirmee |
| T43 | P33, P34 | P33 y≈1810 → P34 y≈396 | a_confirmer_visuellement |
| T44 | P34 | P34 y≈396 → P34 y≈1194 | structure_confirmee |
| T45 | P34 | P34 y≈1194 → P34 y≈2088 | structure_confirmee |
| T46 | P34 | P34 y≈2088 → P34 y≈3400 | structure_confirmee |
| T47 | P35 | P35 y≈824 → P35 y≈1859 | a_confirmer_visuellement |
| T48 | P35 | P35 y≈1859 → P35 y≈2616 | structure_confirmee |
| T49 | P35 | P35 y≈2616 → P35 y≈3492 | structure_confirmee |
| T50 | P36 | P36 y≈353 → P36 y≈1610 | structure_confirmee |
| T51 | P36, P37 | P36 y≈2126 → P37 y≈253 | a_confirmer_visuellement |
| T52 | P37 | P37 y≈253 → P37 y≈1106 | structure_confirmee |
| T53 | P37 | P37 y≈1106 → P37 y≈2079 | structure_confirmee |
| T54 | P37 | P37 y≈2079 → P37 y≈3375 | structure_confirmee |
| T55 | P38 | P38 y≈797 → P38 y≈1627 | a_confirmer_visuellement |
| T56 | P38 | P38 y≈1627 → P38 y≈2350 | structure_confirmee |
| T57 | P38 | P38 y≈2350 → P38 y≈3400 | structure_confirmee |
| T58 | P39 | P39 y≈282 → P39 y≈1700 | structure_confirmee |
| T59 | P39, P40 | P39 y≈2431 → P40 y≈325 | a_confirmer_visuellement |
| T60 | P40 | P40 y≈325 → P40 y≈1074 | structure_confirmee |
| T61 | P40 | P40 y≈1074 → P40 y≈2063 | structure_confirmee |
| T62 | P40 | P40 y≈2063 → P40 y≈3246 | structure_confirmee |
| T63 | P41 | P41 y≈736 → P41 y≈1506 | a_confirmer_visuellement |
| T64 | P41 | P41 y≈1506 → P41 y≈2198 | structure_confirmee |
| T65 | P41, P42 | P41 y≈2198 → P42 y≈324 | structure_confirmee |
| T66 | P42 | P42 y≈324 → P42 y≈1725 | structure_confirmee |
| T67 | P42, P43, P44, P45, P46, P47 | P42 y≈2089 → P47 y≈1540 | a_confirmer_visuellement |
| T69 | P47 | P47 y≈2120 → P47 y≈2925 | structure_confirmee |
| T70 | P48 | P48 y≈1003 → P48 y≈1929 | structure_confirmee |
| T71 | P48 | P48 y≈1929 → P48 y≈3174 | a_confirmer_visuellement |
| T72 | P49, P50 | P49 y≈876 → P50 y≈400 | structure_confirmee |
| T73 | P50 | P50 y≈494 → P50 y≈928 | structure_confirmee |
| T74 | P50 | P50 y≈1265 → P50 y≈2094 | structure_confirmee |
| T75 | P50 | P50 y≈2094 → P50 y≈2916 | a_confirmer_visuellement |
| T76 | P51 | P51 y≈370 → P51 y≈1058 | a_confirmer_visuellement |
| T77 | P51 | P51 y≈1058 → P51 y≈3004 | structure_confirmee |
| T78 | P52 | P52 y≈541 → P52 y≈1540 | structure_confirmee |
| T79 | P52 | P52 y≈1942 → P52 y≈2952 | structure_confirmee |
| T80 | P53 | P53 y≈512 → P53 y≈2206 | a_confirmer_visuellement |
| T81 | P53 | P53 y≈2206 → P53 y≈2734 | a_confirmer_visuellement |
| T82 | P54 | P54 y≈158 → P54 y≈1590 | a_confirmer_visuellement |

## Détail par tableau

### Tableau 35 — Maladies non infectieuses et facteurs de risque cardiovasculaire

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : Maladies non infectieuses et facteurs de risque cardiovasculaire (service/format : MED-GEN)
- **Pages PDF** : P28, P29, P30
  - P28 y≈400–3100 : Titre/en-tête sombre puis lignes CIM (Maladies du sang → I10/I11/I25) ; en-tête y~511-660.
  - P29 y≈320–3450 : Continuation I11 → O00 (en-tête répété y~355-480 ; valeurs 0.41, 5.95 à y~355).
  - P30 y≈270–1450 : Fin O14/O15, V99, T14, T30, W69/W67/W65/W74, Autres maladies non infectieuses ; borne avant T36 y=1588.
- **PDF** : Tableau 35 (titre non lu textuellement ; identifié par position après T34 et avant T36 y=1588)
  - Colonnes (11) : CIM | Maladies | 0-4 ans M/F | 5-9 ans M/F | 10-14 ans M/F | 15-19 ans M/F | 20-24 ans M/F | 25-49 ans M/F | 50 ans et + M/F | Total M/F | Cas référés M/F
- **HTML** : Tableau 35 : Maladies non infectieuses et facteurs de risque cardiovasculaire
  - Paragraphe HTML : Couvre les maladies du sang (D57, D56), endocriniennes (R03.0, R73.9, O24, E01, I21, E90), neurologiques (G04, G64, G40, G81, G82.2, G82.5, R40.2, G98), cardiovasculaires (I26, I51, I10, I11, I25, I64, I67, I98), respiratoires (J45, J67, J96, J98), digestives (K30, K31, K64, K74, K76, K92), génito-urinaires (N17, N18, N28, N36, N43, N44, C61, N50), gynéco-obstétriques (N80–O00, O14, O15), traumati
- **Écarts PDF / HTML / SIG** :
  - HTML ne fournit aucune table dédiée pour T35, seulement un paragraphe de périmètre ; PDF détaille ~59 codes CIM ligne par ligne sur 3 pages.
  - HTML résume « N80–O00 » en plage ; PDF liste explicitement N80, N81, N82, N83, C57, D25, N60, O00.
  - Sous-colonnes M/F non lisibles en OCR texte (déduites du motif « MF/MF » de l’en-tête).
- **Limites** :
  - Titre « Tableau 35 » non lu textuellement dans le cache OCR (en-tête sombre).
  - Sous-colonnes M/F et libellés d’âge partiellement bruités (« CHOHCHCHCHCHCHCH »).
  - Valeurs numériques quasi absentes de l’OCR (seuls 0.41 et 5.95 repérés).
- **À confirmer visuellement** :
  - Confirmer le titre exact et la structure M/F des tranches d’âge sur P28-P30.
  - Confirmer la séquence gynéco-obstétrique N80/N81/N82/N83/C57/D25/N60/O00.
  - Confirmer la colonne des valeurs 0.41 et 5.95 (P29 y~355).

### Tableau 36 — Affections bucco-dentaires

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Affections bucco-dentaires (service/format : DENTAIRE)
- **Pages PDF** : P30
  - P30 y≈1588–2910 : Ancre « Tableau 36 : Affections bucco-dentaires » y=1588, consigne, en-tête y=1713-1760, 19 indicateurs jusqu’à « Nombre de D » y=2844.
- **PDF** : Tableau 36 : Affections bucco-dentaires
  - Colonnes (11) : Indicateurs | 0-4 | 5-9 | 10-14 | 15-19 | 20-24 | 25-49 | 50+ | TOTAL | Référés | Cas référés
  - Lignes / groupes (19) : Trouble de l'ATM ; Trouble du frein lingual ; Carie ; Malocclusion ; Gingivite ; Bruxisme/ usure dentaire ; Poches parodontales ; Parodontolyses ; Infection apicale ; Cellulite ; Plague dentaire ; Tartre ; Halitose ; Noma ; Burkit ; Traumatisme bucco - dentaire ; Candidoses buccales ; Autres affections dentaires ; Nombre de D
- **HTML** : Tableau 36 : Affections bucco-dentaires
  - Colonnes HTML : Indicateurs | 0-4 | 5-9 | 10-14 | 15-19 | 20-24 | 25-49 | 50+ | TOTAL | Référés
  - Ligne HTML : Trouble ATM, frein lingual, Carie, Malocclusion, Gingivite, Bruxisme |  |  |  |  |  |  |  |  | 
  - Ligne HTML : Poches parodontales, Parodontolyses, Infection apicale, Cellulite |  |  |  |  |  |  |  |  | 
  - Ligne HTML : Plaque dentaire, Tartre, Halitose, Noma, Burkit, Traumatisme, Candidoses, Nombre de D |  |  |  |  |  |  |  |  | 
- **Écarts PDF / HTML / SIG** :
  - HTML condense les 20 items en 3 lignes séparées par « / » ; PDF les détaille ligne par ligne.
  - Libellé « Nombre de D » identique dans le PDF et dans la 3e ligne HTML (tronqué dans les deux sources ; « Nombre de dents extraites » non confirmé).
  - PDF utilise « Cas référés » en 10e colonne, HTML « Référés ».
- **Limites** :
  - Dernier libellé « Nombre de D » tronqué dans les deux sources (sens complet non confirmé).
  - Aucune valeur numérique lue dans les cellules (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le libellé complet de la dernière ligne (« Nombre de D... »).
  - Confirmer l’intitulé exact de la dernière colonne (« Cas référés » vs « Référés »).

### Tableau 38 — Activités de prise en charge de malades diabétiques

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Activités de prise en charge de malades diabétiques (service/format : MED-GEN)
- **Pages PDF** : P31
  - P31 y≈1348–2260 : Question « Si oui, renseigner le tableau 38 » y=1348 ; ancre T38 y=1502, sous-titre y=1559, en-tête y=1690, 9 lignes jusqu’à Coronaropathie y=2212. T37 (exclu) occupe le haut de P31.
- **PDF** : Tableau 38 : Activités de prise en charge de malades diabétiques
  - Colonnes (2) : Nouveaux Cas de diabète | Nombre
  - Lignes / groupes (9) : Cas de diabetes de type 1 ; Cas de diabetes de type 2 ; Diabetiques atteints d'HTA ; Diabétiques obeses ; Cas de diabete hospitalisés pour pied diabétique ; Cas de diabete hospitalises pour Coma Acidocétosique ; Cas de diabete hospitalisées pour Coma Hypoglycémique ; Cas de diabete hospitalises pour Accident Cardio Vasculaire ; Cas de diabete hospitalises pour Coronaropathie
- **HTML** : Tableau 38 : Activités de prise en charge de malades diabétiques
  - Colonnes HTML : Indicateurs | Nombre
  - Ligne HTML : Nouveaux Cas de diabète | 
  - Ligne HTML : Cas de diabètes de type 1 / type 2 | 
  - Ligne HTML : Diabétiques atteints d'HTA / obèses | 
  - Ligne HTML : Hospitalisés : pied diabétique / Coma Acidocétosique / Coma Hypoglycémique | 
  - Ligne HTML : Hospitalisés : Accident Cardio Vasculaire / Coronaropathie | 
  - Paragraphe HTML : Sections couvertes : IV.1 Médecine (Tableaux 39–42), IV.2 Gynécologie-Obstétrique (Tableaux 43–46), IV.3 Pédiatrie (Tableaux 47–50), IV.4 Chirurgie (Tableaux 51–54), IV.5 ORL (Tableaux 55–58), IV.6 Dermatologie (Tableaux 59–62), IV.7 Ophtalmologie (Tableaux 63–66). Chaque service comprend : activité (lits ouverts, admissions, anciennes admissions, journées d'hospitalisation, DMS, TO), mode d'admis
- **Écarts PDF / HTML / SIG** :
  - PDF détaille 9 lignes distinctes ; HTML condense en 5 lignes (1ère ligne « Nouveaux Cas de diabète » + 4 lignes en « / »).
  - PDF affiche « Nouveaux Cas de diabète » comme libellé d’en-tête de la colonne gauche ; HTML « Indicateurs ».
- **Limites** :
  - Pas de ligne Total visible après « Coronaropathie » (y=2212, fin de page).
  - Aucune valeur numérique lue.
- **À confirmer visuellement** :
  - Confirmer l’absence d’une ligne Total / de lignes supplémentaires sous « Coronaropathie ».
  - Confirmer le libellé exact de l’en-tête de colonne gauche sur P31.

### Tableau 39 — Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO)

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO) (service/format : HOSP-MED)
- **Pages PDF** : P32, P33
  - P32 y≈758–1468 : Ancre T39 y=758 ; lits ouverts, DMS, TO, anciennes admissions, journées, formules.
  - P33 y≈0–230 : Borne basse estimée avant T42 y=230 (P33 ne montre pas de lignes T39 dans l’OCR).
- **PDF** : Tableau 39 — Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO) (Médecine, IV.1)
  - Colonnes (4) : Indicateurs | Valeurs | DMS : ... Jours | TO : ... %
  - Lignes / groupes (6) : Nombre de lits ouverts ; Nombre d’admissions au cours du mois ; Nombre d’anciennes admissions encore hospitalisées au début du mois ; Nombre total de journées d’hospitalisations du mois ; DMS = nombre de journées d’hospitalisations / nombre d’admissions ; TO = nombre de journées d’hospitalisations / nombre potentiel de journées (lits ouverts x 30 ou 31 jours)
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Mise en page composite (indicateurs à gauche + DMS/TO à droite) partiellement captée en OCR texte ; formules lues mais champs numériques absents.
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 39 (Médecine, IV.1).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 40 — Mode d'admission

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Mode d'admission (service/format : HOSP-MED)
- **Pages PDF** : P32
  - P32 y≈1468–2052 : Ancre T40 y=1468 ; Mode admission (6 lignes) + Nombre.
- **PDF** : Tableau 40 — Mode d'admission (Médecine, IV.1)
  - Colonnes (2) : Mode admission | Nombre
  - Lignes / groupes (6) : Consultation ; Urgences ; Mutation d’un autre service ; Mutation / Transféré d’un autre établissement ; Autre mode d’admission ; Total
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 40 (Médecine, IV.1).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 41 — Mode de sortie (domicile, décès, mutations, contre avis médical)

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Mode de sortie (domicile, décès, mutations, contre avis médical) (service/format : HOSP-MED)
- **Pages PDF** : P32
  - P32 y≈2052–2867 : Ancre T41 y=2052 ; Mode de sortie (7 lignes) + Nombre + note décès.
- **PDF** : Tableau 41 — Mode de sortie (domicile, décès, mutations, contre avis médical) (Médecine, IV.1)
  - Colonnes (2) : Mode de sortie | Nombre
  - Lignes / groupes (8) : Vers le domicile ; Décès ; Mutation vers un autre service ; Mutation / Transféré vers un autre établissement ; Contre avis médical ; Autre mode de sortie ; Total ; Note : ne pas oublier de notifier les décès dans la section V. Mortalité / tableau des maladies
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 41 (Médecine, IV.1).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 42 — Transfusion sanguine

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Transfusion sanguine (service/format : HOSP-MED)
- **Pages PDF** : P33
  - P33 y≈230–1286 : Ancre T42 y=230 ; Nature / Nombre d’unités reçues / Nombre d’unités transfusées ; fin avant IV.2 y=1286.
- **PDF** : Tableau 42 — Transfusion sanguine (Médecine, IV.1)
  - Colonnes (3) : Nature | Nombre d’unités reçues | Nombre d’unités transfusées
  - Lignes / groupes (9) : Sang total Unité Adulte ; Sang total Unité Pédiatrique ; Concentré Érythrocytaire Adulte ; Concentré Érythrocytaire Pédiatrique ; Concentré Érythrocytaire Déleucocyté Adulte ; Plasma à usage thérapeutique ; Concentré Plaquettaire Standard ; Cryoprécipité ; Total
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 42 (Médecine, IV.1).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 43 — Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO)

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO) (service/format : HOSP-GYNE)
- **Pages PDF** : P33, P34
  - P33 y≈1810–2800 : Ancre T43 y=1810 ; activité complète + DMS/TO + formule « lits ouverts x 30 ou 31 jours ».
  - P34 y≈0–396 : Borne basse estimée avant ancre T44 y=396.
- **PDF** : Tableau 43 — Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO) (Gynécologie-Obstétrique, IV.2)
  - Colonnes (4) : Indicateurs | Valeurs | DMS : ... Jours | TO : ... %
  - Lignes / groupes (6) : Nombre de lits ouverts ; Nombre d’admissions au cours du mois ; Nombre d’anciennes admissions encore hospitalisées au début du mois ; Nombre total de journées d’hospitalisations du mois ; DMS = nombre de journées d’hospitalisations / nombre d’admissions ; TO = nombre de journées d’hospitalisations / nombre potentiel de journées (lits ouverts x 30 ou 31 jours)
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Mise en page composite (indicateurs à gauche + DMS/TO à droite) partiellement captée en OCR texte ; formules lues mais champs numériques absents.
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 43 (Gynécologie-Obstétrique, IV.2).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 44 — Mode d'admission

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Mode d'admission (service/format : HOSP-GYNE)
- **Pages PDF** : P34
  - P34 y≈396–1194 : Ancre T44 y=396 ; Mode admission (6 lignes) + Nombre.
- **PDF** : Tableau 44 — Mode d'admission (Gynécologie-Obstétrique, IV.2)
  - Colonnes (2) : Mode admission | Nombre
  - Lignes / groupes (6) : Consultation ; Urgences ; Mutation d’un autre service ; Mutation / Transféré d’un autre établissement ; Autre mode d’admission ; Total
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 44 (Gynécologie-Obstétrique, IV.2).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 45 — Mode de sortie (domicile, décès, mutations, contre avis médical)

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Mode de sortie (domicile, décès, mutations, contre avis médical) (service/format : HOSP-GYNE)
- **Pages PDF** : P34
  - P34 y≈1194–2088 : Ancre T45 y=1194 ; Mode de sortie (7 lignes) + Nombre + note décès.
- **PDF** : Tableau 45 — Mode de sortie (domicile, décès, mutations, contre avis médical) (Gynécologie-Obstétrique, IV.2)
  - Colonnes (2) : Mode de sortie | Nombre
  - Lignes / groupes (8) : Vers le domicile ; Décès ; Mutation vers un autre service ; Mutation / Transféré vers un autre établissement ; Contre avis médical ; Autre mode de sortie ; Total ; Note : ne pas oublier de notifier les décès dans la section V. Mortalité / tableau des maladies
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 45 (Gynécologie-Obstétrique, IV.2).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 46 — Transfusion sanguine

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Transfusion sanguine (service/format : HOSP-GYNE)
- **Pages PDF** : P34
  - P34 y≈2088–3400 : Ancre T46 y=2088 ; transfusion 8 produits + Total.
- **PDF** : Tableau 46 — Transfusion sanguine (Gynécologie-Obstétrique, IV.2)
  - Colonnes (3) : Nature | Nombre d’unités reçues | Nombre d’unités transfusées
  - Lignes / groupes (9) : Sang total Unité Adulte ; Sang total Unité Pédiatrique ; Concentré Érythrocytaire Adulte ; Concentré Érythrocytaire Pédiatrique ; Concentré Érythrocytaire Déleucocyté Adulte ; Plasma à usage thérapeutique ; Concentré Plaquettaire Standard ; Cryoprécipité ; Total
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 46 (Gynécologie-Obstétrique, IV.2).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 47 — Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO)

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO) (service/format : HOSP-PED)
- **Pages PDF** : P35
  - P35 y≈824–1859 : Ancre T47 y=824 ; activité (lits, admissions, DMS, TO, journées, formule 31 jours).
- **PDF** : Tableau 47 — Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO) (Pédiatrie, IV.3)
  - Colonnes (4) : Indicateurs | Valeurs | DMS : ... Jours | TO : ... %
  - Lignes / groupes (6) : Nombre de lits ouverts ; Nombre d’admissions au cours du mois ; Nombre d’anciennes admissions encore hospitalisées au début du mois ; Nombre total de journées d’hospitalisations du mois ; DMS = nombre de journées d’hospitalisations / nombre d’admissions ; TO = nombre de journées d’hospitalisations / nombre potentiel de journées (lits ouverts x 30 ou 31 jours)
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Mise en page composite (indicateurs à gauche + DMS/TO à droite) partiellement captée en OCR texte ; formules lues mais champs numériques absents.
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 47 (Pédiatrie, IV.3).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 48 — Mode d'admission

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Mode d'admission (service/format : HOSP-PED)
- **Pages PDF** : P35
  - P35 y≈1859–2616 : Ancre T48 y=1859 ; Mode admission (6 lignes) + Nombre.
- **PDF** : Tableau 48 — Mode d'admission (Pédiatrie, IV.3)
  - Colonnes (2) : Mode admission | Nombre
  - Lignes / groupes (6) : Consultation ; Urgences ; Mutation d’un autre service ; Mutation / Transféré d’un autre établissement ; Autre mode d’admission ; Total
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 48 (Pédiatrie, IV.3).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 49 — Mode de sortie (domicile, décès, mutations, contre avis médical)

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Mode de sortie (domicile, décès, mutations, contre avis médical) (service/format : HOSP-PED)
- **Pages PDF** : P35
  - P35 y≈2616–3492 : Ancre T49 y=2616 ; Mode de sortie (7 lignes) + Nombre + note décès.
- **PDF** : Tableau 49 — Mode de sortie (domicile, décès, mutations, contre avis médical) (Pédiatrie, IV.3)
  - Colonnes (2) : Mode de sortie | Nombre
  - Lignes / groupes (8) : Vers le domicile ; Décès ; Mutation vers un autre service ; Mutation / Transféré vers un autre établissement ; Contre avis médical ; Autre mode de sortie ; Total ; Note : ne pas oublier de notifier les décès dans la section V. Mortalité / tableau des maladies
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 49 (Pédiatrie, IV.3).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 50 — Transfusion sanguine

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Transfusion sanguine (service/format : HOSP-PED)
- **Pages PDF** : P36
  - P36 y≈353–1610 : Ancre T50 y=353 ; transfusion produits sanguins ; fin avant IV.4 y=1610.
- **PDF** : Tableau 50 — Transfusion sanguine (Pédiatrie, IV.3)
  - Colonnes (3) : Nature | Nombre d’unités reçues | Nombre d’unités transfusées
  - Lignes / groupes (9) : Sang total Unité Adulte ; Sang total Unité Pédiatrique ; Concentré Érythrocytaire Adulte ; Concentré Érythrocytaire Pédiatrique ; Concentré Érythrocytaire Déleucocyté Adulte ; Plasma à usage thérapeutique ; Concentré Plaquettaire Standard ; Cryoprécipité ; Total
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 50 (Pédiatrie, IV.3).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 51 — Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO)

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO) (service/format : HOSP-CHIR)
- **Pages PDF** : P36, P37
  - P36 y≈2126–3176 : Ancre T51 y=2126 ; activité + DMS/TO + formules.
  - P37 y≈0–253 : Borne basse estimée avant ancre T52 y=253.
- **PDF** : Tableau 51 — Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO) (Chirurgie, IV.4)
  - Colonnes (4) : Indicateurs | Valeurs | DMS : ... Jours | TO : ... %
  - Lignes / groupes (6) : Nombre de lits ouverts ; Nombre d’admissions au cours du mois ; Nombre d’anciennes admissions encore hospitalisées au début du mois ; Nombre total de journées d’hospitalisations du mois ; DMS = nombre de journées d’hospitalisations / nombre d’admissions ; TO = nombre de journées d’hospitalisations / nombre potentiel de journées (lits ouverts x 30 ou 31 jours)
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Mise en page composite (indicateurs à gauche + DMS/TO à droite) partiellement captée en OCR texte ; formules lues mais champs numériques absents.
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 51 (Chirurgie, IV.4).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 52 — Mode d'admission

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Mode d'admission (service/format : HOSP-CHIR)
- **Pages PDF** : P37
  - P37 y≈253–1106 : Ancre T52 y=253 ; Mode admission (6 lignes) + Nombre.
- **PDF** : Tableau 52 — Mode d'admission (Chirurgie, IV.4)
  - Colonnes (2) : Mode admission | Nombre
  - Lignes / groupes (6) : Consultation ; Urgences ; Mutation d’un autre service ; Mutation / Transféré d’un autre établissement ; Autre mode d’admission ; Total
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 52 (Chirurgie, IV.4).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 53 — Mode de sortie (domicile, décès, mutations, contre avis médical)

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Mode de sortie (domicile, décès, mutations, contre avis médical) (service/format : HOSP-CHIR)
- **Pages PDF** : P37
  - P37 y≈1106–2079 : Ancre T53 y=1106 ; Mode de sortie (7 lignes) + Nombre + note décès.
- **PDF** : Tableau 53 — Mode de sortie (domicile, décès, mutations, contre avis médical) (Chirurgie, IV.4)
  - Colonnes (2) : Mode de sortie | Nombre
  - Lignes / groupes (8) : Vers le domicile ; Décès ; Mutation vers un autre service ; Mutation / Transféré vers un autre établissement ; Contre avis médical ; Autre mode de sortie ; Total ; Note : ne pas oublier de notifier les décès dans la section V. Mortalité / tableau des maladies
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 53 (Chirurgie, IV.4).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 54 — Transfusion sanguine

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Transfusion sanguine (service/format : HOSP-CHIR)
- **Pages PDF** : P37
  - P37 y≈2079–3375 : Ancre T54 y=2079 ; transfusion 8 produits + Total.
- **PDF** : Tableau 54 — Transfusion sanguine (Chirurgie, IV.4)
  - Colonnes (3) : Nature | Nombre d’unités reçues | Nombre d’unités transfusées
  - Lignes / groupes (9) : Sang total Unité Adulte ; Sang total Unité Pédiatrique ; Concentré Érythrocytaire Adulte ; Concentré Érythrocytaire Pédiatrique ; Concentré Érythrocytaire Déleucocyté Adulte ; Plasma à usage thérapeutique ; Concentré Plaquettaire Standard ; Cryoprécipité ; Total
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 54 (Chirurgie, IV.4).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 55 — Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO)

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO) (service/format : ORL)
- **Pages PDF** : P38
  - P38 y≈797–1627 : Ancre T55 y=797 ; activité + DMS/TO + formule 31 jours.
- **PDF** : Tableau 55 — Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO) (ORL, IV.5)
  - Colonnes (4) : Indicateurs | Valeurs | DMS : ... Jours | TO : ... %
  - Lignes / groupes (6) : Nombre de lits ouverts ; Nombre d’admissions au cours du mois ; Nombre d’anciennes admissions encore hospitalisées au début du mois ; Nombre total de journées d’hospitalisations du mois ; DMS = nombre de journées d’hospitalisations / nombre d’admissions ; TO = nombre de journées d’hospitalisations / nombre potentiel de journées (lits ouverts x 30 ou 31 jours)
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Mise en page composite (indicateurs à gauche + DMS/TO à droite) partiellement captée en OCR texte ; formules lues mais champs numériques absents.
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 55 (ORL, IV.5).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 56 — Mode d'admission

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Mode d'admission (service/format : ORL)
- **Pages PDF** : P38
  - P38 y≈1627–2350 : Ancre T56 y=1627 ; Mode admission (6 lignes) + Nombre.
- **PDF** : Tableau 56 — Mode d'admission (ORL, IV.5)
  - Colonnes (2) : Mode admission | Nombre
  - Lignes / groupes (6) : Consultation ; Urgences ; Mutation d’un autre service ; Mutation / Transféré d’un autre établissement ; Autre mode d’admission ; Total
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 56 (ORL, IV.5).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 57 — Mode de sortie (domicile, décès, mutations, contre avis médical)

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Mode de sortie (domicile, décès, mutations, contre avis médical) (service/format : ORL)
- **Pages PDF** : P38
  - P38 y≈2350–3400 : Ancre T57 y=2350 ; Mode de sortie (7 lignes) + Nombre + note.
- **PDF** : Tableau 57 — Mode de sortie (domicile, décès, mutations, contre avis médical) (ORL, IV.5)
  - Colonnes (2) : Mode de sortie | Nombre
  - Lignes / groupes (8) : Vers le domicile ; Décès ; Mutation vers un autre service ; Mutation / Transféré vers un autre établissement ; Contre avis médical ; Autre mode de sortie ; Total ; Note : ne pas oublier de notifier les décès dans la section V. Mortalité / tableau des maladies
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 57 (ORL, IV.5).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 58 — Transfusion sanguine

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Transfusion sanguine (service/format : ORL)
- **Pages PDF** : P39
  - P39 y≈282–1700 : Ancre T58 y=282 ; transfusion produits sanguins ; fin avant IV.6 y=2035.
- **PDF** : Tableau 58 — Transfusion sanguine (ORL, IV.5)
  - Colonnes (3) : Nature | Nombre d’unités reçues | Nombre d’unités transfusées
  - Lignes / groupes (9) : Sang total Unité Adulte ; Sang total Unité Pédiatrique ; Concentré Érythrocytaire Adulte ; Concentré Érythrocytaire Pédiatrique ; Concentré Érythrocytaire Déleucocyté Adulte ; Plasma à usage thérapeutique ; Concentré Plaquettaire Standard ; Cryoprécipité ; Total
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 58 (ORL, IV.5).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 59 — Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO)

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO) (service/format : DERMATO)
- **Pages PDF** : P39, P40
  - P39 y≈2431–3222 : Ancre T59 y=2431 ; activité + DMS/TO + formules.
  - P40 y≈0–325 : Borne basse estimée avant ancre T60 y=325.
- **PDF** : Tableau 59 — Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO) (Dermatologie, IV.6)
  - Colonnes (4) : Indicateurs | Valeurs | DMS : ... Jours | TO : ... %
  - Lignes / groupes (6) : Nombre de lits ouverts ; Nombre d’admissions au cours du mois ; Nombre d’anciennes admissions encore hospitalisées au début du mois ; Nombre total de journées d’hospitalisations du mois ; DMS = nombre de journées d’hospitalisations / nombre d’admissions ; TO = nombre de journées d’hospitalisations / nombre potentiel de journées (lits ouverts x 30 ou 31 jours)
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Mise en page composite (indicateurs à gauche + DMS/TO à droite) partiellement captée en OCR texte ; formules lues mais champs numériques absents.
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 59 (Dermatologie, IV.6).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 60 — Mode d'admission

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Mode d'admission (service/format : DERMATO)
- **Pages PDF** : P40
  - P40 y≈325–1074 : Ancre T60 y=325 ; Mode admission (6 lignes) + Nombre.
- **PDF** : Tableau 60 — Mode d'admission (Dermatologie, IV.6)
  - Colonnes (2) : Mode admission | Nombre
  - Lignes / groupes (6) : Consultation ; Urgences ; Mutation d’un autre service ; Mutation / Transféré d’un autre établissement ; Autre mode d’admission ; Total
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 60 (Dermatologie, IV.6).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 61 — Mode de sortie (domicile, décès, mutations, contre avis médical)

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Mode de sortie (domicile, décès, mutations, contre avis médical) (service/format : DERMATO)
- **Pages PDF** : P40
  - P40 y≈1074–2063 : Ancre T61 y=1074 ; Mode de sortie (7 lignes) + Nombre + note.
- **PDF** : Tableau 61 — Mode de sortie (domicile, décès, mutations, contre avis médical) (Dermatologie, IV.6)
  - Colonnes (2) : Mode de sortie | Nombre
  - Lignes / groupes (8) : Vers le domicile ; Décès ; Mutation vers un autre service ; Mutation / Transféré vers un autre établissement ; Contre avis médical ; Autre mode de sortie ; Total ; Note : ne pas oublier de notifier les décès dans la section V. Mortalité / tableau des maladies
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 61 (Dermatologie, IV.6).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 62 — Transfusion sanguine

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Transfusion sanguine (service/format : DERMATO)
- **Pages PDF** : P40
  - P40 y≈2063–3246 : Ancre T62 y=2063 ; transfusion produits sanguins.
- **PDF** : Tableau 62 — Transfusion sanguine (Dermatologie, IV.6)
  - Colonnes (3) : Nature | Nombre d’unités reçues | Nombre d’unités transfusées
  - Lignes / groupes (9) : Sang total Unité Adulte ; Sang total Unité Pédiatrique ; Concentré Érythrocytaire Adulte ; Concentré Érythrocytaire Pédiatrique ; Concentré Érythrocytaire Déleucocyté Adulte ; Plasma à usage thérapeutique ; Concentré Plaquettaire Standard ; Cryoprécipité ; Total
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 62 (Dermatologie, IV.6).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 63 — Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO)

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO) (service/format : OPHTALMO)
- **Pages PDF** : P41
  - P41 y≈736–1506 : Ancre T63 y=736 ; activité + DMS/TO + formule « 30 ou 31 jours ».
- **PDF** : Tableau 63 — Activité d'hospitalisation (lits ouverts, admissions, journées, DMS, TO) (Ophtalmologie, IV.7)
  - Colonnes (4) : Indicateurs | Valeurs | DMS : ... Jours | TO : ... %
  - Lignes / groupes (6) : Nombre de lits ouverts ; Nombre d’admissions au cours du mois ; Nombre d’anciennes admissions encore hospitalisées au début du mois ; Nombre total de journées d’hospitalisations du mois ; DMS = nombre de journées d’hospitalisations / nombre d’admissions ; TO = nombre de journées d’hospitalisations / nombre potentiel de journées (lits ouverts x 30 ou 31 jours)
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Mise en page composite (indicateurs à gauche + DMS/TO à droite) partiellement captée en OCR texte ; formules lues mais champs numériques absents.
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 63 (Ophtalmologie, IV.7).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 64 — Mode d'admission

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Mode d'admission (service/format : OPHTALMO)
- **Pages PDF** : P41
  - P41 y≈1506–2198 : Ancre T64 y=1506 ; Mode admission (6 lignes) + Nombre.
- **PDF** : Tableau 64 — Mode d'admission (Ophtalmologie, IV.7)
  - Colonnes (2) : Mode admission | Nombre
  - Lignes / groupes (6) : Consultation ; Urgences ; Mutation d’un autre service ; Mutation / Transféré d’un autre établissement ; Autre mode d’admission ; Total
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 64 (Ophtalmologie, IV.7).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 65 — Mode de sortie (domicile, décès, mutations, contre avis médical)

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Mode de sortie (domicile, décès, mutations, contre avis médical) (service/format : OPHTALMO)
- **Pages PDF** : P41, P42
  - P41 y≈2198–3400 : Ancre T65 y=2198 ; Mode de sortie (7 lignes) + Nombre + note.
  - P42 y≈0–324 : Borne basse estimée avant ancre T66 y=324.
- **PDF** : Tableau 65 — Mode de sortie (domicile, décès, mutations, contre avis médical) (Ophtalmologie, IV.7)
  - Colonnes (2) : Mode de sortie | Nombre
  - Lignes / groupes (8) : Vers le domicile ; Décès ; Mutation vers un autre service ; Mutation / Transféré vers un autre établissement ; Contre avis médical ; Autre mode de sortie ; Total ; Note : ne pas oublier de notifier les décès dans la section V. Mortalité / tableau des maladies
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 65 (Ophtalmologie, IV.7).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 66 — Transfusion sanguine

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Transfusion sanguine (service/format : OPHTALMO)
- **Pages PDF** : P42
  - P42 y≈324–1725 : Ancre T66 y=324 ; transfusion produits sanguins ; fin avant V. MORTALITÉ y=1725.
- **PDF** : Tableau 66 — Transfusion sanguine (Ophtalmologie, IV.7)
  - Colonnes (3) : Nature | Nombre d’unités reçues | Nombre d’unités transfusées
  - Lignes / groupes (9) : Sang total Unité Adulte ; Sang total Unité Pédiatrique ; Concentré Érythrocytaire Adulte ; Concentré Érythrocytaire Pédiatrique ; Concentré Érythrocytaire Déleucocyté Adulte ; Plasma à usage thérapeutique ; Concentré Plaquettaire Standard ; Cryoprécipité ; Total
- **HTML** : pas de <table> dédiée pour ce code ; comparaison via le paragraphe / le modèle condensé
- **Écarts PDF / HTML / SIG** :
  - HTML ne contient pas de table dédiée par code : comparaison effectuée contre le modèle commun décrit dans le paragraphe HTML de la section III/IV.
  - Variantes mineures de libellés entre services (« Mutation » vs « Transféré » vers un autre établissement ; « note décès » formulée différemment).
- **Limites** :
  - Comparaison HTML fondée sur le modèle commun en prose, non sur une table HTML par code.
  - Valeurs numériques non relevées (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement le titre complet et les libellés exacts du tableau 66 (Ophtalmologie, IV.7).
  - Confirmer la variante locale de libellé pour la mutation/transfersion vers un autre établissement et la note décès.

### Tableau 67 — Causes des décès enregistrés (par tranche d'âge et sexe M/F)

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : Causes des décès enregistrés (par tranche d'âge et sexe M/F) (service/format : ADMIN)
- **Pages PDF** : P42, P43, P44, P45, P46, P47
  - P42 y≈2089–3248 : Ancre T67 y=2089, titre « CAUSES DES DECES ENREGISTRES » y=2189, en-tête tranches d’âge y=2448-2580, début maladies parasitaires.
  - P43 y≈0–3060 : En-tête répété y=263-378 ; diarrhées, affections respiratoires, maladies à potentiel épidémique, gynéco-obstétriques.
  - P44 y≈0–3288 : En-tête répété y=240-392 avec motifs MFMF ; gynéco-obstétriques, affections cardio-vasculaires et endocriniennes (fin).
  - P45 y≈0–3224 : En-tête répété y=325-413 ; cardio, digestif, génito-urinaire, début Affections ORL.
  - P46 y≈0–3420 : En-tête répété y=363-532 avec MFMF ; ORL, dermatologiques, ophtalmologiques, autres maladies infectieuses et non infectieuses.
  - P47 y≈0–1540 : En-tête répété y=339-459 ; fin A41, M86, M01*, S09, T07, T14, W69/W67/W65/W74, B99, Autres maladies non infectieuses. Borne basse stricte avant T68 y=1566 (T68 exclu).
- **PDF** : Tableau 67 : CAUSES DES DECES ENREGISTRES (par tranche d’âge et sexe M/F)
  - Colonnes (10) : CIM | Maladies | 0-4 ans M/F | 5-9 ans M/F | 10-14 ans M/F | 15-19 ans M/F | 20-24 ans M/F | 25-49 ans M/F | 50 ans et plus M/F | Total M/F
- **HTML** : Tableau 67 : Causes des décès enregistrés (par tranche d'âge et sexe M/F)
  - Paragraphe HTML : Maladies parasitaires (Paludisme, VIH/Sida, Amibiase, Diarrhées, Typhoïde), voies respiratoires, maladies à potentiel épidémique, gynéco-obstétriques, cardio-vasculaires et endocriniennes, appareil digestif, génito-urinaires, ORL, dermatologiques, ophtalmologiques et autres maladies infectieuses/non infectieuses.
- **Écarts PDF / HTML / SIG** :
  - HTML fournit uniquement titre + paragraphe de familles ; PDF contient la table détaillée (~150 codes/libellés) sur 6 pages.
  - T68 est intercalé avant la fin de T69 sur P47 ; T67 s’arrête strictement avant l’ancre T68 y=1566 (T68 exclu de l’extraction).
- **Limites** :
  - Tableau très long : bornes, en-têtes et groupes relevés, sans reconstitution cellule par cellule.
  - Bandes d’en-tête sombres : libellés d’âge parfois fragmentaires ; la structure M/F repose sur les motifs MFMF et le paragraphe HTML/SIG.
  - Borne basse P47 fixée avant l’ancre T68 y=1566 (à valider visuellement).
- **À confirmer visuellement** :
  - Confirmer visuellement la frontière T67 / T68 sur P47 (y≈1566).
  - Confirmer la structure M/F de toutes les tranches d’âge sur les en-têtes répétés P42-P47.
  - Confirmer l’ordre complet des causes CIM et l’absence de lignes supplémentaires après « Autres maladies non infectieuses » (y=1394).

### Tableau 69 — Décès liés aux maladies néonatales et congénitales (P07–Q89)

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Décès liés aux maladies néonatales et congénitales (P07–Q89) (service/format : HOSP-PED)
- **Pages PDF** : P47
  - P47 y≈2120–2925 : Ancre T69 y=2120, consigne y=2176, en-tête CIM/Maladie/Nombre de cas Décédés y=2326-2386, 8 lignes P07→Q89, note « sous ensemble du tableau 68 » y=2919.
- **PDF** : Tableau 69 : Décès liés aux maladies néonatales et congénitales
  - Colonnes (3) : CIM | Maladie | Nombre de cas Décédés
  - Lignes / groupes (8) : P07 Anomalies liées à une brièveté de la gestation ; P22 Détresse respiratoire ; P15 Traumatisme obstétrical ; P54 Hémorragie ; P36 Infection ; P59 Ictère ; P95 Autres maladies néonatales ; Q89 Malformations congénitales
- **HTML** : Tableau 69 : Décès liés aux maladies néonatales et congénitales (P07, P22, P15, P54, P36, P59, P95, Q89)
  - Colonnes HTML : CIM | Maladie | Nombre de cas Décédés
  - Ligne HTML : P07–Q89 | Anomalies, détresse, traumatisme, hémorragie, infection, ictère, malformations | 
- **Écarts PDF / HTML / SIG** :
  - PDF détaille 8 codes CIM en lignes distinctes ; HTML condense en une seule ligne « P07–Q89 / ... ».
  - Titre HTML reprend la liste des codes ; PDF affiche titre court + lignes détaillées.
- **Limites** :
  - Valeurs numériques non relevées (préparation structure uniquement).
  - T68 (exclu) occupe P47 y=1566-1964 entre la fin de T67 et le début de T69.
- **À confirmer visuellement** :
  - Confirmer visuellement la note de bas de tableau « sous ensemble du tableau 68 » (y=2919).
  - Confirmer l’orthographe exacte des 8 libellés CIM sur P47.

### Tableau 70 — Diagnostics biologiques du paludisme (TDR)

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Diagnostics biologiques du paludisme (TDR) (service/format : LABO)
- **Pages PDF** : P48
  - P48 y≈1003–1929 : Ancre « Tableau 70 : Diagnostics biologique du paludisme » y=1003, consigne y=1146, en-tête tranches y=1330-1404, 3 lignes TDR + note * y=1662 ; fin avant T71 y=1929.
- **PDF** : Tableau 70 : Diagnostics biologique du paludisme (TDR)
  - Colonnes (10) : Résultat | 0-4 ans | 5-09 ans | 10-14 ans | 15-19 ans | 20-24 ans | 25-49 ans | 50 ans et plus | Total | Femmes enceintes*
  - Lignes / groupes (4) : TDR positifs ; TDR negatifs ; TDR invalides ; *femmes enceintes est un sous total de l’ensemble
- **HTML** : Tableau 70 : Diagnostics biologique du paludisme (TDR)
  - Colonnes HTML : Résultat | 0-4 | 5-09 | 10-14 | 15-19 | 20-24 | 25-49 | 50+ | Total | Femmes enceintes*
  - Ligne HTML : TDR positifs / négatifs / invalides |  |  |  |  |  |  |  |  | 
- **Écarts PDF / HTML / SIG** :
  - PDF détaille 3 lignes ; HTML condense « TDR positifs / négatifs / invalides » en une ligne.
- **Limites** :
  - En-tête en bande sombre (lecture OCR ciblée par fragments : 0-4, 5-09, 10-14, 15-19, 20-24, 25-49, 50 ans et plus, Total, Femmes enceintes*).
  - Valeurs numériques non relevées.
- **À confirmer visuellement** :
  - Confirmer visuellement le découpage multi-lignes des en-têtes de tranches d’âge.
  - Confirmer la note « * femmes enceintes est un sous total de l’ensemble » (P48 y=1662).

### Tableau 71 — Réalisation des tests du VIH (niveau poste)

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : Réalisation des tests du VIH (niveau poste) (service/format : LABO)
- **Pages PDF** : P48
  - P48 y≈1929–3174 : Ancre OCR « Tableau 7l : Réalisation des tests du VIH » y=1929, en-tête y=2212-2278, 7 lignes + notes y=2990-3096 ; fin de page 48.
- **PDF** : Tableau 71 : Réalisation des tests du VIH (niveau poste) — OCR cache lit « Tableau 7l »
  - Colonnes (4) : INDICATEURS | Homme | Femme | TOTAL
  - Lignes / groupes (8) : Total de tests* réalisés ; Total de test* Positif (test réactif) ; Total de tests* negatifs (Non Réactif) ; Total de tests* invalides ; Total de personnes depistees positives au VIH ; Total de personnes depistees negatives au VIH ; Total de resultats indetermines** ; Notes : tests* = cassette/bandelette utilisée ; ** test invalide (INV) si lignes/points absents fenêtre de contrôle
- **HTML** : Tableau 71 : Réalisation des tests du VIH (Niveau poste)
  - Colonnes HTML : INDICATEURS | Homme | Femme | TOTAL
  - Ligne HTML : Tests* réalisés / Positifs / Négatifs / Invalides |  |  | 
  - Ligne HTML : Personnes dépistées positives / négatives / indéterminées** |  |  | 
- **Écarts PDF / HTML / SIG** :
  - OCR du cache lit « Tableau 7l » (l minuscule) au lieu de 71 ; titre HTML « Tableau 71 ».
  - PDF détaille 7 lignes + 2 notes ; HTML condense en 2 lignes.
- **Limites** :
  - Numéro de tableau ambigu en OCR (« 7l »).
  - Valeurs numériques non relevées ; P49 débute par la question de la section VII (y=530), pas par une continuation visible.
- **À confirmer visuellement** :
  - Confirmer visuellement le numéro « 71 » sur P48.
  - Confirmer la borne basse exacte (fin P48 y=3174 / début section VII P49 y=530).

### Tableau 72 — Type d'interventions chirurgicales

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Type d'interventions chirurgicales (service/format : BLOC)
- **Pages PDF** : P49, P50
  - P49 y≈876–2992 : Section VII.1 Bloc opératoire y=707 ; ancre T72 y=876, sous-titre y=918, colonne « Nombre » y=984 ; familles Traumatologie-orthopédie → Cancers génito-urinaires.
  - P50 y≈188–400 : Fin de T72 : Autres maladies génito-urinaires, Maladies diverses, Autres maladies, Ulcère de Buruli, Total ; borne avant T73 y=494.
- **PDF** : Tableau 72 : Type d’interventions chirurgicales
  - Colonnes (2) : Interventions chirurgicales | Nombre
  - Lignes / groupes (6) : Traumatologie-orthopédie : Fractures, Luxations, Plaie, Ablation de materiel, Amputation, Osteomyelite-osteite, Abces-phlegmon, Autres interventions traumatologie ; Maladies digestives : Appendicite, Occlusion, Hernie, Fistule digestive, Peritonite, Laparotomie, Cancers digestifs, Autres maladies digestives ; Obstétrique : Césarienne, Grossesse extra-utérine, Révision utérine, Suture-dechirure, Rupture utérus, Autres maladies obstetriques ; Maladies génito-urinaires : Fibrome, Fistules de l’appareil genital de la femme, Adénome prostate, Hydrocele, Circoncision masculine, Cancers genito-urinaires, Autres maladies genito-urinaires ; Maladies diverses : Autres maladies, Ulcère de Buruli ; Total
- **HTML** : VII.1. Bloc opératoire — Tableaux 72 & 73
  - Paragraphe HTML : Tableau 72 : Type d'interventions chirurgicales (traumatologie-orthopédie, maladies digestives, obstétrique, génito-urinaires, diverses, Total). Tableau 73 : Nombre Total de K.
- **Écarts PDF / HTML / SIG** :
  - PDF détaille chaque intervention (~35 lignes) sur P49-P50 ; HTML résume uniquement les familles.
  - La fin du tableau se poursuit en haut de P50 avant l’ancre T73 y=494.
- **Limites** :
  - Libellés bruités par OCR (ex. « Intorvontlons chirurglcales », « Osteomyelite-osteite ») ; orthographe exacte à contrôler.
  - Valeurs numériques non relevées.
- **À confirmer visuellement** :
  - Confirmer la borne T72/T73 sur P50 (dernière ligne « Total » y=400 avant T73 y=494).
  - Confirmer l’orthographe des libellés d’interventions.

### Tableau 73 — Nombre total de kits (K)

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Nombre total de kits (K) (service/format : BLOC)
- **Pages PDF** : P50
  - P50 y≈494–928 : Ancre T73 y=494, sous-titre « Cotation des interventions chirurgicales » y=546, consigne y=593-634, champ « Nombre Total de K » y=746 ; fin avant VII.2 Laboratoire y=928.
- **PDF** : Tableau 73 : Cotation des interventions chirurgicales
  - Colonnes (1) : Nombre Total de K
  - Lignes / groupes (1) : Nombre Total de K
- **HTML** : VII.1. Bloc opératoire — Tableaux 72 & 73
  - Paragraphe HTML : Tableau 72 : Type d'interventions chirurgicales (traumatologie-orthopédie, maladies digestives, obstétrique, génito-urinaires, diverses, Total). Tableau 73 : Nombre Total de K.
- **Écarts PDF / HTML / SIG** :
  - Cohérence PDF / SIG / HTML (champ unique « Nombre Total de K »).
- **Limites** :
  - Valeur numérique non relevée (préparation structure uniquement).
- **À confirmer visuellement** :
  - Confirmer visuellement que le tableau ne comporte qu’un seul champ « Nombre Total de K ».

### Tableau 74 — Examens par spécialité & nombre de B

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Examens par spécialité & nombre de B (service/format : LABO)
- **Pages PDF** : P50
  - P50 y≈1265–2094 : Ancre T74 y=1265, en-tête Spécialité / Nombre d’examens / Nombre de B y=1462-1503, 8 lignes jusqu’à Total y=1930.
- **PDF** : Tableau 74 : Examens par spécialité & nombre de B
  - Colonnes (3) : Spécialité | Nombre d’examens | Nombre de B
  - Lignes / groupes (8) : Hématologie ; Biochimie ; Bactériologie-virologie ; Parasitologie ; Immunologie ; Histologie ; Autres spécialités ; Total
- **HTML** : VII.2. Laboratoire — Tableaux 74, 75, 76 & 77
  - Paragraphe HTML : Tableau 74 : Examens par spécialité & nombre de B. Tableau 75 : Gouttes épaisses (GE) paludisme. Tableau 76 : Diagnostics confirmés (PCR, RPR, Trypanosomiase, Onchocercose, Bilharzioses, Tuberculose, Méningite, Filariose). Tableau 77 : Tests VIH laboratoire.
- **Écarts PDF / HTML / SIG** :
  - Cohérence structurelle PDF / SIG / HTML (3 colonnes, 8 lignes).
- **Limites** :
  - Valeurs numériques non relevées ; « Autres spéecialités » bruité en OCR.
- **À confirmer visuellement** :
  - Confirmer visuellement l’orthographe exacte des libellés de spécialités.

### Tableau 75 — Gouttes épaisses (GE) paludisme

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : Gouttes épaisses (GE) paludisme (service/format : LABO)
- **Pages PDF** : P50
  - P50 y≈2094–2916 : Ancre « Tableau 75: Diagnostics biologique du paludisme » y=2094, consigne GE y=2142, en-tête tranches y=2237-2330, 4 lignes GE y=2390-2744 ; fin de page y=2916.
- **PDF** : Tableau 75 : Diagnostics biologique du paludisme (gouttes épaisses GE)
  - Colonnes (10) : Libellé | 0-4 ans | 5-09 ans | 10-14 ans | 15-19 ans | 20-24 ans | 25-49 ans | 50 ans et plus | Total | Femmes enceintes
  - Lignes / groupes (4) : GE positives patient de la structure* ; GE positives patient exterieur** ; GE negatives patient de la structure* ; GE negatives patient exterieur**
- **HTML** : VII.2. Laboratoire — Tableaux 74, 75, 76 & 77
  - Paragraphe HTML : Tableau 74 : Examens par spécialité & nombre de B. Tableau 75 : Gouttes épaisses (GE) paludisme. Tableau 76 : Diagnostics confirmés (PCR, RPR, Trypanosomiase, Onchocercose, Bilharzioses, Tuberculose, Méningite, Filariose). Tableau 77 : Tests VIH laboratoire.
- **Écarts PDF / HTML / SIG** :
  - Le PDF intitule T75 comme T70 (« Diagnostics biologique du paludisme ») mais le contenu porte sur les gouttes épaisses (GE), distinct des TDR de T70.
  - HTML/SIG indiquent uniquement « Gouttes épaisses (GE) paludisme » sans détailler structure/extérieur.
- **Limites** :
  - En-tête en bande sombre ; tranches d’âge confirmées par OCR ciblé mais quelques chiffres (5-09) bruités.
  - Notes * / ** en bas de page partiellement lisibles ; aucune valeur numérique relevée.
- **À confirmer visuellement** :
  - Confirmer visuellement les notes * (patient de la structure) et ** (patient extérieur).
  - Confirmer le libellé exact du titre (GE vs « Diagnostics biologique du paludisme »).

### Tableau 76 — Diagnostics confirmés (PCR, RPR, Trypanosomiase, Onchocercose, Bilharzioses, Tuberculose, Méningite, Filariose)

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : Diagnostics confirmés (PCR, RPR, Trypanosomiase, Onchocercose, Bilharzioses, Tuberculose, Méningite, Filariose) (service/format : LABO)
- **Pages PDF** : P51
  - P51 y≈370–1058 : Ancre T76 y=370, consigne/bandeau sombre « Diagnostic | Nombre de cas confirmés » y=420-590, 9 lignes d’examens y=593-966 ; fin avant T77 y=1058.
- **PDF** : Tableau 76 : Diagnostics confirmés
  - Colonnes (2) : Diagnostic | Nombre de cas confirmés
  - Lignes / groupes (9) : PCR ; RPR ; Trypanosomiase ; Onchocercose ; Bilharziose urinaire ; Bilharziose intestinale ; Tuberculose ; Meningite a méningocogue ; Filariose lymphatigue
- **HTML** : VII.2. Laboratoire — Tableaux 74, 75, 76 & 77
  - Paragraphe HTML : Tableau 74 : Examens par spécialité & nombre de B. Tableau 75 : Gouttes épaisses (GE) paludisme. Tableau 76 : Diagnostics confirmés (PCR, RPR, Trypanosomiase, Onchocercose, Bilharzioses, Tuberculose, Méningite, Filariose). Tableau 77 : Tests VIH laboratoire.
- **Écarts PDF / HTML / SIG** :
  - PDF donne 9 lignes d’examens avec colonne « Nombre de cas confirmés » ; HTML/SIG résument la liste en prose.
- **Limites** :
  - Bandeau d’en-tête sombre : « Nombre de cas confirmés » reconstitué par OCR fragmenté (« ombro da cas connmen »).
  - Valeurs numériques non relevées.
- **À confirmer visuellement** :
  - Confirmer visuellement l’intitulé exact des 2 colonnes (en-tête sombre).
  - Confirmer l’orthographe de « Méningite à méningocoque » et « Filariose lymphatique ».

### Tableau 77 — Tests VIH laboratoire

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Tests VIH laboratoire (service/format : LABO)
- **Pages PDF** : P51
  - P51 y≈1058–3004 : Ancre T77 y=1058, sous-titre « Réalisation des tests du VIH » y=1102, en-tête « Niveau Laboratoire / Homme / Femme / Total » y=1273-1352, 9 lignes + note tests* y=1882 ; VII.3 Radiologie débute P52 y=189.
- **PDF** : Tableau 77 : Réalisation des tests du VIH (niveau laboratoire)
  - Colonnes (4) : Indicateurs | Homme | Femme | Total
  - Lignes / groupes (10) : Total de tests réalisés ; Total de test Positif (test réactif) ; Total de tests négatifs (Non Reactif) ; Total de tests invalides* ; Total de personnes dépistees positives au VIH ; Total de personnes Positives VIH-1 ; Total de personnes Positives VIH-2 ; Total de personnes Positives VIH-1+2 ; Total de personnes Negatives au VIH ; Tests* = nombre de cassettes/bandelettes utilisées
- **HTML** : VII.2. Laboratoire — Tableaux 74, 75, 76 & 77
  - Paragraphe HTML : Tableau 74 : Examens par spécialité & nombre de B. Tableau 75 : Gouttes épaisses (GE) paludisme. Tableau 76 : Diagnostics confirmés (PCR, RPR, Trypanosomiase, Onchocercose, Bilharzioses, Tuberculose, Méningite, Filariose). Tableau 77 : Tests VIH laboratoire.
- **Écarts PDF / HTML / SIG** :
  - PDF détaille 9 lignes (dont VIH-1 / VIH-2 / VIH-1+2) vs mention courte HTML/SIG « Tests VIH laboratoire ».
- **Limites** :
  - Valeurs numériques non relevées ; pas de table HTML dédiée pour comparaison cellule à cellule.
- **À confirmer visuellement** :
  - Confirmer visuellement la note « * » relative aux tests invalides ( absence éventuelle en bas de page).

### Tableau 78 — Examens de radiologie / imagerie (osseuse, pulmonaire, ASP, échographies, autres)

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Examens de radiologie / imagerie (osseuse, pulmonaire, ASP, échographies, autres) (service/format : IMAGERIE)
- **Pages PDF** : P52
  - P52 y≈541–1540 : Section VII.3 Radiologie y=189 ; ancre T78 y=541, en-tête y=727-816, 6 lignes y=816-1122 ; fin avant VIII. GESTION y=1540.
- **PDF** : Tableau 78 : Examens de radiologie / imagerie
  - Colonnes (3) : Type | Nombre d'examens | Nombre de Z
  - Lignes / groupes (6) : Radiographie osseuse ; Radiographie Pulmonaire ; ASP ; Echographies ; Autres type d'examens ; Total
- **HTML** : VII.3. Radiologie — Tableau 78
  - Colonnes HTML : Type | Nombre d'examens | Nombre de Z
  - Ligne HTML : Radiographie osseuse / Pulmonaire / ASP / Échographies / Autres / Total |  | 
- **Écarts PDF / HTML / SIG** :
  - PDF détaille 6 lignes ; HTML condense en une seule ligne séparée par « / ».
- **Limites** :
  - 3e colonne « Nombre de Z » confirmée par HTML mais partiellement fragmentée dans l’OCR du PDF (« Nombre de » + « Z »).
  - Valeurs numériques non relevées.
- **À confirmer visuellement** :
  - Confirmer visuellement l’intitulé exact « Nombre de Z » sur P52.

### Tableau 79 — Produits sanguins (commandés, reçus, distribués)

- **Statut** : `structure_confirmee` ; **mapping automatique** : `false`
- **Référentiel SIG** : Produits sanguins (commandés, reçus, distribués) (service/format : ADMIN)
- **Pages PDF** : P52
  - P52 y≈1942–2952 : Section VIII.1 Gestion des produits sanguins y=1689 ; ancre T79 y=1942, en-tête y=2033-2145, 8 produits + Total y=2174-2600.
- **PDF** : Tableau 79 : Gestion des produits sanguins
  - Colonnes (4) : Nature | Nombre d’unités de sang commandées | Nombre d’unités de sang reçues | Nombre d’unités de sang Distribuées
  - Lignes / groupes (9) : Sang total Unité Adulte ; Sang total Unite Pediatrique ; Concentré Erythrocytaire Adulte ; Concentré Erythrocytaire Pediatrique ; Concentré Erythrocytaire Deleucocyte Adulte ; Plasma a usage therapeutique ; Concentre Plaquettaire Standard ; Cryoprécipité ; Total
- **HTML** : VIII.1. Gestion des produits sanguins — Tableau 79
  - Colonnes HTML : Nature | Unités commandées | Unités reçues | Unités Distribuées
  - Ligne HTML : Sang total, Concentrés érythrocytaires, Plasma, Plaquettes, Cryoprécipité, Total |  |  | 
- **Écarts PDF / HTML / SIG** :
  - PDF détaille 9 lignes ; HTML condense en 1 ligne.
  - Libellés de colonnes PDF plus verbeux (« Nombre d’unités de sang ... ») que HTML.
- **Limites** :
  - Valeurs numériques non relevées ; libellés PDF parfois bruités (accents).
- **À confirmer visuellement** :
  - Confirmer visuellement les libellés exacts des 3 colonnes numériques (présence de « de sang »).

### Tableau 80 — Prestations et recettes (Gratuit, CMU, CMU+, Indigents, Part structure)

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : Prestations et recettes (Gratuit, CMU, CMU+, Indigents, Part structure) (service/format : ADMIN)
- **Pages PDF** : P53
  - P53 y≈512–2206 : Ancre T80 y=512, en-tête multi-lignes dense y=660-902, 16 lignes de prestations y=944-2106 ; fin avant T81 y=2206.
- **PDF** : Tableau 80 : Prestations et recettes
  - Colonnes (12) : Nature des prestations | Coût unitaire de la prestation | Nombre d’acte | Non assurés : Gratuit à 100% | Non assurés : Gratuit à 30% | Payant | CMU | Assurances complémentaires (AC) | CMU + AC | Indigent | Part de la structure (Montant à recouvrer) | Total Recette
  - Lignes / groupes (17) : Consultations medecine ; Consultations chirurgie ; Consultations gynécologie ; Consultations pediatrie ; Consultations ophtalmologie ; Consultations ORL ; Consultations autres services ; Obstétrique ; Accouchement eutocique ; Césarienne ; Urgences ; Hospitalisation ; Laboratoire ; Odontologie ; Petite chirurgie ; Autres ; Total
- **HTML** : VIII.2. Gestion des finances — Tableaux 80, 81 & 82 — Tableau 80 : Prestations
  - Colonnes HTML : Tableau 80 : Prestations | Coût unit. | Gratuit 100% | Gratuit 30% | Payant | CMU | AC | CMU+AC | Indigents | Part structure | Total Recette
  - Ligne HTML : Consultations, Obstétrique, Accouchement, Césarienne, Urgences, Hosp., Labo, Total |  |  |  |  |  |  |  |  |  | 
- **Écarts PDF / HTML / SIG** :
  - PDF possède un en-tête à deux niveaux (« Non assurés », « Assurances complémentaires (AC) », « Nombre d’acte ») ; HTML aplatit les colonnes.
  - HTML sépare « CMU » et « CMU+AC » et « AC » ; le regroupement exact des colonnes PDF doit être confirmé visuellement.
- **Limites** :
  - En-tête très dense et sombre : OCR partiel/ambigu sur le rattachement exact de « Nombre d’acte » et des groupes CMU / AC / CMU+AC.
  - Valeurs numériques non relevées.
- **À confirmer visuellement** :
  - Confirmer visuellement la hiérarchie exacte des colonnes (groupes « Non assurés », « Assurances complémentaires (AC) », position de « Nombre d’acte »).
  - Confirmer le découpage des lignes « Obstétrique / Accouchement eutocique » (1 ou 2 lignes).

### Tableau 81 — État des ressources (Montant FCFA)

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : État des ressources (Montant FCFA) (service/format : ADMIN)
- **Pages PDF** : P53
  - P53 y≈2206–2734 : Ancre T81 y=2206, sous-titre « Etat des ressources » y=2248, en-tête « Libelle | Montant FCFA » y=2323-2352, lignes y=2466 et y=2624.
- **PDF** : Tableau 81 : État des ressources
  - Colonnes (2) : Tableau 81 : État des ressources | Montant FCFA
  - Lignes / groupes (2) : Ressources propres percues (cumul) ; Fond d'action sanitaire
- **HTML** : VIII.2. Gestion des finances — Tableaux 80, 81 & 82 — Tableau 81 : État des ressources
  - Colonnes HTML : Tableau 81 : État des ressources | Montant FCFA
  - Ligne HTML : Ressources propres perçues (cumul) / Partenaires / Fond d'action sanitaire | 
- **Écarts PDF / HTML / SIG** :
  - HTML inclut « Partenaires » dans la ligne condensée ; PDF montre « Ressources propres percues (cumul) » et « Fond d’action sanitaire » en OCR.
  - Pas de ligne « Autres / Total » lue dans le PDF, alors que la formulation HTML est condensée.
- **Limites** :
  - Bas du tableau (y=2624-2734) peu dense en OCR : présence de lignes supplémentaires (« Partenaires », « Total ») non confirmée.
  - Valeurs numériques non relevées.
- **À confirmer visuellement** :
  - Confirmer visuellement la liste complète des lignes (notamment « Partenaires » et une éventuelle ligne « Total »).

### Tableau 82 — Nature des dépenses (BGE, Ressources propres, Total)

- **Statut** : `a_confirmer_visuellement` ; **mapping automatique** : `false`
- **Référentiel SIG** : Nature des dépenses (BGE, Ressources propres, Total) (service/format : ADMIN)
- **Pages PDF** : P54
  - P54 y≈158–1590 : Ancre T82 y=158, en-tête sombre « Code | Nature | BGE | Ressources [propres] | Total » y=458-500, codes 10→62 y=558-1494, « Total » y=1586.
- **PDF** : Tableau 82 : Nature des dépenses (BGE, Ressources propres, Total)
  - Colonnes (5) : Code | Tableau 82 : Nature des dépenses | BGE | Ressources propres | Total
  - Lignes / groupes (16) : 10 Personnel permanent ; 20 Personnel journalier ; 31 Mobilier et materiel technique ; 33 Abonnements ; 40 Alimentation ; 53 Fournitures de bureau ; 54 Fournitures techniques ; 55 Habillement ; 56 Entretien locaux et materiel ; 57 Entretien motos et vehicules ; 58 Carburant et lubrifiant ; 59 Diverses natures de depenses ; 60 Deplacements forfaitaires ; 61 Interessement du personnel ; 62 ... ; Total
- **HTML** : VIII.2. Gestion des finances — Tableaux 80, 81 & 82 — Tableau 82 : Nature des dépenses
  - Colonnes HTML : Code | Tableau 82 : Nature des dépenses | BGE | Ressources propres | Total
  - Ligne HTML : 10–62 | Personnel, mobilier, abonnements, alimentation, fournitures, entretien, carburant, divers, Total |  |  | 
- **Écarts PDF / HTML / SIG** :
  - PDF détaille les codes et libellés ligne par ligne ; HTML condense « 10–62 / Personnel, mobilier, ..., Total ».
  - OCR du PDF montre les codes 55/56/57 consécutifs ; la correspondance exacte code ↔ libellé doit être vérifiée visuellement.
- **Limites** :
  - En-tête sombre : « Ressources propres » et « Total » partiellement fragmentés en OCR.
  - Alignement code ↔ libellé autour de 55/56/57/58 et code 62 non entièrement confirmé ; valeurs non relevées.
- **À confirmer visuellement** :
  - Confirmer visuellement la séquence complète des codes 10→62 et l’alignement de chaque libellé.
  - Confirmer l’intitulé exact des colonnes « BGE / Ressources propres / Total ».

## Points de vigilance pour la suite du mapping

- Les tableaux en bandeau sombre (T35, T67, T70, T75, T76, T80, T82) ont des en-têtes partiellement reconstitués par OCR ciblé + profils de pixels ; les sous-colonnes M/F de T35/T67 sont déduites des motifs `MFMF` et du référentiel.
- Le HTML est **condensé** (souvent une seule ligne avec séparateurs `/`) : il ne doit pas servir de source de vérité pour le nombre de lignes ni pour les valeurs.
- Bloc IV (T39–T66) : 4 modèles récurrents × 7 services, avec de légères variantes de libellés (« Mutation » vs « Transféré ») et de notes de décès ; la vérification doit être faite service par service.
- Pages de transition sans extraction : T37 (P31) et T68 (P47) servent uniquement de bornes ; la note P47 y=1964 « sous ensemble du tableau 67 » appartient à T68, tandis que la note P47 y=2919 « sous ensemble du tableau 68 » appartient à T69.

## Règles respectées

- Aucun fichier applicatif existant, `db.sqlite3` ou migration modifié ; aucun `git add/commit/push`.
- Seuls les 2 livrables non suivis sont déposés dans `gestion/data/`.
- `gestion/grilles_sig.py` non référencé par les livrables et laissé intact.
- JSON UTF-8 sans BOM, `ensure_ascii=False`, `indent=2`, clés stables, 46 objets triés numériquement.