# Âme d'un profilé tirée par un plat : comparaison à un logiciel indépendant

**Objet.** L'EN 1993-1-8 ne donne pas de règle pour l'âme d'un I ou d'un H tirée perpendiculairement à son plan par un plat ou un gousset (défaut D22). Le logiciel emploie des lignes de rupture. Ce sont des bornes supérieures : une démonstration de l'auteur ne suffit pas. Elles sont donc comparées à **OpenSees 3.8.0**, logiciel libre d'éléments finis de l'université de Californie à Berkeley, écrit par d'autres.

**Modèle** (`outils/validation/paroi_opensees.py`) : paroi rectangulaire, coques MITC4 à 8 couches, acier de 235 MPa presque parfaitement plastique, petits déplacements, donc sans effet de membrane. Grands bords articulés, sauf deux cas. Plat indéformable. Compression longitudinale appliquée d'abord. Résultat : plus forte charge jusqu'à une flèche de 1,5 fois l'épaisseur. Les 27 résultats sont dans `tests/reference_opensees.json` ; les essais y comparent le logiciel à chaque passage.

**Règle retenue, 0.15.0.** R = 0,75·√(1 - n²)·fy·t²·(η + 2·√2·√(1 - β))/(1 - β), plafonnée par 1,3·(1 - n) fois la solution à bords encastrés. n : compression longitudinale rapportée à fy.

| Cas, âme de 146 × 5,3 mm | OpenSees, kN | 0.15.0, kN | 0.14.0, kN |
|---|---|---|---|
| Plat de 120 le long, n = 0 | 20,1 (20,4 en maillage fin) | 18,7 | 19,3 |
| Plat de 292 le long | 27,9 | 24,9 | 27,5 |
| Plat de 75 en travers, n = 0 | 22,1 | 20,6 | 17,2 |
| Plat de 120 le long, n = 0,3 | 19,8 | 17,8 | 19,3 |
| **Plat de 120 le long, n = 0,6** | **18,2** | 15,0 | **19,3 : non sûr, 6 %** |
| Plat de 75 en travers, n = 0,6 | 18,1 | 16,5 | 17,2 |
| Plat de 120 le long, n = 0,8 | 15,5 | 10,1 | 10,1 |
| **Plat de 120 au ras d'un bord libre** | **13,4** | 11,5 | **19,3, bord non traité : non sûr, 44 %** |
| **Deux plats de 120, 30 mm entre eux, total** | **28,5** | 24,1 (contrôle d'ensemble) | **38,6, voisinage non traité : non sûr, 36 %** |
| **Deux plats de 120, 80 mm entre eux, total** | **31,3** | 25,9 | **38,6 : non sûr, 23 %** |

La 0.14.0 supposait tout plat le long du support, d'où ses valeurs prudentes pour un plat en travers. Sur les 23 cas à un plat, la règle de la 0.15.0 vaut au plus 0,98 fois OpenSees.

**Une première tentative écartée.** CalculiX 2.21 (coques S8R) donne 40,9 kN au lieu de 32,8 pour le plat de 120 à bords encastrés. Ses coques n'ont que deux points d'intégration dans l'épaisseur, ce qui surestime le moment plastique de 15 % : ce modèle ne pouvait pas servir de référence.

**Ce que cette comparaison ne dit pas.** Ni essai de laboratoire, ni référence publiée pour cette géométrie ; un seul acier ; plat centré ; voilement et second ordre non modélisés ; pas de cisaillement simultané. Le modèle est de l'auteur du logiciel, même si le calcul ne l'est pas. À faire relire par un ingénieur.

## Platine sous deux moments (D23) : non validée

Un modèle OpenSees de la platine complète, avec contact unilatéral et boulons, a été écrit et **n'a pas convergé** au-delà de l'élasticité. Aucun résultat n'en est tiré. Aucune référence publiée n'a été trouvée. La méthode reste « partielle » ; elle est restreinte en 0.15.0 : sans platine assez mince au sens de 6.4.2(2), la redistribution entre rangées n'est plus admise.
