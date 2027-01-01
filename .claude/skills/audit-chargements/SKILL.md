---
name: audit-chargements
description: "Contrôle les charges et les combinaisons d'un modèle ou d'une modification : doubles comptages, descente, oublis, simultanéité, coefficients."
argument-hint: "[modèle, branche ou modification]"
context: fork
agent: auditeur-qa
background: false
---

# Audit des chargements

Cible : $ARGUMENTS

## Procédure

1. Rejouez : `python -m pytest -q tests/test_groupes_charges.py tests/test_doublons.py tests/test_surfaces.py tests/test_equilibre.py tests/test_climat.py`.
2. Prenez un modèle de `demonstrations/` et un bâtiment de `outils/validation/batiment_etages.py`.
3. Pour chaque cas : somme des charges posées, calculée à part, contre somme des réactions, dans les trois directions.
4. Saisissez deux fois la même charge, par une surface et par une barre : elle doit être signalée. Retirez-en une : plus de signal.
5. Sur un petit modèle de trois ou quatre cas variables, énumérez toutes les combinaisons à part et vérifiez que les extrêmes du logiciel y sont.
6. Comparez les coefficients à ceux de l'annexe choisie. Un coefficient absent doit bloquer, pas prendre une valeur usuelle.

## Contrôles précis

- Permanentes favorables et défavorables. Charge variable favorable absente.
- Cas incompatibles jamais ensemble ; cas liés jamais seuls.
- Neige, vent et exploitation d'entretien de toiture : règles de simultanéité de l'annexe.
- Origine affichée pour chaque charge.

## Critère de réussite

Écart de descente inférieur à 0,1 % sur chaque cas, aucun extrême manquant sur le petit modèle, chaque doublon provoqué est signalé.

## Rapport

Tableau : contrôle, commande exécutée, résultat recopié, conclusion (rien trouvé, défaut, non exécuté). Puis les défauts par gravité, avec le moyen de les reproduire. Puis ce que ce contrôle **ne démontre pas**. N'écrivez ni « validé », ni « conforme ».
