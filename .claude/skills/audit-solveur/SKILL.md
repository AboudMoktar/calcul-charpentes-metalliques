---
name: audit-solveur
description: "Contrôle le solveur : premier ordre, second ordre, grands déplacements, instabilités, convergence, comparaison à OpenSees."
argument-hint: "[branche, commit ou méthode]"
context: fork
agent: auditeur-qa
background: false
---

# Audit du solveur

Cible : $ARGUMENTS

## Procédure

1. Rejouez : `python -m pytest -q tests/test_structure.py tests/test_solveur_etendu.py tests/test_analyses_avancees.py tests/test_grands_deplacements.py tests/test_etages.py`.
2. Cas à solution exacte, recalculés sous `/tmp` : console, poutre sur deux appuis, poteau d'Euler dans ses quatre cas, portique à nœuds déplaçables, console comprimée et fléchie (coefficient d'amplification).
3. Équilibre : pour dix combinaisons, somme des forces et des moments, refaite à partir des réactions et des charges.
4. Changement de repère : le même modèle tourné de 37° autour de Z rend les mêmes efforts locaux.
5. Finesse : deux fois plus de tronçons. L'écart doit baisser.
6. Second ordre : approchez la charge critique. Le logiciel doit refuser au-delà, pas rendre un nombre.
7. Mécanisme : retirez une liaison nécessaire. Le refus doit nommer l'endroit.
8. Si OpenSees est installé, `outils/validation/ossature_opensees.py` sur un bâtiment contreventé et un à portiques.

## Contrôles précis

- Un état rendu est-il **stable** ? Contrôlez la rigidité tangente, pas seulement le résidu.
- Ce que le second ordre P-Delta ne voit pas : flexion-torsion et déversement. Est-ce affiché ?
- Aucune tolérance élargie depuis la version précédente : `git diff <base> -- src/charpente/structure`.

## Critère de réussite

Écart inférieur à 0,5 % aux solutions exactes dans leur domaine, résidu d'équilibre inférieur à 1e-6, refus explicite dans chaque cas impossible.

## Rapport

Tableau : contrôle, commande exécutée, résultat recopié, conclusion (rien trouvé, défaut, non exécuté). Puis les défauts par gravité, avec le moyen de les reproduire. Puis ce que ce contrôle **ne démontre pas**. N'écrivez ni « validé », ni « conforme ».
