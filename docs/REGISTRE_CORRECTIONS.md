# Registre des corrections

Défauts relevés dans la version 0.10.0. Un défaut est dit **corrigé** quand un essai qui lui est propre passe et reste rejoué à chaque envoi. D1, D9, D11 et D13 ont été reproduits sur l'ancien code ;
D2 à D8 étaient des contrôles ou des mécanismes absents, constatés à la lecture. « Corrigé » ne veut pas dire « validé » : aucun ingénieur structure n'a relu
ces calculs. Essais : `tests/test_defauts_0_10_0.py`, sauf mention contraire. Branche `v4/fiabilite`, version 0.11.0.

| N° | Défaut | État | Fichiers | Commits |
|---|---|---|---|---|
| D1 | Pied comprimé et fléchi déclaré satisfait sans vérifier les tiges tendues ni leur ancrage | Corrigé | `normes/ec3_assemblages.py`, `normes/ancrages_beton.py`, `structure/assemblages.py`, `domaine/qualification.py` | `8ad9f38`, `5fbe1b0` |
| D2 | Pas d'interaction traction et cisaillement des tiges | Corrigé | `normes/ec3_assemblages.py`, `normes/ancrages_beton.py` | `8ad9f38` |
| D3 | Coefficient kwc de l'âme comprimée absent | Corrigé | `normes/ec3_assemblages.py`, `structure/assemblages.py` | `8ad9f38` |
| D4 | Réduction des joints longs absente | Corrigé | `normes/ec3_assemblages.py` | `8ad9f38` |
| D5 | Formule approchée d'αcr employée hors de son domaine | Corrigé | `conception/dimensionnement.py` | `8ad9f38` |
| D6 | Combinaisons des assemblages tirées de celles des barres | Corrigé | `structure/selection.py`, `conception/dimensionnement.py` | `8ad9f38` |
| D7 | Combinaisons gardées après modification du modèle | Corrigé | `structure/selection.py`, `structure/service.py` | `8ad9f38` |
| D8 | Maintiens supposés, sans effort ni justification | Corrigé, **sauf bracons et butons de membrure inférieure**, déclarés non vérifiés | `structure/stabilisation.py`, `structure/verification.py`, `conception/dimensionnement.py` | `8ad9f38`, `5fbe1b0` |
| D9 | Paroi du support non vérifiée ; réserve d'effort normal jamais affichée | Corrigé | `normes/ec3_assemblages.py`, `structure/assemblages.py` | `8ad9f38` |
| D10 | Documentation et code en désaccord | Corrigé | `docs/` | `5fbe1b0` et commits de documentation |
| D11 | Conception impossible pour un toit à deux versants de moins de 5° (relevé en corrigeant D5) | Corrigé | `conception/charges.py` | `5fbe1b0` |
| D12 | Une sauvegarde de moteurs faisait exécuter ses programmes dès son import | Corrigé | `moteurs/registre.py`, `moteurs/paquet.py` | `897bbbc` |
| D13 | Facteur Cm : division par zéro, ou valeur tirée du bruit numérique, quand le moment est nul aux bouts et au milieu (relevé par les essais Windows ; présent depuis la 0.10.0 au moins) | Corrigé | `normes/ec3_barres.py` | `3b616c5` |
| D14 | Platine mince : la traction des tiges tirée de l'EN 1993-1-8, 6.2.8 peut être inférieure à celle qui précède la redistribution plastique ; les ruptures fragiles du béton étaient vérifiées avec la plus faible des deux (relevé par l'[étude du cas D1](ETUDE_D1.md)) | Corrigé en 0.12.0 | `normes/platine_contact.py`, `normes/ec3_assemblages.py` | `dec5ceb` |
| D15 | Plans de toiture, de montage et de perçage produits par le logiciel, mais absents des choix de l'écran « Plans d'exécution » | Corrigé en 0.12.0 | `interface/pages/execution.py` | `af1e381` |
| D16 | Moment au milieu d'un tronçon : signe inversé dans le classement des combinaisons ; oublié dans l'effort de stabilisation des maintiens d'un modèle saisi à la main | Corrigé en 0.12.0 | `structure/selection.py`, `structure/stabilisation.py` | 0.12.0 |
| D17 | Modes propres : la masse des barres comptée deux fois quand le cas choisi comme masse contient déjà le poids propre. Périodes trop longues | Corrigé en 0.12.0 | `structure/nonlineaire.py`, `structure/resultats.py` | 0.12.0 |
| D18 | Second ordre : des croix presque sans effort se détendaient et se retendaient sans fin. Une structure stable était déclarée instable, et la conception d'un hall à fermes n'aboutissait pas ; elle renforçait en plus la mauvaise pièce | Corrigé en 0.12.0 | `structure/nonlineaire.py`, `conception/dimensionnement.py`, `conception/atelier.py` | 0.12.0 |

## Preuves

**D1.** Cas signalé : HEA 300, platine 500 × 400 × 30, 4 M24, N = -200 kN, M = 60 kN.m. La 0.10.0 rend « Contrôles satisfaits ». La 0.11.0 rend « Incomplet ».
- Cause : la traction n'était calculée que si N soulevait le poteau. Avec un moment, la file de tiges opposée est tendue même sous compression (e = 300 mm, noyau comprimé à 138 mm).
- Traction de la file : (60 - 200 × 0,138) / 0,338 = **95,9 kN**, retrouvée par le logiciel. Sept cas : compression forte et faible, moment seul, soulèvement, excentricité au-dedans du noyau (aucune tige tendue).
- Écart avec les 36 kN d'un bloc de contraintes en bord de platine : tranché en 0.12.0 par une [étude mécanique](ETUDE_D1.md). Sans hypothèse sur le centre de compression, la traction vaut 84 kN pour cette platine de 30 mm, et 59 kN si elle était infiniment rigide. 36 kN est donc faux ; 95,9 kN est à 14 % près.
- Ancrage : EN 1992-4, cône, extraction, éclatement, fendage, bord, levier. Comparé à trois exemples publiés (`tests/test_ancrages.py`). Sans les cotes du massif, il reste « non vérifié ».

**D2.** Tableau 3.4 pour l'acier, EN 1992-4 tableau 7.3 pour le béton. Boulons d'encastrement : la règle 0,4/1,4 de 6.2.2(2) était déjà employée ; l'essai montre qu'elle est la frontière exacte du tableau 3.4.

**D3.** Équation (6.14), avec la contrainte longitudinale de l'âme du poteau lue dans l'analyse, au nœud, sous la même combinaison.

**D4.** βLf (3.5) pour les boulons, βLw (4.9) pour les cordons. Aucun assemblage proposé par le logiciel n'est assez long pour l'atteindre ; une saisie peut l'être.

**D5.** La formule (5.2) est écartée au-delà de 26,6° ou si l'arbalétrier est trop comprimé (NEd ≥ 0,09·Ncr). αcr vient alors des valeurs propres, et le second ordre est imposé si αcr < 10. Valeurs propres contrôlées par
Euler, un pied semi-rigide, un appui élastique et la formule d'Engesser.
**Conséquence** : un hall courant de 20 m à pieds articulés sort du domaine de la formule. Il est désormais calculé au second ordre, plus long.

**D6.** Pour chaque bout de barre, toutes les combinaisons qu'aucune autre ne couvre en N, V et M sont gardées. Contre-épreuve exhaustive sur un bâtiment : chaque assemblage vérifié sous toutes les combinaisons donne le même
état, et un taux qui ne dépasse jamais de plus de 0,02 celui des combinaisons gardées.

**D7.** Le modèle porte l'empreinte de ce qui a produit ses combinaisons. Un changement de profilé, de géométrie, de charge, d'appui ou d'annexe les fait rechercher à l'analyse suivante. Résultats périmés : jamais affichés ni imprimés.

**D8.** Efforts équivalents qd = 8·NEd·(e0 + δq)/L² (5.3.3) posés sur les pannes et la poutre au vent, dans chaque ELU, et mis à jour jusqu'à concordance avec l'analyse. Dans un modèle saisi à la main, un maintien compte
si une barre le matérialise, porte 2,5 % de l'effort de semelle et rejoint un contreventement ou un appui ; sinon « non vérifié ».

**D9.** Cisaillement local, poinçonnement et effort normal de la paroi. Une paroi que le logiciel ne sait pas vérifier est « non vérifiée ».

**D14.** Platine de 15 mm : 135,6 kN avant redistribution, contre 95,9 kN. Cône, extraction, éclatement et bord emploient désormais la plus forte des deux tractions (EN 1992-4, 6.1). `tests/test_pied_contact.py`.

**D15.** L'écran tenait sa propre liste, plus courte que celle du dossier. Il lit maintenant la même. `tests/test_interface.py`.

**D16.** Sur le bâtiment de contre-épreuve (456 combinaisons), le signe inversé ne changeait aucun taux : les combinaisons gardées suffisaient malgré lui. Pour un modèle saisi à la main, une barre chargée entre deux maintiens
donnait un effort de maintien trop faible de 11 % dans l'essai. `tests/test_bracons.py`.

**D17.** Relevé en écrivant l'action sismique. La fréquence est maintenant la même, que le poids propre soit ou non dans le cas choisi. `tests/test_seisme.py`.

**D18.** Relevé en produisant un projet d'exemple. Le modèle en cause, dont αcr vaut 2,97, sert d'essai (`tests/test_solveur_etendu.py`) : la version précédente du code y échoue. Trois changements : la structure penche dans le sens où les
charges la poussent, une seule croix change à la fois quand l'état se répète, et l'autre diagonale est essayée si la même répartition revient. L'équilibre final reste contrôlé comme avant. Le rôle renforcé est désormais celui dont la
compression travaille le plus dans le mode critique. Hall à fermes de 18 × 24 m : 332 combinaisons gardées, toutes résolues ; conception aboutie en 14 min.
