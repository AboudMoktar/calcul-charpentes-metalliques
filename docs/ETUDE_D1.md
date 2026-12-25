# Étude du défaut D1 : 95,9 kN ou 36 kN ?

Cas : HEA 300, platine 500 × 400 × 30 mm, 4 M24 en deux files distantes de 400 mm, N = 200 kN de compression, M = 60 kN.m, béton C25. Combien tire la file de tiges tendue ?

## L'équilibre ne laisse qu'une inconnue

Moments autour de la file tendue, avec zc la distance du centre de compression à l'axe du poteau et 200 mm celle des tiges : **T = (M - N·zc) / (zc + 0,2)**. Tout dépend de zc.

| Hypothèse sur la compression | zc | T |
|---|---|---|
| Centre sous la semelle comprimée (EN 1993-1-8, 6.2.8.1) | 138 mm | 95,9 kN |
| Bloc à fjd contre la limite de la zone d'appui, c = 80 mm | 185 mm environ | 52 kN |
| Bloc à fjd contre le **bord** de la platine | 217 mm environ | 36 à 40 kN |

La troisième valeur suppose que la platine porte jusqu'à son bord, donc qu'elle est infiniment raide. Avec 105 mm de porte-à-faux pour 30 mm d'épaisseur, ce n'est pas le cas.

## Calcul sans hypothèse sur zc

`outils/etude_pied_poteau.py` traite la platine comme une poutre élasto-plastique posée sur un béton qui ne tire pas, plafonné à fjd, et retenue par des tiges qui ne poussent pas. Le centre de compression en résulte. Ce programme
ne partage aucune ligne avec le logiciel.

| Épaisseur | T | zc |
|---|---|---|
| 15 mm | 135,6 kN | 98 mm |
| 20 mm | 100,2 kN | 133 mm |
| **30 mm** | **84,2 kN** | **152 mm** |
| 40 mm | 81,4 kN | 155 mm |
| 60 mm | 73,7 kN | 165 mm |
| 100 mm | 63,7 kN | 179 mm |
| infiniment raide, solution directe | 58,6 kN | 187 mm |

Pour 30 mm : 82 à 91 kN selon la longueur des tiges (100 à 600 mm) et la profondeur du béton (200 à 800 mm). Le maillage (250, 500, 800 éléments) ne change rien au-delà de 0,1 kN.

## Conclusions

1. **36 kN est faux pour cette platine**, et dangereux. Même une platine infiniment raide donne 58,6 kN.
2. **95,9 kN est proche de la réalité**, 14 % au-dessus de 84,2 kN. Ce n'est pas un choix du plus prudent : la position supposée par la norme, 138 mm, est voisine de celle calculée, 152 mm.
3. **L'étude a révélé un défaut inverse.** Pour une platine mince, l'hypothèse de la norme est optimiste : 135,6 kN au lieu de 95,9 kN avec 15 mm. La norme l'admet pour l'acier, qui se déforme avant de rompre. Le béton
   autour des tiges, lui, rompt sans prévenir, et l'EN 1992-4 (6.1) n'admet alors pas de redistribution.

**Correction (D14)** : les ruptures du béton sont vérifiées avec la plus forte des deux tractions, avant et après redistribution, car le béton doit tenir dans les deux états. Les tiges, ductiles, gardent la règle de l'EN 1993-1-8.
Le calcul de contact est dans `normes/platine_contact.py`, comparé à l'étude séparée et à la solution directe d'une platine rigide.

## Limites

Flexion dans un seul plan, platine étudiée comme une poutre et non comme une plaque, béton élastique avant plafond, deux files de tiges. Une comparaison avec des essais de laboratoire et un modèle 3D reste à faire.
