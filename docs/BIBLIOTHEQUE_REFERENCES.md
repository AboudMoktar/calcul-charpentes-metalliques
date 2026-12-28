# Bibliothèque de références

Chaque cas a des données, une référence extérieure au logiciel, un écart admis fixé avant l'essai, et une conclusion. Tous sont rejoués à chaque envoi.

**Trois niveaux, à ne pas confondre**

| Marque | Ce qui est contrôlé |
|---|---|
| **R** Résolution seule | Le logiciel donne ses nœuds, charges et propriétés à un autre programme, qui refait la résolution |
| **M** Modélisation et résolution | La structure est décrite deux fois, séparément, à partir des données de projet |
| **F** Formule, exemple ou essai publié | Solution exacte, exemple chiffré d'un tiers, ou essai de laboratoire |

## Les dix-neuf familles demandées

| Famille | Cas | Niveau | Où | Conclusion |
|---|---|---|---|---|
| 1 Consoles | Charge en bout, répartie, torsion, effort tranchant | F | `campagne_analytique.py`, `test_solveur_etendu.py` | Satisfait |
| 2 Poutres simples | Six chargements, flèche exacte | F | idem, `test_structure.py` | Satisfait |
| 3 Poutres continues | Trois travées ; passerelle de huit panneaux | F, M | idem, `modeles_independants.py` | Satisfait |
| 4 Portiques déplaçables | Kleinlogel ; deux nefs ; deux versants | F, M | idem | Satisfait, 0,35 % au plus |
| 5 Ossatures spatiales | 26 ossatures PyNite ; quatre niveaux | R, M | `reference_pynite.json`, `modeles_independants.py` | Satisfait, 0,13 % |
| 6 Fermes | Ferme plane ; Pratt de 24 m | F, M | idem | Satisfait, 0,02 % |
| 7 Contreventements | Croix en traction seule ; quatre niveaux ; EXEMPLE-1 à 3 | F, R, M | idem, `ossature_opensees.py` | Satisfait |
| 8 Excentricités | Poteau décalé ; plateforme d'équipement | F, M | idem | Satisfait, 0,005 % |
| 9 Appuis élastiques, tassements | Ressort central ; quatre niveaux sur sol élastique ; tassement de 12 mm | F, M | idem | Satisfait. **A révélé D63** |
| 10 Second ordre | Sécante ; deux nefs ; trois bâtiments entiers | F, M, R | idem | Satisfait, 0,22 %. Couplage flexion-torsion **non traité** |
| 11 Flambement | Euler, quatre appuis ; kh·tan(kh) ; JRC nᵒˢ 3 à 7 | F | `test_analyses_avancees.py`, `test_eurocode3.py` | Satisfait |
| 12 Déversement | ENV 1993-1-1 annexe F ; JRC ; SOFiSTiK 29 | F | `test_eurocode3.py` | Satisfait |
| 13 Assemblages boulonnés | JRC, SBE partie 5, manuel SCIA, SCI P358 | F | `test_assemblages.py` | Satisfait |
| 14 Assemblages soudés | SBE partie 8 ; reste à la main | F en partie | idem | **Barre soudée et éclissage : à la main seulement** |
| 15 Platines | Joint publié, tronçon en T de Dlubal ; [D23](VALIDATION_D23.md) | F | idem, `d23_equilibre.py` | Satisfait pour My ; **partiel** sous deux moments |
| 16 Pieds de poteaux | JRC, SBE | F | idem | Satisfait pour N et My ; **deux moments : à la main** |
| 17 Ancrages | Trois exemples EN 1992-4 | F | `test_ancrages.py` | Satisfait |
| 18 Fondations | Dlubal 001910, SkyCiv | F | `test_fondations.py` | Satisfait, sans exemple pour le poinçonnement excentré |
| 19 Structures à plusieurs niveaux | Quatre niveaux ; ossatures de 1 000 à 50 000 barres, équilibre seul | M | `modeles_independants.py`, [PERFORMANCES](PERFORMANCES.md) | Satisfait |

## Structures modélisées deux fois

`outils/validation/modeles_independants.py`. Le modèle OpenSees 3.8 ne reprend rien du logiciel : géométrie, liaisons, poids propre, neige projetée, combinaisons, températures, tassements y sont écrits de nouveau, et les profilés viennent des tables publiées.
Résultats d'OpenSees enregistrés dans `tests/opensees/independants.json`. Chaque barre y est découpée en 24.

- **PORTIQUE** : Portique plan à deux nefs, 6 m et 9 m, poteaux HEB 300 de 5 m, traverses IPE 400 continues. Pieds : encastré, articulé, encastré. Poids propre, 8 kN/m permanents, 12 kN/m d'exploitation, vent de 3 kN/m sur le poteau de gauche, 60 kN à 0,30 m du poteau central (console de pont). Combinaison 1,35 G + 1,5 Q + 0,9 V.
- **PORTIQUE2** : Le même au second ordre, avec 900 kN en tête de chaque poteau et un défaut d'aplomb de 1/200.
- **VERSANTS** : Portique à deux versants, portée 16 m, 5 m au sablière, 6,60 m au faîtage, HEA 200 et IPE 300, pieds articulés. Neige de 3,2 kN/m en projection, dissymétrique (la moitié à droite) ; échauffement de 30 °C ; tassement de 12 mm d'un pied.
- **NIVEAUX** : Ossature spatiale à quatre niveaux de 3,6 m, trames 2 × 6 m et 2 × 5 m, poteaux HEB 200 continus sur appuis élastiques verticaux (80 000 kN/m), poutres X semi-rigides (15 000 kN.m/rad), poutres Y articulées, croix remplacées par des diagonales travaillant dans les deux sens. Plancher 5 kN/m² permanents et 3 kN/m² d'exploitation, porté par les poutres X ; vent de 0,9 kN/m² selon Y et X.
- **FERME** : Ferme Pratt de 24 m, huit panneaux, 2 m de haut, membrures HEA 200 continues, âme IPE 200 articulée. 14 kN/m sur la membrure supérieure et poids propre.
- **PASSERELLE** : Passerelle de 20 m sur appuis simples : deux poutres IPE 400 écartées de 2 m, entretoises IPE 200 encastrées tous les 2,5 m, contreventement horizontal en IPE 200 articulé, foule de 5 kN/m² excentrée sur une demi-largeur, vent horizontal. Six fréquences propres.
- **EXCENTRE** : Plateforme d'équipement : quatre poteaux HEA 200 de 4 m, décalés de 150 mm par rapport aux poutres IPE 300, cuve de 200 kN au centre d'une poutre IPE 400 et effort horizontal de 15 kN.

| Structure | Genre | Grandeurs | Plus grande valeur, référence | Pire écart | Grandeur du pire écart : logiciel ; référence | Admis | Verdict |
|---|---|---|---|---|---|---|---|
| PORTIQUE | déplacement | 9 | 2,492 | 0,013 % | ux T0 (mm) : -2,2234 ; -2,223 | 1 % | satisfait |
| PORTIQUE | réaction | 9 | 344,8 | 0,001 % | Rz P1 (kN) : 344,78 ; 344,77 | 1 % | satisfait |
| PORTIQUE | moment | 17 | 201 | 0,132 % | My max TR : 132,72 ; 132,45 | 1 % | satisfait |
| PORTIQUE | effort normal | 8 | 344,8 | 0,001 % | N min PO1 : -344,78 ; -344,77 | 1 % | satisfait |
| PORTIQUE2 | déplacement | 9 | 1,985 | 0,015 % | uz T1 (mm) : -1,9851 ; -1,9848 | 2 % | satisfait |
| PORTIQUE2 | réaction | 9 | 1247 | 0,000 % | Rz P1 (kN) : 1246,8 ; 1246,8 | 2 % | satisfait |
| PORTIQUE2 | moment | 17 | 195,2 | 0,219 % | My max TR : 130,82 ; 130,39 | 2 % | satisfait |
| PORTIQUE2 | effort normal | 8 | 1247 | 0,000 % | N min PO1 : -1246,8 ; -1246,8 | 2 % | satisfait |
| VERSANTS | déplacement | 9 | 76,9 | 0,010 % | uz C (mm) : -76,908 ; -76,9 | 1 % | satisfait |
| VERSANTS | réaction | 6 | 40,96 | 0,004 % | Rz F (kN) : 31,362 ; 31,361 | 1 % | satisfait |
| VERSANTS | moment | 14 | 59,88 | 0,014 % | My min VG : -59,365 ; -59,356 | 1 % | satisfait |
| VERSANTS | effort normal | 8 | 40,96 | 0,011 % | N max PG : -38,164 ; -38,16 | 1 % | satisfait |
| NIVEAUX | déplacement | 12 | 45,51 | 0,002 % | uy N114 (mm) : 44,721 ; 44,722 | 1 % | satisfait |
| NIVEAUX | réaction | 27 | 1468 | 0,001 % | Rz N120 (kN) : 704,5 ; 704,49 | 1 % | satisfait |
| NIVEAUX | moment | 39 | 146,2 | 0,124 % | My max X011 : 142,99 ; 142,81 | 1 % | satisfait |
| NIVEAUX | effort normal | 12 | 1468 | 0,000 % | N min C11 : -1468 ; -1468 | 1 % | satisfait |
| FERME | déplacement | 9 | 57,49 | 0,024 % | uz S4 (mm) : -57,475 ; -57,489 | 1 % | satisfait |
| FERME | réaction | 6 | 272,4 | 0,009 % | Rz I0 (kN) : 272,37 ; 272,39 | 1 % | satisfait |
| FERME | moment | 18 | 16,95 | 0,009 % | My max MI : 7,4409 ; 7,4425 | 1 % | satisfait |
| FERME | effort normal | 12 | 817 | 0,009 % | N min MS : -816,93 ; -817 | 1 % | satisfait |
| PASSERELLE | déplacement | 6 | 289,2 | 0,004 % | uz B4 (mm) : -133,97 ; -133,99 | 1 % | satisfait |
| PASSERELLE | réaction | 12 | 68,5 | 0,008 % | Rz B8 (kN) : 30,995 ; 31,001 | 1 % | satisfait |
| PASSERELLE | moment | 20 | 337,2 | 0,007 % | My max PB : 156,48 ; 156,5 | 1 % | satisfait |
| PASSERELLE | effort normal | 8 | 22,55 | 0,006 % | N min PB : -22,555 ; -22,553 | 1 % | satisfait |
| PASSERELLE | fréquence | 6 | 17,54 | 0,800 % | Fréquence 5 (Hz) : 15,168 ; 15,048 | 2 % | satisfait |
| EXCENTRE | déplacement | 9 | 24,48 | 0,005 % | ux K (mm) : 15,611 ; 15,609 | 1 % | satisfait |
| EXCENTRE | réaction | 12 | 84,25 | 0,001 % | Rz P1 (kN) : 84,249 ; 84,249 | 1 % | satisfait |
| EXCENTRE | moment | 20 | 301,8 | 0,001 % | My min PO0 : -46,088 ; -46,086 | 1 % | satisfait |
| EXCENTRE | effort normal | 8 | 84,25 | 0,002 % | N max PO0 : -74,17 ; -74,168 | 1 % | satisfait |

**Écarts expliqués.** Les moments en travée diffèrent de 0,1 à 0,2 % : le logiciel donne le maximum exact, OpenSees le lit à 24 stations. La cinquième fréquence de la passerelle diffère de 0,8 % : le logiciel concentre les masses sur des barres découpées en quatre, OpenSees en vingt-quatre.

**Une première lecture était fausse, et c'était la mienne** : axe local des poteaux pris à l'envers, réaction d'un nœud lié rigidement lue à zéro, écarts rapportés à des moments nuls. Corrigé dans la comparaison, écrit ici pour que le lecteur puisse le vérifier.

**Limite.** Les deux modèles ont le même auteur. Ils ne partagent aucun code, mais une même erreur de compréhension serait commune. D'où le [protocole pour un tiers](PROTOCOLE_ESSAIS_INDEPENDANTS.md).
