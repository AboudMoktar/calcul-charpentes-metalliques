# Validation des assemblages

**Aucun assemblage n'est « validé » : aucun ingénieur indépendant ne les a relus.** Ce document dit, famille par famille, quels modes de ruine sont contrôlés et à quoi le résultat a été comparé. Les articles sont dans la [matrice normative](MATRICE_NORMATIVE.md).

| Famille | Modes contrôlés | Comparé à | Reste ouvert |
|---|---|---|---|
| Plat d'âme | Boulons sous excentricité, pression diamétrale, section brute et nette, bloc, flexion du plat, déversement du plat, soudure, paroi du support | SBE partie 5 (exemple publié) | Effort normal : à la main |
| Platine articulée | Idem, plus rotation et ductilité | JRC | |
| Gousset de contreventement | Boulons, cornière 3.10.3, bloc, Whitmore, soudure, paroi | JRC | **Gousset comprimé : voilement non traité** |
| Encastrement par platine | Rangées (tronçons en T, âme tendue), semelle comprimée, panneau d'âme, raidisseurs, soudures, 6.2.3(4) | Joint publié, tronçon en T de Dlubal, SCIA | (6.24) contestée ; **deux moments : [état « Partiel »](VALIDATION_D23.md)** ; pas d'encastrement sur l'âme |
| Joint de continuité | Idem | Formules communes | |
| Pied de poteau | Béton, tiges, platine, soudures, bêche, ancrage | JRC, SBE ; [étude D1](ETUDE_D1.md) | **Mz et torsion : à la main** |
| Barre soudée | Cordons, semelle et âme du support | À la main | **Aucune référence publiée** |
| Éclissage | Boulons, plats, sections nettes | À la main | **Aucune référence publiée** |
| Nœud de tubes | Ruine de la face, poinçonnement, écart | Formules lues dans deux publications | Recouvrement, KT |
| Pose sur semelle | Âme sous réaction, tronçons en T, boulons | SBE partie 8 | |
| Bracon | Boulon, patte, cordon, flambement, raideur | Valeurs propres d'une membrure sur appuis élastiques | Boulon unique excentré : à la main |

## Paroi du support sous un plat (D22, D32)

Règle du logiciel, hors norme : lignes de rupture, calées sur 27 calculs OpenSees au second ordre. [Dossier](VALIDATION_PAROIS.md). Un seul modèle numérique, de l'auteur du logiciel. Aucun essai de laboratoire.

## Contrôles de cohérence

- **Oubli.** Un mode de ruine attendu et non rendu par le calcul devient « non vérifié » ; l'assemblage est « Incomplet ».
- **Taux indéfini.** Jamais masqué par un taux satisfait (D51).
- **Tri des combinaisons.** 13 285 taux comparés à une vérification sans tri : aucun sous-estimé.
- **Matière.** Acier le plus faible des pièces soudées, dans les quatre familles (D48).
- **Montage.** Accès de la clé et jeux contrôlés sur la maquette.

## Ce qu'un tiers devrait vérifier d'abord

1. D23 : les dix assemblages du [protocole](protocole_d23/README.md), en éléments finis d'assemblages.
2. D22 : six parois de la [liste](VALIDATION_PAROIS.md), dont deux avec une âme très comprimée.
3. Un encastrement avec effort normal, face à une autre formule que (6.24).
4. Un plat sur tube, tableau 7.13 en main.
