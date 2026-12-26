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
| D19 | Fausse alerte « n'entre pas entre les semelles » : le contrôle d'encombrement traitait un tube comme un I sans semelles. 54 alertes sans objet sur un hall à fermes | Corrigé en 0.12.1 | `detail/pieces.py` | 0.12.1 |
| D20 | Plat d'âme plus haut que la partie plane de son support : ni limité à la conception, ni contrôlé. 1 mm de trop sur 44 attaches des exemples 1 et 2 ; 75 mm sur 59 mm possibles sur un tube de 70 | Corrigé en 0.12.1 | `normes/ec3_assemblages.py`, `conception/attaches.py`, `conception/dimensionnement.py` | 0.12.1 |
| D21 | Une solution de la conception automatique pouvait être annoncée sans dire que des pièces s'interpénètrent (axes concourants, croix dans le même plan, goussets) | Annoncé en 0.12.1, réduit en 0.13.0, **corrigé en 0.14.0 sauf le montant de faîtage des fermes** : 206, 298 et 316 couples, puis 24, 29 et 85, puis 0, 0 et 3 (boulons exclus) | `detail/disposition.py`, `detail/pieces.py`, `conception/batiment.py`, `conception/attaches.py`, `structure/bracons.py` | 0.14.0 |
| D22 | Gousset : la paroi du support (âme d'un I, face d'un tube) sous l'effort d'une diagonale n'était jamais vérifiée, et rien ne le disait | Corrigé en 0.13.0 | `normes/ec3_assemblages.py`, `structure/assemblages.py` | 0.13.0 |
| D23 | Joints et encastrements à platine : tranchant et moment hors du plan annoncés non vérifiés, alors que la diagonale voisine les crée | Contrôle ajouté en 0.13.0 ; en 0.14.0, Mz,Rd exige des boulons utiles près des deux semelles, et baisse (15,26 → 9,27 kN.m sur une IPE 330). Le pied de poteau reste non vérifié sous Mz | `normes/ec3_assemblages.py` | 0.14.0 |
| D24 | Renfort latéral estimé avec la rigidité des assemblages du profilé précédent : un arbalétrier pouvait sortir un cran trop lourd (sûr, mais inutile) | Corrigé en 0.13.0 | `conception/atelier.py` | 0.13.0 |
| D25 | Paroi du support sous une panne : l'effort des goussets voisins était déduit comme s'il agissait au même endroit. **Côté non sûr** : 4 attaches de panne du hall à fermes 0.12.1 dépassent, deux à 1,190 et deux à 1,081, alors qu'elles étaient annoncées satisfaites (0,893 à 0,968) | Corrigé en 0.13.0 ; en 0.14.0, l'enveloppe couvre aussi le cas où un seul des goussets agit | `structure/assemblages.py` | 0.14.0 |
| D26 | Le fichier journal restait ouvert après la fermeture : sous Windows, son dossier ne pouvait être ni supprimé ni déplacé. L'outil de rejeu de l'étape 1 échouait pour cette raison (essai Windows 51934632628) | Corrigé en 0.13.0 | `donnees/journalisation.py`, `noyau.py` | 0.13.0 |
| D27 | Un assemblage non satisfait demandait au profilé une aire proportionnelle au dépassement, même quand c'est une paroi qui fléchit. Le hall à fermes sortait à 28,9 t au lieu de 25,4 t, avec une membrure travaillant à 24 %. Dans un autre cas, la panne grossissait alors que c'est le tube qui limite le plat | Corrigé en 0.14.0 : épaisseur en racine du dépassement, bonne pièce désignée | `conception/atelier.py`, `conception/dimensionnement.py` | 0.14.0 |
| D28 | Paroi d'un tube qui reçoit un plat ou un gousset : réduction km pour la compression du tube oubliée, dénominateur supprimé par le rectificatif AC:2009 encore présent, largeur prise sans les arrondis. **Côté non sûr** : 14 % sur un SHS 100 × 6, et bien plus si le tube est très comprimé | Corrigé en 0.14.0 | `normes/ec3_assemblages.py`, `structure/assemblages.py` | 0.14.0 |
| D29 | Pied articulé à deux tiges : la maquette et les plans dessinaient les deux tiges au même point, au milieu de l'âme. Le calcul les écartait bien | Corrigé en 0.14.0 | `detail/pieces.py` | 0.14.0 |
| D30 | Les boulons étaient exclus du contrôle d'interférences : des boulons d'encastrement heurtaient les sablières sans être signalés | Corrigé en 0.14.0 : boulons et tiges comptés, seuil abaissé de 50 à 1 mm³, sablières arrêtées avant les boulons | `detail/solides.py`, `conception/attaches.py` | 0.14.0 |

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
compression travaille le plus dans le mode critique. Hall à fermes de 18 × 24 m : conception aboutie en 14 min, 315 combinaisons gardées. (Rectifié en 0.12.1 : les 332 combinaisons citées ici auparavant étaient celles du modèle intermédiaire de D18, non celles de la solution.)

**D19.** `detail/pieces.py` prenait 0 pour l'épaisseur de semelle d'un tube et comparait la hauteur de la panne (200 mm) à celle du tube (140 mm). Or la panne s'arrête à 10 mm de la face du tube. Sur les solides exacts, aucune panne de l'exemple 3
ne touche une membrure. L'alerte ne vise plus que les supports à semelles, où elle est confirmée par les solides. `tests/test_attaches_support.py`.

**D20.** Trouvé en vérifiant D19. Le plat se soude entre les congés d'un I ou les arrondis d'un tube (hauteur moins 3·t, comme b0 - 3·t0 au tableau 7.10). Contrôle `paroi_hauteur` ajouté, plats proposés limités à cette place, profilés de
départ d'au moins 110 mm (poteaux, arbalétriers) et 90 mm (membrures) pour loger deux M12. `tests/test_attaches_support.py`.

**D21.** Compté à l'adoption d'une solution, avec les solides exacts ; l'état passe à « Incomplet » et la note de calcul le dit. En 0.13.0 : cornières couchées et dos à dos,
bouts des diagonales écartés des nœuds dans le modèle de calcul lui-même, goussets posés du côté de la barre et découpés autour des voisins, membrures coupées en bissectrice, bracons du bord de semelle au dessous de panne.
En 0.14.0 : une maille de poutre au vent par intervalle de pannes, lisses de long pan posées sur la semelle extérieure des poteaux, pieds des diagonales de ferme écartés. `tests/test_disposition.py`, `tests/test_semelle.py`, `tests/test_demonstrations.py`.

**D22.** Démonstration par le travail virtuel dans `tests/test_audit_0_13_0.py` : bords encastrés 8·mp·(η + 2·√(1-β))/(1-β), bords articulés 4·mp·(η + 2·√2·√(1-β))/(1-β). Le logiciel prend la moitié du premier. Référence publiée : guide SCI P358, contrôle 14, 405 kN retrouvés ; la formule du logiciel donne 0,62 fois cette valeur.

**D23.** L'EN 1993-1-8 n'a pas de règle pour deux moments : méthode du logiciel, par le théorème statique, expliquée dans le code. Comparée à une programmation linéaire (autre méthode, même auteur) sur trois profilés et dix directions : jamais au-dessus. La 0.13.0 ne comptait que les rangées du haut : avec elles seules, l'équilibre de Mz sans My ne donne que 4,77 kN.m sur une IPE 180, pour 5,21 annoncés. Avec les rangées du bas, que ces platines ont toutes, la borne est de 11,37 kN.m : la valeur était sûre, sa justification ne l'était pas, et une platine sans boulons en bas aurait été mal jugée. **Aucune référence publiée trouvée ; à relire par un ingénieur.**

**D24.** Trouvé par l'essai `test_un_profil_plus_leger_ne_conviendrait_pas`, qui échouait. Le logiciel essaie maintenant le cran en dessous par le calcul complet, avec la rigidité de ses propres assemblages, et le dit en note. L'essai refait ce même calcul complet.

**D25.** Le modèle EXEMPLE-3 de la 0.12.1, sans aucun changement, vérifié par les trois versions du code : PL.19 0,897 puis 1,190 et 1,190 ; PL.20 0,968 puis 1,190 et 1,190 ; PL.29 0,893 puis 1,081 et 1,081 ; PL.30 0,938 puis 1,081 et 1,081. Résistance identique, 24,489 kN ; efforts 21,98, 23,71, 21,87 et 22,96 kN, puis 29,14 et 26,47 kN. `test_d25_modele_0_12_1_rejoue_sans_rien_changer`. (La 0.13.0 annonçait « 4 attaches, taux 1,19 » : inexact.)

**D27.** Mesuré en refaisant la conception avec chaque règle, tout le reste étant égal. `test_d27_la_bonne_piece_et_la_bonne_grandeur`.

**D28.** EN 1993-1-8, tableau 7.13, et rectificatif AC:2009, qui supprime « 1 - t1/b0 » au dénominateur ; km = 1,3·(1 - n) ≤ 1. Les relations sont reprises d'un guide de Tata Steel et du texte du rectificatif. `test_d28_*`.

**D29 et D30.** Trouvés en suivant la remarque du contrôle indépendant sur les tolérances. Avec les boulons, les projets de la 0.12.1 comptent 346, 516 et 522 heurts, ceux de la 0.13.0 46, 47 et 85.
