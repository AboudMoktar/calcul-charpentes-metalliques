# Validation du solveur linéaire 1.0

**Statut : vérifié par des tests, non certifié.** Aucun ingénieur structure n'a encore relu ces résultats. Une revue indépendante est nécessaire avant tout usage professionnel.

## Domaine

Ossatures planes et spatiales, barres droites à section constante, élastiques, premier ordre, petits déplacements. Relâchements d'extrémité, appuis rigides, charges ponctuelles,
moments, charges réparties linéaires, poids propre.

**Non traité** : second ordre, flambement, déversement, imperfections, plasticité, assemblages semi-rigides, appuis élastiques, excentricités, déformation d'effort tranchant, gauchissement,
plaques et coques, modes propres. Ces limites figurent dans chaque note de calcul.

## Solutions connues (`tests/test_structure.py`)

| Cas | Grandeurs comparées | Écart admis |
|---|---|---|
| Console, charge en bout | Flèche, rotation, moment | 1e-10 (moment : 1e-6) |
| Poutre bi-encastrée, charge uniforme | Moments qL²/12 et qL²/24, flèche qL⁴/384EI | 1e-6 |
| Poutre encastrée-appuyée | Réaction 3qL/8, moment 9qL²/128 et sa position | 1e-6 (réaction), 1e-9 (moment) |
| Charge triangulaire | Moment qL²/(9√3) et sa position | 1e-9 |
| Charge ponctuelle, charge partielle, moment concentré | Moments et réactions | 1e-6 |
| Poutre continue à trois travées | Réactions 0,4 et 1,1 qL ; moments -0,1 et 0,08 qL² | 1e-6 |
| Portique à deux articulations | Poussée, moments d'angle et de traverse | 1e-5 |
| Ferme triangulaire | Efforts par équilibre des nœuds, absence de flexion | 1e-6 |
| Torsion, flexion déviée, section tournée | Rotation, flèches | 1e-6 |
| Poids propre, charge projetée, pression locale | Résultantes | 1e-6 |

## Invariants

Superposition ; réciprocité de Maxwell ; indépendance au repère, au déplacement de l'origine et à l'ajout d'un point intermédiaire ; continuité de la déformée ; équilibre global vérifié à
chaque analyse.

## Comparaison à un logiciel indépendant

Six ossatures 3D irrégulières tirées au hasard (18 nœuds, liaisons, sections, orientations et charges variées), comparées à **PyNite 3.3** (licence MIT, écrit par d'autres auteurs) :

- déplacements et rotations de tous les nœuds : écart inférieur à 1e-7 du maximum ;
- réactions : écart inférieur à 1e-6 kN et kN.m ;
- extrêmes de N, My, Mz par barre : écart inférieur à 0,2 % ou 0,02 kN, kN.m (PyNite lit ses extrêmes par échantillonnage).

Cette comparaison a réussi sous Linux et sur Windows (GitHub Actions, 24/12/2026).

## Refus vérifiés

Structure sans appui horizontal, portique comportant trop d'articulations, rotule en travée, barre libre en torsion, points confondus, barres superposées, partie non tenue, section incomplète,
charge hors de la barre.

## Reste à faire

Comparaison avec un logiciel du commerce sur des charpentes réelles, relecture par un ingénieur, cas publiés (par exemple les cas-tests de l'AFNOR ou de NAFEMS).
