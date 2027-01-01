---
name: audit-complet
description: "Audit de tout le logiciel par les agents spécialisés en parallèle, puis consolidation. Long et coûteux : à lancer sur demande seulement."
argument-hint: "[branche ou commit]"
disable-model-invocation: true
---

# Audit complet

Cible : $ARGUMENTS (à défaut, la branche actuelle).

## Procédure

1. Figez la cible : `git status --porcelain` doit être vide ; notez branche, commit et version.
2. Lisez `docs/ETAT.md`, `docs/REGISTRE_RISQUES.md` et la dernière étape de `docs/JOURNAL.md`.
3. Lancez en parallèle, en lecture, un agent par domaine : `calcul-structures`, `normes-eurocodes`, `chargements-combinaisons`, `assemblages`, `fondations-geotechnique`, `cao-bim-fabrication`, `performance-securite`. Consigne commune : le commit, « aucune modification », trois risques les plus graves du domaine, chacun reproduit par une commande. Aucun ne lance la suite complète.
4. Lancez une seule suite complète vous-même : `QT_QPA_PLATFORM=offscreen python -m pytest -q`.
5. Transmettez à `auditeur-qa` les défauts annoncés, sans commentaire : il les reproduit ou les écarte.
6. Consolidez. Un défaut non reproduit se dit « non confirmé ».

## Contrôles obligatoires

- Chaque affirmation de `docs/ETAT.md` marquée comparée ou contrôlée a un essai qui existe et réussit.
- Aucun classeur, projet ou base suivi par Git : `git ls-files | grep -iE '\.(xlsx?|xlsm|xlsb|ccproj|db)$'` ne rend rien.
- `main` et la branche de la 0.17.1 n'ont pas bougé : `git ls-remote --heads origin`, comparé à `.claude/hooks/politique.json`.

## Critère de réussite

Les sept domaines ont un rapport avec commandes, la suite complète a été exécutée sur ce commit, et chaque défaut bloquant a été reproduit deux fois, par deux agents.

## Rapport

Tableau : contrôle, commande exécutée, résultat recopié, conclusion (rien trouvé, défaut, non exécuté). Puis les défauts par gravité, avec le moyen de les reproduire. Puis ce que ce contrôle **ne démontre pas**. N'écrivez ni « validé », ni « conforme ».
