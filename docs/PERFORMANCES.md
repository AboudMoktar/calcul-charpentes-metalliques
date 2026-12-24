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

Limites : tableau des résultats à l'écran jusqu'à 400 barres, note PDF jusqu'à 300 ; l'export Excel n'a pas de limite. La fluidité de la vue sur de très grands modèles n'a pas été mesurée sur
un poste réel.
