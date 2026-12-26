# État des fonctionnalités — version 0.15.0

En gras : ce qui est nouveau ou a changé dans cette version.

| Marque | Sens |
|---|---|
| **[I]** | Implémentée et testée par des essais automatiques |
| **[P]** | Partielle : utilisable dans le domaine indiqué |
| **[R]** | Représentée (saisie, dessin) sans être calculée |
| **[N]** | Non développée |

**Niveau de preuve** : **A** essais du logiciel sur lui-même ; **B** solutions exactes ou calculs à la main ; **C** comparaison à un exemple publié ou à un logiciel indépendant ; **D** revue par un ingénieur indépendant.
**Rien n'a le niveau D à ce jour.** Aucune fonction n'est donc « validée », et aucune conformité n'est déclarée.

Règle commune : un contrôle obligatoire absent, incomplet ou non exécuté rend l'élément « Incomplet » et le projet « Non vérifié », quels que soient les taux.

## Analyse

| Fonction | | Preuve |
|---|---|---|
| Barres 2D et 3D, premier ordre | [I] | B, C (PyNite, dont trois bâtiments entiers) |
| Second ordre P-Δ et P-δ, charge critique αcr, modes propres | [I] | B, C |
| Déformation d'effort tranchant (Timoshenko) | [I] | B |
| Appuis élastiques, tassements d'appui | [I] linéaires | B |
| Liaisons semi-rigides | [P] raideur linéaire, saisie par vous **ou calculée à partir de l'assemblage** | B |
| Barres en traction seule, températures, excentricités | [I] | B |
| Plaques | [P] calculées à part, sans lien avec les barres | B |
| Gauchissement et torsion gênée, sections variables, grandes rotations, plasticité, contact, appuis non linéaires, coques, analyse temporelle, flambement local par éléments finis | [N] | |

## Actions et normes

| Fonction | | Preuve |
|---|---|---|
| EN 1990, combinaisons (6.10) et ELS | [I] | B |
| EN 1991-1-3 neige, EN 1991-1-4 vent | [P] bâtiments fermés courants ; voir les limites plus bas | B, C |
| EN 1993-1-1, barres | [P] sections courantes | B, C (JRC, SOFiSTiK, ECCS) |
| EN 1993-1-8, assemblages | [P] dix types, dont **la pose d'une barre sur la semelle de son support** | B, C selon le type |
| EN 1992-4, tiges à tête dans le béton | [P] béton non armé pour l'effort, massif à saisir | C (trois exemples publiés) |
| **Rigidité des assemblages, courbe moment-rotation, classement** (EN 1993-1-8, 5.2 et 6.3) | [P] encastrements et continuités par platine, pieds, barres soudées, sur profilés en I ou H | B, C (Weynand et Jaspart, SCIA) |
| **EN 1997-1, semelles isolées et massifs** : portance, glissement, renversement, soulèvement, excentricité, tassement élastique | [P] sol homogène, terrain horizontal, approches 2 et 3. Aucune valeur de sol n'est supposée | B, C (Dlubal, SkyCiv) |
| **EN 1992-1-1, semelles et fûts** : flexion, effort tranchant, poinçonnement, ancrage des barres, dispositions | [P] section rectangulaire, sans étriers dans la semelle | B, C (SkyCiv) pour la flexion, l'effort tranchant et l'armature minimale |
| Annexes nationales | [P] coefficients réglables et tracés ; aucune annexe n'est fournie | A |
| **EN 1998-1, forces latérales** | [P] acier peu dissipatif (DCL, q de 1 à 2), bâtiments réguliers ; effort à la base contrôlé par la réponse modale (CQC) ; combinaisons (6.12b) | B, C (exemple du JRC) |
| Incendie, fatigue, zones dissipatives sismiques, AISC, ASCE, CSA, AS, IS, CM66, NV65 | [N] | |

## Conception, détail et fabrication

| Fonction | | Preuve |
|---|---|---|
| Conception automatique de bâtiments à portiques ou fermes, variantes, optimisation | [P] halls ; ni croupes, ni débords, ni structures spéciales | A, B |
| Efforts de stabilisation et justification des maintiens | [P] sauf butons de membrure inférieure | B |
| **Bracons** : créés, dimensionnés, vérifiés, comptés, dessinés | [P] cornière à un boulon ; leur raideur n'entre pas dans l'analyse d'ensemble | B |
| **Dimensionnement des fondations, plans de coffrage et de ferraillage** | [P] semelles isolées et massifs | A, B |
| Combinaisons recherchées pour chaque assemblage **et chaque appui fondé**, refaites quand le modèle change | [I] | A, contre-épreuve exhaustive |
| Longrines, pieux, radiers | [N] | |
| Dessin 2D, import DXF, DWG, PDF, images | [I] | A, C |
| Maquette 3D, STEP, IFC2x3 et IFC4 | [I] | C (IfcOpenShell) |
| Plans, nomenclatures, débit | [I] | A |
| Fichiers de fabrication DSTV (NC1) | [P] plats percés, profilés en I, tubes et barres droites non percés. Jamais essayés sur une machine | A |
| Grugeages, marquage, cordons dans les fichiers NC1, imbrication des plats | [N] | |

## Logiciel

| Fonction | | Preuve |
|---|---|---|
| Projets, révisions, sauvegardes, rapports PDF et Excel | [I] | A |
| Qualification du projet : ce qui est vérifié, ce qui échoue, ce qui manque, dans l'explorateur et les rapports | [I] | A |
| Moteurs de vos classeurs, intégrés par vous | [I] bibliothèque vide à l'installation | A, données fictives |
| Accord demandé avant d'exécuter un programme importé | [I] | A |
| Calcul réparti sur plusieurs processeurs | [I] | A |
| **Programmes externes isolés** : conteneur d'application et objet travail de Windows. Ni réseau, ni documents, ni registre ; mémoire, processus et durée bornés. Sans isolement possible, le programme n'est pas lancé | [P] programmes exécutables seulement | B, programme hostile essayé sous Windows |
| Isolement des modules Python et C++ intégrés par vous, et d'Excel : ils tournent avec vos droits | [N] | |
| Signature de l'installateur, chiffrement des moteurs | [N] | |

## Implémenté, mais jamais essayé dans les conditions réelles

| Fonction | Ce qui manque |
|---|---|
| Exécution d'un classeur par **Excel** | Excel est absent des machines d'essai. Le même mécanisme est essayé avec LibreOffice |
| **Vos classeurs** | Aucun ne sera transmis. Seul votre poste peut le dire |
| **Windows 10** | Aucune machine d'essai disponible. L'installateur n'emploie rien qui lui soit étranger, mais ce n'est pas une preuve |
| **Windows 11 sur processeur Intel ou AMD** | Essayé sur un vrai Windows 11 de bureau, à processeur ARM, qui exécute le logiciel par émulation ; et sur Windows Server 2025 à processeur AMD |
| Affichage 3D par la **carte graphique d'un PC** | Essayé en rendu logiciel |
| Fichiers **NC1** sur une machine de perçage ou de découpe | Format reconstitué d'après des fichiers publics ; essayez d'abord une pièce sans valeur |
| Écriture **DWG** | Demande ODA File Converter. Jamais essayée avec lui |

## Limites dans les fonctions disponibles

| Domaine | Non traité |
|---|---|
| Conception | Structures spéciales (courbes, tours, passerelles), croupes, débords, bâtiments accolés de hauteurs différentes, jarrets, escaliers, planchers comptés comme diaphragmes. Raideur et trous des bracons non repris dans l'analyse et les plans d'atelier |
| Dimensionnement | Le plus léger absolu n'est pas garanti. La vérification finale porte, pour chaque barre, sur les combinaisons les plus sévères parmi toutes celles analysées |
| Pont roulant | Fatigue, pression des galets sur l'âme, torsion de la poutre ; positions : milieu de travée et droit de portique |
| Vent | Débords, acrotères, effets dynamiques (hauteur de plus de 15 m), petits éléments (cpe,1). Écran « Structure » : pignons et un versant non posés, passez par « Conception » |
| Neige | Accumulation contre un obstacle, neige exceptionnelle |
| Annexes nationales | Aucune n'est fournie |
| Séisme | Composante verticale, zones dissipatives (q > 2), bâtiments irréguliers, contrôle des déplacements entre étages |
| Barres | Fatigue, incendie, rupture fragile, charges concentrées sur l'âme, sections variables |
| Assemblages | Tubes à recouvrement, gousset fendu dans un tube, boulons précontraints, gousset comprimé, encastrement sur l'âme d'un poteau, soulèvement d'une platine à tiges intérieures |
| Ancrages | Armatures d'ancrage, tiges collées, chevilles, séisme |
| Fondations | Sols stratifiés, pentes, butée, consolidation, tassements différentiels, approche 1, séisme, recouvrement des tiges avec les barres du fût, étriers de poinçonnement |
| Reprise de plans | Un texte reconnu est une lecture à vérifier, jamais une cote. Dans un DWG : solides 3D, tableaux, repères multiples et objets métier non repris, et signalés |
| Maquette | Grugeages et coupes en gueule de loup |
| **Conception automatique** | Le montant de faîtage d'une ferme demande une coupe en V, non représentée : un couple par ferme, compté et annoncé (D21). Aucun jeu de montage n'est contrôlé. **Les plans de fabrication restent à relire avant tout usage** |
| Conception automatique, effets non comptés | Décalage des cornières par rapport à leur axe (15 à 25 mm environ) ; flexion locale de la semelle de panne sous un bracon ; moment Mz d'un pied de poteau, annoncé non vérifié ; appui d'un jambage de long pan, ramené à la ligne des poteaux. La sablière reste dans l'axe du poteau alors que les lisses sont dehors : le haut du bardage demande une costière, non étudiée |

Ces points apparaissent « non traité », « incomplet » ou en note, jamais « satisfait ».

## Non réalisé, et pourquoi

| Fonction | Raison |
|---|---|
| **Moteurs métier** | Ils viennent de vos classeurs, intégrés par vous. La bibliothèque est vide à l'installation |
| **CM66 et NV65** | Je ne dispose pas du texte de ces règles ; leurs formules ne seront pas écrites de mémoire. L'emplacement est prévu et refuse tout calcul |
| **Fatigue, incendie** | Emplacements prévus dans l'architecture, sans aucun calcul. L'écran « Hypothèses », bouton **Référentiels**, le dit |
| **Signature de l'installateur** | Certificat payant, à votre nom. Sans elle, Windows affiche un avertissement |
| **Interface en C++** | L'interface est en Python avec Qt 6 ; géométrie, matrices et rendu passent par du code compilé. Aucune mesure ne justifie une réécriture |
| **Chiffrement du dossier des moteurs** | Protégez la session Windows et le disque (BitLocker) |

## Essais réalisés

Le détail et les chiffres de chaque passage sont dans le [journal](JOURNAL.md), la [revue de la 0.12.0](REVUE_0.12.0.md) et l'[audit révisé 0.12.1](AUDIT_0.12.1.md) ; les défauts corrigés, dans le [registre](REGISTRE_CORRECTIONS.md). Toutes les données d'essai sont fictives.

## Avant tout usage professionnel

Une revue indépendante par un ingénieur structure qualifié est nécessaire. La conception automatique propose ; elle ne valide pas. La concordance avec un classeur ne prouve pas la conformité
réglementaire, et un contrôle satisfait ne vaut que pour ce qu'il contrôle.
