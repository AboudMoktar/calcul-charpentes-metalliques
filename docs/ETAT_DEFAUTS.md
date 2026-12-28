# État final des défauts D1 à D68

Réexamen de la mission du 28/12/2026. Le détail, les causes et les commits sont dans le [registre](REGISTRE_CORRECTIONS.md).

**Corrigé** : la cause est supprimée et un essai propre au défaut est rejoué à chaque envoi. **Partiel** : amélioré, une part reste ouverte. **Aucun n'est « validé »** : aucun ingénieur indépendant n'a relu ces corrections.

| Défauts | État | Preuve de la correction |
|---|---|---|
| D1 à D7, D9 à D21, D24 à D27, D29, D30, D33, D35 à D37, D41 à D43, D46 | Corrigés | Essais propres rejoués, sans régression |
| D8 maintiens | **Partiel** | Butons de membrure inférieure : aucun effort, annoncé |
| D22, D32 âme de support | **Partiel** | 27 calculs OpenSees, modèle de l'auteur ; pas d'essai de laboratoire |
| D23 deux moments | **Partiel** | Équilibre optimal sur 800 cas ; quatre essais publiés, côté sûr ; rigidité non traitée. [Dossier](VALIDATION_D23.md) |
| D28, D57 plats sur tubes | **Partiel** | Formules lues sur le rectificatif officiel ; domaine du tableau 7.13 non confirmé, restreint à 30 |
| D31 orientation du plat | Corrigé | Deux formules publiées |
| D34, D48 bracons, acier des cordons | Corrigés | À la main ; règle confirmée par deux sources publiques |
| D38 pied sous deux moments | **Partiel** | Programmation linéaire ; aucune référence publiée. Inutilisable une fois installé jusqu'à la 0.16.0 : voir D67 |
| D49 nombre impair de tiges | Corrigé par refus | 3 et 5 refusées ; 2, 4, 6 acceptées |
| D39 NC1 | **Non vérifiable ici** | Relu par le seul lecteur du logiciel ; aucune machine |
| D40, D45, D54 combinaisons | Corrigés | Contre-épreuve sans tri : 13 285 taux d'assemblage, 4 032 de barre |
| D44 platine prolongée | Corrigé | À la main ; aucune référence publiée pour cette disposition |
| D47, D52 résultats périmés | Corrigés | Tableaux en lecture seule, empreintes ; modification en place refusée |
| D50 cordons et moment du joint | Corrigé | Article lu dans une transcription publique |
| D51, D53, D55 | Corrigés | Essais propres |
| D56 cornière comprimée | **Partiel** | Calculée depuis la 0.17.0 avec deux boulons (BB.1.2) ; un seul boulon : « Incomplet » |
| D58, D59 STEP, IFC | Corrigés | Relus pièce par pièce par Open CASCADE et IfcOpenShell |
| D60 masse des boulons | Corrigé | Volume à la main et par les solides |
| D61 bouts sans assemblage | Corrigé | 393 retraits, un par un, tous signalés |
| D62, D63, D65, D66 | Corrigés | Essais propres |
| **D67** pied sous deux moments, logiciel installé | Corrigé | Exécutables de la 0.16.0 et de la 0.17.0 construits et comparés. **Toujours présent dans `main` (0.15.1)** |
| D68 | Corrigé avant livraison | Essai de la recette de l'installateur |
| **D64** défaut en arc | **Partiel** | La barre concernée est « Incomplet » ; le défaut n'est pas introduit dans l'analyse |

## Contrôlé de nouveau en priorité

| Question | Réponse |
|---|---|
| Un résultat périmé peut-il être affiché ? | Non trouvé. Modèle, profilé, acier, combinaison, charge modifiés : analyse et contrôles disparaissent de l'écran, des couleurs, du volet et des rapports (`test_d62_*`, `test_d47_*`, `test_d52_*`) |
| Le calcul réparti donne-t-il les mêmes valeurs ? | Oui, au bit près (`test_parallele.py`) |
| Un assemblage manquant peut-il passer inaperçu ? | Non sur 393 essais |
| Une soudure prend-elle le bon acier ? | Oui, le plus faible des deux, dans les quatre familles (`test_d48_*`) |
