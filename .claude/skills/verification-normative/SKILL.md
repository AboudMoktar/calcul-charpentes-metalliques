---
name: verification-normative
description: "Vérifie qu'une règle programmée correspond à l'article de norme cité, dans son domaine, avec un exemple chiffré extérieur. Pour un fichier, une fonction ou un article."
argument-hint: "<article, fonction ou fichier>"
context: fork
agent: auditeur-qa
background: false
---

# Vérification normative

Sujet : $ARGUMENTS

## Procédure

1. Trouvez le code : `grep -rn "<article>" src/charpente/normes src/charpente/structure`. Notez norme, article et édition cités.
2. Recoupez l'article par une source accessible : guide du JRC, document d'un bureau de contrôle, exemple publié. Le texte de la norme, protégé, ne se recopie pas. Source introuvable : écrivez « référence à confirmer par un ingénieur ».
3. Recalculez à la main, dans un script sous `/tmp` qui n'importe rien de `charpente`, puis comparez au logiciel.
4. Essayez les bords : juste avant et juste après chaque changement de règle (classe de section, élancement réduit 0,2, effort nul, signe inversé).
5. Essayez hors du domaine : la réponse attendue est un refus ou « non vérifié ».
6. Vérifiez les paramètres nationaux : absents, ils restent « à définir » ; aucune valeur n'est prise en silence.

## Contrôles précis

- Unités de chaque terme. Coefficient partiel employé : γM0, γM1 ou γM2.
- Une seule édition dans toute la chaîne.
- Essai existant : sa valeur attendue vient-elle de l'extérieur ?

## Critère de réussite

Écart inférieur à 1 % sur au moins un exemple extérieur et deux cas aux bords, ou l'écart est expliqué. Sans exemple extérieur, le résultat est « non démontré ».

## Rapport

Tableau : contrôle, commande exécutée, résultat recopié, conclusion (rien trouvé, défaut, non exécuté). Puis les défauts par gravité, avec le moyen de les reproduire. Puis ce que ce contrôle **ne démontre pas**. N'écrivez ni « validé », ni « conforme ».
