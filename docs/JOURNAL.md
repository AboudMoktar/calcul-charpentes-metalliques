# Journal du développement

Pour l'examen indépendant du dépôt. Une étape par changement significatif, la plus récente en tête. Le code de chaque version se retrouve par le SHA de son commit : `git checkout <SHA>`.

**Vocabulaire.** « Essayé » : des essais automatiques écrits par l'auteur du code passent. « Comparé » : confronté à un exemple publié ou à un autre logiciel, nommé. « Validé » n'est employé pour aucune fonction : aucun ingénieur structure n'a relu ce logiciel.

## Versions

| Version | Commit | Essai Windows | Linux | Windows | Comparaison PyNite | Installateur, SHA-256 |
|---|---|---|---|---|---|---|
| 0.12.1 | `d43cdd242d6cb01944b0a350062f727613ef91ea` | n° 31 | 642 réussis, 4 non exécutés (sur `c2c40ad`) | 620 réussis, 26 non exécutés | 67 réussis | `6bea9ec833d1af82f86f6949360883289c0f9eadb3669e4a1bf608bf4e88f81b` |
| 0.12.0 | `cb4e78ad3e11077cbb7b18f92ad6b0b496a0300c` | n° 29 | 635 réussis, 4 non exécutés (sur `e3da6d5`) | 613 réussis, 26 non exécutés | 67 réussis | `12be2e67649cbdc37a78ca9ac6e5a27ecc1f2867d56d4f850c6252dac49da434` |
| 0.11.0 | `96393d95518889d7817aa890ebcd6d5ba9ddc0b7` | n° 26 | 571 réussis, 1 non exécuté | 547 réussis, 25 non exécutés | 67 réussis | `8ebe10f81d461e11218f43dbc2a6ffa8baefc9cf8b77ba8f3c55374714ef9120` |
| 0.10.0 | `bf8adf472f8144912f881bf34fba83faeb1123ef` | n° 22 | 502 réussis, 1 non exécuté | 479 réussis, 24 non exécutés | 67 réussis | `08a48648d546e00fd36908ab0043f510a19f405b35f07aff3e5425369063b1b1` |
| 0.9.0 | `d391b8a275c21869b15e358865e9eb87b3cd26df` | n° 17 | voir [revue](REVUE_0.9.0.md) | 476 réussis, 21 non exécutés | 64 réussis | `0e10f987641de31d84173331b19e735cf04769c15d0aca34038eb0849aa49f8b` |

Les étiquettes Git ne sont pas publiées : la session de développement n'a pas le droit d'en pousser. Versions 0.1.0, 0.2.0 et 0.2.1 : dans l'historique (`bb8be88`, `3a4e334`, `f157839`). La 0.2.0 ne doit pas servir. Avant l'étape 1, le détail est dans les revues par version et dans le [registre des corrections](REGISTRE_CORRECTIONS.md).

**Reproductible, dans quelle mesure ?** Le code, les essais et les résultats de calcul le sont. L'installateur ne l'est pas octet pour octet : deux constructions du même code donnent deux empreintes (essais n° 30 et n° 31). Celle qui compte est celle du tableau.

**Essais non exécutés, raisons.** Sous Linux : ils demandent Windows (conteneur d'application, 3) ou PowerShell (1). Sous Windows : 23 comparaisons PyNite sautées au premier passage puis rejouées à part, et 3 essais Unix.

## Étapes

### Étape 1 : historique et démonstrations (26/12/2026)

- **Commit** : `53f3738a9c788f91136a8728bc9a02ad97c94d45`, branche `v5/composants-noeuds`.
- **Ajouté** : ce journal ; sept modèles de démonstration conservés avec leurs relevés ; outil qui les rejoue et compare. **Modifié** : `relever_projet.py` lit aussi ces modèles.
- **Fichiers** : `docs/JOURNAL.md`, `demonstrations/`, `outils/rejouer_demonstrations.py`, `outils/relever_projet.py`, `outils/comparer_projet_pynite.py` (mise en forme), `tests/test_demonstrations.py`.
- **Essais exécutés** : `tests/test_demonstrations.py`, 3 réussis. Rejeu complet avec le code 0.12.1 : les trois projets 0.12.1 redonnent les mêmes résultats. Les trois projets 0.12.0 diffèrent sur les plats d'attache seulement :
  EXEMPLE-1, 8 assemblages deviennent « Non satisfait » ; EXEMPLE-2, 36 ; EXEMPLE-3, aucun, seul un taux change. C'est l'effet attendu du contrôle ajouté pour D20.
- **Essais non exécutés** : suite complète Linux et Windows, car aucun code du logiciel ne change. Elle sera passée à l'étape suivante.
- **Défauts, limites** : aucun défaut nouveau. Étiquettes Git refusées par le dépôt distant (erreur 403), remplacées par les SHA. `HALL-14-MINUTES` n'a pas de relevé : il est antérieur aux fondations. Point non validé : un rejeu identique ne prouve pas la justesse.
- **Architecture, méthodes de calcul** : inchangées.

## Modèle d'une étape

Commit ; ajouté ou modifié ; fichiers ; essais exécutés et résultats ; essais non exécutés et raisons ; défauts, limites, points non validés ; architecture et méthodes de calcul.
