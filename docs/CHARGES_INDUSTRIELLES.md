# Charges industrielles, réductions et variantes

Ce que la 0.25.0 ajoute, d'après quel texte, comment c'est contrôlé, et ce qui manque. **Aucun ingénieur n'a relu ces calculs, et aucun équipement réel n'a servi d'essai.**

## Principe

Un équipement est une donnée du projet. **Générer les charges** le transforme en cas, groupes et charges ordinaires : analyse, combinaisons, descente de charges et vérifications les lisent comme les autres.

- Une donnée absente est nommée, et la génération s'arrête. Une donnée facultative absente est écrite dans le compte rendu comme « non étudiée ».
- Données, appuis ou charges changés : l'analyse est bloquée jusqu'à une nouvelle génération.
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
| Groupes 1 à 6 | Tableau 2.2 | Chaque groupe est une seule action. **La copie publique consultée est illisible sur ce tableau et sur la formule de φ3 : la répartition des φ par groupe n'a pas été recoupée. À contrôler sur le texte de la norme** |
| Plusieurs ponts | Tableau 2.3 | Trois au plus pour le vertical, deux pour l'horizontal sur une voie ; réglable |
| Coefficients | Annexe A | γ = 1,35 ; ψ0 = 1,0 ; ψ1 = 0,9 ; ψ2 = 0,9, majorant faute du rapport propre au pont |

### Recherche des positions

1. Une force unité est placée sur chaque file, dans les trois directions, à toutes les places qu'un galet peut prendre : 16 par travée, au droit des appuis et à 2 cm de part et d'autre, au milieu, et là où une travée isostatique a son moment maximal.
2. L'effet du pont s'en déduit par addition, pour tous les groupes, les deux côtés du chariot et tous les sens. Plusieurs ponts gardent leur ordre et leur distance ; la meilleure combinaison de leurs places est exacte sur les positions étudiées.
3. La recherche est refaite avec un pas trois fois plus fin autour des places trouvées.
4. Pour chaque barre, travée, appui et coin de section, l'état le plus défavorable est connu. Le plus petit nombre d'états qui les donne tous, à 3 % près, devient des cas de charge. **La perte réelle est mesurée et écrite.** Tolérance nulle possible.

La recherche est faite au premier ordre, tirants comptés dans les deux sens. L'analyse reprend ensuite les états retenus avec toutes ses options. Au second ordre, un autre état pourrait être un peu plus défavorable : ce n'est pas vérifié.

L'enveloppe affichée donne les extrêmes sous le pont seul. Elle vient d'états différents : **ce n'est pas une combinaison**, et elle n'entre dans aucune vérification.

### Contrôles

| Cas | Comparé à | Écart |
|---|---|---|
| Réactions, φ2, K, ξ1, ls, HL | À la main | Arrondi |
| Couples d'accélération ; crabe, quatre systèmes, deux et quatre galets | Équilibre des efforts et des moments, qui fixe h et les λ des tableaux 2.8 et 2.9 | 1e-9 |
| Part de chaque file en travers | λ des tableaux 2.8 et 2.9 recopiés ; fiche de pont de 10 t publiée par Dlubal (001566) : 10,5 kN du côté chargé, 3,1 kN de l'autre | Ordre confirmé ; ses données ne permettent pas de refaire les valeurs |
| Deux galets sur une travée | Mmax = P(L − a/2)²/2L ; effort tranchant à l'appui | 1e-6 |
| Deux galets sur une poutre continue à deux travées inégales | Équation des trois moments, balayée au centimètre, écrite sans le solveur | 0,5 % au plus. Avant le resserrement : 0,6 %, du côté non sûr |
| Tous les états, à d'autres positions, posés comme de vraies charges | Aucun effort au-delà de l'extrême trouvé | 0,5 % au plus |
| Deux ponts | Énumération de toutes les paires de positions | 1e-9 |
| Cas générés, calculés par l'analyse ordinaire | Extrêmes annoncés | 3 % au plus, la tolérance |

**Erreur trouvée en relisant, avant toute livraison** : la norme appelle rail 1 le moins chargé. La première écriture donnait la plus petite part des efforts transversaux à la poutre la plus chargée, donc du côté non sûr. Les essais d'équilibre ne la voyaient pas : échanger les deux files garde l'équilibre. Un essai la surveille maintenant.

Ce sont des contrôles de la mécanique et des formules. **Aucun exemple publié complet de pont roulant n'a été rejoué**, et aucun constructeur n'a fourni de fiche.

### Non traité

Fatigue (2.12 et EN 1993-6), pression locale des galets, torsion due à la hauteur du rail et à l'excentrement du galet (br/4), groupe 7 (vent hors service), groupe 8 (épreuve), basculement, ponts suspendus et monorails, voies courbes, files à des niveaux différents, limites de flèche de l'EN 1993-6. Des ponts sur des voies différentes sont combinés librement : la limite de quatre ponts par halle n'est pas appliquée.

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
- la barre n'est ni une poutre (αA), ni un poteau (αn) ; il n'y a pas plus de deux étages au-dessus ;
- chaque combinaison est calculée à part (second ordre, grands déplacements, tirants, phases).

Elle ne porte que sur la charge dominante : 3.3.2(2)P interdit de cumuler αn et ψ, et le logiciel s'en tient à la même règle pour αA. Jamais αA et αn ensemble. Assemblages, fondations et flèches gardent les charges entières.

L'aire chargée d'une poutre vient de l'analyse : ce qu'elle reçoit, directement et par les solives, divisé par la charge au mètre carré. Contrôlée sur un immeuble de cinq étages aux aires connues. Exemple publié de Bruxelles (2008), quatre étages de logements : 0,85, la même valeur.

## Variantes

Chaque variante est un modèle complet, analysé et vérifié en entier. Le tableau donne résistance, stabilité (αcr sous les six combinaisons les plus chargées), déplacements, flèches, efforts, masse, pièces, assemblages, et un coût si vous donnez vos prix.

- **Aucune n'est choisie.** Le logiciel dit lesquelles sont admissibles, et lesquelles sont battues partout à la fois. Une note n'apparaît qu'avec vos poids.
- Admissible veut dire : les contrôles de barres programmés passent, et αcr ne demande pas mieux que le calcul fait. **Ni les assemblages, ni les fondations, ni le montage ne sont vérifiés dans la comparaison.**
- Fabrication et montage : des comptes (pièces différentes, à lever, bouts encastrés). Le logiciel ne connaît ni durée, ni atelier, ni prix.
- Un résultat périmé n'est pas comparé.
