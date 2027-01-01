# Travail à plusieurs agents

- Analyses : en parallèle, sans réserve.
- Modifications : un fichier, un agent. Les périmètres sont dans `.claude/hooks/perimetres.json` ; les fichiers sans agent (modèle central, services, écrans, journal, état) sont réservés au `cto`.
- Deux agents qui modifient en même temps travaillent chacun dans un dossier Git isolé (`isolation: worktree`), sur leur branche. Sinon, l'un après l'autre.
- Avant d'intégrer un travail : `python3 .claude/hooks/perimetres.py <agent> <base>`, puis `auditeur-qa`, qui ne contrôle jamais ce qu'il a écrit.
- Un rapport d'agent est une affirmation, pas une preuve : le `cto` rejoue au moins une commande citée avant de la reprendre.
