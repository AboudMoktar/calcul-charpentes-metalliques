# Charges industrielles, réductions et variantes

Ce que la 0.25.0 a ajouté, que la 0.25.1 a corrigé et que la 0.26.0 complète, d'après quel texte, comment c'est contrôlé, et ce qui manque. **Aucun ingénieur n'a relu ces calculs, et aucun équipement réel n'a servi d'essai.**

## Principe

Un équipement est une donnée du projet. **Générer les charges** le transforme en cas, groupes et charges ordinaires : analyse, combinaisons, descente de charges et vérifications les lisent comme les autres.

- Une donnée absente est nommée, et la génération s'arrête. Une donnée facultative absente est écrite dans le compte rendu comme « non étudiée ».
- Données, appuis ou charges changés : l'analyse enregistrée devient périmée, et toute nouvelle analyse est bloquée jusqu'à une nouvelle génération.
- Chaque charge porte sa source et le document du constructeur.

## Ponts roulants

EN 1991-3:2006. **L'édition de mars 2026, qui la remplacera, n'est pas programmée**, et rien n'en est repris.

| Action | Article | Ce que fait le logiciel |
|---|---|---|
| Réactions des galets | 2.6 | Poids du pont, du chariot et de la charge, chariot au plus près de chaque file |
| φ1 à φ5 | Tableaux 2.4 à 2.6 | φ1 dans ses deux valeurs, φ et 2 − φ ; φ2 par la classe de levage et la vitesse, ou donné ; φ3 si une part de la charge peut se décrocher ; φ4 et φ5 saisis |
| Accélération, HL et HT | 2.7.2, 2.7.3 | Effort d'entraînement par le frottement, ou donné ; couple dû à l'excentrement du chariot |
| Marche en crabe | 2.7.4, tableaux 2.7 à 2.9 | Systèmes IFF, CFF, IFM, CFM, **guide au droit du premier essieu seulement** ; ailleurs, efforts du constructeur |
| Freinage du chariot | 2.7.5, 2.11.2 | 10 % de la charge et du chariot |
| Choc sur les butées | 2.11.1 | Cas accidentels, si vitesse et raideur des tampons sont données |
| Groupes 1 à 6 | Tableau 2.2 | Chaque groupe est une seule action. **Recoupé en 0.25.1**, colonne par colonne, avec l'extrait publié par l'organisme slovène de normalisation (SIST EN 1991-3:2006, catalogue standards.iteh.ai), lisible sur ce tableau : Qc φ1, φ1, 1, φ4, φ4, φ4 ; Qh φ2, φ3, absent, φ4, φ4, φ4 ; HL et HT φ5 dans les groupes 1 à 4 ; crabe dans le 5, freinage du chariot dans le 6. Un article technique du SCI (New Steel Construction, 2018) donne les mêmes coefficients par action. Un essai compare chaque état du logiciel au tableau |
| φ3, charge décrochée | 2.6, tableau 2.4 | φ3 = 1 − (Δm/m)·(1 + β3), β3 = 0,5 pour un grappin, 1,0 pour un aimant. Même formule dans une thèse du KTH qui cite la norme, et dans l'EN 13001-2. Retrouvée aussi, mot pour mot, dans l'extrait officiel de l'EN 13001-2, la norme de calcul des appareils. **Le texte de l'EN 1991-3 lui-même n'a pas été lu sur ce point** : l'extrait officiel accessible ne le contient pas. Écrit dans le compte rendu. **Une valeur du constructeur la remplace** (0.26.0) |
| Vent en service Fw* (0.26.0) | Tableau 2.2, groupes 1 à 5 | **L'effort que vous donnez**, en travers ou le long de la voie, dans un sens à la fois, avec la hauteur de sa résultante. Chaque état reste aussi étudié sans vent. Rien n'est calculé à votre place. Le vent du projet se combine en plus par l'EN 1990, sans limite de vitesse en service |
| Vent hors service, groupe 7 (0.26.0) | Tableau 2.2 | Effort donné par vous, pont à vide, à toute position de la voie. Majoré de 1,5/1,35 : les cas d'un pont reçoivent 1,35, le vent 1,5. L'annexe A de l'EN 1991-3, qui fixe le coefficient de ce groupe, n'a pas été lue. Aux ELS, l'effort est donc trop fort de 11 % |
| Épreuves, groupe 8 (0.26.0) | 2.10 | Charges d'épreuve et φ6 donnés par vous. Coefficient 1,35 des autres groupes, faute d'avoir lu celui de la norme |
| Basculement (0.26.0) | Statique | **Un galet qui se soulève arrête la génération**, avec l'état qui le soulève : un rail ne retient pas un galet. Sous le vent, le contrôle se fait aussi avec 0,9 fois le poids à vide et 1,5 fois le vent (EN 1990, tableau A1.2(A), valeurs recommandées). La force de basculement d'un pont à charge guidée n'est pas traitée |
| Torsion des rails (0.26.0) | 2.5.2.1(2) pour l'excentrement | Hauteur du rail et excentrement du galet donnés par vous : le couple de chaque galet est posé sur la poutre, le rail étant décalé du même côté pour toute une file ; quand les galets poussent en sens contraires, les deux côtés sont étudiés, et la vérification calcule la torsion avec gauchissement. Les positions du plus fort couple sont cherchées aussi. Profil changé : tout est à refaire |
| Plusieurs ponts | Tableau 2.3 | Trois au plus pour le vertical, deux pour l'horizontal sur une voie ; réglable |
| Coefficients | Annexe A | γ = 1,35 ; ψ0 = 1,0 ; ψ1 = 0,9 ; ψ2 = 0,9, majorant faute du rapport propre au pont |

### Recherche des positions

1. Une force unité est placée à cinq places de chaque travée de rail, sur chaque file, dans les trois directions. Entre deux points du modèle, l'effet d'un galet est un polynôme du troisième degré de sa place (théorème de Betti) : quatre places le fixent, la cinquième le contrôle. Les lignes d'influence sont donc connues partout, sans couper les rails en morceaux.
2. L'effet du pont s'en déduit par addition, pour tous les groupes, les deux côtés du chariot et tous les sens : 16 places par travée, au droit des appuis, juste à côté, à 2 cm, au milieu, et là où une travée isostatique a son moment maximal. Plusieurs ponts gardent leur ordre et leur distance, tampon contre tampon compris ; la meilleure combinaison de leurs places est exacte sur les positions étudiées.
3. La recherche est refaite avec un pas trois fois plus fin autour des places trouvées.
4. Pour chaque barre, travée, appui et coin de section, l'état le plus défavorable est connu. Le plus petit nombre d'états qui les donne tous, à 3 % près, devient des cas de charge. **La perte réelle est mesurée et écrite**, par rapport à un galet posé au plus près de l'appui. Tolérance nulle possible.
5. Deux galets posés par deux états différents sont à 2 cm au moins l'un de l'autre, ou confondus : l'état est décalé de quelques centimètres s'il le faut, avant que sa perte soit mesurée.

**Second ordre et tirants (0.25.1).** Si le modèle est analysé au second ordre, ou a des barres en traction seule, les états sont aussi jugés par l'analyse elle-même, sous 1,35 G + 1,35 pont. Les candidats sont choisis pour leur effort et pour la compression qui l'accompagne (celle de chaque file, celle de la barre). Le compte rendu écrit ce qui aurait manqué sans cette étape. Option changée après coup : avertissement, sans blocage. Limites : neige, vent et autres charges n'y sont pas ; ce n'est pas un balayage complet, seulement une sélection contrôlée contre des balayages complets ; grands déplacements jugés en P-Δ.

L'enveloppe affichée donne les extrêmes sous le pont seul. Elle vient d'états différents : **ce n'est pas une combinaison**, et elle n'entre dans aucune vérification.

### Contrôles

| Cas | Comparé à | Écart |
|---|---|---|
| Réactions, φ2, K, ξ1, ls, HL | À la main | Arrondi |
| Couples d'accélération ; crabe, quatre systèmes, deux et quatre galets | Équilibre des efforts et des moments, qui fixe h et les λ des tableaux 2.8 et 2.9 | 1e-9 |
| Part de chaque file en travers | λ des tableaux 2.8 et 2.9 recopiés ; fiche de pont de 10 t publiée par Dlubal (001566) : 10,5 kN du côté chargé, 3,1 kN de l'autre | Ordre confirmé ; ses données ne permettent pas de refaire les valeurs |
| **Exemple publié complet** : pont de 10 t sur 15 m, poutre de 7 m (Sedlacek, Schneider, Schäfer, Aix-la-Chapelle, 2003) | φ2, ξ, HL, S, HS, HT3, réactions par groupe, moment 193,7 kN.m, effort tranchant 134,7 kN | 0,6 % au plus. HT1 et HT2 : 2 à 4 %, l'exemple arrondit son bras de levier de 4,85 à 4,95 m ; avec le sien, arrondi |
| **Halle de trois travées, balayage complet par OpenSees**, géométrie, actions et groupes écrits à part (`outils/validation/pont_opensees.py`) | Premier ordre, 870 calculs : extrêmes des appuis et des rails | 2e-4 |
| La même au second ordre, 1 976 calculs | Extrêmes atteints par les états retenus | 1,9 % de perte au plus à 3 % de tolérance, 0,1 % à tolérance nulle |
| Lignes d'influence | Charges réellement posées ailleurs ; barre parcourue à l'envers, barres décalées, effort tranchant déformant | 1e-6 |
| Deux galets sur une travée | Mmax = P(L − a/2)²/2L ; effort tranchant à l'appui | 1e-6 |
| Deux ponts en contact, travée de 12 m | Balayage au centimètre, à la main | 0,3 % |
| Deux galets sur une poutre continue à deux travées inégales | Équation des trois moments, balayée au centimètre, écrite sans le solveur | 0,5 % au plus. Avant le resserrement : 0,6 %, du côté non sûr |
| Tous les états, à d'autres positions, posés comme de vraies charges | Aucun effort au-delà de l'extrême trouvé | 0,5 % au plus |
| Deux ponts | Énumération de toutes les paires de positions | 1e-9 |
| Cas générés, calculés par l'analyse ordinaire | Extrêmes annoncés | 3 % au plus, la tolérance |

**Erreur trouvée en relisant, avant toute livraison** : la norme appelle rail 1 le moins chargé. La première écriture donnait la plus petite part des efforts transversaux à la poutre la plus chargée, donc du côté non sûr. Les essais d'équilibre ne la voyaient pas : échanger les deux files garde l'équilibre. Un essai la surveille maintenant.

**Défauts de la 0.25.0, corrigés en 0.25.1**

| Défaut | Effet mesuré | Sens |
|---|---|---|
| Au second ordre, l'état retenu pouvait être le moins chargé de deux états égaux au premier ordre : chariot loin au lieu de près | 7 à 25 % de l'effort tranchant et du moment d'un poteau, 52 % sur une ossature presque instable | **Non sûr** |
| Galet à 2 cm de l'appui au lieu d'au droit | 0,3 % de l'effort tranchant, non déclarés dans la perte | Non sûr |
| Deux ponts : place tampon contre tampon non étudiée exactement | 1 à 2 % | Non sûr |
| Rails coupés en morceaux de 2 cm, parfois de quelques millimètres | Analyse refusée sur de longues halles à rails raides et poteaux souples : perte de précision du solveur | Refus, jamais un résultat faux |

La recherche est aussi 6 à 9 fois plus rapide : 7,4 s ramenées à 1,2 s pour trois travées, 47 s à 5,2 s pour six.

Ce sont des contrôles de la mécanique et des formules. Aucun constructeur n'a fourni de fiche.

**Ajoutés en 0.26.0**

| Cas | Comparé à | Écart |
|---|---|---|
| Vent, dans chaque état | Effort et moment au niveau du rail, à la main | 1e-9 |
| Couple d'un galet sur un HEB300 | 5·(0,15 + 0,06) + 50·0,015 = 1,8 kN.m, à la main | 1e-6 |
| Taux de torsion, de déversement avec torsion et de cisaillement de deux poutres, états retenus | Balayage de 1 300 états par le logiciel lui-même | 0,5 % au plus. **20 % sur le cisaillement de torsion avant d'ajouter la recherche du plus fort couple** |

### Ce qui interdit de conclure

**Une poutre de roulement est toujours « Incomplet » (0.26.0)**, quel que soit son taux : la pression des galets sur l'âme et la fatigue ne sont pas calculées, et elles gouvernent souvent. Elles sont écrites comme des contrôles non faits, non comme une réserve. Si le rail n'est pas décrit, la torsion s'y ajoute. La conception automatique choisit son profilé sur les autres contrôles, et reste « Incomplet ».

### Non traité

Fatigue (2.12 et EN 1993-6), pression locale des galets, force de basculement d'un pont à charge guidée, ancrage d'un pont hors service, ponts suspendus et monorails, voies courbes, files à des niveaux différents, limites de flèche de l'EN 1993-6. Des ponts sur des voies différentes sont combinés librement : la limite de quatre ponts par halle n'est pas appliquée.

## Machines

Poids, charge de service, effort de fonctionnement multiplié par le coefficient dynamique du constructeur, un sens horizontal à la fois. Équipement rigide sur des appuis de même raideur : les réactions suivent un plan, comme dans un groupe de boulons. Le constructeur peut donner d'autres parts.

Vibrations : la fréquence d'excitation est comparée aux modes propres calculés. **L'amplitude n'est pas calculée, et aucune conclusion n'est tirée.**

## Cuves et réservoirs

Cylindre vertical ou horizontal, parallélépipède, ou volume donné. Vide, pleine, ou en épreuve à l'eau, jamais deux à la fois. Efforts horizontaux : ceux que vous donnez, et seulement cuve pleine.

Non traités : ballottement, séisme du liquide, pression sur les parois, vent sur la cuve, remplissage excentré, coefficients propres aux réservoirs de l'EN 1991-4.

## Tuyauteries

Tube, fluide, isolation, tôle, pièces lourdes ; tuyau continu sur appuis de niveau, ou travées indépendantes ; dilatation par le frottement des supports, tuyau plein, dans les deux sens, équilibrée au support fixe.

Non traités : flexibilité de la ligne, coups de bélier, poussée des coudes, vibrations du fluide. Un effort donné par l'étude de flexibilité se saisit sur le support fixe.

| Cas | Comparé à | Écart |
|---|---|---|
| Réactions d'un équipement, six dispositions quelconques | Équilibre des efforts et des moments | 1e-9 |
| Plateau très raide sur quatre ressorts égaux | Solveur du logiciel | 0,1 % |
| Tuyau continu, quatre travées inégales | Équation des trois moments | 1e-9 |
| Volume d'un cylindre horizontal partiellement rempli | Intégration numérique | 1e-4 |

## Réductions αA et αn

EN 1991-1-1, 6.3.1.2(10) et (11) : αA = 5/7·ψ0 + 10/A, au plus 1, au moins 0,6 en catégories C et D ; αn = (2 + (n − 2)·ψ0)/n. Les constantes se règlent avec l'annexe nationale.

Rien n'est réduit sans votre demande, barre par barre. La valeur est recalculée à chaque vérification, jamais saisie, et arrondie vers le haut. Elle est refusée, avec la raison, quand :

- un cas porte des charges directes, ou des surfaces sans usage, de catégories différentes, ou hors de A à D ;
- le cas n'a pas partout la même valeur au mètre carré ;
- la barre n'est ni une poutre (αA), ni un poteau (αn) ; la poutre porte un poteau ou une suspente, donc plusieurs étages (6.2.1) ; moins de trois étages chargent vraiment le poteau ;
- chaque combinaison est calculée à part (second ordre, grands déplacements, tirants, phases).

Elle ne porte que sur la charge dominante : 3.3.2(2)P interdit de cumuler αn et ψ, et le logiciel s'en tient à la même règle pour αA. Jamais αA et αn ensemble. Assemblages, fondations et flèches gardent les charges entières.

**Aire chargée (refaite en 0.25.1).** Elle est géométrique : largeurs que les planchers donnent aux barres, puis chemin des solives vers les poutres par la règle du levier. L'analyse dit seulement qui s'appuie sur qui. Une poutre à plusieurs travées prend la plus petite de leurs aires. Chaque maille compte une fois, même chargée par plusieurs cas.

**Nombre d'étages (refait en 0.25.1).** Relevé le long de la file du poteau : chaque étage compte pour la charge qu'il lui apporte. S'ils sont inégaux, n devient leur somme divisée par la plus grande, donc jamais plus que leur nombre. Un cas à part d'un autre usage (toiture, stockage) reste entier et ne compte pas.

Ces deux règles complètent un texte qui ne dit pas comment mesurer A ni compter des étages inégaux. Elles vont toujours vers moins de réduction. **À faire valider.**

| Défaut de la 0.25.0 | Effet mesuré | Sens |
|---|---|---|
| Étages comptés dans tout le modèle | Poteau d'une aile de deux étages accolée à un immeuble de cinq : αn = 0,82 alors que rien n'est permis | **Non sûr** |
| Travées d'une poutre continue additionnées | Trois travées de 30 m² : 0,62 au lieu de 0,84 | **Non sûr** |
| Maille désignée de deux façons comptée deux fois | 24 m² au lieu de 12 : 0,92 au lieu de 1 | **Non sûr** |
| Continuité des solives comptée dans l'aire | Jusqu'à 25 % d'aire en trop sur des appuis raides | Non sûr |
| Planchers du générateur de bâtiments sans usage | Réduction toujours refusée | Sûr, mais inutilisable |

Contrôles : aires connues à la main (solives continues, porte-à-faux, dalle sur quatre côtés, trémie, zone) ; moment réduit contre la formule, avec (6.10) et (6.10a/b), pour chaque combinaison : 1e-6, seule l'action dominante à γQ est réduite. Exemple publié de Bruxelles (2008), quatre étages de logements : 0,85, la même valeur.

## Variantes

Chaque variante est un modèle complet, analysé et vérifié en entier. Le tableau donne résistance, stabilité (αcr sous les six combinaisons les plus chargées), déplacements, flèches, efforts, masse, pièces, assemblages, et un coût si vous donnez vos prix.

- **Aucune n'est choisie.** Le logiciel dit lesquelles sont admissibles, et lesquelles sont battues partout à la fois. Une note n'apparaît qu'avec vos poids.
- Admissible veut dire : les contrôles de barres programmés passent, et αcr ne demande pas mieux que le calcul fait. **Ni les assemblages, ni les fondations, ni le montage ne sont vérifiés dans la comparaison.**
- Fabrication et montage : des comptes (pièces différentes, à lever, bouts encastrés). Le logiciel ne connaît ni durée, ni atelier, ni prix.
- Un résultat périmé n'est pas comparé.
