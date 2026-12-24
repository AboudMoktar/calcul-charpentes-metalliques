# Documentation technique

## Principes

- L'interface (`interface/`) ne contient aucune formule. Elle appelle `Noyau`, qui assemble les services et fonctionne sans elle.
- Le logiciel ne connaît des moteurs que leur contrat (`moteurs/contrat.py`).
- Rien n'est supposé : une donnée absente, une fonction inconnue ou un domaine dépassé arrêtent le calcul avec un message.

```
src/charpente/
  domaine/       statuts, unités (Pint), erreurs
  moteurs/       contrat, registre M01-M17, interpréteur Excel, analyse, paquet, concordance, fiche
  repartition/   dispatcher, dépendances, point d'accueil de l'analyse globale
  calculs/       exécution, historique, comparaison de profilés
  donnees/       SQLite, projets, catalogues, sauvegardes, journal
  plans/         DXF, PDF, DWG (convertisseur externe), IFC (composant optionnel)
  rapports/      PDF, Excel, CSV
  securite/      verrou réseau
  interface/     PySide6
```

## Moteurs

Un paquet moteur (`moteurs/M05/1/moteur.json`) contient les cellules nécessaires aux sorties choisies, formules reprises telles quelles, et les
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

**Analyse globale** : `repartition.dispatcher.AnalyseGlobale` définit l'interface. Aucune implémentation n'est fournie ; une structure hyperstatique
est signalée dans le plan de calcul, le résultat et le rapport.

## Données

SQLite en mode WAL, `synchronous=FULL`, clés étrangères actives, schéma versionné (`PRAGMA user_version`). Pour une migration : augmenter
`VERSION_SCHEMA`, ajouter les instructions dans `MIGRATIONS`. Une sauvegarde est faite avant.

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
| SciPy | Non inclus | Aucun besoin actuel, environ 100 Mo de plus |
| Réécriture des formules en Python | Interpréteur local | Le développeur ne voit jamais les classeurs ; une réécriture serait invérifiable |
| Dernière version de Qt | PySide6 6.8 (support long) | Compatibilité Windows 10 |
| IfcOpenShell livré | Composant optionnel | Taille, et lecture encore partielle |

## Construire l'installateur

Sous Windows avec Python 3.13 et NSIS : `pip install -r packaging/requirements-windows.txt`, puis `python packaging/construire.py`. Le script lance les tests, crée
l'exécutable, exécute son contrôle `--essai`, puis produit `packaging/sortie/CalculCharpentes-<version>-installation.exe`.

Pour publier une version : modifier `__version__` dans `src/charpente/__init__.py`, compléter `docs/ETAT.md`, construire, essayer sur un poste.
