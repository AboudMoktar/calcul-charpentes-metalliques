# Présentation du logiciel

**Calcul Charpentes Métalliques**, version 0.17.1 candidate. Ce document ne cite comme disponible que ce qui existe dans le code livré. L'état et la preuve de chaque fonction sont dans la matrice de maturité (11), les réserves dans les limites (06).

## Finalité

Un logiciel Windows, local, pour modéliser une ossature en acier, l'analyser, en vérifier barres et assemblages selon les Eurocodes, et produire maquette, plans, nomenclatures et note de calcul. Il propose aussi des halls complets par conception automatique.

**Usage admis aujourd'hui : l'évaluation.** Il n'est ni certifié, ni validé.

## Organisation générale

| Écran | Rôle |
|---|---|
| Projets, Hypothèses | Projets, révisions, normes retenues, coefficients nationaux |
| Conception | Halls à portiques ou à fermes proposés par le logiciel |
| Structure | Modélisation, charges, combinaisons, analyse, résultats |
| Vérification EC3, Assemblages, Fondations | Contrôles, article par article |
| Maquette 3D, Plans d'exécution, Dessin 2D | Pièces, interférences, plans, fabrication |
| Optimisation, Plaques | Réduction de masse ; plaque isolée |
| Rapports | Note de calcul et tableaux |
| Moteurs de calcul | Vos propres classeurs, intégrés par vous. **Bibliothèque vide à l'installation** |

## Architecture technique

| Couche | Contenu |
|---|---|
| Interface | Python 3.13, Qt 6. N'appelle que des services ; aucune formule |
| Services | Projets, structure, vérifications, rapports |
| Normes | Règles par norme, sans lien avec l'interface |
| Solveur | Développé pour ce logiciel : méthode des déplacements, matrices creuses (NumPy, SciPy) |
| Géométrie | Open CASCADE pour les solides, les interférences et le STEP |
| Données | Base SQLite sur le poste ; chaque enregistrement est une révision |

Le code compte 148 modules. Un essai interdit au solveur de connaître la base, les projets ou les normes.

## Modélisation

- Structures planes et spatiales, barres droites de section constante.
- Points, barres continues sur plusieurs points, appuis bloqués ou élastiques, tassements.
- Liaisons rigides, articulées ou semi-rigides (raideur linéaire).
- Excentricités, barres travaillant en traction seule.
- Générateurs : portiques, poutre continue, ferme (Pratt, Howe, Warren), neige, vent, séisme.
- 773 profilés européens : IPE, IPN, HEA, HEB, HEM, HD, HL, UPE, UPN, cornières, tubes ronds, carrés et rectangulaires. Section calculée à partir de vos dimensions.
- Aciers S235, S275, S355, S450.

## Analyse

| Méthode | Remarque |
|---|---|
| Premier ordre, linéaire | |
| Second ordre, P-Δ et P-δ | Petites rotations ; sans couplage avec la torsion |
| Défaut d'aplomb | Forces équivalentes |
| Charge critique αcr | Valeurs propres |
| Modes propres | Masses des barres et des cas choisis |
| Déformation d'effort tranchant | Sur option |
| Séisme, forces latérales | Bâtiment régulier, q de 1 à 2 |

**Absents** : défaut en arc des barres, gauchissement, grandes rotations, plasticité, contact, analyse temporelle, coques liées aux barres.

## Dimensionnement

Chaque contrôle montre sa clause, sa formule, ses valeurs et la combinaison déterminante. Un contrôle nécessaire qui manque donne « Incomplet ».

- **Barres** : classe de section, traction, compression, flexion, tranchant, torsion, flambement, déversement, interactions de l'annexe B, flèches.
- **Conception automatique** : choix des profilés, assemblages et fondations d'un hall, puis vérification complète.
- **Fondations** : semelles isolées et massifs.

## Assemblages

| Type | Domaine |
|---|---|
| Plat d'âme ; platine articulée | Tranchant |
| Encastrement et joint de continuité par platine | My ; **deux moments : hors norme, « Partiel »** |
| Pied de poteau, avec ancrage | I et H ; **deux moments : hors norme, « Partiel »** |
| Gousset boulonné | Traction ; compression sans voilement du gousset |
| Pose sur semelle, bracon | Pannes, lisses |
| Barre soudée, éclissage | **Aucune comparaison extérieure** |
| Nœud de tubes | T, Y, K avec écart |

## Normes effectivement programmées

Éditions de **première génération**, coefficients recommandés. Aucun texte de norme n'est livré.

| Norme | Édition | Emploi |
|---|---|---|
| EN 1990 | 2002 | Combinaisons (6.10), ELS |
| EN 1991-1-3 | 2003 | Neige, un ou deux versants |
| EN 1991-1-4 | 2005 | Vent, bâtiment fermé jusqu'à 15 m |
| EN 1991-3 | 2006 | Pont roulant : charges de galets saisies par vous, positions et combinaisons |
| EN 1992-1-1 | 2004 | Semelles |
| EN 1992-4 | 2018 | Tiges à tête dans le béton |
| EN 1993-1-1 | 2005, AC:2009 | Barres |
| EN 1993-1-5 | 2006, en partie | Section efficace en compression, charge sur semelle |
| EN 1993-1-8 | 2005, AC:2009 | Assemblages |
| EN 1997-1 | 2004 | Fondations, approches 2 et 3 |
| EN 1998-1 | 2004 | Forces latérales, acier peu dissipatif |

**Non programmées** : annexes nationales, incendie, fatigue, rupture fragile, CM66, NV65, AISC, seconde génération des Eurocodes. Clause par clause : annexe « Matrice normative ».

**Sources.** Une partie des règles a été écrite d'après des guides et des transcriptions publiques, non d'après l'exemplaire officiel. La matrice normative dit laquelle.

## État des fonctions

| État | Fonctions |
|---|---|
| **Opérationnelles**, essayées et comparées en partie | Analyse linéaire et second ordre, αcr, modes ; barres courantes ; assemblages courants sous My ; IFC, STEP ; plans et nomenclatures ; projets et rapports |
| **Partielles**, dans un domaine limité | Neige et vent, séisme, ancrages, fondations, cornières par une aile, conception automatique, liaisons semi-rigides |
| **Expérimentales**, hors norme ou jamais essayées en réel | Deux moments sur platine ou pied, âme sous un plat, platine prolongée, fichiers NC1, écriture DWG |
| **Absentes** | Annexes nationales, défaut en arc, fatigue, incendie, gauchissement, plasticité, sections variables, pieux, radiers |

« Opérationnelle » veut dire : programmée, essayée automatiquement et utilisable. **Cela ne veut pas dire validée.**

## Formats

| Sens | Formats | Remarque |
|---|---|---|
| Entrée, plans | DXF, DWG, PDF, PNG, JPG, TIFF, BMP | DWG : lecture directe, objets non repris listés |
| Entrée, structure | IFC | Axes des barres |
| Entrée, catalogues | XLSX, XLSM, CSV | |
| Sortie, maquette | IFC2x3, IFC4, STEP | Relus par IfcOpenShell et Open CASCADE |
| Sortie, plans | PDF, DXF | DWG : seulement avec ODA File Converter, **jamais essayé** |
| Sortie, fabrication | DSTV (NC1) | **Jamais essayé sur une machine** |
| Sortie, calculs | PDF, XLSX, CSV | |
| Échange de projet | `.ccproj` | Propre au logiciel |

## Configuration et usage hors connexion

Windows 64 bits, 8 Go de mémoire. Ni Internet, ni compte, ni droit d'administrateur. Toute connexion est refusée dans le programme ; les essais le confirment, pare-feu fermé. **Vos projets ne quittent pas votre poste.**

Interface en français seulement.
