# État des défauts D1 à D70

Mission corrective du 28/12/2026, version 0.17.1 candidate, et compléments de la 0.17.2. Causes et commits : [registre](REGISTRE_CORRECTIONS.md).

## Niveaux de preuve

| Niveau | Sens |
|---|---|
| 1 Implémenté | Le code est présent |
| 2 Essayé | Des essais automatiques l'exécutent |
| 3 Calculé à la main | Calcul indépendant du code, **fait par l'auteur** |
| 4 Comparé | Confronté à une référence extérieure, nommée |
| 5 Validé | Relu par un ingénieur indépendant |

**Aucun défaut n'est au niveau 5.** Un essai réussi ne prouve pas qu'une méthode est juste.

## Fiches de la mission

### D64, défaut en arc des barres comprimées

| | |
|---|---|
| **Description** | EN 1993-1-1, 5.3.2(6) : dans une ossature sensible au second ordre, un défaut en arc est à introduire dans l'analyse pour certaines barres comprimées. Le logiciel ne l'introduit pas |
| **Introduit** | Absence non dite dès la 0.2.1, première version au second ordre. Condition signalée par la 0.17.0, **mais avec une longueur fausse** |
| **Cause** | La 0.17.0 prenait la plus petite de la longueur de la barre et de la longueur de flambement saisie. La norme demande une barre « supposée articulée à ses extrémités » : la longueur saisie n'a rien à y faire. **Côté non sûr** : avec Lcr = 3 m sur un poteau de 6 m, le seuil était multiplié par quatre. Elle prenait aussi les deux tronçons d'une pièce coupée par la saisie pour deux barres, et ne disait rien au premier ordre |
| **Correction** | Longueur entre points tenus, jamais la valeur saisie ; les deux conditions du texte ; plan par plan ; αcr par combinaison ; état toujours écrit |
| **Fichiers** | `structure/imperfections.py` (nouveau), `structure/verification.py`, `domaine/qualification.py` |
| **Essais** | 14 `test_d64_*` dans `tests/test_corrections_0_17_1.py`, `test_defaut_en_arc_*` |
| **Références** | ДСТУ-Н Б EN 1993-1-1:2010, adoption nationale bilingue identique à l'EN 1993-1-1:2005 et AC:2009. Lue par extraction de texte : (5.8) n'y est pas rendue, elle est reprise d'autres publications |
| **Preuve** | **3, calculé à la main**, pour la condition ([calcul](VALIDATION_SOLVEUR.md#défaut-en-arc-calcul-à-la-main)) |
| **0.17.2** | Défaut introduit dans l'analyse au second ordre, sur option : [méthode et contrôles](VALIDATION_SOLVEUR.md#défaut-en-arc-introduit-dans-lanalyse), 11 essais `test_d64_*` de `tests/test_version_0_17_2.py`. Preuve **4, comparé** (OpenSees, modèle de l'auteur) |
| **Limites** | « Longueur entre points tenus » est une interprétation, à faire relire. Trois répartitions de sens étudiées. Cornières non traitées. La conception automatique n'emploie pas l'option |
| **Statut** | **PARTIEL** : traité sur option, dans ce domaine ; « Incomplet » au-delà |

### D56, cornière comprimée attachée par une aile

| | |
|---|---|
| **Description** | EN 1993-1-1, BB.1.2 : l'excentricité de l'attache |
| **Introduit** | 0.2.1, simple réserve à côté de « Contrôles satisfaits ». « Incomplet » en 0.16.0. Calculée en 0.17.0 **sur le seul nombre de boulons** |
| **Cause** | Le texte pose deux conditions : attaches d'une rigidité appropriée **et** maintien approprié par les membrures. La 0.17.0 n'examinait que la première |
| **Correction** | Domaine « vérifié », « non vérifié » ou « non pris en charge ». Aucun taux, ni χ, ni Nb,Rd hors du premier. Le maintien des bouts se déclare, avec sa justification, et figure dans la note |
| **Fichiers** | `normes/ec3_barres.py`, `structure/verification.py`, `structure/modele.py`, `interface/pages/verifications.py` |
| **Essais** | 8 `test_d56_*`, `test_corniere_*` |
| **Références** | Même édition, BB.1.2(1)B et (2). Les conditions y ont été lues ; **les trois expressions (BB.1) n'y sont pas rendues par l'extraction**, elles viennent de deux publications. Un seul boulon : excentricité par **6.2.9**, Lcr = L ; confirmé par ArcelorMittal, *Orange Book* |
| **Preuve** | **3, calculé à la main** |
| **Limites** | Un boulon, classe 4 en partie efficace, cornière fléchie, bout hors d'une membrure : non calculés. Le maintien est **déclaré par l'utilisateur**, non vérifié par le logiciel. La norme ne chiffre pas « approprié » |
| **Statut** | **Corrigé dans son domaine** ; « Incomplet » au-delà |

### D23, assemblage sous deux moments

| | |
|---|---|
| **Description** | L'EN 1993-1-8 n'a pas de règle pour My et Mz ensemble |
| **Introduit** | Méthode du logiciel, 0.13.0 |
| **Cause** | Absence de règle et d'exemple chiffré publié |
| **Correction** | La méthode ne change pas. **Nouvel état « Partiel »**, avec sa mise en garde, dans les tableaux, la vue 3D, l'arbre, le bilan, la conception, la note PDF et le classeur. Le pied sous deux moments (D38) le reçoit aussi. Un défaut trouvé par l'audit : D70 |
| **Fichiers** | `domaine/qualification.py`, `normes/ec3_assemblages.py`, `structure/bilan.py`, `rapports/`, `interface/`, `conception/` |
| **Essais** | `test_d23_*`, `test_partiel_*` |
| **Références** | Neumann et Nuhic (2011), Kristensen (2010), **connus seulement par un manuel de SCIA** ; essais publiés dans *Advanced Steel Construction* 16-1 (2020) |
| **Preuve** | **4, comparé, en partie** : quatre essais, un seul poteau. 800 cas contre une programmation linéaire **du même auteur** ne comptent pas comme référence extérieure |
| **Limites** | Neuf hypothèses non démontrées et la rigidité autour de l'axe faible : [dossier](VALIDATION_D23.md). [Protocole pour un tiers](protocole_d23/README.md) prêt, non exécuté |
| **Statut** | **PARTIEL** |

### D67, modules absents du logiciel installé

| | |
|---|---|
| **Description** | Un pied sous deux moments, Mz de plus de 1 kN.m, arrête la vérification dans le logiciel **installé** |
| **Introduit** | 0.15.0 |
| **Cause** | `scipy.optimize` écarté par la recette de l'installateur ; les essais portaient sur le code source |
| **Correction** | 0.17.0 dans cette branche. **Pour `main`** : branche distincte `hotfix/0.15.2-d67-installateur`, version 0.15.2 |
| **Fichiers** | `packaging/CalculCharpentes.spec`, `essai.py` ; et `packaging/manifeste.py` dans le correctif |
| **Essais** | `tests/test_livraison.py`, auto-contrôle de l'exécutable installé |
| **Références** | Sans objet |
| **Preuve** | **2, essayé**, sur l'exécutable installé en machine virtuelle. Défaut reproduit sur le code de `main` |
| **Limites** | Aucune machine physique, ni Windows 10, ni Windows 11 Intel ou AMD |
| **Statut** | **Corrigé** dans les deux branches, **présent dans `main`** tant que le correctif n'est pas fusionné |

### D69, réglage de la poutre de roulement effacé

| | |
|---|---|
| **Description** | Ouvrir puis valider les paramètres d'une poutre de roulement effaçait « semelle supérieure seule » : Mz n'était plus compté deux fois. **Côté non sûr** |
| **Introduit** | 0.9.0. **Présent dans `main`**, reproduit sur son code le 28/12/2026 |
| **Cause** | Le formulaire recréait les paramètres sans ce champ, qu'il n'affiche pas |
| **Correction** | Champ conservé pour chaque barre |
| **Fichiers** | `interface/pages/verifications.py` |
| **Essais** | `test_d69_*` : échoue sans la correction, réussit avec |
| **Références** | Sans objet |
| **Preuve** | **2, essayé** |
| **0.17.2** | Case à cocher dans le formulaire ; à demi cochée si les barres choisies diffèrent |
| **Limites** | **Un projet déjà enregistré après ce passage a perdu le réglage** : à contrôler |
| **Statut** | **Corrigé** hors de `main` |

### D70, cisaillement des boulons sous Mz

| | |
|---|---|
| **Description** | Sous Mz, les rangées que My laisse au repos gardaient leur résistance entière au cisaillement. **Côté non sûr** |
| **Introduit** | 0.13.0. **Présent dans `main`**, reproduit sur son code le 28/12/2026 (0,286 au lieu de 0,465) |
| **Cause** | Mz tend aussi ces rangées ; le compte des boulons tendus ne regardait que My |
| **Correction** | Tous les boulons sont comptés tendus dès que Mz agit (EN 1993-1-8, 6.2.2(2)) |
| **Fichiers** | `normes/ec3_assemblages.py` |
| **Essais** | `test_d23_aucun_boulon_ne_garde_tout_son_cisaillement` |
| **Références** | EN 1993-1-8, 6.2.2(2) |
| **Preuve** | **3, calculé à la main** : 8 M20, taux 0,46, contre 0,29 avant |
| **Limites** | Aucun assemblage des trois exemples ne change de taux |
| **Statut** | **Corrigé** dans cette branche seulement |

## Tous les défauts

Le registre donne la cause, les fichiers et les essais de chacun. Le niveau est celui de la **correction**, non de toute la fonction.

| Défauts | Statut | Niveau | Ce qui l'appuie, ce qui manque |
|---|---|---|---|
| D1 à D7, D9 à D21, D24 à D27, D29, D30, D33, D35 à D37, D41 à D43, D46 | Corrigés | 2 | Essais propres rejoués ; certains calculs à la main, voir le registre |
| D8 maintiens | **Partiel** | 2 | Butons de membrure inférieure : aucun effort, annoncé |
| D22, D32 âme de support | **Partiel** | 4 | 27 calculs OpenSees, **modèle de l'auteur** ; aucun essai de laboratoire |
| D23 deux moments | **Partiel** | 4, en partie | Ci-dessus |
| D28, D57 plats sur tubes | **Partiel** | 4 | Formules lues sur le rectificatif officiel ; domaine du tableau 7.13 non confirmé |
| D31 orientation du plat | Corrigé | 4 | Deux formules publiées |
| D34 bracons | Corrigé | 3 | À la main |
| D38 pied sous deux moments | **Partiel** | 3 | Programmation linéaire ; aucune référence publiée |
| D39 NC1 | **Non vérifiable ici** | 2 | Relu par le seul lecteur du logiciel ; aucune machine |
| D40, D45, D54 combinaisons | Corrigés | 2 | Contre-épreuve sans tri : 13 285 et 4 032 taux |
| D44 platine prolongée | **Partiel** | 3 | Aucune référence publiée pour cette disposition |
| D47, D52 résultats périmés | Corrigés | 2 | Empreintes, tableaux en lecture seule |
| D48 acier des cordons | Corrigé | 4 | Règle confirmée par deux sources publiques |
| D49 nombre impair de tiges | Corrigé par refus | 2 | 3 et 5 refusées |
| D50 cordons et moment du joint | Corrigé | 3 | Article lu dans une transcription publique |
| D51, D53, D55, D61, D62, D65, D66, D68 | Corrigés | 2 | Essais propres |
| **D56** cornière comprimée | Corrigé dans son domaine | 3 | Ci-dessus |
| D58, D59 STEP, IFC | Corrigés | 4 | Relus par Open CASCADE et IfcOpenShell |
| D60 masse des boulons | Corrigé | 3 | À la main et par les solides |
| D63 appui déplacé | Corrigé | 4 | OpenSees |
| **D64** défaut en arc | **Partiel** | 4 | Ci-dessus |
| **D67** installateur | Corrigé hors de `main` | 2 | Ci-dessus |
| **D69**, **D70** | Corrigés hors de `main` | 2 et 3 | Ci-dessus |

## Contrôlé de nouveau en priorité

| Question | Réponse |
|---|---|
| Une méthode hors norme peut-elle donner « Contrôles satisfaits » ? | Pour deux moments : non (`test_partiel_*`, `test_d23_partiel_*`). Pour l'âme de support (D22, D32) et la platine prolongée (D44) : non depuis la 0.17.2 (`test_d22_*`, `test_d32_*`) |
| Un résultat périmé peut-il être affiché ? | Non trouvé (`test_d62_*`, `test_d47_*`, `test_d52_*`) |
| Le calcul réparti donne-t-il les mêmes valeurs ? | Oui, au bit près (`test_parallele.py`) |
| Un assemblage manquant peut-il passer inaperçu ? | Non sur 393 essais |
| Une soudure prend-elle le bon acier ? | Oui, le plus faible des deux (`test_d48_*`) |
