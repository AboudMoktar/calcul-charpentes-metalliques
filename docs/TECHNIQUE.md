# Documentation technique

## Principes

- L'interface (`interface/`) ne contient aucune formule. Elle appelle `Noyau`, qui assemble les services et fonctionne sans elle.
- Le logiciel ne connaît des moteurs que leur contrat (`moteurs/contrat.py`).
- Rien n'est supposé : une donnée absente, une fonction inconnue ou un domaine dépassé arrêtent le calcul avec un message.

```
src/charpente/
  domaine/       statuts, unités (Pint), erreurs
  structure/     modèle, contrôles, analyse, plaques, vérifications, assemblages, neige et vent, optimisation
  normes/        EN 1993-1-1, EN 1993-1-8, EN 1991-1-3 et 1-4, moment critique de déversement
  sections/      géométrie exacte des sections, bibliothèque de profilés et d'aciers
  detail/        pièces, maillage, solides, IFC, STEP, nomenclature, plans d'exécution
  cao/           document DXF, géométrie, commandes, symboles de charpente, tracé PDF
  plans/         import DXF, PDF, images, DWG (lu directement, écrit par ODA File Converter), IFC
  moteurs/       contrat, registre sans limite, interpréteur Excel, exécution par tableur, paquet, concordance, fiche
  repartition/   dispatcher, dépendances
  calculs/       exécution, historique, comparaison de profilés
  donnees/       SQLite, projets, catalogues, sauvegardes, journal
  rapports/      PDF, Excel, CSV
  securite/      verrou réseau
  interface/     PySide6
  essai.py       contrôle d'une installation
```

Unités internes : modèle de structure en m, kN, kN.m ; normes, détail et dessins en mm, N, MPa. Repère : Z vertical, N > 0 en traction, My > 0 tend la face inférieure.

## Moteurs

Un paquet moteur (`moteurs/M0005/1/moteur.json`) contient les cellules nécessaires aux sorties choisies, formules reprises telles quelles, et les
liaisons. `formules.py` les évalue sans Excel. Règles reproduites : priorité du moins unaire (`-2^2 = 4`), comparaison sur 15 chiffres,
arrondis commerciaux, intersection implicite, formules matricielles, conversions de texte, écriture française ou anglaise des nombres dans les textes.

- Chaque paquet a une empreinte SHA-256, revérifiée avant chaque calcul. Toute modification sur le disque place le moteur en « Erreur ».
- « Validé » exige : au moins 3 cas distincts, aucun écart au-delà de 0,01 %, un nom et un fondement.
- Une nouvelle version repart toujours à « Intégré ». Un moteur validé dont la concordance échoue perd sa validation.

Pour ajouter une fonction Excel : décorateur `@_f("NOM")` dans `formules.py`, un cas dans `tests/test_formules.py` (comparé à LibreOffice).

## Calcul

`ServiceCalculs.calculer` : contrôle des données validées, contrôle d'intégrité des moteurs, plan du dispatcher, exécution dans l'ordre des dépendances,
enregistrement. Un calcul est refusé s'il mêle des règles de familles différentes (Eurocodes et CM66/NV65).

Les résultats sont figés par des déclencheurs SQLite (`executions_figees`, `executions_conservees`). La validation humaine est une ligne séparée. L'état
« à jour » se déduit en reconstituant la demande et en comparant son empreinte.

## Structure

`ModeleStructure` (Pydantic, unités fixes) est la pièce physique. `analytique.construire` en déduit nœuds et tronçons : une barre est découpée aux points qu'elle traverse et aux
discontinuités de charge. `solveur.resoudre` ne reçoit que ce modèle analytique. `ResultatAnalyse` stocke les cas (déplacements, réactions, efforts d'extrémité) sans arrondi ; les
combinaisons sont obtenues par superposition à la lecture.

Refus plutôt que résultat douteux : `Instabilite` si la matrice est singulière (conditionnement réciproque < 1e-12) ou si l'équilibre global dépasse 1e-6. Voir
[la validation](VALIDATION_SOLVEUR.md).

**Qualification.** `domaine/qualification.py` porte la seule règle : `completer` ajoute « non vérifié » pour chaque contrôle obligatoire que le calcul n'a pas rendu, `etat_global` interdit de conclure s'il en reste un, et
`Methode` dit ce qui prouve chaque méthode. « Validé dans son périmètre » exige le nom d'un valideur. `structure/bilan.py` étend la règle au projet entier.

**Combinaisons.** `structure/selection.py` garde celles qui peuvent gouverner une barre ou un assemblage, et inscrit dans le modèle l'empreinte de ce qui les a produites. `ServiceStructure.analyser` les refait si elle a changé.

**Interruption.** `analyser(..., progres)` appelle `progres(fait, total)` entre deux combinaisons ; une exception `Interrompu` y arrête tout, avant l'enregistrement. Pas de reprise au milieu : l'analyse repart du début.

**Grands modèles.** Recherches dans l'espace par arbres (`analytique._Nuage`), rang gardé des objets du modèle (`ModeleStructure._objet`), lectures groupées des résultats (`fleches_groupees`, `valeurs_extremes`, `contraintes`), tableaux virtuels (`interface/composants.py`). Mesures : `outils/validation/performances.py`.

**Calcul réparti.** `parallele.repartir` partage le second ordre et la vérification des barres entre processus (`spawn`). Une erreur de démarrage ramène au calcul sur place. `CHARPENTECALC_PROCESSUS=1` l'interdit.

Au second ordre, avec des barres en traction seule ou une charge critique demandée, chaque combinaison est résolue séparément, sans superposition.

Une vérification rend une liste de `Controle` : code, article, taux, formule, valeurs, combinaison. Un taux absent signifie « non traité » et interdit l'état « satisfait ». Pour ajouter un type
d'assemblage : le calcul dans `normes/ec3_assemblages.py`, ses cotes et sa proposition dans `structure/assemblages.py`, sa géométrie dans `detail/pieces.py` (méthode `_<type>`). L'écran, la
maquette, les plans, les nomenclatures et les rapports suivent.

Barres en traction seule au premier ordre : `nonlineaire.premier_ordre` factorise chaque état tendu ou détendu une seule fois, pour toutes les combinaisons.

## Conception

| Module de `conception` | Rôle |
|---|---|
| `programme` | Données saisies, contrôles de cohérence, rôles des barres (nature, préfixe, familles) |
| `batiment` | Programme → `ModeleStructure`. Déterministe ; `Barre.groupe` porte le rôle. Rend aussi les surfaces porteuses |
| `charges` | Permanentes, entretien, plancher, neige, vent sur toutes les faces, pont roulant |
| `dimensionnement` | Boucle de choix des profilés, critères d'ensemble (déplacement en tête, αcr), contrôle complet |
| `attaches` | Type d'assemblage de chaque bout, recherche des cotes parmi des dispositions courantes |
| `atelier` | Enchaîne profilés et assemblages, renforce un profilé quand un assemblage ne passe pas, compare les variantes |

Le contrôle complet analyse toutes les combinaisons par lots, garde pour chaque barre celles qui rendent maximal l'un de neuf indicateurs, puis vérifie toutes les barres sous toutes les combinaisons gardées.
Un essai le compare au calcul exhaustif. Le défaut d'aplomb passe par des cas « X_AX » et « X_AY » que `combinaisons.generer` accompagne d'office.

Pour ajouter un type d'ouvrage : son tracé dans `batiment`, ses charges dans `charges`, un rôle dans `programme.ROLES`, et l'assemblage de ses bouts dans `attaches._choisir_types`.

## Référentiels

`normes/referentiels.py` tient la liste des domaines réglementaires et de leur statut. Un futur module (fatigue, feu, séisme, ancrages, CM66, NV65) s'y branche par `Domaine.calcul` ; sans lui, `calculer`
refuse. `Annexe` porte les paramètres nationaux du projet, dans `ModeleStructure.annexe`.

## Maquette et plans

`modele_detail` transforme le modèle et ses assemblages en `Piece` : contour exact, coupes, perçages, position. Tout en découle : triangles pour l'écran, solides Open CASCADE, IFC, STEP, repères,
nomenclature, plans. Deux pièces de même forme, retournées ou non, portent le même repère ; une pièce miroir en porte un autre.

## Lecture de plans

`plans/dwg.py` lit le DWG par ezdwg, puis rétablit l'unité. `plans/ocr.py` repère et lit les textes avec deux modèles PaddleOCR exécutés par ONNX Runtime ; sa télémétrie Windows est coupée avant tout usage.
Les modèles viennent du paquet `rapidocr`, installé sans ses dépendances (`packaging/requirements-modeles.txt`) ; seuls les deux fichiers `.onnx` sont livrés.

## Dessin 2D

`cao.document.Dessin` enveloppe un document ezdxf. Une commande est un générateur Python qui demande un point, un objet ou une valeur (`cao/commandes.py`, décorateur `@outil`). La même commande sert
à la souris, au clavier et dans les essais. L'annulation garde les entités retirées et ajoutées, sans limite.

L'interface abstraite `AnalyseGlobale` de la 0.1.0, vide, est remplacée par `ServiceStructure`. Une structure hyperstatique sans analyse à jour reste signalée.

## Données

SQLite en mode WAL, `synchronous=FULL`, clés étrangères actives, schéma versionné (`PRAGMA user_version`). Pour une migration : augmenter
`VERSION_SCHEMA`, ajouter les instructions dans `MIGRATIONS`. Une sauvegarde est faite avant. La migration 1 → 2 est testée sur une base produite par la vraie version 0.1.0 (`tests/donnees_0_1_0`).

Une sauvegarde contient un manifeste d'empreintes, vérifié à la création et avant restauration.

## Confidentialité

| Mesure | Où |
|---|---|
| Connexions refusées dans tout le processus Python | `securite/reseau.py`, actif avant tout autre chargement |
| Aucun module réseau importé ni livré | `tests/test_confidentialite.py`, exclusions de `packaging/CalculCharpentes.spec` |
| Aucune formule dans journaux, exports, rapports et sauvegardes courantes | `tests/test_confidentialite.py`, `tests/test_donnees.py` |
| Aucun classeur ni base dans Git | `.gitignore`, `outils/git-hooks/pre-commit`, test dédié |

Le verrou agit au niveau de Python : il complète un pare-feu, il ne le remplace pas. Le dossier `moteurs` n'est pas chiffré.

## Choix qui s'écartent du cahier des charges

| Prévu | Retenu | Raison |
|---|---|---|
| PyMuPDF | pypdfium2 | PyMuPDF est sous licence AGPL, contraignante pour un logiciel non publié |
| SciPy | Inclus depuis 0.2.0 | Matrices creuses du solveur |
| C++ et Qt 6 | Python et Qt 6 | Voir [l'architecture](ARCHITECTURE.md) |
| Réécriture des formules en Python | Interpréteur local | Le développeur ne voit jamais les classeurs ; une réécriture serait invérifiable |
| Dernière version de Qt | PySide6 6.8 (support long) | Compatibilité Windows 10 |
| IfcOpenShell livré | Code interne, contrôlé par IfcOpenShell dans les essais | Composants sous GPL dans sa distribution |
| VTK | OpenGL par Qt | Taille |

## Construire l'installateur

Sous Windows avec Python 3.13 et NSIS : `pip install -r packaging/requirements-windows.txt`, `pip install --no-deps -r packaging/requirements-modeles.txt`, puis `python packaging/construire.py`. Le script lance les tests, crée
l'exécutable, exécute son contrôle `--essai`, puis produit `packaging/sortie/CalculCharpentes-<version>-installation.exe`.

GitHub Actions fait la même chose sur `windows-latest` à chaque envoi sur `main`, `v3/**`, `v4/**` ou `v5/composants*`, ou à la demande sur une autre branche, puis installe, contrôle, met à jour et désinstalle le logiciel
(`packaging/essai_installation.py`). L'installateur est un artefact du workflow.

Pour publier une version : modifier `__version__` dans `src/charpente/__init__.py`, compléter `docs/ETAT.md`, construire, essayer sur un poste.
