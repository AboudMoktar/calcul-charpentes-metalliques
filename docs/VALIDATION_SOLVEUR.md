# Validation des calculs

**Statut : vérifié par des essais, non certifié.** Aucun ingénieur structure n'a encore relu ces résultats. Une revue indépendante est nécessaire avant tout usage professionnel.

Chaque essai ci-dessous est rejoué à chaque modification, sous Linux et sur un Windows réel.

## 1. Solveur de barres 1.4

**Domaine** : ossatures planes et spatiales, barres droites à section constante, élastiques. Premier ordre, second ordre (P-Δ et P-δ), charge critique, modes propres, barres en traction seule, températures,
excentricités par bras rigides, déformation d'effort tranchant (en option), appuis élastiques, tassements, liaisons semi-rigides linéaires.

**Non traité** : plasticité, gauchissement, sections variables, grandes rotations, appuis à un seul sens. Ces limites figurent dans chaque note de calcul.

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

| Effort tranchant : console, poutre simple, encastrée-appuyée, charge trapézoïdale contre 64 tronçons | F·L³/3EI + F·L/GAv ; q·L²/8/(1 + 3EI/(GAv·L²)) | 1e-6 à 1e-9 ; 2e-4 pour le maillage |
| Appui élastique central, tassement d'appui | δ0/(L³/48EI + 1/k) ; 3·EI·Δ/L² | 1e-9 |
| Liaisons semi-rigides, trois raideurs | q·L²/12/(1 + 2EI/(S·L)) | 1e-7 |
| Flambement : pied semi-rigide, tête élastique, effort tranchant | β·tan β = S·L/EI ; k·L ; Engesser | 1e-3 ; 1e-6 ; 1 % |

**Invariants** : superposition, réciprocité de Maxwell, indépendance au repère et à l'ajout d'un point, continuité de la déformée, équilibre global contrôlé à chaque analyse.

### Comparaison à un logiciel indépendant

- Six ossatures 3D tirées au hasard, comparées en direct à **PyNite 3.3** (licence MIT) : déplacements à 1e-7 près, réactions à 1e-6 kN, extrêmes d'efforts à 0,2 %.
- Vingt ossatures 3D enregistrées dans `tests/reference_pynite.json`, rejouées avec les bibliothèques exactes de l'installateur.
- **Trois bâtiments entiers** sortis de la conception automatique (deux nefs sous neige, un versant sous vent, mezzanine et ouverture), lisses décalées comprises : déplacements à 1e-5 près, efforts à 0,5 %. PyNite demande une raideur infime aux nœuds libres de tourner : de 10⁻¹ à 10⁻⁹, l'écart lui est proportionnel et tombe de 4·10⁻³ à 2·10⁻¹⁰.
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
| Pied comprimé et fléchi, traction des tiges | Équilibre à la main, sept cas ; bloc de contraintes en méthode indépendante |
| Ancrage dans le béton, EN 1992-4 | CivilAxis, SkyCiv, note IDEA StatiCa : cône, extraction, éclatement, acier, bord |
| Plat d'âme avec effort normal, encastrement avec effort normal (6.24), **barre de treillis en tube carré** | **Calculs à la main seulement** |
| **Barre posée sur la semelle de son support** | Âme sous réaction d'about : SBE, partie 8, 518 kN (523 kN trouvés, χF non arrondi). Tronçons en T, boulons, âme du support : calculs à la main seulement |
| **Paroi d'un support en I sous un plat ou un gousset** | Guide SCI P358, contrôle 14 : 405 kN retrouvés ; la formule du logiciel est à 0,62 fois cette valeur. Travail virtuel, calcul de l'auteur |
| **Platine sous deux moments** | Programmation linéaire, autre méthode du même auteur. Aucun exemple publié trouvé |
| **Tube soudé sur la semelle d'un poteau (tableau 7.21)** | Calcul à la main seulement |
| **Barre soudée, éclissage** | **Calculs à la main seulement.** Aucun exemple publié comparé |

| Rigidité d'un encastrement et d'un pied (6.3) | Weynand et Jaspart ; exemple SCIA : chaque composant et Sj,ini à 1 ou 2 % |
| Traction des tiges d'un pied sans hypothèse de répartition | Poutre élasto-plastique sur béton, programme séparé : [étude D1](ETUDE_D1.md) |

## 4 bis. Fondations, bracons, séisme

| Sujet | Référence |
|---|---|
| Portance drainée, charge excentrée et inclinée | Dlubal 001910 : chaque facteur à 0,001, taux 0,771 (approche 2) et 1,117 (approche 3) |
| Portance, armature minimale, effort tranchant sans armature | SkyCiv : 723 kPa, 554 mm², 169,7 kN |
| Portance non drainée, glissement, soulèvement, renversement, massif non armé | Calculs à la main |
| Pressions sous une base partiellement comprimée | Solution exacte du triangle ; équilibre en flexion déviée |
| Fût en flexion composée | Calcul par fibres, écrit à part, cinq efforts normaux : 0,3 % |
| Tassement élastique | Coefficients publiés du rectangle souple (1,122 ; 1,532 ; 2,105) |
| Rigidité exigée d'un bracon, 4·NE/a | Valeurs propres d'une membrure sur appuis élastiques, 2 à 6 travées : 0,2 % |
| Flexion ajoutée à la panne | Le solveur, poutre à deux appuis |
| Spectre de calcul, effort à la base, répartition | Exemple du Centre commun de recherche (EUR 25204) : 2 676 et 3 621 kN, douze forces d'étage à 1,5 kN près |
| Période | 2π·√(m/k), k tirée d'une analyse statique séparée |

**Sans référence publiée** : poinçonnement excentré, ancrage des barres de semelle, bracon excentré sur un boulon.

## 5. Neige et vent, EN 1991-1-3 et 1-4

- Pression dynamique recalculée formule par formule, et coefficient d'exposition à 10 m comparé à la figure 4.2.
- Coefficients de pression recopiés des tableaux 7.1, 7.2, 7.4a et 7.4b, recoupés avec deux publications.
- Résultante des charges posées comparée à une intégration indépendante par petits carreaux, pour chaque direction, sur pannes et sur arbalétriers.
- Vent opposé : image miroir exacte.

- « Steel Buildings in Europe », partie 3, annexe B (bâtiment de 60 m sur 16 m, 8 m de haut) : pression de pointe à 0,6 % près, coefficients des façades identiques. Partie 4, annexe D : défaut d'aplomb
  d'un portique à 1 % près.
- Bâtiments de la conception : neige, neige dans les noues, poids et vent comparés à une intégration à la main ; équilibre de neuf configurations.
- Tableaux 7.3a et 7.3b (un versant) : 7.3b recoupé avec deux publications ; 7.3a recoupé, valeur par valeur jusqu'à 45°, avec la DIN EN 1991-1-4:2010 publiée au journal officiel de Basse-Saxe et deux copies de l'EN 1991-1-4. Un manuel de fabricant donne -0,8 au lieu de -0,9 en zone H à 15° ; la valeur de la norme est gardée.

Aucun exemple publié n'a été comparé pour la toiture d'un bâtiment complet.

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

## 8. Conception automatique

| Essai | Résultat |
|---|---|
| Contre-épreuve d'une solution : tous les vents, toutes les combinaisons, toutes les barres, sans présélection | Même taux maximal, à 1 % près, et aucun dépassement |
| Poteau et arbalétrier réduits d'un cran | La solution échoue : l'acier retenu est utile |
| αcr par la souplesse latérale (5.2) contre valeurs propres, portique à étage | Écart de moins de 25 %, celui de la formule |
| Chaque bout de barre | Un assemblage défini, ou la raison écrite |
| Assemblages sous toutes les combinaisons, sans présélection | Même état partout ; écart de taux inférieur à 0,02 |
| Efforts de stabilisation relus dans le modèle | Formule de 5.3.3 retrouvée ; résultante et moment en plan nuls |
| Profilé imposé insuffisant | Signalé, jamais remplacé ni accepté |
| Neuf bâtiments complets, du petit hall au pont roulant (hors essais automatiques) | Tous aboutis ; seuls restent les contrôles non programmés |

## 9. Géométrie, plans et échanges

- Volumes des solides exacts ; fichiers STEP relus à l'identique ; fichiers IFC validés par IfcOpenShell (schéma et règles), géométrie comparée pièce par pièce.
- Cotes des plans recalculées depuis le dessin ; plan imprimé en PDF, reconverti, longueurs retrouvées.

- DWG : 26 lignes, 8 cercles et 29 textes d'un dessin AutoCAD, identiques au DXF enregistré par le même AutoCAD. Neuf versions du format lues.
- Textes reconnus : dessins produits par l'essai, droits, verticaux et inclinés, tous lus juste. **Aucun plan ancien ou abîmé n'a été essayé.**

## Reste à faire

Comparaison avec un logiciel du commerce sur des charpentes réelles, relecture par un ingénieur, cas-tests de l'AFNOR ou de NAFEMS.
