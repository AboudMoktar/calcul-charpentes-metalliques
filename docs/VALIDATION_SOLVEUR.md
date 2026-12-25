# Validation des calculs

**Statut : vérifié par des essais, non certifié.** Aucun ingénieur structure n'a encore relu ces résultats. Une revue indépendante est nécessaire avant tout usage professionnel.

Chaque essai ci-dessous est rejoué à chaque modification, sous Linux et sur un Windows réel.

## 1. Solveur de barres 1.3

**Domaine** : ossatures planes et spatiales, barres droites à section constante, élastiques. Premier ordre, second ordre (P-Δ et P-δ), charge critique, modes propres, barres en traction seule, températures,
excentricités par bras rigides.

**Non traité** : plasticité, assemblages semi-rigides, appuis élastiques, déformation d'effort tranchant, gauchissement. Ces limites figurent dans chaque note de calcul.

### Solutions connues

| Cas | Comparé à | Écart admis |
|---|---|---|
| Console, bi-encastrée, encastrée-appuyée, poutre continue à trois travées | Formules de résistance des matériaux | 1e-5 à 1e-10 |
| Charges triangulaire, partielle, ponctuelle, moment concentré | Idem | 1e-6 à 1e-9 |
| Portique à deux articulations, ferme, torsion, flexion déviée | Idem | 1e-5 à 1e-6 |
| Barres d'Euler, quatre conditions d'appui | π²EI/(kL)² | Voir `test_analyses_avancees.py` |
| Portique déplaçable à pieds articulés | Racine de kh·tan(kh) = 6·EIt·h/(EIp·L) | Idem |
| Poutre comprimée et fléchie, console comprimée, colonne excentrée | Formules en sécante | Idem |
| Croix de Saint-André en traction seule, dilatation, fréquences d'une poutre | Équilibre et formules | Idem |

**Invariants** : superposition, réciprocité de Maxwell, indépendance au repère et à l'ajout d'un point, continuité de la déformée, équilibre global contrôlé à chaque analyse.

### Comparaison à un logiciel indépendant

- Six ossatures 3D tirées au hasard, comparées en direct à **PyNite 3.3** (licence MIT) : déplacements à 1e-7 près, réactions à 1e-6 kN, extrêmes d'efforts à 0,2 %.
- Vingt ossatures 3D enregistrées dans `tests/reference_pynite.json`, rejouées avec les bibliothèques exactes de l'installateur.
- 5 000 ossatures comparées à un calcul de rang exact pour la détection des mécanismes : aucun désaccord.

## 2. Sections et profilés

Aires, inerties et modules sont calculés sur le contour exact, congés compris, puis recoupés avec les valeurs publiées de profilés courants. Les 773 profilés livrés passent un contrôle de cohérence.

## 3. Barres, EN 1993-1-1

| Référence publiée | Contrôlé |
|---|---|
| Exemples du Centre commun de recherche européen (JRC), nᵒˢ 3 à 7 | Flambement, déversement, interaction, moment réduit |
| SOFiSTiK, cas de vérification 29 | Poteau HEA 200 maintenu à mi-hauteur |
| ECCS nᵒ 119, exemple 5 | Interaction en flexion déviée |
| ENV 1993-1-1, annexe F | Moment critique sous moments d'extrémité |
| Calcul à la main, EN 1993-1-5 | Section efficace d'une âme élancée |

Le moment critique de déversement est calculé numériquement avec la vraie répartition des moments, la hauteur de la charge et les maintiens. Essai de monotonie : augmenter l'effort ou la longueur, ou
retirer de l'acier, ne fait jamais baisser un taux.

## 4. Assemblages, EN 1993-1-8

| Type | Référence |
|---|---|
| Plat d'âme | « Steel Buildings in Europe », partie 5 (SBE) |
| Platine articulée, gousset, pieds comprimé et encastré | Exemples du JRC |
| Encastrement par platine, composant par composant | Exemple publié d'un joint poutre-poteau, tronçon en T d'un exemple Dlubal |
| Pied fortement chargé | SBE |
| **Barre soudée, éclissage** | **Calculs à la main seulement.** Aucun exemple publié comparé |

## 5. Neige et vent, EN 1991-1-3 et 1-4

- Pression dynamique recalculée formule par formule, et coefficient d'exposition à 10 m comparé à la figure 4.2.
- Coefficients de pression recopiés des tableaux 7.1, 7.2, 7.4a et 7.4b, recoupés avec deux publications.
- Résultante des charges posées comparée à une intégration indépendante par petits carreaux, pour chaque direction, sur pannes et sur arbalétriers.
- Vent opposé : image miroir exacte.

Aucun exemple publié complet de bâtiment n'a été comparé.

## 6. Plaques

Élément de plaque épaisse sans verrouillage (MITC4), membrane enrichie, voilement élastique. Écarts mesurés de 1 à 3 % :

| Cas | Référence |
|---|---|
| Appuyée, rapports 1, 1,5 et 2 ; encastrée ; charge concentrée ; quatre appuis ponctuels | Timoshenko et Woinowsky-Krieger |
| Voilement en compression et en cisaillement (k = 4,0 ; 9,34…) | Timoshenko et Gere |
| Consoles en flexion et dans le plan | Théorie des poutres |

## 7. Optimisation

Sur de petits portiques, toutes les combinaisons de profilés possibles sont analysées une par une : le résultat est toujours satisfaisant, et au plus à 4 % du plus léger. Sur une grande structure,
**le minimum absolu n'est pas garanti**.

## 8. Géométrie, plans et échanges

- Volumes des solides exacts ; fichiers STEP relus à l'identique ; fichiers IFC validés par IfcOpenShell (schéma et règles), géométrie comparée pièce par pièce.
- Cotes des plans recalculées depuis le dessin ; plan imprimé en PDF, reconverti, longueurs retrouvées.

## Reste à faire

Comparaison avec un logiciel du commerce sur des charpentes réelles, relecture par un ingénieur, cas-tests de l'AFNOR ou de NAFEMS.
