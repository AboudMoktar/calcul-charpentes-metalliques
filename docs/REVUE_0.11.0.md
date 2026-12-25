# Revue avant fusion de la version 0.11.0 (25/12/2026)

Revue faite par l'auteur du code. Ce n'est pas une revue indépendante par un ingénieur structure, toujours nécessaire. Versions précédentes : [0.2.0](REVUE_0.2.0.md), [0.9.0](REVUE_0.9.0.md), [0.10.0](REVUE_0.10.0.md).

## Examen de la branche

- `v4/fiabilite` part de `main` (`4df8041`). Aucun fichier supprimé, aucun conflit.
- Aucun classeur, base de données, projet, mot de passe ou clé ajouté. Le dépôt reste privé.
- Défauts corrigés, preuves et commits : [registre](REGISTRE_CORRECTIONS.md). Ce qui est fait, partiel ou absent : [état](ETAT.md).

## Essais

Commit essayé : `cee5d77`, essai Windows n° 24. Les changements suivants ne touchent que la documentation et un commentaire d'essai.

| Où | Résultat |
|---|---|
| Linux | 571 réussis, 1 non exécuté : il emploie PowerShell |
| Windows Server 2025 | 547 réussis, 25 non exécutés : 23 comparaisons PyNite, rejouées ci-dessous, et 2 scripts Unix |
| Même machine, comparaison avec PyNite | 67 réussis, dont les 23 précédents |
| Windows Server 2025, logiciel installé | 18 contrôles réussis, réseau coupé ; mise à jour depuis la 0.1.0 et désinstallation réussies, données conservées |
| Windows 11 de bureau, processeur ARM, par émulation | Mêmes 18 contrôles réussis ; mise à jour et désinstallation réussies |

Le premier passage Windows (n° 23) avait échoué sur un essai : division par zéro dans le facteur Cm. C'était un vrai défaut, corrigé (D13).

Part du code parcourue par les essais : 84 % en tout, 93 % pour les calculs, normes, structure et conception. Une ligne parcourue n'est pas une ligne juste.

## Reprise d'un projet de la 0.10.0

Projet créé par la 0.10.0, ouvert par la 0.11.0 : sauvegarde faite avant la migration, analyse signalée périmée puis refaite, mêmes taux des barres à 1e-5 près. Le pied de poteau passe de « Contrôles satisfaits » à « Incomplet » : c'est la
correction D1. **Rouvrez vos projets et relisez tous les pieds de poteaux.**

## Écarts et régressions connus

- Conception d'un hall de 20 × 30 m : 5 min 45 s au lieu de 31 s sur deux processeurs. La formule simple employée avant n'était pas applicable à ce cas.
- Petit bâtiment d'essai : 73 à 80 s sous Windows Server (45 à 54 s en 0.10.0), 214 s sous Windows 11 par émulation.

## Risques restants

1. **Aucun ingénieur structure n'a relu les calculs.** C'est le risque principal.
2. Supposés, jamais calculés : bracons, butons de membrure inférieure, massifs de fondation, sol.
3. Fichiers NC1 : format reconstitué d'après des fichiers publics, jamais essayé sur une machine.
4. Raideurs d'assemblage, d'appui et de sol : saisies par l'utilisateur, jamais déduites.
5. Jamais essayés : Windows 10, Windows 11 sur processeur Intel ou AMD, Excel, un vrai classeur, une carte graphique de PC.
6. Un module Python, C++, programme ou classeur à macros s'exécute avec les droits de l'utilisateur, une fois autorisé. Il n'est pas enfermé dans un bac à sable.
7. Vérification statique des types : 1 156 remarques de l'outil mypy, non traitées. Aucune n'est un défaut constaté.

## Retour arrière

`main` avant la fusion : commit `4df8041`. `git revert -m 1 <commit de fusion>` annule la 0.11.0 sans effacer l'historique. Une base ouverte par la 0.11.0 ne s'ouvre plus dans la 0.10.0 : reprenez la sauvegarde « avant-migration ».
