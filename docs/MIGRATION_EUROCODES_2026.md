# Étude : passage à la deuxième génération des Eurocodes, EN 1991-3:2026

**Le logiciel applique l'EN 1991-3:2006. L'édition 2026 n'est pas couverte, et aucun résultat ne peut s'en réclamer.**

## Ce qui est établi

Lu dans l'aperçu public de la BS EN 1991-3:2026 (éditeur : BSI), seule partie accessible ici.

| Point | Ce que dit l'aperçu |
|---|---|
| Dates | Approuvée par le CEN le 28/12/2025, publiée en mars 2026. Les normes nationales contraires sont retirées au plus tard en mars 2028 |
| Plan | Classement des actions ; actions des appareils sur voies fixes (situations, groupes, dispositions, valeurs, fatigue, vent en service) ; machines fixes |
| Annexes | A, classement pour la fatigue ; B, calcul simplifié pour certains ponts ; C, appareils muraux roulants |
| Changements annoncés | Champ et vocabulaire revus ; bases de calcul renvoyées à l'EN 1990-1 ; nouvelles annexes simplifiées |
| Coefficients partiels | Ils n'y figurent plus |

L'EN 1993-6 a aussi une édition 2026.

**Non lu, donc non affirmé** : les valeurs de φ1 à φ7, la composition des groupes, les tableaux de la marche en crabe, l'excentrement du galet.

## Ce qui devra changer dans le logiciel

| Partie | Dépend de l'édition | Travail |
|---|---|---|
| Recherche des positions, lignes d'influence, statique des galets | Non | Aucun |
| φ, groupes, crabe, freinage, butées | Oui | À réécrire d'après le texte, à part |
| γ et ψ des ponts | Oui, EN 1990-1:2023 et son annexe | À réécrire |
| Vent en service | Oui : il a maintenant son chapitre | À programmer |
| Fatigue | Oui | Jamais programmée |
| Vérification de la poutre | EN 1993-6:2026 et EN 1993-1-1:2022 | À programmer |

## Règles de la migration

1. Une édition est un choix du projet, écrit dans chaque cas de charge et dans la note. **Jamais deux éditions dans un même calcul** : actions, coefficients et résistances changent ensemble.
2. Un ancien projet garde l'édition 2006 et ses résultats.
3. Aucun coefficient écrit sans le texte officiel sous les yeux. Pas de valeur « probable ».
4. Chaque valeur citée par son article, et relue par une autre personne.
5. Un exemple publié de la nouvelle édition avant d'ouvrir le choix à l'utilisateur.

## Ce qu'il faut

Les textes : EN 1991-3:2026, EN 1990-1:2023, EN 1993-6:2026, et l'annexe nationale choisie. Tant qu'ils ne sont pas là, l'édition 2026 n'apparaît pas dans le logiciel, même grisée.
