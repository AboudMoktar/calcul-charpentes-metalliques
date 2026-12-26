# Performances mesurées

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
