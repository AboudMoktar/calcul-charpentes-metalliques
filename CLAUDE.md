# Calcul de charpentes métalliques

Logiciel Windows hors ligne de calcul de charpentes métalliques : Python 3.13, PySide6, SQLAlchemy, numpy, scipy. Propriétaire : Mokhtar ABOUD, qui n'est pas ingénieur structure. **Répondre en français, simplement.**

## Repères

- Code : `src/charpente/`. Modèle central : `structure/modele.py`, seule source de vérité. Calcul : `structure/`. Normes : `normes/`. Écrans : `interface/`.
- État réel du logiciel, à lire avant d'en parler : `docs/ETAT.md`. Essais et empreintes par version : `docs/JOURNAL.md`. Architecture : `docs/ARCHITECTURE.md`.
- Essais : `QT_QPA_PLATFORM=offscreen python -m pytest -q`, 40 à 60 minutes ; un fichier : `python -m pytest -q tests/test_structure.py`. Une seule suite complète à la fois : deux épuisent 8 Go de mémoire.
- Python : celui où les dépendances de `pyproject.toml` sont installées, pas forcément celui du système.
- Windows : `gh workflow run windows.yml --ref <branche>`, environ 1 h 30.

## Toujours vrai

1. `main`, `v5/corrections-normatives-d64-d56-d23` (0.17.1, en évaluation chez un tiers) et `docs/evaluation-independante-0.17.1` ne changent pas sans l'accord écrit du propriétaire. Ni fusion, ni publication, ni étiquette, ni réécriture de l'historique.
2. Aucun classeur Excel, projet `.ccproj` ou base de données n'entre dans le dépôt, ne sort de l'ordinateur ni n'est demandé au propriétaire.
3. Trois choses différentes, jamais confondues : **programmé**, **essayé** (un test automatique réussit), **validé** (un ingénieur indépendant l'a vérifié). Rien n'est validé à ce jour.
4. Aucun coefficient, formule, sol ou résultat inventé. Une donnée manquante se signale.
5. Un essai n'est ni supprimé ni affaibli. Un échec se montre, avec sa cause.
6. Ce qui n'a pas été exécuté s'écrit « non exécuté ».

## Organisation

- Mission en plusieurs domaines : agent `cto`, qui répartit, contrôle et consolide. Question simple : pas d'agent.
- Spécialistes : `calcul-structures`, `normes-eurocodes`, `chargements-combinaisons`, `assemblages`, `fondations-geotechnique`, `cao-bim-fabrication`, `performance-securite`. Contrôle : `auditeur-qa`, qui n'écrit pas dans le dépôt.
- Procédures, chargées à la demande : `/audit-complet`, `/verification-normative`, `/contre-calcul`, `/audit-chargements`, `/audit-solveur`, `/audit-regression`, `/audit-windows`, `/release-control`.
- Un contrôle qui bloque (`.claude/hooks/`) ne se contourne pas : on s'arrête et on le dit. L'accord du propriétaire pour `main` ou une publication se donne au lancement : `CHARPENTES_AUTORISE="main" claude`.
