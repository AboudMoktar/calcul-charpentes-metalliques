# Rapport de qualification, version 0.17.1 candidate

28/12/2026. Branche `v5/corrections-normatives-d64-d56-d23`, issue de `759f0b5f84811f7524ed3ada7db0a8f5ff4a1d83` (0.17.0). Ni fusionnée, ni publiée. Écrit par l'auteur du logiciel : **ce n'est pas un avis indépendant**.

## Verdict

**Présentable à un bureau d'études pour évaluation. Inutilisable pour justifier un ouvrage.** Aucune fonction n'est au niveau de preuve 5, « validé ».

## Ce qui change depuis la 0.17.0

| Sujet | Avant | Maintenant | Preuve |
|---|---|---|---|
| D64, défaut en arc | Seuil fondé sur une longueur saisie, **côté non sûr** | Longueur entre points tenus, deux conditions, état toujours écrit | 3 |
| D56, cornières | Taux donné dès deux boulons | Aucun taux sans maintien des bouts déclaré et justifié | 3 |
| D23, deux moments | « Contrôles satisfaits » avec une réserve | État « Partiel » partout | 4, en partie |
| D69, poutre de roulement | Réglage effacé par le formulaire, **côté non sûr** | Conservé | 2 |
| D70, boulons sous Mz | Cisaillement trop favorable, **côté non sûr** | Tous les boulons comptés tendus | 3 |

Détail : [fiches des défauts](ETAT_DEFAUTS.md).

## Trois exemples, de la 0.16.0 à la 0.17.1

Tous les nombres sont identiques : efforts, réactions, déplacements, taux, fondations. **Seuls des états changent.**

| Exemple | Barres | Assemblages | Dont passés à « Partiel » | Semelles |
|---|---|---|---|---|
| EXEMPLE-1 | 76 satisfaites | 143 | 15 : 6 encastrements, 6 pieds, 3 joints | 2 familles satisfaites |
| EXEMPLE-2 | 131 satisfaites | 250 | 12 : 8 encastrements, 4 joints | 2 satisfaites |
| EXEMPLE-3 | 238 satisfaites | 458 | 6 : 4 encastrements, 2 joints | 2 satisfaites |

**Aucun des trois exemples n'est donc entièrement couvert par une méthode de la norme.**

## Essais

En cours à la date de ce commit. Résultats dans le [journal](JOURNAL.md).

## Ce qui empêche de conclure plus favorablement

1. Aucune revue par un ingénieur structure.
2. Défaut en arc non modélisé.
3. Quatre méthodes hors norme. Deux seulement portent l'état « Partiel ».
4. Aucune annexe nationale fournie.
5. Aucun essai sur une machine physique, ni sous Windows 10, ni sous Windows 11 Intel ou AMD.
6. NC1 jamais essayé sur une machine.

Suite : [risques et travaux](REGISTRE_RISQUES.md), [protocole d'essais](PROTOCOLE_ESSAIS_INDEPENDANTS.md), [protocole D23](protocole_d23/README.md).
