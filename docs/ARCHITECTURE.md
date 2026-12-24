# Architecture cible et choix techniques (V3)

## Noyaux

| Noyau | Paquet | Dépend de | État |
|---|---|---|---|
| Domaine (unités, statuts, erreurs) | `domaine` | — | En place |
| Modèle de structure : points, barres, liaisons, appuis | `structure.modele` | domaine | 0.2.0 |
| Charges, cas, combinaisons | `structure.modele`, `structure.combinaisons` | domaine | 0.2.0 |
| Modèle analytique : nœuds, tronçons, correspondances | `structure.analytique` | modèle | 0.2.0 |
| Solveur | `structure.solveur` | analytique, NumPy, SciPy | 0.2.0 : linéaire 2D et 3D |
| Moteurs métier | `moteurs` | domaine | En place, nombre illimité depuis 0.2.0 |
| Dispatcher et calculs | `repartition`, `calculs` | moteurs, structure | En place |
| CAO 2D | `cao` | géométrie | À faire |
| Solides 3D | `solides` | Open CASCADE | À faire |
| BIM | `plans.ifc`, `bim` | modèle, IfcOpenShell | Partiel |
| Normes et vérifications | `normes` | analyse, sections | À faire |
| Assemblages | `assemblages` | solides, normes | À faire |
| Plans d'exécution | `mise_en_plan` | cao, solides | À faire |
| Projets, stockage, sauvegardes, rapports | `donnees`, `rapports` | tous | En place |
| Interface | `interface` | services uniquement | En place |

Règles, contrôlées par un test : aucun service n'importe Qt ; le solveur ne connaît ni la base, ni les projets, ni les normes ; le modèle géométrique et le modèle
analytique sont deux objets distincts, liés par une table de correspondance.

## Langage : Python et Qt 6, C++ là où une mesure le justifie

L'application utilise déjà Qt 6 (par PySide6), donc la même bibliothèque qu'en C++. Les calculs lourds passent par du code compilé (SciPy, plus tard Open CASCADE et VTK).
Un module C++ sera ajouté si une mesure montre une lenteur que Python ne peut pas corriger. Les mesures figurent dans [PERFORMANCES.md](PERFORMANCES.md).

## Solveur : développé, et comparé à un outil indépendant

| Solution | Licence | Décision |
|---|---|---|
| OpenSees, OpenSeesPy | Redistribution commerciale soumise à une licence de l'université de Berkeley | **Écartée** : compromettrait la distribution |
| anaStruct | GPL-3.0 | **Écartée** : imposerait la GPL au logiciel |
| PyNite | MIT | Fiable et ouverte. Utilisée comme **référence indépendante dans les tests**. Candidate pour le second ordre et les plaques |
| Solveur interne | — | **Retenu pour le linéaire** : méthode des déplacements, environ 400 lignes. Permet de nommer la barre ou le nœud fautif, de garder les unités et l'origine de chaque valeur |

## Licences des composants

| Composant | Version | Licence | Livré | Obligation |
|---|---|---|---|---|
| Python | 3.13 | PSF | Oui | Mention |
| Qt / PySide6 Essentials | 6.8 | LGPL-3.0 | Oui | Mention, bibliothèques remplaçables (fichiers séparés) |
| NumPy, SciPy | 2.x, 1.x | BSD-3 | Oui | Mention |
| SQLAlchemy, Pydantic, openpyxl, ezdxf | — | MIT | Oui | Mention |
| Pint, ReportLab | — | BSD | Oui | Mention |
| pypdfium2 / PDFium | — | Apache-2.0, BSD-3 | Oui | Mention |
| DejaVu (polices) | — | Licence libre DejaVu | Oui | Mention |
| Open CASCADE (par cadquery-ocp) | 8.0 | LGPL-2.1 avec exception | Non, étudié | Mention visible, bibliothèques remplaçables |
| VTK | 9.x | BSD-3 | Non, étudié | Mention |
| IfcOpenShell | 0.9 | LGPL-3.0 ou ultérieure | Non | Mention, bibliothèques remplaçables |
| PyNite | 3.x | MIT | Non, tests seulement | — |
| PyInstaller | 6.x | GPL-2.0 avec exception pour les programmes produits | Outil | Aucune sur le logiciel produit |
| NSIS | 3.x | zlib | Outil | — |

Cette lecture des licences n'est pas un avis juridique. À faire vérifier avant une vente.

Sources : [licence OpenSees](https://openseesdocumentation.readthedocs.io/en/latest/developer/license.html),
[FAQ Open CASCADE](https://dev.opencascade.org/resources/faq), fiches PyPI des composants.

## Visualisation

- **0.2.0** : vue 3D filaire dessinée par Qt, sans carte graphique. Suffisante pour les axes, les charges, les diagrammes et la déformée, et utilisable en bureau à distance.
- **Solides** : VTK et Open CASCADE, à ajouter avec le noyau 3D. Coût mesuré : environ 130 Mo de paquets en plus.
