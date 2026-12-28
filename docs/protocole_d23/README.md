# D23 : protocole de comparaison aux éléments finis

**Pour un tiers.** Rien ici n'a été modélisé par l'auteur du logiciel. Tant que ces comparaisons ne sont pas faites et relues par un ingénieur indépendant, D23 reste **partiel**.

| Fichier | Contenu |
|---|---|
| [geometries.json](geometries.json) | Dix assemblages : toutes les cotes et tous les aciers, **aucun résultat** |
| [chargements.csv](chargements.csv) | 70 cas de charge, colonnes vides à remplir |
| [logiciel.json](logiciel.json) | Résultats du logiciel. **À ouvrir seulement après avoir figé les vôtres** |

Produits par `python outils/validation/protocole_d23.py`.

## Ce que le jeu fait varier

| Donnée | Valeurs |
|---|---|
| Épaisseur de platine | 10, 12, 15, 20 et 25 mm |
| Boulons | M16, M20, M24 ; 8.8 et 10.9 ; quatre ou six rangées ; débords égaux ou non |
| Poteaux | HEA 200 à HEB 340 ; un joint sans poteau |
| Aciers | S235, S275, S355 |
| Chargement | My seul ; Mz seul ; My + Mz à 0,1, 0,3 et 1 ; puis N = ±10 % de Npl |

## Modèle à construire

**N'employez aucune hypothèse du logiciel** : ni tronçons en T, ni file unique de boulons, ni limite de torsion de la semelle. Ce sont elles qu'on éprouve.

| Point | Demande |
|---|---|
| Éléments | Volumiques, au moins trois dans chaque épaisseur, ou coques justifiées par un essai de convergence |
| Étendue | Poteau : 3 fois sa hauteur de part et d'autre. Poutre : 3 fois sa hauteur. Vérifiez que doubler ces longueurs change la ruine de moins de 2 % |
| Appuis | Poteau encastré à ses deux bouts, rotation autour de son axe comprise. **Refaites G02 et G03 avec des bouts libres de tourner autour de cet axe** : la torsion de la semelle en dépend |
| Chargement | Moments au bout de la poutre par un plan rigide. N d'abord, puis les moments, à direction constante, en déplacement imposé |
| Aciers | Élasto-plastique, E = 210 000 MPa, ν = 0,3, fy et fu nominaux. Écrouissage déclaré. Recommencez un cas sans écrouissage |
| Boulons | Tige à la section résistante As, fub réel ; filetage, allongement et critère de rupture déclarés. Sans précontrainte |
| Contacts | Platine et semelle, têtes et écrous, tiges et trous. Unilatéraux, frottement déclaré (0 à 0,3). Refaites un cas sans frottement |
| Soudures | Cordons modélisés à leur gorge, ou liaison avec contrôle séparé de la contrainte |
| Grands déplacements | Oui |
| Maillage | Trois finesses. Écart des deux dernières inférieur à 3 % sur la ruine et 5 % sur la rigidité |
| Étalonnage | Avant tout, reproduisez un essai publié **sous My seul**, puis les quatre essais cités dans le [dossier](../VALIDATION_D23.md) |

## Relever

1. **Ruine** : premier atteint de : 5 % de déformation plastique dans une tôle ; rupture d'un boulon ; rupture d'une soudure ; maximum de la courbe. Dites lequel.
2. **Résistance plastique** aussi, par l'intersection des deux tangentes : la ruine ultime arrive après de grandes rotations.
3. **Rigidité initiale autour des deux axes**, à moins du tiers de la résistance.
4. **Efforts des composants** : traction de chaque boulon ; position et valeur de la compression ; contrainte dans l'âme de la poutre entre deux boulons d'une même rangée ; torsion de la semelle du poteau.
5. **Mode de ruine**, avec une image.

## Comparer

Résistances de calcul du logiciel, γM0 = 1,0 et γM2 = 1,25. Pour une comparaison au même niveau, refaites-les avec γM2 = 1,0 ou divisez votre résistance.

| Question | Résultat attendu si la méthode est sûre | Conclusion contraire |
|---|---|---|
| Résistance | My et Mz à la ruine ≥ ceux du logiciel, **dans les 70 cas** | Un seul cas en dessous : méthode à retirer ou à corriger |
| Interaction | Courbe My–Mz au-dessus de la droite du logiciel, entre les deux axes | Somme linéaire non démontrée |
| Un seul côté de l'âme chargé (hypothèse H3) | L'âme et la soudure tiennent le moment dissymétrique | FRd/2 par boulon trop favorable |
| Rigidité autour de z | À relever : le logiciel n'en donne pas | Fournit la donnée manquante |
| Prudence | Rapport tiers / logiciel, moyenne et dispersion | Au-delà de 5 : méthode sûre mais inutilisable |

**Ce protocole ne vaut pas validation.** Une fois rempli, il doit être relu et signé par l'ingénieur qui l'a exécuté, puis par un second.
