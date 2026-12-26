# Projets de démonstration conservés

Bâtiments **fictifs**, produits par le logiciel. Aucune donnée d'un projet réel, aucun classeur. Rien n'est supprimé ici : une nouvelle version ajoute son dossier.

- `<version>/<nom>.modele.json.gz` : le modèle complet (géométrie, charges, combinaisons, assemblages, fondations).
- `<version>/<nom>.releve.json` : les résultats obtenus par cette version.
- `MANIFESTE.json` : empreintes SHA-256 du modèle et du fichier `.ccproj` remis à l'utilisateur.
- `0.12.0/HALL-14-MINUTES` : solution du calcul de 14 minutes, avant fondations, et son journal.

Rejouer et comparer : `python outils/rejouer_demonstrations.py`. Avec le code d'une version : reprendre d'abord le commit indiqué dans `docs/JOURNAL.md`, avec `outils/relever_projet.py` et son troisième argument.

Les `.ccproj` eux-mêmes restent hors du dépôt, comme tout projet exporté. Un `.ccproj` contient des dates : le refaire donne une autre empreinte, alors que les résultats sont comparables.
« Mêmes résultats » veut dire que le code redonne ses propres nombres. Ce n'est pas une preuve de justesse.
