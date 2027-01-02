# Étude : gauchissement et flambement par torsion dans l'analyse

Question posée par la mission : faut-il un septième degré de liberté par nœud, et que fait-on en attendant ?

## Ce qui existe

| Où | Gauchissement | Terme de Wagner (N·i0²) |
|---|---|---|
| Analyse, premier et second ordre | Non : torsion uniforme seule | Non |
| Analyse en grands déplacements | Non | Non |
| Vérification des barres, moments et efforts critiques (Mcr, Ncr,T, Ncr,TF) | Oui, comparés à des coques | Oui |
| Vérification de la torsion (0.26.0) | **Oui** : équation de Vlassov, barre par barre, sous les efforts de l'analyse | — |

**Avoir le terme de Wagner dans le calcul de Ncr,T ne veut pas dire que l'analyse le voit.** Une ossature dont un poteau cruciforme flambe par torsion donne une analyse sans alerte ; c'est la vérification de la barre qui le refuse.

## Ce que cela change

Rapport entre le moment critique avec et sans gauchissement, moment uniforme, bouts libres de gauchir ; efforts critiques en kN.

| Profilé | Longueur | Mcr avec / sans | Ncr,T avec | Ncr,T sans | Ncr,z |
|---|---|---|---|---|---|
| IPE 200 | 3 m | 1,24 | 1 179 | 770 | 328 |
| IPE 400 | 3 m | 1,93 | 5 325 | 1 425 | 3 035 |
| IPE 400 | 6 m | 1,30 | 2 400 | 1 425 | 759 |
| IPE 600 | 6 m | 1,49 | 4 860 | 2 183 | 1 950 |
| HEB 300 | 3 m | 1,90 | 23 786 | 6 606 | 19 719 |
| HEB 300 | 10 m | 1,11 | 8 152 | 6 606 | 1 775 |

- **Déversement** : sans gauchissement, les grands déplacements annoncent un seuil trop bas, de 10 à 50 % sur les longueurs courantes, et de moitié sur une pièce courte. Côté sûr, mais une poutre peut être refusée à tort.
- **Torsion sous effort normal** : pour un profilé en I ou H laminé, la flexion autour de z gouverne presque toujours (Ncr,z plus petit). Le cas dangereux est celui des sections en croix, des cornières et des U courts : l'analyse ne le voit pas, la vérification oui.

## Pourquoi ne pas ajouter seulement le terme de Wagner

Ce serait court à écrire. Mais sans le gauchissement, un IPE 400 de 3 m cèderait par torsion à 1 425 kN dans l'analyse, alors que sa vraie charge critique est de 3 035 kN. L'analyse refuserait des structures correctes. Les deux vont ensemble, ou aucun.

## Ce que demande un septième degré de liberté

1. Élément de poutre à quatorze degrés de liberté, formulation corotationnelle de Battini et Pacoste (2002), centre de cisaillement distinct du centre de gravité.
2. À chaque nœud, **dire si le gauchissement passe d'une barre à l'autre, est bloqué ou libre**. Cela dépend de l'assemblage : platine épaisse, raidisseurs, angle de portique. Une valeur par défaut serait une hypothèse silencieuse. C'est la vraie difficulté.
3. Charges appliquées hors du centre de cisaillement.
4. Stockage et temps : environ un tiers d'inconnues en plus pour tout le monde, donc sur option.

**Critères d'acceptation avant toute livraison** : les sept cas de torsion et les onze charges critiques déjà calculés par des coques ; dix cas publiés ; un portique entier comparé à un autre logiciel à sept degrés de liberté ; aucun changement des résultats quand l'option est éteinte.

## Décision pour la 0.26.0

- Non programmé. Le besoin immédiat, ne jamais conclure à tort, est couvert autrement : torsion vérifiée barre par barre, seuils détectés dans l'analyse, limites écrites dans chaque résultat.
- À faire après la revue par un ingénieur des hypothèses du point 2.
