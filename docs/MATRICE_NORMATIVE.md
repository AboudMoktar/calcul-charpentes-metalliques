# Matrice normative

Ce que le logiciel applique, dans quel domaine, et ce qu'il ne couvre pas. Unités internes : N, mm, MPa pour les normes ; m, kN, kN.m pour le modèle.

**Lecture des sources.** « Officiel » : page de la norme ou de son rectificatif lue. « Public » : guide, exemple ou transcription publique qui cite l'article. Le logiciel ne contient aucun texte de norme. Toutes les éditions sont de **première génération** ; la seconde génération des Eurocodes n'est pas programmée ([étude](MIGRATION_EUROCODES_2026.md)).

**Coefficients.** Toujours les valeurs recommandées, modifiables par projet. **Aucune annexe nationale n'est fournie** : ni française, ni tunisienne, ni autre. Le projet dit « annexe à confirmer » tant que l'utilisateur ne l'a pas fait.

## Actions

| Fonction | Norme, édition | Articles | Domaine et hypothèses | Non couvert | Source | Preuve |
|---|---|---|---|---|---|---|
| Combinaisons ELU, ELS | EN 1990:2002 | (6.10), 6.5.3, tableaux A1.1, A1.2 | Situations durables, combinaison sismique (6.12b) | KFI, situation après accident | Public | B, exemple publié |
| Neige | EN 1991-1-3:2003 | 5.2, 5.3 | Un ou deux versants, noues ; sk saisi | Obstacles, neige exceptionnelle | Public | B |
| Vent | EN 1991-1-4:2005 | 4.3 à 4.5, 7.2 | Bâtiment fermé, h ≤ 15 m, zones A à J ; vb saisi | Débords, acrotères, cscd ≠ 1, frottement, bâtiments ouverts | Officiel pour 7.3a (copie allemande), public | C |
| Pont roulant | EN 1991-3:2006 | 2.3 à 2.7, 2.11, tableaux 2.2 à 2.9, annexe A | Ponts posés sur deux files droites ; groupes 1 à 8, butées ; positions cherchées. Vent, épreuves et excentrement : valeurs de l'utilisateur | Fatigue (2.12), force de basculement, ponts suspendus. φ3 : texte non lu. [Édition 2026](MIGRATION_EUROCODES_2026.md) non programmée | Officiel pour le tableau 2.2, public ailleurs | B |
| Réduction de l'exploitation | EN 1991-1-1:2002 | 6.3.1.2(10) et (11), 3.3.2(2)P | αA pour une poutre, αn pour un poteau, catégories A à D | Étages de catégories différentes ; fondations et assemblages | Public | B, C pour αn |
| Séisme | EN 1998-1:2004 | 4.3.3.2, 3.2.2.5, 6.1.2 | Forces latérales, DCL, q de 1 à 2, bâtiment régulier | Zones dissipatives, vertical, irrégulier, déplacements entre étages | Public | C (JRC) |

## Analyse

| Fonction | Norme | Articles | Domaine et hypothèses | Non couvert | Preuve |
|---|---|---|---|---|---|
| Choix de l'ordre | EN 1993-1-1:2005 | 5.2.1, (5.1), (5.2) | αcr par valeurs propres ; second ordre exigé sous 10 | | B |
| Défaut d'aplomb | idem | 5.3.2(3), (5.5) | Forces équivalentes φ·V | | C |
| **Défaut en arc** | idem | 5.3.2(6) | Condition : αcr, attaches, NEd > 0,25·Ncr sur la longueur entre points tenus. **0.17.2, sur option** : e0 du tableau 5.1 (analyse élastique, ou annexe nationale), charges 8·N·e0/L² et 4·N·e0/L ; barre « Incomplet » sinon | Cornières ; autres répartitions de sens | B, C |
| Stabilisation | idem | 5.3.3 | Efforts équivalents sur pannes et poutre au vent | Butons de membrure inférieure | B |
| Rigidité des assemblages | EN 1993-1-8:2005 | 5.2, 6.3 | Platines, pieds, barres soudées ; raideur linéaire, My | Mz, éclissages, nœuds de tubes | C |

## Barres, EN 1993-1-1:2005

| Contrôle | Article | Domaine | Non couvert | Preuve |
|---|---|---|---|---|
| Classe de section | 5.5, tableau 5.2 | I, H, U, L, tubes, PRS | | B |
| Traction, compression, flexion, cisaillement, torsion | 6.2.3 à 6.2.8 | Section brute ; aire nette saisie. **Torsion avec gauchissement (6.2.7), 0.26.0** | Effort normal et torsion forte ensemble : « Incomplet » | B, C (SCI P385, coques) |
| Section de classe 4 | 6.2.9.3, EN 1993-1-5, 4.4 | Compression seule | **Flexion d'une section de classe 4 : « Incomplet »** | B |
| Flambement | 6.3.1, tableau 6.2 | Longueurs saisies ou égales à la barre | | C (JRC, SOFiSTiK) |
| Flambement par torsion | 6.3.1.4 | I, H, PRS, U, **cornières (0.26.0)** | Croix, sections composées | C (coques) |
| Déversement | 6.3.2.2, 6.3.2.3 | Mcr numérique sur le diagramme réel, maintiens, hauteur de charge ; semelles inégales depuis la 0.25.1 ; **plats et cornières (0.26.0)** | Sections variables | C, et coques |
| **Déversement avec torsion (0.26.0)** | EN 1993-6, annexe A, étendue par le SCI P385 | Profilés en I | **Texte de la norme non lu : « Partiel »** | C (SCI P385) |
| **Poutre de roulement : pression locale, fatigue** | EN 1993-6, 5.7, 6.5, 9 | Aucun calcul | **Toujours « Incomplet » (0.26.0)** | — |
| Interaction | 6.3.3, annexe B | Sections à deux axes de symétrie | **Autres sections fléchies et comprimées : « Incomplet »** ; annexe A | C (JRC, ECCS) |
| **Cornière par une aile** | **BB.1.2(1)B** | **Barre de treillis entre deux membrures, deux boulons au moins à chaque bout, maintien des bouts déclaré et justifié** | Un seul boulon (6.2.9 et Lcr = L, BB.1.2(2)) ; cornière fléchie ; classe 4 en partie efficace | B, à la main |
| Voilement par cisaillement | 6.2.6(6) | Limite 72·ε contrôlée | Au-delà : « Incomplet » | A |
| Charges concentrées sur l'âme | EN 1993-1-5, 6 | Pose sur semelle seulement | Autres cas | B |
| Fatigue, incendie, rupture fragile | — | Aucun calcul | Tout | — |

## Assemblages, EN 1993-1-8:2005 et rectificatif AC:2009

| Contrôle | Article | Domaine | Hors norme ou non couvert | Preuve |
|---|---|---|---|---|
| Boulons : traction, cisaillement, pression diamétrale, interaction | 3.6, tableau 3.4 | M12 à M36, trous ronds normaux | Précontraints au glissement, trous oblongs | C |
| Pinces, entraxes | 3.5, tableau 3.3 | | | B |
| Arrachement de bloc | 3.10.2 | | | C |
| Cornière par une file | 3.10.3 | Traction | | B |
| Soudures d'angle | 4.5.3.2, 4.5.3.3 | Acier le plus faible des deux pièces | Pénétration partielle ; bout à bout à faire à pleine pénétration | C |
| Joints longs | 3.8, 4.11 | | | B |
| Tronçons en T, composants | 6.2.4 à 6.2.6 | Rangées simples | Rangées à quatre boulons | C |
| Moment résistant | 6.2.7.2 | My | | C |
| Moment et effort normal | (6.24) | Au-delà de 5 % de Npl | **Jugée non sûre dans certaines zones par une étude de l'université de Liège** | B |
| **Deux moments** | — | **Hors norme, état « Partiel »**, voir [D23](VALIDATION_D23.md) | Rigidité autour de l'axe faible | C pour la torsion de semelle, B |
| Cordons face au joint | 6.2.3(4) | | | B |
| Pieds : N, My | 6.2.5, 6.2.8 | I et H, tiges paires | | C |
| **Pieds : Mz, torsion** | — | **Hors norme**, équilibre plastique | | B |
| **Âme sous un plat** | — | **Hors norme**, lignes de rupture calées sur OpenSees | | C, modèle de l'auteur |
| Plats sur tubes | 7, tableaux 7.10, 7.13 | b0/t0 ≤ 30 | **Domaine du tableau 7.13 non confirmé** | B |
| Nœuds de treillis en tubes | tableaux 7.10, 7.12 | T, Y, K avec écart | Recouvrement, KT | B |
| Gousset comprimé : voilement | — | | **Non traité, annoncé** | — |

## Béton et sol

| Contrôle | Norme | Articles | Domaine | Non couvert | Preuve |
|---|---|---|---|---|---|
| Tiges d'ancrage | EN 1992-4:2018 | 7.2.1, 7.2.2 | Tiges à tête, béton non armé pour l'effort | Armatures, chevilles, tiges collées, séisme | C |
| Portance, glissement, renversement, soulèvement | EN 1997-1:2004 | 6.5, 2.4.7, annexe D | Sol homogène, terrain horizontal, approches 2 et 3 | Couches, pentes, butée, approche 1 | C |
| Tassement | idem | annexe F | Élastique | Consolidation, différentiel | B |
| Semelle | EN 1992-1-1:2004 | 6.1, 6.2, 6.4, 8.4, 9.8.2 | Rectangulaire, sans étriers | Poinçonnement armé | C en partie |

## Règle d'affichage

Un article non programmé donne « non traité » avec son motif. Il rend la barre ou l'assemblage « Incomplet » et le projet « Non vérifié ». Une méthode hors norme le dit dans la colonne « article » du contrôle, à l'écran et dans la note.
