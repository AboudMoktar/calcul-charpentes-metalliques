# Prise en main

Objectif : votre premier portique, calculé et vérifié. Vingt minutes environ.

## Conventions, à connaître avant de comparer

| | |
|---|---|
| Unités du modèle | m, kN, kN.m, kN/m, degrés |
| Repère global | direct, Z vers le haut. Charge vers le bas : **valeur négative** |
| Effort normal N | **positif en traction** |
| My | positif quand la fibre inférieure d'une poutre horizontale est tendue. Pour un poteau, le signe dépend de l'ordre de ses points |
| My, Mz | My autour de l'axe fort, Mz autour de l'axe faible |
| Orientation des sections | barre horizontale : âme verticale. Poteau : âme dans le plan XZ, axe local z vers -X |
| Réactions | action de l'appui **sur** la structure |
| Structure plane | plan vertical XZ |

## 1. Installer les profilés

**Matériaux et profilés > Bibliothèque européenne > Installer.** 773 profilés sont proposés, avec les aciers S235, S275, S355 et S450. Cochez les familles utiles.

## 2. Créer le projet

**Projets > Nouveau projet.** Référence et désignation sont obligatoires. Le projet s'ouvre sur l'écran **Structure**.

## 3. Modéliser

1. **Générer > Portiques** : portée 12 m, poteaux 5 m, faîtage 6 m. Poteaux HEA 240, traverses IPE 330, acier S355, pieds articulés.
2. Onglet **Cas** : ajoutez `G`, permanente, avec le poids propre ; puis `S`, neige.
3. Onglet **Barres** : choisissez les deux traverses, **Charger**, cas `S`, -4 kN/m selon Z.
4. Onglet **Combinaisons** : **Générer EN 1990**. Relisez les coefficients : ce sont les valeurs recommandées, sans annexe nationale.
5. **Options** : cochez la charge critique.

## 4. Analyser

**Contrôler**, puis **Analyser**. L'onglet **Résultats** donne les extrêmes de chaque barre. Sous la vue, choisissez la combinaison et le diagramme. Un clic sur une barre ouvre son détail.

## 5. Vérifier

1. **Vérification EC3** : par défaut, la longueur de flambement est celle de la barre. **Corrigez-la** pour un portique qui se déplace.
2. **Vérifier**. Chaque contrôle montre son article, sa formule et ses valeurs.
3. **Assemblages** : ajoutez un encastrement, **Proposer des dimensions**, puis **Vérifier**.

## 6. Lire les états

| État | Ce que vous pouvez en conclure |
|---|---|
| Contrôles satisfaits | Les contrôles programmés passent. **Ce n'est pas une justification** |
| Partiel | Un taux vient d'une méthode hors norme. À justifier autrement |
| Incomplet | Un contrôle nécessaire manque. Ne rien conclure |
| Non satisfait | Un contrôle dépasse 1 |
| Impossible | Donnée manquante, ou hors du domaine |

## 7. Garder et sortir

- Le modèle s'enregistre tout seul, 20 s après un changement et à chaque changement d'écran.
- **Rapports** : note de calcul PDF, Excel, CSV.
- **Projets > Exporter** : un fichier `.ccproj`, à joindre à une fiche d'anomalie.

## Et ensuite

| Pour | Voir |
|---|---|
| Un hall complet proposé par le logiciel | Écran **Conception** |
| Les plans, nomenclatures, IFC, STEP | **Plans d'exécution**, **Maquette 3D** |
| Toutes les commandes | Annexe « Guide utilisateur » |
| Les essais | Protocole d'évaluation (07) |
