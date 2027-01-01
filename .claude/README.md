# Organisation de Claude Code

S'applique seulement dans une branche qui contient ce dossier. Le logiciel n'en dépend pas.

## S'en servir

| Besoin | À taper |
|---|---|
| Mission de plusieurs domaines | `claude --agent cto`, ou « Utilise l'agent cto pour… » |
| Une question de spécialiste | « Utilise l'agent assemblages pour… », ou `@agent-assemblages` |
| Contrôler un travail | « Utilise l'agent auditeur-qa sur le commit … » |
| Une procédure | `/audit-solveur v6/ma-branche`, `/contre-calcul flèche de la barre B12 sous ELS3` |
| Avant une livraison | `/release-control` |
| Autoriser `main` ou une publication | `CHARPENTES_AUTORISE="main" claude`, ou `"publication"` ; jamais dans une commande |

Au premier lancement, accepter le dossier comme fiable, sinon les permissions automatiques et les contrôles propres aux agents ne s'appliquent pas. Dans un nouveau clone : `git config core.hooksPath outils/git-hooks`. `python3` doit exister ; sous Windows, sans lui, toute commande est bloquée.

## Trois barrières

| Barrière | Ce qu'elle voit | Ce qui lui échappe |
|---|---|---|
| Contrôles de Claude Code, `.claude/hooks/` | Le texte de chaque commande et chaque fichier modifié par ses outils | Ce que fait un programme lancé : `python -c`, script |
| Garde-fous Git, `outils/git-hooks/` | Tout envoi, tout changement local d'une branche protégée, tout classeur enregistré, quel que soit le programme | `git push --no-verify` ; un clone sans `core.hooksPath` ; les fichiers supprimés, `gh`, `curl` |
| Règle de protection de branche, **sur GitHub** | Tout, sans exception | À activer par le propriétaire : ce dépôt ne peut pas la créer |

**Ces deux premières barrières arrêtent l'erreur, pas une volonté de contourner.** Seule la troisième garantit `main` et la 0.17.1. Sur GitHub : Settings, Rules, New branch ruleset, cibler ces branches, cocher « Restrict updates », « Restrict deletions » et « Block force pushes ».

## Vérifier

- `python3 .claude/hooks/essais.py` : chaque contrôle reçoit des appels comme ceux de Claude Code. Les commandes y sont lues, pas exécutées.
- `python3 .claude/hooks/epreuve.py --details` : chaque attaque est **exécutée** dans un dépôt jetable au faux GitHub local, d'abord sans protection pour prouver le dégât, puis avec chaque barrière. Les commandes légitimes y sont exécutées aussi.
- `python3 .claude/hooks/perimetres.py` : aucun fichier à deux agents.

## Contournements connus, démontrés par l'épreuve

1. Un programme qui lance `git push --no-verify` : la branche distante change. Remède : la règle GitHub.
2. Un programme qui appelle `gh release create` ou l'API. Remède : un jeton GitHub sans droit de publication.
3. Un programme qui supprime un fichier. Remède : Git le rend, s'il était enregistré.

Le journal des opérations est local : `.claude/journal/operations.jsonl`.
