# Journal du développement

Pour l'examen indépendant du dépôt. Une étape par changement significatif, la plus récente en tête. Le code de chaque version se retrouve par le SHA de son commit : `git checkout <SHA>`.

**Vocabulaire.** « Essayé » : des essais automatiques écrits par l'auteur du code passent. « Comparé » : confronté à un exemple publié ou à un autre logiciel, nommé. « Validé » n'est employé pour aucune fonction : aucun ingénieur structure n'a relu ce logiciel.

## Versions

| Version | Commit | Essai Windows | Linux | Windows | Comparaison PyNite | Installateur, SHA-256 |
|---|---|---|---|---|---|---|
| 0.13.0 | `b15c8d9a29582e618d2e94acb88f8f181f8adbfc` | n° 37 | 656 réussis, 4 non exécutés | 634 réussis, 26 non exécutés | 67 réussis | `006d217e811bee26d96a8b41c2ef442415adb98c078d6a8edd876de9ce8bc51f` |
| 0.12.1 | `d43cdd242d6cb01944b0a350062f727613ef91ea` | n° 31 | 642 réussis, 4 non exécutés (sur `c2c40ad`) | 620 réussis, 26 non exécutés | 67 réussis | `6bea9ec833d1af82f86f6949360883289c0f9eadb3669e4a1bf608bf4e88f81b` |
| 0.12.0 | `cb4e78ad3e11077cbb7b18f92ad6b0b496a0300c` | n° 29 | 635 réussis, 4 non exécutés (sur `e3da6d5`) | 613 réussis, 26 non exécutés | 67 réussis | `12be2e67649cbdc37a78ca9ac6e5a27ecc1f2867d56d4f850c6252dac49da434` |
| 0.11.0 | `96393d95518889d7817aa890ebcd6d5ba9ddc0b7` | n° 26 | 571 réussis, 1 non exécuté | 547 réussis, 25 non exécutés | 67 réussis | `8ebe10f81d461e11218f43dbc2a6ffa8baefc9cf8b77ba8f3c55374714ef9120` |
| 0.10.0 | `bf8adf472f8144912f881bf34fba83faeb1123ef` | n° 22 | 502 réussis, 1 non exécuté | 479 réussis, 24 non exécutés | 67 réussis | `08a48648d546e00fd36908ab0043f510a19f405b35f07aff3e5425369063b1b1` |
| 0.9.0 | `d391b8a275c21869b15e358865e9eb87b3cd26df` | n° 17 | voir [revue](REVUE_0.9.0.md) | 476 réussis, 21 non exécutés | 64 réussis | `0e10f987641de31d84173331b19e735cf04769c15d0aca34038eb0849aa49f8b` |

Les étiquettes Git ne sont pas publiées : la session de développement n'a pas le droit d'en pousser. Versions 0.1.0, 0.2.0 et 0.2.1 : dans l'historique (`bb8be88`, `3a4e334`, `f157839`). La 0.2.0 ne doit pas servir. Avant l'étape 1, le détail est dans les revues par version et dans le [registre des corrections](REGISTRE_CORRECTIONS.md).

**Reproductible, dans quelle mesure ?** Le code, les essais et les résultats de calcul le sont. L'installateur ne l'est pas octet pour octet : deux constructions du même code donnent deux empreintes (essais n° 30 et n° 31). Celle qui compte est celle du tableau.

**Essais non exécutés, raisons.** Sous Linux : ils demandent Windows (conteneur d'application, 3) ou PowerShell (1). Sous Windows : 23 comparaisons PyNite sautées au premier passage puis rejouées à part, et 3 essais Unix.

## Étapes

### Étape 2 : disposition des pièces aux nœuds, version 0.13.0 (26/12/2026)

- **Commits**, branche `v5/composants-noeuds` : `527373c2ec76ed4f7b99463a4f64c89eded2704f` (disposition et contrôles ; six essais échouaient encore), `74200101dbeed3c64eb7be5b72e74bb83bda3a5b` (code qui a produit les démonstrations 0.13.0), `4f99dbbc9ff27190a6f367a91da57fcadf7ae506` (démonstrations, documents), `e844af7019aebe07516da255ffc4432dc0ebc4a1` (D26), `b15c8d9a29582e618d2e94acb88f8f181f8adbfc` (rejeu ; version 0.13.0, fusionnée dans `main`).
- **Ajouté** : placement des goussets et des plats autour des pièces voisines ; contrôles de la paroi sous un gousset, du cordon excentré, du pied de gousset, et des platines sous Vy, Mt et Mz ; essai d'un cran plus léger en fin de conception. **Modifié** : cornières de croix couchées et dos à dos ; bracons du bord de semelle au dessous de panne ; membrures coupées en bissectrice.
- **Fichiers** : `src/charpente/detail/disposition.py` (nouveau), `detail/pieces.py`, `normes/ec3_assemblages.py`, `structure/assemblages.py`, `structure/bracons.py`, `conception/batiment.py`, `conception/attaches.py`, `conception/atelier.py` ; `outils/conserver_demonstrations.py` (nouveau), `outils/comparer_projet_pynite.py` ; `tests/test_disposition.py` (nouveau), `test_bracons.py`, `test_conception.py`, `test_structure.py`, `test_demonstrations.py` ; `demonstrations/0.13.0/`.

| Projet | Couples qui s'interpénètrent, 0.12.1 → 0.13.0 | Acier, kg | Déplacement en tête, taux | Barres | Assemblages 0.13.0 |
|---|---|---|---|---|---|
| EXEMPLE-1 | 206 → 24 | 4 079 → 3 916 | 0,863 → 0,867 | 56 satisfaites | 97 satisfaits, 6 incomplets |
| EXEMPLE-2 | 298 → 29 | 11 743 → 11 035 | 0,832 → 0,972 | 109 satisfaites | 192 satisfaits, 14 incomplets |
| EXEMPLE-3 | 316 → 85 | 26 335 → 23 497 | 0,734 → 0,826 | 206 satisfaites | 354 satisfaits, 40 incomplets |

- **Essais exécutés** : sur `b15c8d9a29582e618d2e94acb88f8f181f8adbfc`, suite Linux 656 réussis, 4 non exécutés, 0 échec ; Windows (essai n° 37) 634 réussis, 26 non exécutés, 0 échec, puis installateur posé, contrôlé et désinstallé sur Windows Server 2025 et Windows 11. **Comparé** à PyNite 3.3.0, trois combinaisons par projet : écart le plus grand 6,3·10⁻¹⁰ mm et 3,9·10⁻¹⁰ kN ; premier ordre, croix toutes actives, assemblages rigides ; points ramenés sur leur barre, 0,03 mm au plus, pour les deux solveurs. Rejeu des projets 0.12.1 : charges, efforts, réactions, déplacements et fondations identiques ; les écarts portent sur les assemblages, et sur le taux d'une famille de barres à bracons (0,399 → 0,363 et 0,468 → 0,473).
- **Essais non exécutés** : sous Linux, 3 demandent le conteneur d'application de Windows et 1 PowerShell. Aucune comparaison extérieure pour les contrôles d'assemblage ajoutés : seulement des calculs à la main de l'auteur. Aucun essai avec Excel.
- **Essais modifiés, à examiner** : `test_un_profil_plus_leger_ne_conviendrait_pas` refait désormais la conception complète, assemblages compris ; `test_batiments_generes_contre_pynite` ramène d'abord les points sur leur barre, car PyNite ne relie un point à une barre qu'à 10⁻¹² près ; `test_bracons.py` suit la nouvelle géométrie ; le rejeu porte sur la 0.13.0, et sur la 0.12.1 hors assemblages ; il compare tous les nombres, et signale à part les ex æquo : entre deux barres symétriques au même taux, Windows et Linux ne désignent pas la même (essai Windows 51944349793 : 2 échecs pour cette seule raison, 631 réussis, 26 non exécutés).
- **Défauts trouvés** : D22 à D26 du [registre](REGISTRE_CORRECTIONS.md). D22, D23 et D25 touchent toutes les versions antérieures qui ont ces fonctions. **D25 est du côté non sûr** : 4 attaches de panne du hall à fermes 0.12.1 dépassent, taux 1,19.
- **Limites, points non validés** : D21 n'est corrigé qu'en partie. Restent les diagonales qui traversent pannes et lisses (24, 29 et 40 couples) et, dans les fermes, 45 couples de barres (treillis entre elles 24, sablières 12, poteaux 6, membrures 3). Aucun plan de fabrication utilisable tel quel. Assemblages incomplets : ancrages sans cotes de massif, moment Mz d'un pied, paroi du poteau sous une membrure soudée, angle de treillis inférieur à 30°. Non comptés : décalage des cornières (15 à 25 mm environ), flexion locale de la semelle de panne sous un bracon, boulons dans le contrôle d'interférences. Aucun ingénieur n'a relu ces calculs.
- **Architecture** : un module de plus, `detail/disposition.py`, sans dépendance nouvelle. **Méthodes de calcul** : les diagonales aboutissent à 0,15 à 0,40 m du nœud dans le modèle de calcul, ce qui ajoute une flexion locale aux poteaux et arbalétriers ; bras de levier des bracons recalculé ; somme linéaire des deux moments d'une platine ; solveur inchangé.

### Étape 1 : historique et démonstrations (26/12/2026)

- **Commit** : `53f3738a9c788f91136a8728bc9a02ad97c94d45`, branche `v5/composants-noeuds`.
- **Ajouté** : ce journal ; sept modèles de démonstration conservés avec leurs relevés ; outil qui les rejoue et compare. **Modifié** : `relever_projet.py` lit aussi ces modèles.
- **Fichiers** : `docs/JOURNAL.md`, `demonstrations/`, `outils/rejouer_demonstrations.py`, `outils/relever_projet.py`, `outils/comparer_projet_pynite.py` (mise en forme), `tests/test_demonstrations.py`.
- **Essais exécutés** : `tests/test_demonstrations.py`, 3 réussis. Rejeu complet avec le code 0.12.1 : les trois projets 0.12.1 redonnent les mêmes résultats. Les trois projets 0.12.0 diffèrent sur les plats d'attache seulement :
  EXEMPLE-1, 8 assemblages deviennent « Non satisfait » ; EXEMPLE-2, 36 ; EXEMPLE-3, aucun, seul un taux change. C'est l'effet attendu du contrôle ajouté pour D20.
- **Essais non exécutés** : suite complète Linux et Windows, car aucun code du logiciel ne change. Elle sera passée à l'étape suivante.
- **Rectification, étape 2** : l'essai Windows s'est lancé tout seul à la publication et a échoué (n° 51934632628 : 1 échec, 622 réussis, 26 non exécutés). `test_demonstrations.py` n'y supprimait pas son dossier temporaire. Le compte rendu de l'étape 1 ne le disait pas. Corrigé à l'étape 2 (D26).
- **Défauts, limites** : Étiquettes Git refusées par le dépôt distant (erreur 403), remplacées par les SHA. `HALL-14-MINUTES` n'a pas de relevé : il est antérieur aux fondations. Point non validé : un rejeu identique ne prouve pas la justesse.
- **Architecture, méthodes de calcul** : inchangées.

## Modèle d'une étape

Commit ; ajouté ou modifié ; fichiers ; essais exécutés et résultats ; essais non exécutés et raisons ; défauts, limites, points non validés ; architecture et méthodes de calcul.
