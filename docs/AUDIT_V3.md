# Audit du dépôt avant la V3 (24/12/2026)

Réalisé avant toute modification, sur `main` (`bb8be88`) et toutes les branches accessibles.

## Branches

| Branche | Contenu | Décision |
|---|---|---|
| `main` | Version 0.1.0 : 4 commits, environ 9 400 lignes Python, 1 180 lignes de tests | Conservée, non modifiée par ce travail |
| `claude/plan-et-interface` | Partie du premier commit du socle, un seul fichier ajouté : `docs/PLAN_TECHNIQUE.md`. Aucun code | Conservée. Idées reprises : coefficients de combinaison saisis avec leur origine, test des règles d'architecture. Écarté : « une fois les Excel fournis », contraire à la règle de confidentialité ; périmètre limité à 17 moteurs et à une analyse 2D |
| `v3/noyau-structure` | Créée pour la V3 | Branche de travail |

Aucune pull request, aucun workflow GitHub Actions.

## Mesures

91 tests réussis sous Linux. Couverture : 79 % des lignes. Les parties les moins couvertes sont `moteur_python.py` et `essai.py` (0 % par pytest, le second
étant exécuté par l'essai d'installation), `dialogues.py` (32 %), `fiche.py` (29 %) et plusieurs écrans (46 à 60 %).

## Inventaire

**1. Opérationnel** (code et tests) : projets, corbeille, versions, export et import ; hypothèses avec origine ; catalogues importés ; unités ; contrat de moteur ;
interpréteur de formules Excel local ; concordance ; validation nominative ; dispatcher et dépendances ; historique inaltérable ; lecture DXF ; rapports PDF, Excel, CSV ;
sauvegardes et restauration ; verrou réseau ; installateur.

**2. Partiel** : PDF (textes et aperçu) ; IFC (lecture simple, composant non livré) ; DWG (code présent, jamais essayé avec le vrai convertisseur) ; optimisation (comparaison de
profilés, aucune contrainte propre) ; combinaisons (simple catégorie d'hypothèse).

**3. Interface sans logique métier** : aucune. Chaque écran appelle un service.

**4. Préparatoire** : `AnalyseGlobale` est une interface vide. Aucun moteur métier n'est intégré.

**5. Absent** : CAO 2D, modélisation 3D, modèle analytique, solveur, cas de charge, combinaisons, vérifications réglementaires, assemblages, plans d'exécution, export DXF et IFC,
ruban et espaces de travail, compilation sur un vrai Windows.

**6. Problèmes constatés**

| Problème | Gravité | Traitement |
|---|---|---|
| **Nombre de moteurs figé à 17** : liste `IDENTIFIANTS`, contrôle du contrat, base, assistant, écrans, tests | Bloquant pour la V3 | Registre dynamique, migration des bases 0.1.0 |
| Les éléments n'ont ni position ni liaison : la longueur est un simple nombre | Bloquant pour l'analyse | Modèle de structure |
| Les essais Windows de la 0.1.0 ont été faits avec Wine, pas sur un Windows réel | Élevée | GitHub Actions sur `windows-latest` |
| Statuts « Préparé » et « Obsolète » absents | Moyenne | Ajout, anciens libellés toujours lus |
| Pas d'annulation des modifications à l'écran | Moyenne | Annuler et rétablir dans le modèle |

**7. Réutilisable tel quel** : `domaine/`, `donnees/`, `moteurs/formules.py`, `classeur.py`, `concordance.py`, `paquet.py`, `plans/`, `rapports/`, `securite/`, composants d'interface.

**8. À adapter** : `registre.py`, `contrat.py`, `integration.py` (nombre de moteurs), `dispatcher.py` et `calculs/service.py` (brancher l'analyse), rapports (charges et analyse).

## Conclusion

L'architecture existante est **conservée et étendue**. Les services sont indépendants de l'interface et testés : une réécriture en C++ ferait perdre ces acquis sans gain démontré.
