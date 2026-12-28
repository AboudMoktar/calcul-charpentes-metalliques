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
| D23 | Joints et encastrements à platine : tranchant et moment hors du plan annoncés non vérifiés, alors que la diagonale voisine les crée | Contrôle ajouté en 0.13.0 ; en 0.14.0, Mz,Rd exige des boulons utiles près des deux semelles, et baisse (15,26 → 9,27 kN.m sur une IPE 330) ; en 0.15.0, plus de redistribution entre rangées si la platine est trop épaisse (6.4.2(2)). Pied de poteau : D38. En 0.16.0, **défaut du côté non sûr corrigé** : la torsion de la semelle du poteau était ignorée (HEA 160 : 5,65 kN.m comptés pour 0,53 ; moments de 0,19 kN.m au plus dans les exemples), et l'effort normal n'entrait pas dans la somme. En 0.17.1, état « Partiel » dans toutes les sorties. **Toujours partiel** : limites et somme linéaire tirées d'une méthode publiée, aucun exemple chiffré comparé | `normes/ec3_assemblages.py` | 0.17.1 |
| D24 | Renfort latéral estimé avec la rigidité des assemblages du profilé précédent : un arbalétrier pouvait sortir un cran trop lourd (sûr, mais inutile) | Corrigé en 0.13.0 | `conception/atelier.py` | 0.13.0 |
| D25 | Paroi du support sous une panne : l'effort des goussets voisins était déduit comme s'il agissait au même endroit. **Côté non sûr** : 4 attaches de panne du hall à fermes 0.12.1 dépassent, deux à 1,190 et deux à 1,081, alors qu'elles étaient annoncées satisfaites (0,893 à 0,968) | Corrigé en 0.13.0 ; en 0.14.0, l'enveloppe couvre aussi le cas où un seul des goussets agit | `structure/assemblages.py` | 0.14.0 |
| D26 | Le fichier journal restait ouvert après la fermeture : sous Windows, son dossier ne pouvait être ni supprimé ni déplacé. L'outil de rejeu de l'étape 1 échouait pour cette raison (essai Windows 51934632628) | Corrigé en 0.13.0 | `donnees/journalisation.py`, `noyau.py` | 0.13.0 |
| D27 | Un assemblage non satisfait demandait au profilé une aire proportionnelle au dépassement, même quand c'est une paroi qui fléchit. Le hall à fermes sortait à 28,9 t au lieu de 25,4 t, avec une membrure travaillant à 24 %. Dans un autre cas, la panne grossissait alors que c'est le tube qui limite le plat | Corrigé en 0.14.0 : épaisseur en racine du dépassement, bonne pièce désignée | `conception/atelier.py`, `conception/dimensionnement.py` | 0.14.0 |
| D28 | Paroi d'un tube qui reçoit un plat ou un gousset : réduction km pour la compression du tube oubliée, dénominateur supprimé par le rectificatif AC:2009 encore présent, largeur prise sans les arrondis. **Côté non sûr** : 14 % sur un SHS 100 × 6, et bien plus si le tube est très comprimé | Corrigé en 0.14.0 | `normes/ec3_assemblages.py`, `structure/assemblages.py` | 0.14.0 |
| D29 | Pied articulé à deux tiges : la maquette et les plans dessinaient les deux tiges au même point, au milieu de l'âme. Le calcul les écartait bien | Corrigé en 0.14.0 | `detail/pieces.py` | 0.14.0 |
| D30 | Les boulons étaient exclus du contrôle d'interférences : des boulons d'encastrement heurtaient les sablières sans être signalés | Corrigé en 0.14.0 : boulons et tiges comptés, seuil abaissé de 50 à 1 mm³, sablières arrêtées avant les boulons | `detail/solides.py`, `conception/attaches.py` | 0.14.0 |
| D31 | Attache par plat : l'orientation du plat n'était pas distinguée. Sur un tube, un plat **en travers** était vérifié par la formule du plat longitudinal : **côté non sûr** de 5 % à β = 0,5, sûr au-delà de 0,55, et rien n'était dit sous 0,5, hors du tableau. Sur une semelle, un plat en travers mobilisait hp + 5·(tf + r) d'âme au lieu de tp + 5·(tf + r) : **côté non sûr**. Sur une âme, l'erreur était du côté sûr | Corrigé en 0.15.0 : tableau 7.13, plat transversal ; largeur efficace (4.10) ; moment de l'excentrement sur un tube | `normes/ec3_assemblages.py`, `structure/assemblages.py` | 0.15.0 |
| D32 | Suite de D22 : la résistance d'une âme fortement comprimée, sous un plat le long du support, dépassait un calcul indépendant de 6 % à n = 0,6 ; l'extrémité libre d'un poteau et deux goussets voisins n'étaient pas pris en compte. **Côté non sûr** : 12 sablières d'EXEMPLE-3 0.14.0 dépassent, taux 1,14 | Corrigé en 0.15.0, [comparé à OpenSees](VALIDATION_PAROIS.md) | mêmes fichiers | 0.15.0 |
| D33 | Le surplat des écrous (24 mm pour un M16) était pris pour leur surangle (27,7 mm) : têtes dessinées 13 % trop petites, place de l'écrou comptée trop large de 15 % dans la pose sur semelle | Corrigé en 0.15.0 | `normes/ec3_assemblages.py`, `detail/pieces.py`, `structure/assemblages.py` | 0.15.0 |
| D34 | Bracons : ni pattes, ni boulons, ni trous dans la maquette, donc absents des nomenclatures ; l'excentrement du boulon par rapport à la soudure de la patte n'était pas compté, et la patte de cotes fixes pouvait ne pas suffire. **Côté non sûr** : taux 1,34 sur la soudure et 1,62 sur la patte dans un portique de 25 m | Corrigé en 0.15.0 : deux pattes dimensionnées, dessinées et vérifiées ; patte de la panne dans le plan de son âme, qui est vérifiée | `structure/bracons.py`, `detail/pieces.py` | 0.15.0 |
| D35 | Montant de faîtage d'une ferme : une seule coupe là où il en faut deux, il entrait dans une membrure (D21) | Corrigé en 0.15.0 : coupe en V, soudures et fichier NC1 compris | `detail/pieces.py`, `detail/dstv.py` | 0.15.0 |
| D36 | Long pan : le haut du bardage était porté par la sablière, dans l'axe du poteau, à une dizaine de centimètres en arrière des lisses ; l'articulation d'un jambage était dans l'axe des poteaux et non à son pied | Corrigé en 0.15.0 : lisse haute posée sur les poteaux ; articulation au vrai pied, l'appui reprend N·e | `conception/batiment.py` | 0.15.0 |
| D37 | Aucun jeu de montage n'était contrôlé : douille gênée par le cordon de la semelle (M16 des joints de continuité), 0,9 à 4,8 mm entre un plat et une platine voisine, 2,5 mm entre une croix et une lisse | Corrigé en 0.15.0 : contrôle de chaque boulon et de chaque couple de pièces voisines ; règles de disposition reprises | `detail/montage.py` (nouveau), `structure/assemblages.py`, `conception/` | 0.15.0 |
| D38 | Pied sous deux moments : Mz et Mt annoncés non vérifiés ; bord de béton contrôlé dans un seul sens, l'autre étant signalé incomplet s'il était plus proche | Corrigé en 0.15.0 : équilibre plastique, répartition élastique pour l'ancrage, deux bords | `normes/pied_biaxial.py` (nouveau), `normes/ec3_assemblages.py`, `normes/ancrages_beton.py` | 0.15.0 |
| D39 | NC1 : cornières percées, tubes à coupe biaise et poteaux d'angle refusés, faute de connaître le repère des vues | Corrigé en 0.15.0 : repère tiré de deux lecteurs publiés, dont l'un cite la page de la norme DSTV. **Jamais essayé sur une machine** | `detail/dstv.py` | 0.15.0 |
| D40 | Combinaisons gardées pour les assemblages : choisies bout de barre par bout de barre, elles pouvaient laisser de côté celle qui donne le plus fort effort **net** sur la paroi d'un support, entre deux barres qui se font face. Faiblesse de la méthode, démontrée par un essai construit ; aucun cas réel constaté dans les trois exemples | Corrigé en 0.15.0 : effort net du nœud, seul et cumulé avec la compression du support, plus fort effort de chaque sorte, plus fort cumul des deux moments | `structure/selection.py` | 0.15.0 |
| D41 | Plans d'ensemble soudé : plats non cotés dès que l'âme était percée, bout du cordon d'un gousset non coté, un demi-trou sur deux non dessiné, textes de cotes voisines superposés (19 couples sur les plans d'EXEMPLE-1, 80 sur ceux d'EXEMPLE-3), coins d'un gousset percé non cotés, diamètres mélangés dans la légende d'un plat | Corrigé en 0.15.0 | `detail/plans.py`, `detail/solides.py` | 0.15.0 |
| D42 | Recherche automatique des profilés : arrêt brutal, sans rien rendre, quand un essai ne donne pas un équilibre vérifiable à 10⁻⁶ (HEB 1000 avec un tronçon de 0,20 m et des arbalétriers IPE 80 imposés). Apparu avec la lisse haute de D36 | Corrigé en 0.15.0 : la tolérance ne change pas ; la recherche s'arrête, rend le dernier essai calculable, « non abouti », et dit pourquoi | `conception/dimensionnement.py` | 0.15.0 |
| D43 | Efforts de stabilisation (EN 1993-1-1, 5.3.3) : refaire les combinaisons d'un projet déjà conçu repartait de zéro et s'arrêtait sur d'autres valeurs, elles aussi dans la marge admise. Les attaches dimensionnées pour les premières pouvaient dépasser sous les secondes : deux attaches de panne d'EXEMPLE-3 passaient de 0,995 à 1,008 quand les fondations s'ajoutaient. Le dépassement était affiché | Corrigé en 0.15.0 : les efforts posés sont conservés avec le projet et repris comme départ ; ils sont toujours recontrôlés par l'analyse | `structure/stabilisation.py`, `structure/selection.py` | 0.15.0 |
| D44 | Barre attachée par plat au droit d'un joint de continuité de son support (panne ou potelet au faîtage) : les platines du joint ferment l'âme, le plat ne la touche donc pas. Il était compté soudé à l'âme et dessiné contre le bord des platines, ou à 5 mm de ce bord dans une version de travail de la 0.15.0. **Contrôle incomplet présenté comme satisfait** : 6, 8 et 4 attaches des trois exemples | Corrigé en 0.15.0 : le plat est taillé dans une des platines du joint, prolongée d'un seul tenant et percée ; les cordons de cette platine portent l'attache et le joint ensemble. Un plat rapporté d'un ancien projet devient « Incomplet » | `structure/assemblages.py`, `normes/ec3_assemblages.py`, `conception/attaches.py`, `detail/pieces.py` | 0.15.0 |
| D45 | Assemblages : avant d'être vérifiées, les combinaisons étaient triées par les seuls efforts du bout de la barre, alors que la résistance de la paroi dépend aussi de l'effort net du nœud et de la compression du support. **Contrôles sous-estimés** : 0,128 au lieu de 0,204 sur deux attaches d'EXEMPLE-3, sans qu'ils gouvernent | Corrigé en 0.15.0 : toutes les combinaisons gardées sont vérifiées ; le dimensionnement les choisit aussi sur ces grandeurs. Conception ralentie : voir D47 | `structure/assemblages.py`, `conception/attaches.py` | 0.15.0 |
| D46 | Plat d'âme à deux files : la maquette plaçait la première file là où le calcul place le centre des boulons, un demi-pas trop loin. Aucun des trois exemples n'emploie deux files | Corrigé en 0.15.0 | `detail/pieces.py` | 0.15.0 |
| D47 | Conception automatique environ 70 % plus longue en 0.15.0 qu'en 0.14.0, et non un tiers comme écrit d'abord ici. Sur un Windows 11 à processeur ARM, l'auto-contrôle du logiciel installé a dépassé dix minutes et l'essai a échoué | Corrigé en 0.15.1 : la géométrie d'un nœud et les efforts d'un bout de barre ne sont lus qu'une fois ; les assemblages sont vérifiés sur plusieurs processeurs. Aucune formule, aucune combinaison et aucune limite de temps ne change | `structure/assemblages.py`, `structure/resultats.py`, `conception/attaches.py`, `detail/disposition.py` | 0.15.1 |
| D48 | Acier des cordons. Plat d'âme : résistance prise sur l'acier de la **poutre**, qui est boulonnée, au lieu du **support** ; gousset : sur le seul gousset ; bracons : `fu` d'un acier et `βw` d'un autre. **Côté non sûr si le support est d'une nuance plus faible** : 26 % (S235 sous S355), 41 % pour un bracon. Sans effet dans les trois exemples, tout en S235 | Corrigé en 0.16.0 : le plus faible des aciers réunis (4.5.3.2(6)) | `normes/ec3_assemblages.py`, `structure/assemblages.py`, `structure/bracons.py` | 0.16.0 |
| D49 | Pied de poteau à nombre impair de tiges : 3 déclarées, 2 posées, 1,5 comptée par file (**traction surestimée de 50 %**). Nombres décimaux de boulons tronqués sans un mot | Corrigé en 0.16.0 : refus motivé, dans le calcul et dans la maquette ; cote entière exigée | `normes/ec3_assemblages.py`, `normes/pied_biaxial.py`, `detail/pieces.py`, `structure/assemblages.py` | 0.16.0 |
| D50 | Platines : les cordons n'étaient comparés qu'aux efforts de calcul, jamais au moment résistant du joint (6.2.3(4)) ; la traction de la barre n'entrait pas dans le cordon de semelle | Corrigé en 0.16.0 : contrôle `soudure_joint` ajouté ; N/2 par semelle | `normes/ec3_assemblages.py` | 0.16.0 |
| D51 | Un taux indéfini (NaN) pouvait disparaître derrière un taux satisfait, selon l'ordre des calculs. Aucun cas constaté | Corrigé en 0.16.0 : « non vérifié » | `domaine/qualification.py` | 0.16.0 |
| D52 | Acier propre à une platine et profilé d'un bracon : une modification au catalogue laissait affichée l'ancienne vérification ; absents de l'export d'un projet | Corrigé en 0.16.0 | `structure/service.py`, `donnees/projets.py` | 0.16.0 |
| D53 | Import d'un projet : si l'écriture des fichiers échouait (disque plein), le projet restait en base sans eux et ne pouvait plus être réimporté | Corrigé en 0.16.0 : tout ou rien | `donnees/projets.py` | 0.16.0 |
| D54 | Combinaisons gardées pour les barres : la flexion déviée sans compression n'avait pas d'indicateur. Contrôle sous-estimé de 1,7 % sur une panne d'EXEMPLE-1, sans gouverner la barre | Corrigé en 0.16.0 : la combinaison manquante est ajoutée si aucune des autres ne l'approche à 0,5 % près | `structure/selection.py` | 0.16.0 |
| D55 | Un échec d'analyse ne disait sa nature que dans son texte | Corrigé en 0.16.0 : insuffisamment contraint, instable, non convergent, erreur numérique | `structure/solveur.py`, `structure/nonlineaire.py` | 0.16.0 |
| D56 | Cornière comprimée attachée par une aile : l'excentricité non comptée (annexe BB.1.2) était une réserve à côté de « Contrôles satisfaits » | Corrigé en 0.16.0 : « Incomplet ». Calculée en 0.17.0 sur le seul nombre de boulons. **0.17.1 : domaine explicite, maintien des bouts à déclarer, aucun taux au-delà** | `normes/ec3_barres.py` | 0.17.1 |
| D57 | Plat longitudinal sur tube accepté jusqu'à b0/t0 = 35, limite que rien de lu n'établit (suite de D28) | Restreint à 30 en 0.16.0 | `normes/ec3_assemblages.py` | 0.16.0 |
| D58 | Export STEP : deux pièces de même repère, à 0,3 mm près, dessinées identiques | Corrigé en 0.16.0 : géométrie de chacune au centième | `detail/solides.py` | 0.16.0 |
| D59 | Export IFC : un buton coupé en V était écrit comme deux tubes entiers superposés (volume doublé, 1 mm de trop) ; 3 pièces d'EXEMPLE-3 | Corrigé en 0.16.0 : chaque moitié garde son contour ; volumes relus par IfcOpenShell | `detail/ifc.py` | 0.16.0 |
| D60 | Écrou représenté plein : la tige qui le traverse comptait deux fois, dans la masse de la boulonnerie (jusqu'à 16 % par boulon, 7,4 kg sur les 57,4 kg d'EXEMPLE-3) et dans l'IFC | Corrigé en 0.16.0 : écrou percé | `detail/pieces.py` | 0.16.0 |
| D61 | Bilan du projet : une barre qui porte d'autres attaches n'était jamais comptée parmi les bouts sans assemblage. Les 3 soudures de faîtage manquantes d'EXEMPLE-3 n'y figuraient donc pas ; la conception, elle, les signalait et restait « Incomplet » | Corrigé en 0.16.0 : examen nœud par nœud ; retirer n'importe lequel des 393 assemblages d'EXEMPLE-1 et 2 est signalé | `structure/bilan.py` | 0.16.0 |
| D62 | Écran « Vérification EC3 » : quitter puis revenir faisait disparaître des résultats pourtant à jour. **Défaut introduit en 0.16.0** par la nouvelle clé de cache de D52. Aucun résultat faux affiché | Corrigé en 0.17.0 | `interface/pages/verifications.py`, `structure/service.py` | 0.17.0 |
| D63 | Tassement d'appui qui ne crée aucun effort (portique à deux articulations) : l'analyse était refusée, l'arrondi des réactions étant comparé à zéro. Refus à tort, jamais un résultat faux | Corrigé en 0.17.0 : la référence de l'équilibre comprend l'arrondi du calcul lui-même. La tolérance de 1e-6 ne change pas | `structure/solveur.py` | 0.17.0 |
| D64 | Défaut en arc (EN 1993-1-1, 5.3.2(6)) : au second ordre, une barre continue très comprimée le demande dans l'analyse. Le logiciel ne l'introduit pas et **ne le disait pas** pour la barre concernée | Annoncé en 0.17.0 : barre « Incomplet » si NEd > 0,25·Ncr. **0.17.1, côté non sûr corrigé** : la longueur de flambement saisie réduisait la longueur, contre le texte ; pièces coupées par la saisie ; premier ordre muet. **Toujours partiel** : le défaut lui-même reste à programmer | `structure/imperfections.py`, `structure/verification.py` | 0.17.1 |
| D65 | Grandes structures : recherche des croisements et des points sur une barre **abandonnée au-delà de 3 000 barres**, avec un simple avertissement ; forme d'instabilité cherchée pendant 283 s à 5 000 barres ; vue, tableaux et rapports limités à quelques centaines de lignes | Corrigé en 0.17.0 | `structure/analytique.py`, `structure/nonlineaire.py`, `interface/`, `rapports/` | 0.17.0 |
| D66 | Logiciel arrêté brutalement (panne, gestionnaire des tâches) pendant ou après un calcul réparti : ses processus de calcul **restaient en mémoire** jusqu'à la fin de la session, 0,5 Go chacun après une vérification de 25 000 barres. Trouvé par la campagne de performances. Second ordre d'une grande structure : deux factorisations gardées ensemble, et autant de processus que de cœurs sans regarder la mémoire | Corrigé en 0.17.0 : ils s'arrêtent avec le logiciel ; une seule factorisation à la fois ; calcul dans un seul processus si la mémoire manque ; manque de mémoire annoncé (**simulé seulement**) | `parallele.py`, `structure/nonlineaire.py`, `structure/resultats.py`, `structure/service.py` | 0.17.0 |
| D67 | **Logiciel installé seulement** : pied de poteau sous deux moments (Mz de plus de 1 kN.m), module de SciPy écarté de l'installateur. La vérification s'arrêtait sur une erreur. **Touche la 0.15.0, la 0.15.1, qui est dans `main`, et la 0.16.0.** Aucun résultat faux ; les essais, faits sur le code source, ne pouvaient pas le voir, et l'auto-contrôle ne l'essayait pas | Corrigé en 0.17.0 : module livré, contrôle ajouté à l'auto-contrôle, essai qui compare la recette de l'installateur au code | `packaging/CalculCharpentes.spec`, `essai.py` | 0.17.0 |
| D68 | Même cause, `scipy.spatial` : la 0.17.0 en cours n'aurait pas démarré une fois installée. Arrêté par l'essai Windows, jamais livré | Corrigé avant livraison | `packaging/CalculCharpentes.spec` | 0.17.0 |
| D69 | Valider le formulaire des paramètres d'une poutre de roulement effaçait « semelle supérieure seule » : Mz n'était plus compté deux fois. **Côté non sûr. Depuis la 0.9.0, donc dans `main`** (reproduit sur son code) | Corrigé en 0.17.1 | `interface/pages/verifications.py` | 0.17.1 |
| D70 | Platine sous My et Mz : les boulons tendus par Mz seul gardaient tout leur cisaillement. **Côté non sûr. Depuis la 0.13.0, donc dans `main`** (reproduit sur son code). Aucun taux déterminant des exemples ne change | Corrigé en 0.17.1 | `normes/ec3_assemblages.py` | 0.17.1 |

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

**D28, complément 0.15.0.** Relu à l'écran sur le rectificatif officiel EN 1993-1-8:2005/AC:2009, pages 12 à 14 (exemplaire de la SIA) : suppression de « 1 - t1/b0 » au dénominateur, km devant fy0·t0 pour l'écrasement, formule du plat transversal. Formule entière et km = 1,3·(1 - n) retrouvés dans Tata Steel, *Design of welded joints*, 5.3.2.1 et 5.3.7. Domaine du tableau 7.13 (0,5 ≤ β ≤ 1 et b0/t0 ≤ 30 pour un plat transversal) : lu dans un extrait du BS EN 1993-1-8, non dans le texte complet.

**D31.** `test_d31_*`. L'essai `test_d25_modele_0_12_1_rejoue_sans_rien_changer` retrouve encore 1,081 et 1,190 avec l'ancienne règle : les efforts n'ont pas changé.

**D32.** 27 calculs OpenSees dans `tests/reference_opensees.json` ; `test_d22_*` de `tests/test_version_0_15_0.py`.

**D34.** Portique d'essai de `test_dimensionnement_et_maquette` : patte de 6 × 80 mm fixe jusqu'à la 0.14.0, taux 1,34 et 1,62 une fois l'excentrement compté ; 6 × 120 mm retenue depuis. `test_bracon*`.

**D38.** Avec un seul moment, la programmation linéaire redonne le moment résistant de 6.2.8.3 à 1 % près ; la répartition élastique redonne à 2 % près celle de la platine souple de la 0.12.0. Sans référence publiée pour deux moments. `test_pied_*`.

**D39.** `peter-marien/Dstv-viewer` (qui cite la 7e édition de 1998, page 7) et `azwsd/OpenSteel`. Les figures de la norme n'ont pas été lues. Chaque trou relu du fichier est replacé dans l'espace et comparé à la maquette. `tests/test_dstv.py`.

**D40.** `test_l_effort_net_au_noeud_garde_sa_combinaison` échoue avec le code précédent. La formule qui classe les combinaisons ne vérifie rien : les taux viennent toujours du contrôle entier. La sélection se fait au premier ordre, à 1 % près.

**D41.** `test_plan_d_ensemble_place_chaque_plat`, `test_trou_dessine_en_entier`, `test_aucun_texte_de_cote_n_en_recouvre_un_autre`, `test_tous_les_coins_d_un_gousset_sont_cotes`.

**D42.** `test_profil_impose_et_programme_impossible`, essai antérieur inchangé, qui a révélé le défaut.

**D43.** `test_regenerer_un_batiment_inchange_ne_change_pas_ses_efforts`. Cause d'abord attribuée à D40, à tort : la correction de D40 ne changeait rien à ces deux attaches.

**D44.** `test_panne_au_faitage_sur_la_platine_prolongee`, `test_plat_rapporte_au_bord_d_une_platine_n_est_pas_satisfait`, `test_cordons_de_la_platine_a_la_main` (calcul de l'auteur). Trouvé en relisant la liste des limites, non par un essai.

**D45.** `test_aucun_controle_sous_estime_par_le_tri_des_combinaisons` compare à une vérification sans aucun tri. La première contre-épreuve de l'étape 4 employait le même tri : elle ne pouvait pas voir ce défaut.

**D46.** `test_plat_a_deux_files_centre_sur_z`.

**D47.** `tests/test_parallele.py` : répartis ou non, résultats identiques au bit près ; mémoire oubliée avec l'analyse. Les trois démonstrations recalculées en entier en 0.15.1 ne diffèrent de celles de la 0.15.0 que par la date et le numéro de version.

**D44, complément 0.16.0.** Deux cas restaient. (1) L'acier de la platine n'était pas lu : cordons et section de la platine prolongée prenaient celui du support, et le taux du joint donnait à ses deux barres la section et l'acier de l'une. (2) Un plat saisi sans la cote `bord` au droit d'un joint, ou une barre hors du plan des platines, retombait sur le calcul ordinaire et pouvait être « satisfait ». `test_d44_*` de `tests/test_audit_0_15_1.py`.

**D45, D40, complément 0.16.0.** Contre-épreuve refaite sans aucun tri sur les trois exemples, 456, 464 et 456 combinaisons : 13 285 taux d'assemblage comparés, aucun sous-estimé ; 4 032 taux de barre, un seul sous-estimé (D54). `tests/test_audit_0_15_1.py::test_d54_*` pour EXEMPLE-1.

**D47, complément 0.16.0.** L'identité du tableau ne suffisait pas : un tableau modifié en place, ou les coefficients d'une combinaison changés, laissaient les anciennes valeurs, et cela dès avant la 0.15.1 pour les efforts combinés. Les tableaux de résultats sont maintenant en lecture seule, les coefficients entrent dans les clés, et une empreinte est comparée avant chaque vérification. Aucun chemin du logiciel ne modifiait ces tableaux en place : le défaut n'était atteignable que par du code extérieur ou futur. `test_d47_*`.

**D23, complément 0.16.0.** Source : manuel « Advanced Training, Steel Connections » de SCIA Engineer 24, 4.9, qui reprend Neumann et Nuhic (Eurosteel 2011) et Kristensen (Stavanger, 2010). Lu par extraction de texte : la formule de la semelle tordue, 0,3·bc·tfc²·fyc/(√3·y), l'est sans ambiguïté ; celle de l'âme fléchie ne l'est pas, elle n'est donc pas comptée (côté sûr). Les articles d'origine n'ont pas été lus. `test_d23_*`.

**D48.** `test_d48_*`. Règle confirmée par deux sources publiques qui citent 4.5.3.2(6), `fu` de la pièce la plus faible : aide de SolidWorks et documentation d'IDEA StatiCa.

**D50.** Texte de 6.2.3(4) lu dans une transcription publique de la norme, non dans l'exemplaire officiel. `test_d50_*`.

**D49, D51 à D61.** Un essai du même numéro dans `tests/test_audit_0_15_1.py`. Tous échouent sur la 0.15.1.

**D56, complément 0.17.0.** EN 1993-1-1, BB.1.2(1)B : λeff,v = 0,35 + 0,7·λv et λeff,y ou z = 0,50 + 0,7·λ, courbe b, pour au moins deux boulons à chaque bout. Un seul boulon, bouts non définis ou cornière aussi fléchie : « Incomplet ». Texte lu dans deux publications, non dans la norme. `test_corniere_*`.

**D62 à D66.** `tests/test_qualification_0_17_0.py` et `tests/test_interface.py`. D63 a été trouvé par la [bibliothèque de références](BIBLIOTHEQUE_REFERENCES.md), non par un utilisateur.

**D67 et D68.** `tests/test_livraison.py`. Preuve sur l'exécutable de la 0.16.0, reconstruit avec sa propre recette et les versions exactes de l'installateur, sous Linux : `No module named 'scipy.optimize'` ; avec la recette corrigée, 61,8 kN.m retrouvés. Pour la 0.15.0 et la 0.15.1 : même recette et même code, constaté à la lecture, non reconstruites.

**D64, complément 0.17.1.** Texte lu dans l'adoption nationale bilingue ДСТУ-Н Б EN 1993-1-1:2010 (dnaop.com), qui reprend l'EN 1993-1-1:2005 et AC:2009 : « supposée articulée à ses extrémités » exclut toute longueur de flambement saisie. `test_d64_*` de `tests/test_corrections_0_17_1.py`, dont un seuil refait à la main et une charge critique par différences finies.

**D56, complément 0.17.1.** Même exemplaire, BB.1.2 : deux conditions, non une. Pour un seul boulon, la clause renvoie à 6.2.9 avec Lcr = L. L'exemplaire ne dit rien de la classe 4 ni de la courbe : courbe b, tableau 6.2. `test_d56_*`.

**D23, complément 0.17.1.** Audit de la méthode : neuf hypothèses non démontrées, [dossier](VALIDATION_D23.md), partie 5. `test_partiel_*`, `test_d23_*`.

**D22, D32, D44, complément 0.17.2.** Leurs taux viennent de méthodes hors norme : état « Partiel », comme D23. Aucun nombre ne change dans les trois exemples ; 98, 148 et 104 attaches passent de « Contrôles satisfaits » à « Partiel ». Sont restés satisfaits les contrôles que la norme donne : semelle (6.2.6.2 et 6.2.6.3), un plat sur un tube (tableau 7.13).

**D64, complément 0.17.2.** Défaut introduit par charges équivalentes, sur option : `structure/imperfections.py`, classe `Introduction`. [Contrôles](VALIDATION_SOLVEUR.md#défaut-en-arc-introduit-dans-lanalyse). Option éteinte, les empreintes et les résultats des anciens projets ne changent pas.

**D69, complément 0.17.2.** Réglage visible dans le formulaire. **Écran « Plans »** : il annonçait que lire un DWG demande le convertisseur ODA, ce qui est faux depuis la lecture directe ; texte corrigé, de même que l'invite des Paramètres.

**D69.** `test_d69_*` de `tests/test_interface.py`, qui échoue sans la correction. **D70.** `test_d23_aucun_boulon_ne_garde_tout_son_cisaillement`, à la main.
