---
name: audit-windows
description: "Relève et contrôle l'essai Windows d'une branche : commit essayé, tests, installation, mise à jour, empreinte de l'installateur."
argument-hint: "<branche ou numéro>"
context: fork
agent: auditeur-qa
background: false
---

# Audit Windows

Branche ou numéro d'essai : $ARGUMENTS

## Procédure

1. `gh run list --workflow windows.yml --branch <branche>`, puis `gh run view <numéro> --json headSha,status,conclusion,jobs`.
2. Le commit essayé est-il celui annoncé ? `git diff --stat <headSha> <branche>` : seuls des documents peuvent avoir changé depuis.
3. Journaux des deux machines : `gh api repos/{owner}/{repo}/actions/jobs/<id>/logs`. Relevez les lignes ` passed`, `FAILED`, `SKIPPED`, `OK ` et `installation.exe : `.
4. Essais non exécutés : la raison de chacun. Un essai sauté n'est pas réussi.
5. Installation, contrôle interne, mise à jour depuis la 0.1.0, désinstallation avec données conservées : une ligne `OK` chacune.
6. SHA-256 de l'installateur, recopié du journal de cet essai.

## Ce que cet essai ne dit pas

Windows Server 2025 et Windows 11 sur processeur ARM, machines virtuelles. Ni Windows 10, ni Windows 11 sur processeur Intel ou AMD, ni ordinateur physique, ni écran réel.

## Critère de réussite

Les deux travaux sont terminés avec succès sur le commit annoncé, sans échec ni ligne d'installation manquante, et l'empreinte vient de ce journal. Sans accès à GitHub : « non exécuté ».

## Rapport

Tableau : contrôle, commande exécutée, résultat recopié, conclusion (rien trouvé, défaut, non exécuté). Puis les défauts par gravité, avec le moyen de les reproduire. Puis ce que ce contrôle **ne démontre pas**. N'écrivez ni « validé », ni « conforme ».
