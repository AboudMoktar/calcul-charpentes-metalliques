# Matrice des exigences

Chaque chapitre du cahier des charges V3 et de ses deux compléments du 25/12/2026, ce qui y répond et ce qui manque. **Oui** : implémenté et testé dans le domaine décrit. **Partiel** : la colonne de droite dit
ce qui manque. **Non** : aucun calcul n'existe.

## Cahier des charges V3

| Chapitre | État | Où | Reste |
|---|---|---|---|
| 2 Environnement | Oui | Installateur, aucun compte, aucun réseau | Windows 10 jamais essayé |
| 3 Audit | Oui | [AUDIT_V3](AUDIT_V3.md), revues 0.2.0, 0.9.0, 0.10.0 | |
| 4 Architecture | Oui | [ARCHITECTURE](ARCHITECTURE.md), frontières contrôlées par un test | |
| 5 Technologies | Oui | Choix et licences motivés | Interface en Python et Qt 6, sans C++ propre |
| 6 Projets | Oui | Projets, versions, corbeille, export | |
| 7 CAO 2D | Oui | Dessin 2D | |
| 8 Modélisation 3D | Oui | Structure, Maquette 3D, Conception | |
| 9 BIM et échanges | Oui | IFC, DXF, DWG, PDF, images, textes reconnus | Interprétation automatique d'un plan en structure : seulement les barres et désignations d'un DXF, à confirmer |
| 10 Modèle analytique | Oui | Contrôles avant calcul, mécanismes nommés | |
| 11 Analyse et MEF | Partiel | Barres, second ordre, modes, plaques | Non-linéarité du matériau, coques |
| 12 Charges et combinaisons | Oui | EN 1990, EN 1991-1-3 et 1-4 | Voir les limites de [l'état](ETAT.md) |
| 13 Normes | Partiel | EN 1993-1-1 et 1-8 | CM66 et NV65 : **Non**, texte absent |
| 14 Moteurs métier | Oui | Registre sans limite, intégration locale | Aucun moteur réel : il viendra de vous |
| 15 Matériaux et profilés | Oui | 773 profilés, import | |
| 16 Optimisation | Oui | Structure entière, élément, conception | Minimum absolu non garanti |
| 17 Assemblages | Oui | Neuf types | Voir les limites |
| 18 Plans | Oui | Plans d'exécution, nomenclatures | |
| 19 Interface | Partiel | Menus, vues, explorateur, propriétés, historique, volets réglables | Pas de ruban : les commandes sont en tête de chaque écran |
| 20 Rapports | Oui | PDF, Excel, CSV | |
| 21 Base et sauvegardes | Oui | SQLite, intégrité, restauration | |
| 22 Confidentialité | Oui | Verrou réseau, tests dédiés | Dossier des moteurs non chiffré |
| 23 Performance | Oui | Mesures publiées, interruption | Vue 3D non mesurée sur un PC |
| 24 Validation | Partiel | [VALIDATION](VALIDATION_SOLVEUR.md) | **Relecture par un ingénieur structure** |
| 25 Licences | Oui | Architecture, dossier « licences » installé | Avis juridique avant une vente |
| 28 Tests et livraison | Oui | Linux, Windows Server 2025, Windows 11 | Signature de l'installateur |

## Finalisation globale

| Demande | État | Remarque |
|---|---|---|
| Lecture DWG | Oui | ezdwg, licence MIT |
| OCR | Oui | Lectures à vérifier, jamais utilisées comme cotes |
| Plans d'exécution améliorés | Oui | Toiture, montage, perçage |
| Assemblages : références supplémentaires | Partiel | Aucun exemple publié trouvé pour les tubes selon l'édition 2005 |
| Vent et neige renforcés | Oui | Pignons, un versant, noues, face dominante, frottement |
| Notes de calcul | Oui | Origine de la solution, critères, étapes, annexe |
| Architecture pour fatigue, feu, séisme, ancrages | Oui | Emplacements seulement : **aucun calcul** |
| Référentiels séparés, annexes réglables, avertissement | Oui | |
| 21 essais Windows non exécutés | Expliqué | 20 demandent PyNite et passent dans une passe séparée ; 1 est un script Unix |
| Windows 10 et 11 | Partiel | 11 : oui, sur processeur ARM. 10 : aucune machine |
| Intégration des classeurs | Oui | Procédure essayée avec des classeurs fictifs |

## Conception automatique

| Demande | État | Remarque |
|---|---|---|
| Assistant | Oui | |
| Générateurs | Oui | Structures spéciales : **Non** |
| Variantes | Oui | |
| Dimensionnement en boucle, second ordre, imperfections, stabilité | Oui | |
| Assemblages automatiques | Oui | Éclissage et platine articulée non choisis d'office ; pas de jarret |
| 3D paramétrique | Oui | Un changement du programme refait tout ; une retouche à la main n'est pas reprise |
| Plans | Oui | |
| Ergonomie | Oui | |
| Aucune validation automatique | Oui | Avertissement à chaque solution |
