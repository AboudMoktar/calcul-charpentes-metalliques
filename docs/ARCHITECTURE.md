# Architecture cible et choix techniques (V3)

## Noyaux

| Noyau | Paquet | Dépend de |
|---|---|---|
| Domaine : unités, statuts, erreurs, qualification | `domaine` | — |
| Modèle géométrique : points, barres, liaisons, appuis, charges, assemblages | `structure.modele`, `generateurs`, `transformations`, `climat`, `combinaisons` | domaine |
| Modèle analytique : nœuds, tronçons, correspondances | `structure.analytique` | modèle |
| Solveurs : barres, plaques | `structure.solveur`, `plaques` | analytique, NumPy, SciPy |
| Sections et profilés | `sections` | domaine |
| Normes : barres, assemblages, neige et vent, déversement | `normes` | domaine, sections |
| Vérification, assemblages, stabilisation, choix des combinaisons, bilan de projet, optimisation | `structure.verification`, `assemblages`, `stabilisation`, `selection`, `bilan`, `optimisation` | résultats, normes |
| Charges de surface, descente de charges, dépendances des résultats | `structure.surfaces`, `descente`, `dependances` | modèle, résultats |
| Enchaînement : étapes, propositions, visas, passages inscrits | `automatisation` | services de structure, projets et rapports |
| Conception : programme, bâtiment, charges, dimensionnement, assemblages, variantes | `conception` | structure, normes, sections |
| Moteurs métier | `moteurs` | domaine |
| Répartition et calculs | `repartition`, `calculs` | moteurs, structure |
| CAO 2D | `cao` | ezdxf |
| Maquette : pièces, solides, IFC, STEP, NC1, nomenclature, plans | `detail` | modèle, sections, cao, Open CASCADE |
| Import de plans, DWG, textes reconnus | `plans` | cao, PDFium, ezdwg, ONNX Runtime |
| Projets, stockage, sauvegardes, rapports | `donnees`, `rapports` | tous |
| Interface | `interface` | services uniquement |

Règles, contrôlées par un test : aucun service n'importe Qt ; le solveur ne connaît ni la base, ni les projets, ni les normes ; le modèle géométrique et le modèle
analytique sont deux objets distincts, liés par une table de correspondance.

## Un seul modèle, et ce qui en dépend

Le modèle de structure est la seule donnée saisie. Tout le reste en découle et peut être refait.

- **Empreintes.** Chaque résultat porte l'empreinte du modèle, moins ce qu'il ne lit pas (`structure.dependances`). On retire ce dont on est sûr, jamais l'inverse : un champ nouveau périme tout, par défaut. Un essai fait lire à chaque calcul un modèle espion, et échoue si un champ lu était retiré.
- **Charges de surface.** Jamais enregistrées sur les barres : reportées à chaque lecture (`charges_effectives`). Déplacer une solive suffit.
- **Passages.** Table `etapes_faites`, protégée par des déclencheurs : ni modification, ni suppression à la main. Elle garde la date, l'auteur, la version, la durée et le résultat.
- **Trois niveaux.** A, fait sans demander. B, proposé : le modèle ne change que si vous acceptez. C, visa d'une personne nommée.
- **Doubles comptages** (`structure.doublons`) : chaque charge porte sa désignation, son document et ce qui l'a créée. Ces étiquettes n'entrent dans aucune empreinte de calcul : nommer une charge ne périme rien. Une réponse de l'utilisateur est liée au contenu des deux charges.
- **Combinaisons** (`structure.combinaisons`, `zones`, `explication`) : les groupes disent quels cas vont ensemble ; l'explication refait chaque coefficient et signale ce qu'elle ne retrouve pas.
- **Bâtiment à étages** (`structure.etages`) : les données saisies sont gardées dans le modèle (`batiment`) pour rouvrir l'assistant ; aucun calcul ne les lit. Le modèle généré est un modèle ordinaire : aucun calcul ne sait d'où il vient. `controler_donnees` refuse, `generer` pose, `preparer` ajoute défauts d'aplomb et combinaisons. Une autre famille d'ouvrages reprendrait ce découpage.
- **Équipements** (`structure.equipements`, `structure.ponts`) : un équipement est une donnée du modèle, et ses charges sont des cas et des charges ordinaires, marqués de leur source. Aucun moteur ne sait qu'un pont existe. L'empreinte de l'équipement couvre ses données, ses appuis et ses charges : si l'un change, l'analyse est bloquée jusqu'à une nouvelle génération.
- **Variantes** (`structure.variantes`) : gardées par leur définition, non par leur modèle. Le modèle est refait, et le résultat porte l'empreinte du modèle, des catalogues, du solveur et du logiciel.
- **Gros résultats** (`structure.gros_resultats`) : au-delà de 200 Mo, les états des combinaisons vont au fur et à mesure dans quatre fichiers, en nombres à virgule flottante de 64 bits, sans arrondi ni compression. Ils sont lus par adressage ; les processus de calcul lisent les mêmes, sans copie. La base garde la révision, les combinaisons, les hypothèses et l'empreinte de chaque fichier, contrôlée à l'ouverture. Un fichier perdu ou changé rend l'analyse « absente », jamais fausse.
- **Base au schéma 8.** Une version antérieure à la 0.23.0 ne peut plus l'ouvrir. Une sauvegarde est faite avant la mise à niveau.

## Langage : Python et Qt 6, C++ là où une mesure le justifie

L'application utilise déjà Qt 6 (par PySide6), donc la même bibliothèque qu'en C++. Les calculs lourds passent par du code compilé (SciPy, Open CASCADE, PDFium, OpenGL).
Un module C++ sera ajouté si une mesure montre une lenteur que Python ne peut pas corriger. Les mesures figurent dans [PERFORMANCES.md](PERFORMANCES.md).

## Solveur : développé, et comparé à un outil indépendant

| Solution | Licence | Décision |
|---|---|---|
| OpenSees, OpenSeesPy | Redistribution commerciale soumise à une licence de l'université de Berkeley | **Écartée** : compromettrait la distribution |
| anaStruct | GPL-3.0 | **Écartée** : imposerait la GPL au logiciel |
| PyNite | MIT | Fiable et ouverte. Utilisée comme **référence indépendante dans les tests** |
| Solveur interne | — | **Retenu** : méthode des déplacements, second ordre, modes, plaques. Permet de nommer la barre ou le nœud fautif, de garder les unités et l'origine de chaque valeur |

## Licences des composants

| Composant | Version | Licence | Livré | Obligation |
|---|---|---|---|---|
| Python | 3.13 | PSF | Oui | Mention |
| Qt / PySide6 Essentials | 6.8 | LGPL-3.0 | Oui | Mention, bibliothèques remplaçables (fichiers séparés) |
| NumPy, SciPy | 2.x, 1.x | BSD-3 | Oui | Mention |
| SQLAlchemy, Pydantic, openpyxl, ezdxf | — | MIT | Oui | Mention |
| Pint, ReportLab | — | BSD | Oui | Mention |
| pypdfium2 / PDFium | — | Apache-2.0, BSD-3 | Oui | Mention |
| ezdwg | 0.24 | MIT | Oui | Mention |
| ONNX Runtime | 1.32 | MIT | Oui | Mention |
| Modèles PP-OCRv6 de PaddleOCR, tirés de RapidOCR | — | Apache-2.0 | Oui | Mention, texte joint |
| LibreDWG | — | GPL-3.0 | Non, écarté : imposerait la GPL | — |
| DejaVu (polices) | — | Licence libre DejaVu | Oui | Mention |
| Open CASCADE (par cadquery-ocp-novtk) | 8.0 | LGPL-2.1 avec exception ; Apache-2.0 pour la liaison Python | Oui | Mention visible, bibliothèques remplaçables (fichiers séparés) |
| VTK | 9.x | BSD-3 | Non, écarté : 130 Mo pour un rendu que Qt et OpenGL assurent | — |
| IfcOpenShell | 0.9 | LGPL-3.0, mais ses paquets contiennent CGAL, en partie sous GPL | Non, tests seulement | — |
| PyNite | 3.x | MIT | Non, tests seulement | — |
| PyInstaller | 6.x | GPL-2.0 avec exception pour les programmes produits | Outil | Aucune sur le logiciel produit |
| NSIS | 3.x | zlib | Outil | — |

Cette lecture des licences n'est pas un avis juridique. À faire vérifier avant une vente.

Sources : [licence OpenSees](https://openseesdocumentation.readthedocs.io/en/latest/developer/license.html),
[FAQ Open CASCADE](https://dev.opencascade.org/resources/faq), fiches PyPI des composants.

## Visualisation et géométrie

- Vue filaire dessinée par Qt : axes, charges, diagrammes, déformée. Elle marche partout, y compris en bureau à distance.
- Maquette en solides : OpenGL hors écran, avec repli logiciel de Qt. Les triangles sont produits par notre propre code, à partir du contour exact.
- Open CASCADE sert aux opérations qui exigent de vrais solides : volumes, interférences, vues cachées des plans, STEP.

## IFC : lu et écrit par notre code

IfcOpenShell est la référence, mais sa distribution entraîne des composants sous GPL. Le logiciel lit et écrit lui-même le sous-ensemble utile de l'IFC2x3 et de l'IFC4. IfcOpenShell contrôle nos fichiers
dans les essais : schéma, règles et géométrie.

## Choix qui protègent la confidentialité

- Une image citée par un dessin reçu n'est lue que si elle se trouve à côté de lui. Un chemin réseau écrit dans un DXF ferait sinon contacter un serveur inconnu.
- Aucun composant n'est téléchargé à l'exécution, et toute connexion est refusée dans le processus Python.
