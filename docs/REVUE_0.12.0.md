# Revue avant fusion de la version 0.12.0 (26/12/2026)

Revue faite par l'auteur du code. Ce n'est pas une revue indépendante par un ingénieur structure, toujours nécessaire. Version précédente : [0.11.0](REVUE_0.11.0.md).

## Examen de la branche

- `v5/composants-fondations` part de `main` (`96393d9`). Aucun fichier source supprimé, aucun conflit.
- Aucun classeur, base de données, projet, mot de passe ou clé ajouté. Le dépôt reste privé.
- Défauts corrigés, preuves : [registre](REGISTRE_CORRECTIONS.md), D14 à D18. Ce qui est fait, partiel ou absent : [état](ETAT.md).

## Essais

Commit essayé : `e3da6d5`, essai Windows n° 28. Après fusion (`cb4e78a`), essai n° 29 : mêmes résultats ; son installateur est celui à employer, SHA-256 `12be2e67649cbdc37a78ca9ac6e5a27ecc1f2867d56d4f850c6252dac49da434`.

| Où | Résultat |
|---|---|
| Linux | 635 réussis, 4 non exécutés : ils demandent Windows ou PowerShell |
| Windows Server 2025 | 613 réussis, 26 non exécutés : 23 comparaisons PyNite, rejouées ci-dessous, et 3 essais Unix |
| Même machine, comparaison avec PyNite | 67 réussis, dont les 23 précédents |
| Windows Server 2025, logiciel installé | 20 contrôles réussis, réseau coupé ; mise à jour depuis la 0.1.0 et désinstallation réussies, données conservées |
| Windows 11 de bureau, processeur ARM, par émulation | Mêmes contrôles réussis ; mise à jour et désinstallation réussies |

Part du code parcourue par les essais : 85 % en tout, 93 % pour les calculs, normes, structure et conception. Une ligne parcourue n'est pas une ligne juste.

## Reprise d'un projet de la 0.11.0

Projet créé par la 0.11.0, ouvert par la 0.12.0 : sauvegarde faite avant la migration, mêmes taux pour les 56 barres et les 103 assemblages. Les arbalétriers qui comptaient sur des bracons supposés deviennent « Incomplet ».
**Vérification EC3 > Créer les bracons** les rétablit.

## Écarts et régressions connus

- Hall à fermes de 18 × 24 m : 14 minutes. Auparavant, la conception n'aboutissait pas (D18).
- Un hall conçu avec la reprise des rigidités demande deux tours de calcul de plus.

## Risques restants

1. **Aucun ingénieur structure n'a relu les calculs.** C'est le risque principal.
2. Aucune relecture face aux textes officiels des normes, qui n'étaient pas disponibles.
3. Sol : le calcul vaut ce que valent les caractéristiques saisies.
4. Efforts hors du plan d'un assemblage, armatures d'ancrage, butons de membrure inférieure : signalés « non vérifiés ».
5. Fichiers NC1 jamais essayés sur une machine.
6. Jamais essayés : Windows 10, Windows 11 sur processeur Intel ou AMD, Excel, un vrai classeur, une carte graphique de PC.
7. Modules Python et C++ intégrés par l'utilisateur : exécutés avec ses droits. Seuls les programmes externes sont isolés.
8. 704 remarques de l'outil mypy, non traitées. Pillow 13.0.0 : CVE-2026-137940 dans un module que le logiciel n'emploie pas, sans version corrigée à ce jour.

## Retour arrière

`main` avant la fusion : commit `96393d9`. `git revert -m 1 <commit de fusion>` annule la 0.12.0 sans effacer l'historique. Une base ouverte par la 0.12.0 ne s'ouvre plus dans la 0.11.0 : reprenez la sauvegarde « avant-migration ».
