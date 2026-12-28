# Protocole d'évaluation indépendante

Pour éprouver la version 0.17.1 **sans lire son code**. Prévoyez cinq à huit jours d'ingénieur, à répartir. Durée indicative, à ajuster.

## Règles

1. **Calculez d'abord.** Vos modèles, votre logiciel, vos hypothèses. N'ouvrez le dossier « Sous pli » qu'après avoir figé vos résultats.
2. **Fixez vos écarts admis avant de comparer.** Proposition : réactions 0,5 % ; déplacements et efforts 1 % ; second ordre et fréquences 2 % ; taux de barre 5 % ; taux d'assemblage 10 %.
3. **Un faible écart ne prouve pas la conformité.** Deux calculs peuvent partager une erreur. Dites pourquoi vous jugez le résultat juste.
4. Un écart s'explique. Sinon, il va au registre des anomalies.
5. « Incomplet » ou « Partiel » n'est pas une anomalie : c'est une limite annoncée. Une **limite non annoncée** en est une, et la plus grave.
6. Un essai non fait se note « non fait », jamais « conforme ».

## Trois valeurs à ne pas confondre

| Valeur | D'où elle vient |
|---|---|
| Référence indépendante | **Vous** |
| Résultat du logiciel | **Vous**, lu à l'écran du logiciel installé |
| Réponse sous pli | L'auteur. Elle dit si votre installation donne la même chose que la sienne, **non si c'est juste** |

## Déroulement

| Étape | Contenu | Pièces |
|---|---|---|
| 0 | Lecture des limites ; écarts admis fixés | 06 |
| 1 | Installation, contrôle, hors ligne | 03, 12 |
| 2 | Prise en main | 04 |
| 3 | Vos calculs des cas choisis, figés et datés | 08 |
| 4 | Saisie dans le logiciel, comparaison | 08 |
| 5 | Scénarios libres et cas piégés | ci-dessous |
| 6 | Robustesse | ci-dessous |
| 7 | Méthodes hors norme | 06, annexe D23 |
| 8 | Avis | grille ci-dessous |

**Programme court**, deux jours : B02, B04, B07, C02, C04, C05, C09, C11, D01, D03, D04, D08, puis les cas piégés.

## A. Modélisation

| Sujet | Cas défini | À faire en plus |
|---|---|---|
| Structures 2D | B01 à B05, B07 | |
| Structures 3D | B06, B08, B09 | |
| Portiques simples | B02, B05 | |
| Portiques à plusieurs nefs ou niveaux | B03, B04, B06 | |
| Fermes, treillis | B07 | Une ferme de votre bureau, membrure brisée |
| Passerelles | B08 | Le générateur automatique ne les traite pas : saisie à la main |
| Bâtiments industriels | B11 pour les charges | Scénario S1 |
| Structures complexes | — | Scénario S3 |
| Excentricités | B09 | |
| Appuis | B05 (tassement), B06 (élastiques) | |

Contrôlez : la saisie, les liaisons lues sur la note de calcul, les unités.

## B. Analyse

| Sujet | Cas |
|---|---|
| Charges permanentes et d'exploitation | B03, B06, B07 |
| Charges climatiques | B05, B11 |
| Combinaisons ELU et ELS | B02, puis « Générer EN 1990 » sur le même modèle |
| Réactions, efforts, déplacements | tous |
| Premier ordre | B01 à B03, B05 à B09 |
| Second ordre, P-Δ | B04 |
| Second ordre, P-δ | B10 |
| Stabilité, charges critiques | B02, B04, B10 |
| Modes propres | B08 |

## C. Barres

| Sujet | Cas |
|---|---|
| Traction | C01 |
| Compression, flambement | C02, C08 |
| Flexion simple | C03 |
| Déversement | C04 |
| Flexion composée, interactions | C05 |
| Flexion déviée | C06 |
| Section élancée, classe 4 | C07 |
| Cornière par une aile | C09, C10 |
| Défaut en arc | C11 |

Pour chaque barre : classe, élancement réduit, χ, χLT, facteurs d'interaction, et non le seul taux.

## D. Assemblages

| Sujet | Cas |
|---|---|
| Boulonnés | D01, D02, D06, D07 |
| Soudés | D05, D11 |
| Platines, poutre-poteau | D03 |
| Goussets | D06 |
| Pieds et ancrages | D08, D09 |
| Plusieurs sollicitations | D04, D10 |

Relevez le **mode de ruine**, non le seul taux. Un même taux par un autre mode est un écart.

## E. Robustesse

| N° | Essai | Attendu |
|---|---|---|
| E1 | Changer un profilé après l'analyse | Aucun ancien résultat affiché |
| E2 | Changer une charge, recalculer, revenir à la première valeur | Les premiers résultats, exactement |
| E3 | Enregistrer, fermer, rouvrir | Modèle et résultats identiques |
| E4 | Exporter en `.ccproj`, importer sur un autre poste | Idem |
| E5 | Calculer trois fois, puis sur un second ordinateur | Mêmes valeurs affichées |
| E6 | Arrêter le programme pendant une analyse | Aucun résultat partiel ; projet lisible |
| E7 | Valeurs impossibles : longueur nulle, 1 000 kN/m, texte dans un nombre | Refus clair, sans arrêt |
| E8 | Structure instable | Analyse refusée, points nommés |
| E9 | Note PDF, Excel, CSV | Complète, lisible, identique à l'écran |
| E10 | IFC et STEP dans votre CAO, dix cotes | 0,1 mm |
| E11 | DXF et PDF des plans | Lisibles, cotes justes |
| E12 | Sauvegarde, puis restauration | État retrouvé |

## Scénarios libres

| N° | Scénario | Contrôler |
|---|---|---|
| S1 | Hall à portiques de 15 à 20 m par **Conception**, vos charges | Reprendre la structure proposée dans votre logiciel : charges, efforts, cinq barres, trois assemblages |
| S2 | Hall à fermes | Idem, stabilité hors plan comprise |
| S3 | Ossature irrégulière à trois niveaux, saisie à la main | Efforts, second ordre |
| S4 | Projet réel ancien, déjà justifié par vous | De la saisie à la note ; temps passé |
| S5 | Hall avec pont roulant | Poutre de roulement (D69) |

## Cas piégés

| Essai | Réponse juste |
|---|---|
| Retirer le contreventement d'une façade | Analyse refusée si la structure devient un mécanisme ; sinon, αcr ou déplacements qui l'annoncent |
| Supprimer un assemblage | Le bilan le nomme |
| Pied à trois tiges | « Impossible », avec le motif |
| Cornière sur un seul boulon | « Incomplet », sans taux |
| Longueur de flambement de 1 m saisie sur le poteau de C11 | Toujours « Incomplet » |
| Petit Mz sur la platine de D03 | « Partiel », même à un taux faible |
| Poutre S355 sur poteau S235 | L'acier le plus faible gouverne la soudure |
| Âme d'un poteau tirée par un plat | Taux donné : trouvez-vous la mise en garde assez visible ? |

## Gravité d'une anomalie

| Gravité | Sens |
|---|---|
| Critique | Résultat du côté non sûr, sans avertissement |
| Majeure | Résultat faux du côté sûr, ou limite mal annoncée |
| Mineure | Gêne, sans effet sur un résultat |
| Remarque | Proposition |

## Grille d'avis

| Question | Oui / Non / Non évalué | Preuve |
|---|---|---|
| L'analyse linéaire est-elle juste dans les cas essayés ? | | |
| Le second ordre et la stabilité ? | | |
| Les vérifications de barres ? | | |
| Les assemblages sous My ? | | |
| Les pieds et ancrages ? | | |
| Les charges climatiques ? | | |
| Les limites sont-elles toutes annoncées ? | | |
| Un résultat peut-il tromper un ingénieur ? | | |
| La note de calcul est-elle vérifiable ? | | |

**Conclusion**, au choix : à rejeter ; à corriger puis réévaluer ; utilisable en contre-calcul, dans un domaine que vous décrivez ; autre.

Fonctions à interdire :

Conditions avant une nouvelle version :

Nom, qualité, entreprise, date, signature :

**Sans cette approbation écrite, la version reste une candidate.**
