# Performances mesurées

## Non-régression, 0.25.1

Même bâtiment de 3 078 barres, même outil, même type de machine virtuelle, un seul passage de chaque version : du modèle à la note, **12 min 06 s contre 11 min 53 s** en 0.25.0 (+ 2 %), mémoire 2,25 Go contre 2,21. Combinaisons, écart d'équilibre, appui le plus chargé et taux maximal identiques. [Valeurs brutes](mesures/batiment_etages_0.25.1.json). Les tailles de 5 106 à 9 720 barres n'ont pas été mesurées de nouveau.

Recherche des positions d'un pont roulant, même machine : trois travées isostatiques 7,4 s → 1,2 s, continues 9,5 s → 1,4 s, six travées 47 s → 5,2 s. Jugement au second ordre compris, 2 à 5 s pour deux ou trois travées.

## Bâtiment à étages au second ordre, 0.25.0

Mesuré le 01/01/2027 par `outils/validation/mesure_batiment.py`, un processus neuf par taille, sur la même machine virtuelle que la 0.24.0 (2 cœurs, 7,8 Go, Linux). Portiques dans les deux directions, trames de 6 × 5 m, 28 cas, vent, neige, défauts d'aplomb. **Second ordre, chaque combinaison calculée à part, tous ses résultats gardés.** Ni assemblage, ni fondation. Valeurs brutes : [batiment_etages_0.25.0.json](mesures/batiment_etages_0.25.0.json).

| | 3 078 barres | 5 106 barres | 7 400 barres | 9 720 barres |
|---|---|---|---|---|
| Bâtiment | 13 × 9 travées, 6 niveaux | 18 × 11 travées, 6 niveaux | 18 × 12 travées, 8 niveaux | 22 × 13 travées, 8 niveaux |
| Nœuds de calcul | 10 276 | 16 996 | 24 583 | 32 250 |
| Combinaisons | 334 | 330 | 341 | 344 |
| **Secondes** | | | | |
| Création du modèle | 0,3 | 0,6 | 1,0 | 1,3 |
| Défauts d'aplomb, choix des combinaisons | 27 | 59 | 181 | 285 |
| Contrôle du modèle | 4,8 | 7,5 | 9,6 | 15 |
| Analyse, toutes les combinaisons | 252 | 649 | 1 335 | 2 125 |
| Descente de charges | 7,4 | 12 | 18 | 23 |
| Vérification EC3 des barres | 225 | 490 | 654 | 869 |
| Recherche de profilés | 4,0 | 6,4 | 12 | 11 |
| Plans et nomenclatures | 20 | 33 | 45 | 62 |
| Note de calcul | 169 | 346 | 543 | 835 |
| Reprise après un changement de limite de flèche | 263 | 639 | 713 | 1 023 |
| **Total, du premier clic à la note** | **12 min** | **27 min** | **47 min** | **71 min** |
| **Mémoire maximale du processus principal, Mo** | 2 214 | 3 251 | 4 199 | 4 597 |
| États gardés sur le disque, Go (calculé) | 1,0 | 1,6 | 2,4 | 3,2 |

Les deux premières tailles ont été mesurées pendant que d'autres calculs occupaient la machine : leurs durées sont majorées, sans qu'on sache de combien. Quelques essais courts ont aussi tourné au début des 7 400.

**Ce qui a changé.** La 0.24.0 refusait le second ordre à 5 106 barres, et demandait 5,0 Go pour 2 550. Les états des combinaisons vont maintenant au fur et à mesure sur le disque, sans arrondi ni compression, et se lisent par adressage. Les nombres sont les mêmes, au bit près, qu'en mémoire quand le découpage du calcul est le même ; par lots de huit, ils s'accordent à 1e-8 près, la précision de convergence du second ordre.

**Ce que ces chiffres ne disent pas.** Un calcul terminé n'est pas un bâtiment qualifié : chaque projet reste « non vérifié », et la note le dit. Les deux processus de calcul demandent chacun de la mémoire en plus (0,6 Go environ à 5 106 barres). Ossatures régulières à portiques, sans tirants, qui demandent plus de tours. Non mesuré au-delà de 9 720 barres, ni sur une machine physique.

**Sous Windows**, même outil, serveur d'essai Windows Server 2025 à 4 processeurs logiques, machine virtuelle : [valeurs brutes](mesures/batiment_etages_0.25.0_windows.json).

| | 681 barres, croix de tirants | 3 078 barres, portiques |
|---|---|---|
| Combinaisons | 297 | 334 |
| Analyse au second ordre, s | 130 | 194 |
| Vérification EC3, s | 37 | 211 |
| Plans, s | 8,9 | 21 |
| Note, s | 48 | 177 |
| Total, du premier clic à la note | 4 min | 11 min |
| Mémoire maximale du processus principal, Mo | 1 329 | 1 343 |

Les tailles de 5 000 à 10 000 barres n'ont pas été mesurées sous Windows.

**Ce qui limite désormais** : le temps. À 9 720 barres, l'analyse prend 35 minutes, la vérification 14, la note 14. Une reprise après un changement de flèche refait toute la vérification.

## Bâtiment à étages généré, 0.24.0

Mesuré le 31/12/2026 par `outils/validation/mesure_batiment.py`, un processus neuf par taille, même machine virtuelle que plus bas (2 cœurs, 7,8 Go, Linux). Trames de 6 × 5 m, 28 cas de charge, vent, neige et défauts d'aplomb. **Ni assemblage, ni fondation.** Valeurs brutes : [batiment_etages_0.24.0.json](mesures/batiment_etages_0.24.0.json). La colonne de 681 barres vient d'un commit antérieur à la limite de mémoire ; le calcul n'a pas changé depuis.

| | 681 barres | 2 550 barres | 5 106 barres | 9 720 barres |
|---|---|---|---|---|
| Bâtiment | 8 × 5 travées, 3 niveaux | 12 × 8 travées, 6 niveaux | 18 × 11 travées, 6 niveaux | 22 × 13 travées, 8 niveaux |
| Stabilité | Croix de tirants | Portiques | Portiques | Portiques |
| Analyse | Second ordre | Second ordre | **Premier ordre** | **Premier ordre** |
| Combinaisons | 295 | 336 | 330 | 344 |
| **Secondes** | | | | |
| Création du modèle | 0,08 | 0,49 | 0,66 | 1,3 |
| Défauts d'aplomb, choix des combinaisons | 15 | 24 | 57 | 265 |
| Contrôle du modèle | 1,3 | 5,4 | 8,0 | 17 |
| Analyse, toutes les combinaisons | 199 | 186 | 23 | 91 |
| Descente de charges | 2,8 | 14 | 12 | 23 |
| Vérification EC3 des barres | 51 | 399 | 377 | 749 |
| Recherche de profilés | 1,1 | 3,9 | 6,5 | 11 |
| Plans et nomenclatures | 12 | 21 | 34 | 58 |
| Note de calcul | 49 | 200 | 243 | 446 |
| Reprise après un changement de limite de flèche | 49 | 398 | 383 | 719 |
| **Total, du premier clic à la note** | **6 min** | **14 min** | **13 min** | **28 min** |
| **Mémoire maximale du processus principal, Mo** | 1 654 | 5 020 | 1 600 | 3 041 |

**Ce que ces chiffres ne disent pas.** Le bâtiment de 5 106 barres a une charge critique αcr de 5,4 et celui de 9 720 barres de 3,8 : l'EN 1993-1-1, 5.2.1, y demande le second ordre. Au premier ordre, ce sont des durées, non un dimensionnement recevable. **Au second ordre avec toutes les combinaisons, 5 106 barres sont refusées sur ce poste, avant de commencer.** Aucune taille n'a été essayée entre 2 550 et 5 106 barres. Non mesuré au-delà de 9 720 barres, ni sous Windows, ni sur une machine physique.

**Ce qui limitait** : au second ordre, chaque combinaison garde ses résultats complets. Levé en 0.25.0, ci-dessus.

## Enchaînement automatique, 0.21.0

Mesuré le 30/12/2026 par `outils/validation/mesure_chaine.py`, un processus neuf par taille, même machine virtuelle que plus bas. Bâtiment à étages régulier, planchers chargés au m², 2 cas, 6 combinaisons, premier ordre. **Ni assemblages, ni fondations, donc pas de plans** : un projet complet demande davantage.

| | 62 barres | 715 barres | 3 512 barres |
|---|---|---|---|
| Report des surfaces | 0,02 s | 0,12 s | 0,67 s |
| Premier passage, du modèle à la note | 1,9 s | 12 s | 59 s |
| dont analyse | 0,1 s | 0,7 s | 4,0 s |
| dont vérification des barres | 0,2 s | 2,6 s | 16 s |
| dont note de calcul | 1,2 s | 6,5 s | 30 s |
| Après un changement de limite de flèche (barres et note refaites, analyse gardée) | 1,8 s | 11 s | 50 s |
| Sans changement | 0,1 s | 0,8 s | 5,2 s |
| Mémoire maximale | 173 Mo | 205 Mo | 400 Mo |

Non mesuré au-delà.

## Grandes structures, 0.17.0

Mesuré le 28/12/2026 par `outils/validation/performances.py`, chaque partie dans un processus neuf. Valeurs brutes : [performances_0.17.0.json](mesures/performances_0.17.0.json).

**Machine** : virtuelle, 2 cœurs à 2,3 GHz, 7,8 Go, Linux. Windows : [plus bas](#sous-windows). **Aucune mesure sur une machine physique, ni sur une carte graphique.**
**Structure** : bâtiment industriel régulier à plusieurs niveaux, 4 cas, 12 combinaisons. C'est une charge de travail, non un projet.

| | 1 000 | 5 000 | 10 000 | 25 000 | 50 000 |
|---|---|---|---|---|---|
| Barres | 1 029 | 5 225 | 10 374 | 26 253 | 50 600 |
| Points | 592 | 2 795 | 5 423 | 13 178 | 25 164 |
| Inconnues, premier ordre | 3 024 | 15 210 | 29 988 | 74 844 | 144 342 |
| Inconnues, second ordre | 20 106 | 101 850 | 202 032 | 510 570 | 983 862 |
| **Calcul, secondes** | | | | | |
| Contrôle du modèle | 0,10 | 0,51 | 1,1 | 2,7 | 5,3 |
| Construction | 0,21 | 1,1 | 2,8 | 6,2 | 12 |
| Résolution, premier ordre, 4 cas | 0,04 | 0,48 | 2,7 | 19 | 67 |
| Charge critique, 1 combinaison | 0,08 | 1,0 | 7,0 | 21 | 74 |
| **Second ordre, 1 combinaison** | 0,24 | 3,0 | 15 | 252 | — |
| Enveloppes, toutes les barres | 0,02 | 0,13 | 0,43 | 1,2 | 2,7 |
| Flèches | 0,01 | 0,05 | 0,12 | 0,31 | 0,57 |
| Vérification EC3, 12 combinaisons | 3,1 | 14 | 25 | 65 | 119 |
| **Projet et écran, secondes** | | | | | |
| Enregistrer | 0,02 | 0,06 | 0,13 | 0,32 | 0,62 |
| Analyser et enregistrer | 0,29 | 1,7 | 4,7 | 26 | 80 |
| Relire les résultats | 0,04 | 0,31 | 0,52 | 1,6 | 3,2 |
| Ouvrir l'écran | 0,27 | 0,66 | 1,2 | 3,4 | 6,9 |
| Image en mouvement | 0,01 | 0,02 | 0,02 | 0,04 | 0,08 |
| Diagramme My | 0,05 | 0,06 | 0,29 | 0,58 | 1,0 |
| Enveloppe My | 0,08 | 0,09 | 0,18 | 0,81 | 2,0 |
| Trier le tableau | 0,09 | 0,10 | 0,34 | 1,1 | 1,9 |
| Rechercher | 0,02 | 0,06 | 0,10 | 0,22 | 0,41 |
| Maquette | 0,08 | 0,47 | 0,70 | 1,8 | 4,0 |
| Écrire l'IFC | 0,38 | 2,6 | 6,6 | 27 | 79 |
| Relire l'IFC | 0,32 | 1,8 | 4,1 | 9,6 | 19 |
| **Mémoire maximale, Mo** | | | | | |
| Calcul, premier ordre | 168 | 396 | 684 | 2 213 | 4 886 |
| Second ordre | 205 | 672 | 1 409 | 5 200 | — |
| Projet et écran | 272 | 486 | 778 | 2 393 | 5 160 |
| Écart d'équilibre (admis 1e-6) | 1e-13 | 4e-13 | 8e-13 | 2e-12 | 3e-12 |

### Sous Windows

Poste virtuel de GitHub, Windows Server 2025, essai n° 52226940753, en secondes. Au-delà de 10 000 barres : non mesuré. [Valeurs brutes](mesures/performances_windows_0.17.0.json).

| | 1 000 | 5 000 | 10 000 |
|---|---|---|---|
| Résolution, premier ordre | 0,04 | 0,32 | 1,3 |
| Second ordre, 1 combinaison | 0,19 | 1,9 | 8,9 |
| Vérification EC3 | 2,5 | 9,3 | 18 |
| Assemblages (988, 5 010, 9 929) | 3,3 | 13 | 33 |
| Analyser et enregistrer | 0,28 | 1,8 | 7,0 |
| Ouvrir l'écran | 0,22 | 0,69 | 1,4 |
| Image en mouvement | 0,00 | 0,01 | 0,01 |
| Écrire l'IFC | 0,34 | 2,0 | 4,8 |

### Ce qui est démontré, et ce qui ne l'est pas

| Taille | Premier ordre, barres, écran, IFC | Second ordre |
|---|---|---|
| Jusqu'à 10 000 | Oui, fluide | Oui : 15 s par combinaison |
| 25 000 | Oui | Une combinaison en 4 min, 5,2 Go. Les douze n'ont pas été mesurées ; l'une après l'autre, elles demanderaient de l'ordre de 50 min |
| 50 000 | Oui, avec 5,2 Go | **Non.** Environ 12 Go seraient nécessaires. Jamais essayé |

**Assemblages**, dix combinaisons ELU, trois familles (plats d'âme, encastrements, pieds) :

| Barres | 1 000 | 5 000 | 10 000 | 25 000 |
|---|---|---|---|---|
| Assemblages | 988 | 5 010 | 9 929 | 24 698 |
| Vérification, secondes | 3,7 | 18 | 39 | 125 |
| Mémoire, Mo | 173 | 434 | 768 | 2 262 |

Cotes de départ, non dimensionnées : seule la durée compte. Valeurs brutes : [assemblages_0.17.0.json](mesures/assemblages_0.17.0.json).

**Haute résolution** : écran Structure relu à 150 % et 200 %, sans texte coupé, en rendu logiciel sous Linux.

**Non mesuré** au-delà de 400 barres : plans d'exécution, conception automatique, qui ne connaît que les halls. L'exactitude à grande taille repose sur l'équilibre et le conditionnement, contrôlés à chaque analyse, non sur une comparaison extérieure.

**αcr passe sous 10 dès 10 000 barres sur cette ossature** : une vraie structure de cette taille demanderait donc le second ordre, et 50 000 barres resteraient hors de portée sur ce poste.

**Interrompre.** Possible entre deux combinaisons, entre deux barres vérifiées. La résolution elle-même ne se coupe pas : jusqu'à 67 s à 50 000 barres. Pas de reprise au milieu : l'analyse repart du début.

### Ce qui a changé depuis la 0.16.0

| Point | 0.16.0 | 0.17.0 |
|---|---|---|
| Croisements et points sur une barre | Abandonnés au-delà de 3 000 barres | Sans limite |
| Refus d'une ossature instable de 5 000 barres, nœuds nommés | 283 s pour la seule forme | 30 s en tout |
| Tableaux à l'écran | 400 lignes | Toutes, 50 000 essayées |
| Note PDF, enveloppes | 300 barres | Toutes, dans la note complète |
| Mémoire après une panne | Processus restés ouverts | Aucun |

## Mesures antérieures


Halls à portiques de 30 m avec pannes, 3 cas de charge, 10 combinaisons. Mesure : `python outils/mesurer_performances.py`, serveur Linux à 2 cœurs, le 24/12/2026.

```
Linux-6.18.44-fc-v5705-x86_64-with-glibc2.39, Python 3.13.18
portiques  barres   nœuds     ddl  contrôle+modèle  résolution  enveloppes
        5     104     115     690           0.03 s      0.02 s      0.01 s
       20     479     460    2760           0.12 s      0.07 s      0.03 s
       60    1479    1380    8280           0.41 s      0.19 s      0.10 s
      150    3729    3450   20700           1.09 s      0.43 s      0.17 s
```

Avant optimisation, le plus grand cas demandait 25,7 s de préparation et 6,9 s d'enveloppes. La résolution elle-même (SciPy, matrices creuses) prenait déjà 0,4 s : un solveur en
C++ n'apporterait rien de sensible à cette taille.

## Chaîne complète

Hall de 20 m, neige et vent, 117 combinaisons générées, même machine, le 25/12/2026.

```
portiques  barres   analyse  vérif. EC3  maquette  maillage  plans d'ensemble
        5      72     0.0 s       7.7 s     0.0 s     0.0 s             1.8 s
       20     327     0.2 s      29.0 s     0.2 s     0.0 s             1.6 s
       60    1007     0.6 s      99.6 s     0.2 s     0.2 s            13.4 s
```

La vérification Eurocode 3 domine. Ces chiffres datent de la 0.9.0 ; elle est depuis trois à quatre fois plus rapide (tri exact des stations, moments critiques partagés, un seul fil de calcul). Elle tourne en arrière-plan, avec progression et bouton **Interrompre**. Réduire le nombre de directions de vent réduit
d'autant le temps.

## Conception automatique

Serveur Linux à 2 cœurs, assemblages compris, le 25/12/2026.

**0.12.0** : hall 20 × 30 m, **3 min 15 s**, reprise de la rigidité des assemblages comprise (deux tours de calcul de plus). Sans les optimisations de cette version, le même calcul demandait 4 min 28 s ; profilés, taux et masse sont
identiques. Gains : structure creuse de la matrice réemployée d'une combinaison à l'autre, premier ordre réparti entre processus, contrôle de toutes les barres sous toutes les combinaisons fait une seule fois, sur la solution retenue.
Hall 12 × 15 m : 1 min 22 s. Hall à fermes 18 × 24 m : **14 min**, vingt-trois tours de calcul ; c'est le point faible actuel. Aucune tolérance ni aucun nombre d'itérations n'a changé.

**0.11.0** : petit hall 8 × 10 m, 40 à 75 s ; hall 20 × 30 m, 5 min 45 s au lieu de 31 s. La formule approchée d'αcr ne s'appliquait pas à ce hall : il est maintenant calculé au second ordre, avec les efforts de stabilisation. Le calcul
se répartit sur huit processeurs au plus ; il sera plus court sur un PC à quatre cœurs ou davantage, non mesuré.

Mesures de la 0.10.0 :

| Ouvrage | Barres | Combinaisons étudiées | Durée |
|---|---|---|---|
| Petit hall 8 × 10 m | 50 | 456 | 25 à 35 s |
| Hall 20 × 30 m | 184 | 456 | 31 s |
| Deux nefs, 35 × 30 m | 299 | 327 | 2 min 35 s |
| Fermes, 24 × 30 m | 384 | 456 | environ 4 min |
| Pont roulant, 20 × 30 m | 242 | 6 240 | 5 min 20 s |
| Sept variantes, 16 × 20 m | — | — | 10 min |

Le petit hall demande 46 s sur le serveur Windows d'essai et 2 min 04 s sur Windows 11 ARM, par émulation. Un PC récent devrait se situer entre les deux ou en dessous ; ce n'est pas mesuré.

NumPy répartissait ces petites matrices sur plusieurs fils, qui s'attendaient : le calcul durait deux fois plus. Le logiciel n'en utilise plus qu'un.

Limites : tableau des résultats à l'écran jusqu'à 400 barres, note PDF jusqu'à 300 ; l'export Excel n'a pas de limite. La fluidité de la vue 3D n'a pas été mesurée sur un poste réel.
