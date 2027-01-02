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

### Structures modélisées deux fois

Sept structures décrites séparément pour le logiciel et pour OpenSees 3.8, à partir des mêmes données de projet : charges, liaisons, poids propre, températures et tassements ne sont pas transmis d'un programme à l'autre. Déplacements à 0,03 %, réactions à 0,01 %, moments à 0,25 %, fréquences à 0,8 %. [Tableau complet](BIBLIOTHEQUE_REFERENCES.md).

### Limites théoriques

| Sujet | Effet de l'absence | Quand s'en méfier |
|---|---|---|
| Flexion et torsion couplées | Le second ordre P-Δ et αcr ne les couplent pas : 13 à 51 % d'écart sur des barres très élancées, contre un calcul corotationnel. **L'option « grands déplacements » les couple**, [ci-dessous](#flexion-torsion-et-stabilité-qui-calcule-quoi) | Pannes et arbalétriers non maintenus. Le déversement réglementaire est vérifié à part (6.3.2) |
| Gauchissement, flambement par torsion | Dans aucune analyse de structure. Pris en compte barre par barre, dans Mcr, Ncr,T et Ncr,TF | Profils ouverts minces, sections en croix, barres comprimées dont la torsion n'est pas tenue |
| Grandes rotations, sans l'option | Câbles, structures très souples | Déplacement de plus de 1/20 de la portée. **Depuis la 0.18.0, sur option**, [ci-dessous](#câbles-et-grands-déplacements) |
| Défaut en arc, sans l'option | Moments sous-estimés si 5.3.2(6) le demande | Barre « Incomplet » (D64), [ci-dessous](#défaut-en-arc-calcul-à-la-main) |
| Plasticité | Pas de redistribution ; résultat prudent | Classe 1 seulement |
| Sections variables | À découper en tronçons constants | Jarrets, PRS à hauteur variable |
| Contact, appuis à un seul sens | Soulèvement non suivi | Réaction de traction sur un appui simple |
| Coques courbes | Panneaux plans seulement, au premier ordre, [ci-dessous](#panneaux-reliés-aux-barres) | Silos, tubes de grand diamètre |
| Dynamique temporelle | Modes, forces latérales et analyse modale spectrale seulement | Machines, foules |

### Flexion, torsion et stabilité : qui calcule quoi

> **Rectification (0.25.0).** Ce document et le rapport de la 0.24.0 disaient « couplage flexion-torsion non calculé ». C'est vrai du second ordre P-Δ, seul visé par la comparaison d'alors. C'est faux du logiciel dans son ensemble : l'option « grands déplacements », présente depuis la 0.18.0, calcule ce couplage. Les résultats chiffrés ne changent pas.

Trois moyens distincts, qui ne se remplacent pas :

| | Second ordre P-Δ/P-δ | Grands déplacements | Vérification EN 1993-1-1, 6.3 |
|---|---|---|---|
| Module | `structure/nonlineaire.py` | `structure/grands_deplacements.py` | `normes/ec3_barres.py`, `normes/deversement.py` |
| Formulation | Rigidité géométrique des efforts normaux, quatre tronçons par barre | Élément corotationnel à deux nœuds (Crisfield ; Battini et Pacoste), rotations finies composées, seize tronçons par barre, Newton par pas de charge | Mcr par l'énergie de Vlassov sur le diagramme réel ; Ncr,y, Ncr,z, Ncr,T, Ncr,TF ; courbes χ et χLT |
| Inconnues par nœud | 3 translations, 3 rotations petites | 3 translations, 1 rotation finie (3 paramètres). **Pas de septième inconnue de gauchissement** | Barre isolée, appuis et maintiens déclarés |
| Torsion | Saint-Venant, linéaire | Saint-Venant, rotations quelconques | Saint-Venant et gauchissement |
| Flexion et torsion couplées | **Non** | **Oui** | Oui, dans Mcr et Ncr,TF |
| Déversement élastique | Non vu | **Vu**, sans gauchissement : la charge critique trouvée est donc trop faible | Oui, avec gauchissement, défauts et plasticité : **seule vérification réglementaire** |
| Flambement par flexion | P-Δ, P-δ, αcr | Oui | Oui |
| Flambement par torsion sous effort normal | Non | **Non** : le terme de Wagner N·i0² manque | Ncr,T, Ncr,TF pour I, IPN, PRS, U, UPN, **et cornières depuis la 0.26.0** |
| Semelles inégales (dissymétrie, terme de Wagner en flexion) | Non | Non | **Depuis la 0.25.1**, dans Mcr ; déjà dans Ncr,TF |
| Centre de cisaillement hors du centre de gravité | Non | Non | U : dans Ncr,TF ; dans Mcr, charges supposées passer par lui. **Torsion d'une charge posée ailleurs : calculée à la vérification depuis la 0.26.0**, si sa position est donnée ; sinon la barre est « Incomplet » |
| Ce qui suit la perte de stabilité | Non | Refusé, avec la part de charge atteinte ; **un seuil franchi est dit même si un équilibre existe ensuite (0.26.0)** | Sans objet |

Essais du moteur de grands déplacements, un par phénomène (`tests/test_flexion_torsion.py`, `outils/validation/flexion_torsion_opensees.py`) :

| Phénomène | Comparé à | Résultat |
|---|---|---|
| Torsion uniforme seule, jusqu'à 2,5 rad | θ = Mt·L/GIt | 1e-10 |
| Déversement élastique : moment uniforme, charge répartie, charge ponctuelle, console | Formules fermées sans gauchissement (Timoshenko et Gere) | 0,4 % au plus |
| Console plate, flèche et rotation avant le déversement | OpenSees corotationnel | 0,03 % à 50 % de la charge critique, 0,3 % à 90 % |
| La même au-delà de sa charge critique | OpenSees suit la barre renversée (1,3 m) | Le logiciel **refuse**, à 94, 86 et 72 % pour 1,0, 1,1 et 1,3 fois Pcr |
| Console en L : flexion d'un bras, torsion de l'autre | OpenSees | 0,001 et 0,007 %. Le second ordre P-Δ s'en écarte de 3,2 et 7,3 % |
| Coude de 45° dans l'espace | Simo et Vu-Quoc, valeurs publiées | 1,1 % au plus |
| Flambement par torsion d'une section en croix | Formule fermée | **Non vu** : déclarée stable à 2,67 fois sa charge critique. L'essai garde cette limite |
| Gauchissement négligé | Mcr de la vérification : IPE400 sur 6 m, 230 kN.m ; IPE270 sur 5 m, 80,8 ; HEB220 sur 4 m, 608 ; IPE600 sur 12 m, 292 | 183, 69,7, 595 et 261 kN.m : 21, 14, 2 et 11 % de moins |

Ajoutés en 0.25.1 :

| Phénomène | Comparé à | Résultat |
|---|---|---|
| Déversement, bouts empêchés de tourner en travers, ou milieu tenu (translation, rotation, ou les deux) | Solution exacte : deux fois la charge des bouts à fourche | 0,3 % |
| Arc initial en travers, moment à 30, 50, 80 et 90 % de Mcr | v0/(1 − m²) et M·v/GIt | 0,7 % au plus |
| Console en U chargée sur son axe | Aucune rotation calculée, alors qu'elle se tordrait | **Limite gardée par un essai** |

**Mcr, Ncr,T et Ncr,TF de la vérification, contre un maillage de coques** (OpenSees, ASDShellQ4 corotationnel, `outils/validation/coques_flambement_opensees.py`). Une coque ne suppose ni gauchissement, ni terme de Wagner, ni centre de cisaillement : c'est la première référence du projet indépendante de la théorie des barres.

| Cas | Coques | Logiciel | Écart |
|---|---|---|---|
| I 300 × 150, 6 m et 3 m, moment uniforme | 102,5 et 283,7 kN.m | 98,9 et 277,1 | −3,5 et −2,3 % |
| Charge répartie sur la semelle du haut, du bas | 89,9 et 152,6 | 86,5 et 144,4 | −3,8 et −5,3 % |
| Bouts encastrés en travers et au gauchissement | 272,7 | 277,1 | +1,6 % |
| Semelle du haut, puis du bas, tenue au milieu | 287,0 et 115,2 | 277,1 et 114,6 | −3,5 et −0,6 % |
| Semelles 200 et 100, grande comprimée | 183,7 | 170,5 | −7,2 % |
| Semelles 100 et 200, **petite comprimée** | 66,8 | 64,8 ; **105,1 en 0.25.0** | −2,9 % ; **+57 % en 0.25.0** |
| U 150 × 100 × 8 et 160 × 120 × 10, 2 m, compression | 941 et 1 533 kN | 946 et 1 544 | +0,6 et +0,7 % |
| I à semelles inégales, 3 m, compression | 1 110 kN | 1 114 | +0,4 % |
| Croix 200 × 200 × 10, 2 m, compression | 3 291 kN | 3 231 (formule) | −1,8 % |

Les coques comptent aussi la courbure que la poutre prend avant de se déverser, favorable de 2 à 7 %, que la formule néglige. Un premier élément de coque, ShellNLDKGQ, donnait 30 % de trop sur un cas connu : écarté avant toute comparaison.

**Défaut corrigé en 0.25.1, du côté non sûr** : Mcr ignorait l'inégalité des semelles d'un profilé reconstitué. Le terme de Wagner (zj, ENV 1993-1-1, F.1) est ajouté à l'énergie ; hauteurs des charges et des maintiens comptées depuis le centre de cisaillement. Les profils à deux axes de symétrie et les U ne changent pas.

| Statut | Phénomènes |
|---|---|
| **Calculé**, contrôlé par une référence indépendante | Couplage flexion-torsion et déversement élastique sans gauchissement (grands déplacements) ; Mcr avec gauchissement, diagramme, hauteur de charge, maintiens, semelles inégales ; Ncr,T et Ncr,TF des I, PRS et U ; appuis à fourche, encastrés, libres ; défaut initial en arc saisi dans la géométrie |
| **Partiel** | Gauchissement et Wagner : dans la vérification, jamais dans l'analyse ; αcr et P-Δ : effort normal seul, aucun déversement ; profil en U : torsion à la vérification seulement, non dans les déplacements de l'analyse ; appuis intermédiaires élastiques au déversement : tout ou rien |
| **Non couvert** | Gauchissement gêné et bimoment dans l'analyse ; flambement par torsion dans l'analyse ; torsion des croix dans la vérification ; interaction 6.3.3 des sections à un axe de symétrie (« Incomplet ») ; distorsion et voilement couplés au déversement ; plasticité étalée |

**Cornières (0.26.0).** Ncr,TF est calculé (équation du troisième degré de Timoshenko) et s'ajoute à BB.1.2, qui n'en parle pas : 68 des 1 869 cas relus dépassaient leur résistance, de 7 % au plus.

Pour lever les limites qui restent, il faudrait une septième inconnue par nœud (le gauchissement) avec EIw et ses liaisons aux assemblages, le terme de Wagner, et le décalage du centre de cisaillement : [étude](ETUDE_GAUCHISSEMENT.md). **Aucune de ces capacités n'est validée par un tiers** ; l'accord avec OpenSees ne vaut que pour la résolution.

Une barre qui tourne de plus de 0,5 rad sur elle-même rend désormais l'analyse inexploitable, avec son nom : un équilibre peut exister après le renversement, ce n'est pas un état de service.

#### Torsion avec gauchissement, à la vérification (0.26.0)

`normes/torsion.py` résout exactement l'équation de Vlassov sous les couples de l'analyse, pour quatre conditions de gauchissement des bouts, et garde la plus défavorable. Contraintes normales et tangentes en chaque point de la ligne moyenne, puis von Mises.

| Cas | Comparé à | Écart |
|---|---|---|
| Sept poutres et consoles en I et en U tordues (`outils/validation/torsion_coques_opensees.py`) | Maillage de coques OpenSees | Rotation 3 %, console 6 %, contraintes 4 % au plus |
| Poutre en I, charge excentrée | SCI P385, exemple 1 : 0,053 rad ; 21,1 kN.m ; χLT ; kα | Arrondi du guide |
| Profilé en U chargé par l'âme | SCI P385, exemple 4 : 0,0225 rad ; 0,48 kN.m | Arrondi du guide |
| Trois cornières comprimées, ailes égales et inégales | Coques | 1,1 % |

Le contrôle de déversement avec torsion suit l'annexe A de l'EN 1993-6, telle que le guide SCI P385 l'étend aux poutres ordinaires. Le texte de la norme n'a pas été lu : état « Partiel ».

#### Seuils d'instabilité en grands déplacements (0.26.0)

Jusqu'à la 0.25.1, le logiciel voyait qu'un état était instable, non qu'il avait franchi un seuil pour arriver à un état stable. Une barre un peu courbe passait ainsi sa charge d'Euler sans un mot, et sous ELU191 les solives d'un bâtiment se renversaient sans que le seuil soit dit.

**Méthode.** À chaque pas, μ est la plus petite part de rigidité que les efforts laissent à la structure : K·φ = μ·Km·φ, Km étant la rigidité de la même position, matériau seul. μ vaut 1 − P/Pcr pour une barre droite, 1 − (M/Mcr)² pour un déversement. Son prolongement jusqu'à zéro annonce le seuil ; le pas se resserre à son approche. Si μ passe par un minimum puis remonte, la structure a changé de forme : le résultat est « inexploitable », et le message donne la part de charge, l'endroit, et dit s'il s'agit d'un déversement.

| Cas | Comparé à | Résultat |
|---|---|---|
| Barre d'Euler parfaite, 30 à 90 % de Pcr | 1 − P/Pcr | 0,4 % |
| La même avec excentricité de L/1000, L/100 et L/33, sous 1,6·Pcr | Pcr, soit 62,5 % | 62,7, 62,8 et 67 % : **plus la barre est imparfaite, plus le passage est progressif, et plus le seuil est annoncé haut** |
| Console pliée à 80° | Aucun seuil | Aucun annoncé, μ = 0,999 |
| Bielles en V qui se retournent | Charge limite exacte | 80 % à 1 % près, dit « point limite » |
| Bâtiment, ELU191, 4 tronçons | OpenSees : 56,2 % | 54,7 à 55 %, solive SO1-8, déversement |
| Les cinq autres cas de bâtiment | Seuils d'OpenSees | 2 à 3 % au-dessous à maillage égal, 8 % à seize tronçons |

Coût mesuré : 7 % de temps en plus sur un bâtiment de 1 781 nœuds.

Trois issues, à ne pas confondre : **bifurcation** (un autre équilibre existe, la structure y part) ; **point limite** (plus aucun équilibre voisin) ; **échec du calcul** (rien n'est établi, et c'est écrit).

**Corrigé avant livraison, après une relecture séparée.** Un pas pouvait tomber juste après un claquage et trouver l'équilibre retourné. Le mouvement d'un pas est maintenant comparé à la moyenne de ce que prévoient les rigidités tangentes avant et après lui ; au-delà de 1,25 fois, le pas est coupé. Poutre de 30 m cintrée de 206 mm : limite à 0,2159 kN/m par OpenSees piloté en déplacement, 0,215 à 0,216 ici, pour des charges de 1 à 2,6 fois la limite. Trois modes sont suivis, reconnus d'un pas à l'autre par leur forme : une partie proche de son seuil ne cache plus celui que l'autre a franchi.

**Limites.** Élastique. Sans gauchissement, donc seuil de déversement trop bas. Sans terme de Wagner, donc flambement par torsion non vu. Le seuil d'un point limite est annoncé trop haut tant qu'on en est loin. Le second ordre P-Δ ne suit pas ces seuils : il contrôle la stabilité à pleine charge, effort normal seul.

### Points réellement tenus

Nouveau en 0.26.0 (`structure/maintiens_reels.py`). Vérifier une barre avec la longueur entre deux nœuds suppose ces nœuds fixes. La fixité est maintenant calculée.

**Méthode.** Chaque pièce comprimée devient une bielle : son effort écarte ses points, la rigidité élastique de l'ossature les retient. Les modes trouvés sont ceux où des points « tenus » se déplacent, à α fois les charges ELU.

- **α d'au moins 10 : les points sont dits fixes.** C'est le critère de 5.2.1. Comme dans la formule (5.2), le flambement propre des poteaux entre étages n'entre pas dans cet α.
- **α sous 10 :** chaque barre qui se courbe dans le mode ajoute son propre flambement entre ses points, N/Ncr, à proportion de son énergie de flexion U : 1/αcr = 1/α + Σ U·(N/Ncr) / Σ U. La longueur laissée vide devient celle que donne Ncr = αcr·N : la longueur « d'après le mode d'ensemble » de 5.2.2(8). Une longueur saisie n'est pas changée ; l'écart est dit. Si les points bougent en travers et que la barre est fléchie, son déversement est « Incomplet ».
- **Chaque combinaison a son Ncr.** Ajouter une combinaison ne peut donc pas baisser un taux.

Deux passes : d'abord les plus fortes compressions de toutes les combinaisons ensemble, sans l'aide des barres tendues ; si un mode descend sous 10, chaque combinaison avec ses propres efforts, traction comprise. Sans cette seconde passe, des fermes courantes étaient refusées à tort.

Au second ordre, le balancement est dans les efforts pour la direction du défaut d'aplomb seulement (5.2.2(7)b), à 25° près : dans cette direction, seul reste compté le flambement d'une pièce entière entre ses bouts. Dans l'autre, tout compte.

| Cas | Valeur exacte | Logiciel |
|---|---|---|
| Deux poteaux de 8 m liés à mi-hauteur, HEA200, axe faible | Ncr = 432,6 kN (Euler, 8 m) | 403 kN |
| Poteau de 8 m, entretoise sur appui glissant | 432,6 kN | 403 kN |
| Ressort latéral de 1 kN/m à mi-hauteur | 434 kN (αcr de l'ossature) | 404 kN |
| Poteau HEB200 tenu à 5 m, qui dépasse de 3 m | αcr = 1,278 (à la main, poutre à deux travées) | 1,211 |
| Arc de 20 m en huit barres, sans maintien latéral | αcr = 0,137 | Taux de 6,8, soit 1/0,147 |
| 2 176 ossatures tirées au hasard, αcr < 10, **points non fixes** | αcr de l'ossature entière, autre module | **Jamais au-dessus** (1,000 au plus) |
| 957 ossatures tirées au hasard, αcr < 10, **points dits fixes** (α ≥ 10) | De même | 5 au-dessus de 1,01, à αcr de 8,1 à 9,4 ; au pire 1,57 à αcr = 9,14. Étude ci-dessous |

Tirages : huit graines (2, 7, 11, 12, 13, 21, 22, 23), 80 structures par famille, avec `outils/validation/points_tenus.py`. Cadres, étages contreventés, files à lisses, treillis, halls, écrits par un relecteur séparé. Rapport médian à la valeur exacte : 1,00 pour les halls, les lisses et les étages contreventés, 0,80 pour les cadres, 0,77 pour les treillis.

**Ce que le seuil de 10 coûte.** Pour des points dits fixes, l'effet du déplacement est négligé, comme l'EN 1993-1-1 le permet. Ncr peut alors être trop grand.

Les cinq dépassements, un par un (`outils/validation/depassements_points_fixes.py`, essai `tests/test_points_fixes.py`). αcr refait par OpenSees, poutres corotationnelles, six éléments par barre, signe des valeurs propres de la rigidité tangente :

| Ossature | αcr du logiciel | αcr d'OpenSees | Ncr/N retenu | Taux de flambement | Le même avec l'αcr d'OpenSees |
|---|---|---|---|---|---|
| Cadre plan, graine 2 | 9,378 | 9,396 | 9,883 | 0,225 | 0,230 |
| File à lisses, graine 2 | 9,323 | 9,351 | 9,763 | 0,195 | 0,257 |
| Cadre 3D, graine 12 | 9,135 | 9,218 | 14,365 | 0,228 | 0,261 |
| File à lisses, graine 12 | 8,102 | 8,269 | 10,166 | 0,142 | 0,213 |
| Cadre plan, graine 13 | 9,112 | 9,203 | 11,500 | 0,278 | 0,296 |

- **Origine.** L'ossature se déplace à un multiplicateur α un peu supérieur à 10, sans le flambement propre des poteaux ; avec lui, αcr passe sous 10. Le logiciel s'arrête au premier, comme la formule (5.2).
- **Risque.** Dans ces cinq cas, aucun : la barre est au tiers de sa résistance au plus. De 8 à 12 % de charge en plus suffisent pour que α passe sous 10 et que le logiciel réponde « Incomplet », bien avant que le taux exact n'approche 1.
- **Pire cas possible.** Il faudrait un poteau trapu, chargé à sa pleine résistance, avec l'écart de 1,57 : le calcul à la main (courbe c, λ̄ de 0,27 à 0,33) donne 4 % sur le taux. Le logiciel peut donc dire 0,97 pour 1,01. C'est l'approximation que l'EN 1993-1-1 admet à αcr = 10 ; elle n'est pas supprimée, elle est dite.

**Barres qui retiennent l'ossature.** Au premier ordre, si α < 10, leurs efforts sont multipliés par 1/(1 - 1/αcr) (5.2.2(5)B). Le taux obtenu compte s'il est d'au plus 1 et si αcr ≥ 3 ; sinon la barre est « Incomplet » et le second ordre est demandé. Sur un poteau encastré qui retient cinq bielles, αcr de 3,7 à 9 : taux amplifié de 0,728 à 0,596, contre 0,725 à 0,593 au second ordre. Un assemblage ou une fondation relié à une barre concernée est « Incomplet » : ses efforts ne sont pas amplifiés.

**Déversement d'ensemble, poutre et pannes.** Entre deux points supposés tenus, une poutre fléchie verse aussi si ces points se déplacent ensemble en travers. L'énergie du moment, -Σ Δv·(Mj·θj - Mi·θi)/L, est comparée à la rigidité élastique de l'ossature ; sous un multiplicateur de 10, la barre est « Incomplet ». Deux IPE 300 de 12 m liés par trois pannes, sans contreventement : multiplicateur 0,364, contre 0,360 à la main (moment critique de la poutre de 12 m sans gauchissement, C1 = 1,15). Ils étaient dits satisfaits à 0,97 ; avec des diagonales, ils le restent. Deux choses sont négligées du côté non sûr : la hauteur des charges au-dessus de l'axe, et l'effort normal, que l'autre contrôle juge à part. Ce contrôle interdit de conclure ; il ne calcule pas la résistance de l'ensemble.

**Limites.** Ce n'est **pas une borne démontrée** : le mode réel diffère de celui des bielles. Le résultat peut être bien trop bas, jusqu'à cinq fois pour un treillis mal tenu : refus à tort possible. La référence est le αcr du logiciel lui-même, par un autre module ; seuls quelques cas sont recoupés à la main. Les combinaisons gardées par le tri ne sont pas choisies pour la stabilité d'ensemble : une combinaison écartée peut faire flamber l'ossature un peu plus tôt. La règle qui dit où une pièce est attachée (appui, barre à 60° au plus, barre au moins aussi raide) reste un choix de l'auteur, à faire relire.

### Câbles et grands déplacements

Depuis la 0.18.0, sur option (`structure/grands_deplacements.py`). Élément de poutre corotationnel, seize tronçons par barre ; câble en vingt-quatre segments droits, sans flexion ni compression. La charge monte par pas. Un pas est refusé si l'équilibre n'est pas atteint, s'il est instable, ou si la structure a **sauté** vers un équilibre lointain (claquage).

| Cas | Comparé à | Écart |
|---|---|---|
| Efforts de l'élément | Dérivées de son énergie, écrite à part | 1e-7 |
| Console, force transversale jusqu'à 10·EI/L² | Élastique exacte (intégrales elliptiques) | 0,02 % |
| Console enroulée en cercle complet | Cercle | 0,1 % |
| Barre comprimée d'Euler | Refus entre 99 et 101 % de la charge critique | 1 % |
| Deux bielles en V (von Mises) | Formule fermée ; refus à 80 % ± 1 quand la charge limite vaut 80 % | 1e-5 |
| Câble pesant, tendu, mou, incliné, 25 % de surlongueur | Chaînette élastique (Irvine) | 0,2 % |
| Portique à croix détendue | Analyse au second ordre du logiciel : l'écart s'annule avec la charge | 0,6 % à 58 mm |
| Ossature à αcr = 1,9, mât haubané, câble porteur, équerre dans l'espace | **OpenSees**, structures décrites deux fois | 0,5 ; 0,2 ; 0,1 ; 0,1 % |
| Hangar entier EXEMPLE-1, trois combinaisons | **OpenSees**, transformation corotationnelle | 2,3 % sur un déplacement, 0,08 kN sur les réactions |

**Ce que cela règle.** L'analyse au second ordre s'écarte de 15 à 18 % d'OpenSees sur les déplacements des lisses fléchies dans les deux sens, faute de coupler la flexion et la torsion. Les grands déplacements ramènent cet écart à 2,3 % au plus.

**D'où viennent les 2,3 %.** Une lisse coulissante s'écarte de son point d'attache : l'effort qu'elle y laisse tord le poteau (8,86 kN × 3,3 mm = 0,029 kN.m, la torsion relevée). L'élément de liaison d'OpenSees néglige ce bras. Le poids propre des tirants y fait aussi naître une tension, qu'OpenSees néglige : pour comparer, ce poids est posé à leurs bouts, des deux côtés.

**Limites.**

- Ni plasticité, ni gauchissement, ni flambement par torsion sous effort normal, ni défaut en arc, ni charge suiveuse. αcr et modes propres refusés s'il y a des câbles.
- Seize tronçons par barre : 1,5 % d'erreur sur les déplacements de l'ossature à αcr = 1,9, 0,3 % sous 70 % de sa charge.
- Un tirant est un seul tronçon. La tension que fait naître son propre poids, bouts bloqués, est sous-estimée : 3,3 kN au lieu de 4,2 pour une cornière de 7 m. Tendu à 5 kN par la structure, l'écart est nul.
- **Résistance des câbles et de leurs ancrages non vérifiée** (EN 1993-1-11) : un câble est toujours « Incomplet ».
- Durée : 2 à 7 s par combinaison pour un petit hall, plus pour un grand.

### Défaut en arc, calcul à la main

EN 1993-1-1, 5.3.2(6). Trois choses distinctes :

| | |
|---|---|
| **Négliger** le défaut | Permis dans l'analyse qui donne les efforts pour 6.3, dont les courbes de flambement le couvrent déjà |
| Devoir l'**introduire** | Ossature sensible au second ordre (αcr < 10), **et** une attache résistant au moment à un bout au moins, **et** λ̄ > 0,5·√(A·fy/NEd) |
| Le **traiter** | Défaut e0 du tableau 5.1, ou charges équivalentes (5.3.2(7)). **Depuis la 0.17.2, sur option**, [ci-dessous](#défaut-en-arc-introduit-dans-lanalyse) |

λ̄ est pris « dans le plan, la barre étant supposée articulée à ses extrémités ». La longueur est donc celle de la barre, non une longueur de flambement.

**Cas.** Poteau HEA 200, S355, 6,00 m, encastré en pied. A = 53,83 cm², iz = 4,98 cm.

1. λ1 = 93,9·√(235/355) = 76,4
2. λ̄z = (6 000/49,8)/76,4 = 1,577
3. Seuil : NEd = A·fy·(0,5/λ̄z)² = 5 383 × 355 × 0,1005 = **192 kN**
4. Autre voie : Ncr,z = π² × 210 000 × 1 336·10⁴/6 000² = 769 kN, et 0,25·Ncr,z = 192 kN

Le logiciel change d'état entre 190 et 194 kN. Ncr est aussi retrouvée par différences finies, à 0,3 % près. **Avec une longueur de flambement saisie de 3 m, la 0.17.0 plaçait ce seuil à 769 kN** : un poteau à 400 kN n'était pas signalé.

| État rendu | Quand |
|---|---|
| Sans objet, avec sa raison | Jamais comprimée ; αcr ≥ 10 ; aucune attache résistant au moment |
| Condition remplie | NEd ≤ 0,25·Ncr : le défaut peut être négligé |
| Incomplet | Condition non remplie, ou données invalides |
| « Non satisfait » | **Jamais** : dépasser le seuil n'est pas une ruine, mais une obligation que le logiciel ne sait pas remplir |

**À faire relire.** Une pièce coupée en plusieurs barres par la saisie est prise entière, entre points tenus. Un point est tenu par un appui, ou par une barre à 60° au plus de la direction étudiée, ni tirant ni console. Le texte ne donne pas cette règle. αcr inconnu n'écarte pas la clause.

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
| **Platine sous deux moments** | Programmation linéaire, 800 cas ; quatre essais de laboratoire publiés, côté sûr. **Partiel** : [dossier](VALIDATION_D23.md) |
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

| Analyse modale, phases, parties | [Ci-dessous](#analyse-modale-phases-et-parties) |

### Analyse modale, phases et parties

Depuis la 0.19.0. Structures décrites deux fois : dans l'essai, et dans un programme OpenSees séparé (`outils/validation`).

| Cas | Comparé à | Écart |
|---|---|---|
| Ossature en L à deux niveaux, irrégulière, modes couplés : effort à la base | **OpenSees**, CQC et racine de la somme des carrés | 0,2 % |
| La même : 92 efforts d'extrémité notables | idem | 0,4 % |
| La même, réglage ordinaire : tous ces efforts | idem | de -0,4 à +6 %. L'excès vient de la majoration annoncée, 5 % |
| Portique symétrique : effort à la base | Masse × ordonnée du spectre | 0,1 % |
| Torsion accidentelle | Moment de 5 % de la longueur, résultante nulle | 1e-6 |
| Masse des modes et cas résiduel | Masse libre totale | 0,2 % |
| Poutre posée travée par travée ; poutre étayée puis désétayée | Formules exactes | 1e-6 |
| Étai retiré d'un portique | Superposition de deux analyses ordinaires | 1e-8 kN |
| Ossature spatiale, quatre étapes, un étai et un appui retirés : 792 efforts et les réactions | **OpenSees**, barres ajoutées sans contrainte | 2e-4 kN |
| La même avec six tirants en traction seule, poussées qui changent de sens | **OpenSees** ; mêmes tirants détendus à chaque étape | 2e-3 kN |
| Montage calculé par accroissements, puis en déplacements totaux | Les deux écritures du logiciel, sans tirant détendu, appui élastique compris | 1e-8 kN |
| Portique sorti du hall EXEMPLE-1 | La structure complète, au premier ordre, au second et en grands déplacements | 1e-6 ; 1e-4 ; 1e-4 |

**Un écart expliqué.** OpenSees trace une barre nouvelle entre les positions déplacées de ses extrémités. Avec l'acier réel, cela change les efforts de 0,2 % (0,09 kN sur 56 kN). Le premier ordre ignore cet effet : pour comparer, le module est multiplié par 10 000 dans OpenSees, ce qui ne change pas les efforts au premier ordre.

**Ce qui n'est pas comparé** : la composante verticale et la torsion accidentelle n'ont été confrontées qu'à des calculs à la main ; les halls entiers sous séisme modal n'ont pas été calculés par un autre logiciel.

**Sans référence publiée** : poinçonnement excentré, ancrage des barres de semelle, bracon excentré sur un boulon.

### Panneaux reliés aux barres

Depuis la 0.20.0. Flexion MITC4, membrane à modes incompatibles corrigés, rotation normale liée à la matière par pénalité (`structure/panneaux.py`).

| Cas | Comparé à | Écart |
|---|---|---|
| Mouvements de solide, états constants sur des mailles irrégulières et inclinées | Solution exacte | 1e-9 |
| Plaque mince carrée appuyée, puis encastrée, 16 × 16 | Timoshenko, flèche | 0,1 et 0,3 % |
| Moment au centre de la plaque appuyée | Timoshenko | 1 % |
| Voile en console dans son plan ; rotation de son bout | Flexion et cisaillement | 1,1 % ; 0,1 % |
| Membrane de Cook, mailles obliques, 16 × 16 | Valeur admise, 23,96 | 0,4 % |
| Bande de tôle posée sur une poutre décalée | Section composée (Steiner) | 1,5 % |
| Plancher et voile sur ossature, trois chargements : déplacements | **OpenSees**, ShellMITC4 | 0,02 % |
| La même : poteaux libres | idem | 0,001 du plus fort effort |
| La même : poutres le long du plancher | idem | jusqu'à 4 % du plus fort effort, à mailles de 0,25 m ; l'écart diminue avec la maille |
| Tirant détendu sous un plancher | La structure sans ce tirant | 1e-5 |
| Séisme : masse, période, cisaillement du voile | Calcul à la main ; forces latérales contre analyse modale | 0,1 % ; 1e-6 ; 35 % admis, les deux méthodes diffèrent |

**À savoir.** Le long d'un panneau, l'effort tranchant d'une poutre près de ses bouts dépend du maillage : le panneau et la poutre s'y partagent l'effort sur la dernière maille. L'effort dans la direction des coins rentrants aussi.

### Surfaces de charge et descente de charges

Depuis la 0.21.0 (`structure/surfaces.py`, `descente.py`).

| Cas | Comparé à | Écart |
|---|---|---|
| Solives parallèles, charges de rive et intérieures | Calcul à la main | 1e-6 |
| Dalle rectangulaire sur quatre côtés, trapèzes et triangles | Calcul à la main | 1e-6 |
| Contour quelconque, plusieurs sens portants : force **et moment** reportés, une direction | Résultante de la surface | 1e-4 (arrondi des cotes) |
| Trémie, toiture inclinée, charge projetée, pression normale | Calcul à la main | 1e-6 |
| Réactions contre charges, poids propre et panneaux compris | Équilibre de chaque cas | 1e-6 kN |

| Équilibre EQU : poutre en porte-à-faux, boîte sous vent et neige, plancher débordant | Calcul à la main | 1e-6 |
| Parts qui retiennent et qui renversent, 20 charges quelconques | Somme indépendante sur 20 000 points par charge | 1e-5 |

| Glissement et poids des massifs | Calcul à la main | 1e-6 |

**Doubles comptages.** 21 essais : ce qui en est un, et ce qui n'en est pas un (autre désignation, autre nature, neiges exclusives, sens contraire, panne faîtière chargée par ses deux versants). Ce sont des indices, non une preuve.

**À savoir.** « Deux directions » donne chaque point à la barre la plus proche. C'est l'usage pour une dalle appuyée sur ses quatre côtés, non un calcul de dalle : le moment d'ensemble n'est exact que pour un contour symétrique. Aucun autre logiciel n'a servi de comparaison pour ces reports.

### Bâtiments à étages

| Contrôle | Référence | Résultat |
|---|---|---|
| Bâtiment contreventé, 3 × 2 travées, 3 niveaux, trémies, archives, vent, défauts d'aplomb ; trois combinaisons, second ordre | **OpenSees 3.8**, `elasticBeamColumn`, PDelta | 0,034 % au plus sur les déplacements, 0,004 % sur les moments |
| Le même à portiques dans les deux directions | Idem | 0,042 % au plus sur les déplacements, 0,038 % sur les moments ; effets du second ordre : 30 % |
| Modes propres | Idem | 0,0002 % ; pour le contreventé, OpenSees n'a pas trouvé le sixième |
| Charges de plancher, chevêtre, escalier, zone d'archives, damier | Calcul à la main | Arrondi |
| Vent sur chaque façade, cpe et hauteur de référence | EN 1991-1-4, tableau 7.1, à la main | 0,01 % |
| Défaut d'aplomb : somme par étage | φ fois la charge que l'étage apporte | 0,1 % |
| Membrane : même moment dans les solives qu'avec la poutre au vent ; files voisines entraînées ensemble | Comparaison interne, sans référence extérieure | 0,2 % ; 20 % |

`python outils/validation/batiment_etages.py`, puis `ossature_opensees.py`. OpenSees refait la résolution, pas la modélisation, ni les charges, ni les normes.

**Les six cas où OpenSees corotationnel s'écartait ou s'arrêtait (réexaminés en 0.25.1).** Deux phénomènes s'y superposent : un échec de convergence, et une instabilité réelle. La 0.25.0 les avait mêlés. `outils/validation/stabilite_batiments.py` les sépare, **sans aucun blocage ajouté** :

- mêmes équations, mais pas de charge réduit à chaque échec : **les six cas vont à 100 %**. Les arrêts à 45, 54, 56, 87 et 94 % étaient donc numériques ;
- rigidité tangente d'OpenSees relevée le long du chemin : dans **cinq cas sur six**, elle prend des valeurs propres négatives bien avant la pleine charge. C'est un déversement élastique. **Cette instabilité est physique** : elle appartient à la structure modélisée, dont les poutres ne sont pas maintenues ;
- passé ce seuil, le calcul suit des poutres renversées de 65 à 95°. Trois de ces états ont encore des valeurs propres négatives à 100 % : ils ne sont même pas stables. **Atteindre 100 % ne veut donc pas dire que le bâtiment tient.**

| Cas | αcr (P-Δ) | Pas fixes : arrêt | Pas adaptés | Seuil sur le chemin d'origine | Valeurs propres négatives : juste après le seuil ; à 100 % | Rotation à 100 % |
|---|---|---|---|---|---|---|
| Contreventé, ELU265 × 1,00 | 2,28 | 56 % | 100 % | **56,2 %** | 2 ; 0 | 80° |
| Contreventé, ELU235 × 1,09 | 3,26 | 87 % | 100 % | **51,7 %** | 2 ; 2 | 74° |
| Contreventé, ELU12 × 8,53 | 25,60 | 45 % | 100 % | **29,4 %** | 9 à 29,5 % ; 9 | 96° |
| Portiques, ELU191 × 1,00 | 2,60 | aucun | 100 % | **56,2 %** | 2 ; 0 | 75° |
| Portiques, ELU235 × 1,03 | 3,10 | 54 % | 100 % | **54,5 %** | 1 ; 1 | 78° |
| Portiques, ELU20 × 2,64 | 7,91 | 94 % | 100 % | aucun : rotation progressive, 0,15 rad à 73,6 % | 0 ; 0 | 67° |

**Ce que fait le logiciel.** Son option « grands déplacements » (seize tronçons par barre) refuse ces combinaisons et nomme le déversement, à 52, 48 et 27 % pour le bâtiment contreventé, 50 % pour les portiques sous ELU235. Au même maillage qu'OpenSees, quatre tronçons : 54,7, 50,2, 28,5 et 53,1 %, soit 3 % sous les seuils ci-dessus. Deux exceptions : sous ELU191, il passe le seuil et suit les poutres renversées jusqu'à 97 % (seize tronçons) ; sous ELU20, il rend à seize tronçons un équilibre où une poutre a tourné de 80°, et le dit inexploitable. **Il ne signale donc pas toujours la charge de bifurcation elle-même**, parfois seulement l'état qui suit.

**Défaut corrigé en 0.25.1** : pour le bâtiment contreventé, ce refus nommait des poteaux, qui n'y sont pour rien. Le mode cherché est maintenant celui dont la rigidité a le plus baissé depuis l'état sans charge. Le message nomme SO1-8 et SO1-9, les solives que la vérification 6.3.2 refuse aussi. **Rectification** : les 55, 50, 29, 53 et 93 % donnés en 0.25.0 étaient obtenus à quatre tronçons, non à seize comme l'option.

**Le second ordre P-Δ et αcr ne voient rien de cela** : αcr vaut 2,28 à 25,6 dans ces cas, alors que les poutres se déversent à 29 à 56 % de la charge. Seule la vérification 6.3.2 le prend en compte : SO1-8 et SO1-9 (IPE270), M = 151 kN.m pour Mcr = 70 kN.m, taux 2,54 ; PX-C2-1, taux 1,61.

**Les blocages sont un diagnostic, pas une correction.** `outils/validation/corotationnel_batiments.py` bloque la rotation propre des poutres continues à 259 nœuds et garde droites les diagonales détendues. Séparées, les deux modifications ne jouent pas le même rôle :

| Modification seule | Effet |
|---|---|
| Rotations bloquées | Les six cas ont leur équilibre à 100 %, rotations de 0,015 à 0,15 rad. C'est donc bien la rotation propre des poutres qui cause l'instabilité |
| Diagonales gardées droites, un élément par tronçon | Aucun effet : 56, 87 et 45 %, comme sans elle |
| Diagonales gardées droites, quatre éléments par tronçon | Lève un arrêt précoce à 15, 14 et 1 %, dû à des tirants détendus qui flambent sous leur propre poids sans rien porter. Les poutres se renversent ensuite de même |

Aucun élément du bâtiment ne fournit ces blocages dans le modèle. Ils servent à comparer le second ordre P-Δ à un autre logiciel, poutres supposées maintenues, et à rien d'autre :

| Cas, rotations bloquées, 4 éléments | Plus grand déplacement, OpenSees | Second ordre du logiciel |
|---|---|---|
| Contreventé, ELU265 | 50,28 mm | 50,28 mm |
| Contreventé, ELU235 | 54,65 mm | 54,65 mm |
| Contreventé, ELU12 | 100,16 mm | 100,14 mm |
| Portiques, ELU191 | 39,66 mm | 39,65 mm |
| Portiques, ELU235 | 181,06 mm | 181,71 mm |
| Portiques, ELU20 | 451,48 mm | 458,63 mm |

Composante par composante, l'écart horizontal reste sous 3,0 % du plus grand déplacement. L'abaissement des nœuds quand les poteaux s'inclinent, lui, n'est pas dans le second ordre P-Δ : 23 mm au pire, pour 459 mm de dévers. Les échecs d'OpenSees sont gardés dans les références (`tests/opensees/BATIMENT-corotationnel.json`, `BATIMENT-stabilite.json`).

**Ce que cela veut dire pour le projet.** Ces bâtiments ne tiennent que si leurs solives et leurs poutres sont réellement maintenues : bac fixé, dalle, liernes ou bracons, calculés et déclarés. Le logiciel ne suppose aucun maintien.

**Limites.** Aucun bâtiment réel n'a été comparé. Les défauts d'aplomb suivent X et Y, jamais une diagonale. Une seule méthode de poutre au vent par plancher.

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

## 10. Campagne de la 0.16.0

Tolérances fixées avant l'essai par la mission d'audit : résidus 0,1 %, déplacements, réactions et efforts 1 %, fréquences et résistances 2 %, reproductibilité 0,01 %. Rejoué par `tests/test_audit_0_15_1.py`.

### Solutions connues (`outils/validation/campagne_analytique.py`)

| Cas | Objectif | Données | Hypothèses | Référence | Grandeur | Logiciel | Référence | Écart | Tolérance | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| S1a | Flèche d'une console | console de 4 m, IPE 300 (A 53,8 cm², Iy 8 356 cm⁴), E 210 000 MPa ; 10 kN au bout | Euler-Bernoulli, premier ordre | Résistance des matériaux : F·L³/(3·E·I) | flèche au bout (mm) | 12,157 | 12,157 | 2,9223e-14 % | 1 % | satisfait |
| S1b | Moment d'encastrement | console de 4 m, IPE 300 (A 53,8 cm², Iy 8 356 cm⁴), E 210 000 MPa ; 10 kN au bout | Euler-Bernoulli, premier ordre | Résistance des matériaux : F·L | moment à l'appui (kN.m) | 40 | 40 | 1,7764e-14 % | 1 % | satisfait |
| S2a | Flèche sous charge répartie | poutre sur deux appuis de 6 m, IPE 300 (A 53,8 cm², Iy 8 356 cm⁴), E 210 000 MPa ; 12 kN/m | Euler-Bernoulli, premier ordre | Résistance des matériaux : 5·q·L⁴/(384·E·I) | flèche à mi-portée (mm) | 11,54 | 11,54 | 7,6965e-14 % | 1 % | satisfait |
| S2b | Moment en travée | poutre sur deux appuis de 6 m, IPE 300 (A 53,8 cm², Iy 8 356 cm⁴), E 210 000 MPa ; 12 kN/m | Euler-Bernoulli, premier ordre | Résistance des matériaux : q·L²/8 | My maximal (kN.m) | 54 | 54 | 1,1842e-13 % | 1 % | satisfait |
| S3 | Moment d'encastrement parfait | poutre bi-encastrée de 6 m ; 12 kN/m | Euler-Bernoulli, premier ordre | Résistance des matériaux : q·L²/12 | moment à l'appui (kN.m) | 36 | 36 | 0 % | 1 % | satisfait |
| S4 | Réaction d'un appui intermédiaire | deux travées de 6 m ; 12 kN/m | Euler-Bernoulli, premier ordre | Théorème des trois moments : 1,25·q·L | réaction centrale (kN) | 90 | 90 | 0 % | 1 % | satisfait |
| S5a | Portique hyperstatique | portique encastré, h 5 m, l 8 m, même profilé ; 20 kN en tête | Euler-Bernoulli, premier ordre ; raccourcissement des barres compris dans le logiciel, négligé dans la référence | Kleinlogel, Rahmenformeln : H·h/2·(3k+1)/(6k+1), k = h/l | moment en pied (kN.m) | 30,37 | 30,263 | 0,35416 % | 1 % | satisfait |
| S5b | Équilibre global des forces | portique encastré, h 5 m, l 8 m, même profilé ; 20 kN en tête | somme refaite à partir des charges et des réactions | 0 | résidu relatif, % (-) | 2,2027e-14 | 0 | 2,2027e-12 % | 0,1 % | satisfait |
| S5c | Équilibre global des moments | portique encastré, h 5 m, l 8 m, même profilé ; 20 kN en tête | idem, moments par rapport à l'origine | 0 | résidu relatif, % (-) | 1,3678e-14 | 0 | 1,3678e-12 % | 0,1 % | satisfait |
| S6 | Barre de treillis | triangle 6 × 4 m articulé ; 60 kN au sommet | barres articulées | Équilibre du nœud : F/2·5/4 | compression de la barre inclinée (kN) | 37,5 | 37,5 | 3,7896e-14 % | 1 % | satisfait |
| S7 | Torsion uniforme | console de 3 m ; 0,5 kN.m autour de son axe | Saint-Venant, sans gauchissement | Résistance des matériaux : T·L/(G·It) | rotation au bout (mrad) | 92,395 | 92,395 | 0 % | 1 % | satisfait |
| S8a | Effet P-Δ | poteau en console de 5 m ; 600 kN en tête et 5 kN horizontaux | second ordre, matériau élastique, barre droite | Équation différentielle : F/(N·k)·(tan kL - kL), k = √(N/EI) | déplacement en tête (mm) | 18,081 | 18,081 | 0,00059761 % | 1 % | satisfait |
| S8b | Moment du second ordre en pied | poteau en console de 5 m ; 600 kN en tête et 5 kN horizontaux | idem | F·tan(kL)/k | moment en pied (kN.m) | 35,849 | 35,849 | 0,00018085 % | 1 % | satisfait |
| S9 | Effet P-δ | poutre simple de 8 m, tenue latéralement tous les mètres ; 5 kN/m et 1000 kN de compression | second ordre, barre droite | q/k²·(sec(kL/2) - 1) | My maximal (kN.m) | 64,136 | 64,136 | 0,00071838 % | 1 % | satisfait |
| S10a | Charge critique, barre bi-articulée | poteau de 5 m, 100 kN en tête | élastique, barre droite | Euler : π²·E·I/(β·L)² | αcr (-) | 5,01 | 5,0074 | 0,051214 % | 1 % | satisfait |
| S10b | Charge critique, barre en console | poteau de 5 m, 100 kN en tête | élastique, barre droite | Euler : π²·E·I/(β·L)² | αcr (-) | 17,319 | 17,319 | 0,0032766 % | 1 % | satisfait |
| S11a | Fréquence propre n° 1 | poutre simple de 6 m, masse 42,2 kg/m | masses concentrées, 24 parties | k²·π/(2·L²)·√(E·I/m) | fréquence (Hz) | 28,136 | 28,136 | 2,0472e-05 % | 2 % | satisfait |
| S11b | Fréquence propre n° 2 | poutre simple de 6 m, masse 42,2 kg/m | masses concentrées, 24 parties | k²·π/(2·L²)·√(E·I/m) | fréquence (Hz) | 112,55 | 112,55 | 0,00033158 % | 2 % | satisfait |
| S11c | Orthogonalité des deux modes | idem | produit par la matrice de masse | 0 | φ1·M·φ2 normé (-) | 6,467e-13 | 0 | 6,467e-11 % | 0,1 % | satisfait |
| S12 | Barre décalée par bras rigides | poteau de 4 m, axe décalé de 0,20 m ; 50 kN au point | Euler-Bernoulli, premier ordre | Statique : N·e, constant | My de la barre (kN.m) | 10 | 10 | 0 % | 1 % | satisfait |
| S13 | Reproductibilité | portique du cas S5, second ordre, calculé deux fois | — | même calcul | plus grand écart sur les efforts (kN) | 0 | 0 | 0 % | 0,01 % | satisfait |
| R1 | Module plastique | IPE 300, congés compris | contour exact | Catalogue ArcelorMittal : 628,4 cm³ | Wpl,y (cm³) | 628,36 | 628,4 | 0,0065784 % | 2 % | satisfait |
| R2 | Aire de cisaillement | IPE 300 | EN 1993-1-1, 6.2.6(3)a | Catalogue ArcelorMittal : 25,68 cm² | Avz (cm²) | 25,682 | 25,68 | 0,0075031 % | 2 % | satisfait |
| R3 | Boulon tendu | M16 classe 8.8 | tableau 3.4, γM2 = 1,25 | Manuel SCIA Engineer « Steel Connections » : 90,43 kN | Ft,Rd (kN) | 90,432 | 90,43 | 0,0022117 % | 2 % | satisfait |
| R4 | Boulon cisaillé | M16 classe 8.8, filetage cisaillé | tableau 3.4 | Même manuel : 60,29 kN | Fv,Rd (kN) | 60,288 | 60,29 | 0,0033173 % | 2 % | satisfait |
| R5 | Courbe de flambement b | élancement réduit 1,0 | EN 1993-1-1, 6.3.1.2 | Formule (6.49) à la main ; tables publiées : 0,597 | χ (-) | 0,59702 | 0,59702 | 0 % | 2 % | satisfait |
| R6 | Cordon d'angle | gorge 1 mm, S235 | EN 1993-1-8, 4.5.3.3 | 360/(√3·0,8·1,25) à la main | fvw,d (MPa) | 207,85 | 207,85 | 0 % | 2 % | satisfait |

### Trois bâtiments entiers contre OpenSees 3.8, second ordre compris (`outils/validation/ossature_opensees.py`)

Seule la résolution est comparée : nœuds, barres, liaisons, charges et propriétés viennent du logiciel. Au second ordre, les charges sont multipliées pour ramener αcr à 3, afin que ses effets soient bien plus grands que l'écart cherché. αcr est ici celui de la barre la plus près de flamber entre ses nœuds, non celui de l'ensemble (48,6 et 23,1 pour EXEMPLE-1 et 3).

| Projet, combinaison, multiplicateur des charges | OpenSees | Déplacement max | Écart | Réactions, écart | N, écart | M, écart | Écart qu'aurait le premier ordre seul : déplacements ; moments |
|---|---|---|---|---|---|---|---|
| EXEMPLE-1, ELU70, ordre 1, charges x 1,00, alpha_cr 6,04 | Linear | 26,4 mm | 0,0026 % | 0,0039 % | 0,00437 % | 0,0023 % | — |
| EXEMPLE-1, ELU70, ordre 2, charges x 2,01, alpha_cr 6,04 | PDelta | 61,5 mm | 0,0665 % | 0,00852 % | 0,00688 % | 0,00607 % | 14,1 % ; 2,38 % |
| EXEMPLE-1, ELU98, ordre 1, charges x 1,00, alpha_cr 6,67 | Linear | 27,1 mm | 0,00211 % | 0,0209 % | 0,018 % | 0,00518 % | — |
| EXEMPLE-1, ELU98, ordre 2, charges x 2,22, alpha_cr 6,67 | PDelta | 67,8 mm | 0,0515 % | 0,0293 % | 0,0255 % | 0,00927 % | 11 % ; 1,68 % |
| EXEMPLE-1, ELU22, ordre 1, charges x 1,00, alpha_cr 5,20 | Linear | 20,2 mm | 0,00271 % | 0,0289 % | 0,0287 % | 0,00545 % | — |
| EXEMPLE-1, ELU22, ordre 2, charges x 1,73, alpha_cr 5,20 | PDelta | 35,5 mm | 0,0306 % | 0,0314 % | 0,0312 % | 0,008 % | 7,1 % ; 0,777 % |
| EXEMPLE-2, ELU117, ordre 1, charges x 1,00, alpha_cr 3,31 | Linear | 29,1 mm | 0,00907 % | 0,00169 % | 0,00733 % | 0,00122 % | — |
| EXEMPLE-2, ELU117, ordre 2, charges x 1,10, alpha_cr 3,31 | PDelta | 32,1 mm | 0,066 % | 0,00302 % | 0,00743 % | 0,00285 % | 13,4 % ; 0,512 % |
| EXEMPLE-2, ELU98, ordre 1, charges x 1,00, alpha_cr 7,30 | Linear | 53,9 mm | 0,00263 % | 0,00434 % | 0,016 % | 0,00142 % | — |
| EXEMPLE-2, ELU98, ordre 2, charges x 2,43, alpha_cr 7,30 | PDelta | 142 mm | 0,0461 % | 0,0159 % | 0,0155 % | 0,0268 % | 8,28 % ; 3,97 % |
| EXEMPLE-2, ELU22, ordre 1, charges x 1,00, alpha_cr 5,31 | Linear | 43,2 mm | 0,00314 % | 0,00564 % | 0,0189 % | 0,00157 % | — |
| EXEMPLE-2, ELU22, ordre 2, charges x 1,77, alpha_cr 5,31 | PDelta | 77,4 mm | 0,0161 % | 0,0108 % | 0,0188 % | 0,00994 % | 3,51 % ; 1,11 % |
| EXEMPLE-3, ELU101, ordre 1, charges x 1,00, alpha_cr 4,93 | Linear | 43 mm | 0,0347 % | 0,00583 % | 0,0189 % | 0,0332 % | — |
| EXEMPLE-3, ELU101, ordre 2, charges x 1,64, alpha_cr 4,93 | PDelta | 78,5 mm | 0,0277 % | 0,00688 % | 0,0251 % | 0,0436 % | 9,98 % ; 6,25 % |
| EXEMPLE-3, ELU66, ordre 1, charges x 1,00, alpha_cr 4,23 | Linear | 64,4 mm | 0,0363 % | 0,0116 % | 0,0169 % | 0,0155 % | — |
| EXEMPLE-3, ELU66, ordre 2, charges x 1,41, alpha_cr 4,23 | PDelta | 93,5 mm | 0,0262 % | 0,0122 % | 0,0327 % | 0,0311 % | 4,93 % ; 2,95 % |
| EXEMPLE-3, ELU222, ordre 1, charges x 1,00, alpha_cr 4,07 | Linear | 55,5 mm | 0,0364 % | 0,0163 % | 0,0169 % | 0,0162 % | — |
| EXEMPLE-3, ELU222, ordre 2, charges x 1,36, alpha_cr 4,07 | PDelta | 75,7 mm | 0,0258 % | 0,0163 % | 0,0324 % | 0,03 % | 3,15 % ; 1,16 % |

Fréquences des six premiers modes : 0,0002 %, 0,0001 % et 0,019 %.

**Limite mesurée.** Avec la transformation corotationnelle, qui couple la flexion et la torsion en grands déplacements, OpenSees s'écarte de 13 à 51 % sur les déplacements, dans les lisses et pannes fléchies dans les deux sens (et de 0,4 à 17 % sur les moments), et ne trouve pas d'équilibre dans un cas sur neuf. Le second ordre P-Δ du logiciel ne calcule pas ce couplage ; son option « grands déplacements » le calcule, et ramène l'écart à 2,3 % au plus sur le hangar EXEMPLE-1. Le déversement réglementaire reste vérifié à part, par l'EN 1993-1-1, 6.3.2 et 6.3.3. Avec la seule influence des efforts normaux (`PDelta`), les deux logiciels s'accordent à 0,07 %.

### Exports relus par d'autres lecteurs (`outils/validation/relecture_exports.py`)

EXEMPLE-1, 592 pièces hors soudures : STEP relu par Open CASCADE, 592 solides, écart d'encombrement nul (0,3 mm sur deux arbalétriers en 0.15.1) ; IFC relu par IfcOpenShell, 592 éléments, 0,02 mm au plus ; NC1, 34 fichiers, relus par le seul lecteur du logiciel. Les soudures ne figurent ni dans le STEP, ni dans les NC1.

Les trois exemples, après D59 et D60 : 592, 989 et 1 348 pièces retrouvées une par une dans le STEP et dans l'IFC ; écart d'encombrement nul en STEP, 0,019 mm au plus en IFC ; écart de volume nul en STEP, 0,37 % au plus en IFC (cercles relus en facettes). NC1 : 34, 38 et 64 fichiers, relus par le seul lecteur du logiciel. Soudures absentes des trois formats.

## Reste à faire

Comparaison avec un logiciel du commerce sur des charpentes réelles, relecture par un ingénieur, cas-tests de l'AFNOR ou de NAFEMS.

### Défaut en arc introduit dans l'analyse

Une parabole de flèche e0 sous l'effort N donne le moment N·e0 au milieu : celui d'une charge uniforme 8·N·e0/L², tenue par 4·N·e0/L à chaque bout. e0/L : tableau 5.1, colonne « analyse élastique » (1/350, 1/300, 1/250, 1/200, 1/150 pour a0, a, b, c, d), valeurs lues dans la même adoption nationale et chez Dlubal ; l'annexe du projet peut les changer.

| Contrôle | Référence | Écart |
|---|---|---|
| Poteau HEA 200 de 6 m, 400 kN, encastré et articulé ; moment à l'encastrement | Formule fermée de la barre comprimée et fléchie | Moins de 0,5 % |
| Le même, encastré aux deux bouts | Idem | Moins de 0,5 % |
| Portique encastré 8 × 6 m, 700 kN par poteau : pied, milieu, tête, dans les deux sens | **OpenSees, poteaux réellement courbés**, éléments corotationnels (`outils/validation/defaut_arc_opensees.py`) | 0,10 kN.m au plus, pour 24,7 |
| Charges équivalentes d'une barre oblique, tournée et décalée | Résultante et moment nuls | Arrondi |

**Limites.** Trois répartitions de sens : toutes les barres d'un côté, de l'autre, et chacune du côté où elle fléchit déjà. Une autre répartition peut être plus sévère. Un plan à la fois. Le modèle OpenSees est de l'auteur. Aucun cas de référence dans l'espace.
