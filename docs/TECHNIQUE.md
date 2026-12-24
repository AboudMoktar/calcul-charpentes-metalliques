# Documentation technique

## Principes

- L'interface (`interface/`) ne contient aucune formule. Elle appelle `Noyau`, qui assemble les services et fonctionne sans elle.
- Le logiciel ne connaît des moteurs que leur contrat (`moteurs/contrat.py`).
- Rien n'est supposé : une donnée absente, une fonction inconnue ou un domaine dépassé arrêtent le calcul avec un message.

```
src/charpente/
  domaine/       statuts, unités (Pint), erreurs
  structure/     modèle, contrôles, modèle analytique, solveur, résultats, générateurs
  moteurs/       contrat, registre sans limite, interpréteur Excel, analyse, paquet, concordance, fiche
  repartition/   dispatcher, dépendances
  calculs/       exécution, historique, comparaison de profilés
  donnees/       SQLite, projets, catalogues, sauvegardes, journal
  plans/         DXF, PDF, DWG (convertisseur externe), IFC (composant optionnel)
  rapports/      PDF, Excel, CSV
  securite/      verrou réseau
  interface/     PySide6
```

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

Refus plutôt que résultat douteux : `Instabilite` si la matrice est singulière (conditionnement réciproque < 1e-14) ou si l'équilibre global dépasse 1e-6. Voir
[la validation](VALIDATION_SOLVEUR.md).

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
| IfcOpenShell livré | Composant optionnel | Taille, et lecture encore partielle |

## Construire l'installateur

Sous Windows avec Python 3.13 et NSIS : `pip install -r packaging/requirements-windows.txt`, puis `python packaging/construire.py`. Le script lance les tests, crée
l'exécutable, exécute son contrôle `--essai`, puis produit `packaging/sortie/CalculCharpentes-<version>-installation.exe`.

GitHub Actions fait la même chose sur `windows-latest` à chaque envoi sur `main` ou `v3/**`, puis installe, contrôle, met à jour et désinstalle le logiciel
(`packaging/essai_installation.py`). L'installateur est un artefact du workflow.

Pour publier une version : modifier `__version__` dans `src/charpente/__init__.py`, compléter `docs/ETAT.md`, construire, essayer sur un poste.
