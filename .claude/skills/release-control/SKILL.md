---
name: release-control
description: "Contrôle une version candidate avant de la remettre au propriétaire : conditions, essais, empreintes, limites, retour arrière. Ne publie et ne fusionne rien."
argument-hint: "[version]"
disable-model-invocation: true
---

# Contrôle de livraison

Version : $ARGUMENTS (à défaut, celle de `src/charpente/__init__.py`).

Cette procédure prépare une décision. Elle ne fusionne, n'étiquette et ne publie rien.

## Procédure

1. `python3 .claude/hooks/livraison.py . --complet`. Un défaut : arrêtez-vous et corrigez-le d'abord.
2. `/audit-regression <dernière version essayée> HEAD`.
3. `/audit-windows <branche>`.
4. Protection : l'étape 1 compare déjà les branches protégées de GitHub aux commits attendus de `.claude/hooks/politique.json`. Recopiez `git ls-remote --heads origin` pour ces branches.
5. Retour arrière : la version précédente reste identifiable, avec son commit et son empreinte. Le schéma de la base a-t-il changé ? Alors l'ancienne version n'ouvrira plus les projets : écrivez-le en tête.
6. `docs/ETAT.md` : chaque fonction partielle est dite partielle. Comparez à la liste des limites de la version précédente ; une limite disparue doit avoir sa preuve.
7. Confidentialité : aucun fichier exclu dans `git ls-files` ; le dépôt est-il public ? `gh repo view --json visibility`.

## Décision demandée au propriétaire

Terminez par une seule question, en mots simples : ce qui serait remis, à qui, et ce que cela change pour lui.

## Critère de réussite

Les sept points sont exécutés sur un même commit. Un seul point manquant : « livraison non prête ».

## Rapport

Tableau : contrôle, commande exécutée, résultat recopié, conclusion (rien trouvé, défaut, non exécuté). Puis les défauts par gravité, avec le moyen de les reproduire. Puis ce que ce contrôle **ne démontre pas**. N'écrivez ni « validé », ni « conforme ».
