---
name: audit-regression
description: "Compare deux versions : suite complète, anciens projets, démonstrations, essais retirés ou affaiblis. À employer avant d'intégrer une branche."
argument-hint: "[base] [nouvelle]"
context: fork
agent: auditeur-qa
background: false
---

# Audit de régression

Versions : $ARGUMENTS (base, puis nouvelle ; à défaut, le dernier commit essayé de `docs/JOURNAL.md` et HEAD).

## Procédure

1. `git log --oneline <base>..<nouvelle>` et `git diff --stat <base> <nouvelle>`. Lisez en entier les différences de `src/charpente/structure` et de `src/charpente/normes`.
2. Essais retirés ou affaiblis : `git diff <base> <nouvelle> -- tests`. Cherchez les lignes ôtées qui contiennent `assert`, `def test_`, `approx`, et les `skip` ajoutés.
3. Références changées : `git diff --stat <base> <nouvelle> -- 'tests/reference_*.json' tests/opensees`. Chaque changement doit avoir sa raison dans `docs/JOURNAL.md`.
4. Suite complète, seule sur la machine : `QT_QPA_PLATFORM=offscreen python -m pytest -q`. Notez réussis, échoués, non exécutés et la raison de chacun de ces derniers.
5. Anciens projets : `python -m pytest -q tests/test_version_0_17_2.py tests/test_migration.py tests/test_dependances.py tests/test_demonstrations.py`.
6. Un échec : rejouez-le sur la base pour savoir s'il est nouveau : `git worktree add --detach /tmp/base <base>`, puis l'essai depuis ce dossier.

## Critère de réussite

Aucun échec, aucun essai ni vérification en moins sans raison écrite, anciens projets ouverts avec la même empreinte ou un changement annoncé.

## Rapport

Tableau : contrôle, commande exécutée, résultat recopié, conclusion (rien trouvé, défaut, non exécuté). Puis les défauts par gravité, avec le moyen de les reproduire. Puis ce que ce contrôle **ne démontre pas**. N'écrivez ni « validé », ni « conforme ».
