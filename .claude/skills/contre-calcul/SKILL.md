---
name: contre-calcul
description: "Refait un résultat du logiciel par une voie indépendante : formule exacte, calcul à la main, OpenSees ou PyNite. Pour douter d'une valeur précise."
argument-hint: "<résultat, barre et combinaison>"
context: fork
agent: auditeur-qa
background: false
---

# Contre-calcul

Résultat à refaire : $ARGUMENTS

## Procédure

1. Écrivez la question : grandeur, modèle, combinaison, valeur annoncée, unité.
2. Choisissez la voie la plus indépendante possible, dans cet ordre : formule exacte, calcul à la main, autre logiciel, autre méthode du logiciel. Dites laquelle.
3. Notez la valeur attendue **avant** de lire celle du logiciel.
4. Écrivez le script sous `/tmp`. Pour une formule ou un calcul à la main, il n'importe rien de `charpente`.
5. Avec OpenSees, s'il est installé : `python outils/validation/ossature_opensees.py exporter <modele.json.gz> /tmp/x.npz`, puis `comparer /tmp/x.npz`. Le modèle y vient du logiciel : seule la résolution est contrôlée.
6. Comparez en valeur et en signe, aux points où le résultat est grand et là où il devrait être nul.
7. Un écart : cherchez lequel des deux se trompe, en simplifiant le modèle jusqu'à un cas au résultat connu. Ne concluez pas que l'autre logiciel a raison.

## Pièges connus

- OpenSees en transformation corotationnelle peut suivre un équilibre instable et rendre un résultat : refaites-le avec plus de pas et des barres plus divisées.
- Le second ordre P-Delta ne voit pas le déversement.
- Une barre en traction seule change de rôle d'une combinaison à l'autre.

## Critère de réussite

Écart inférieur à 1 % sur un phénomène traité par les deux voies, ou cause identifiée par un cas réduit. Dites ce qui a été comparé : solveur, modélisation, charges ou combinaisons.

## Rapport

Tableau : contrôle, commande exécutée, résultat recopié, conclusion (rien trouvé, défaut, non exécuté). Puis les défauts par gravité, avec le moyen de les reproduire. Puis ce que ce contrôle **ne démontre pas**. N'écrivez ni « validé », ni « conforme ».
