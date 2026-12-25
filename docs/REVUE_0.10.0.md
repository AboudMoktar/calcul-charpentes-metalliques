# Revue avant fusion de la version 0.10.0 (25/12/2026)

Revue faite par l'auteur du code. Ce n'est pas une revue indépendante par un ingénieur structure, toujours nécessaire. Les versions précédentes ont leur propre rapport : [0.2.0](REVUE_0.2.0.md), [0.9.0](REVUE_0.9.0.md).

## Examen de la branche

- `main` est un ancêtre direct de la branche : aucun travail propre à `main` n'est perdu, aucun conflit. Aucun fichier supprimé.
- `claude/plan-et-interface` ne contient aucun commit absent de la branche. Elle est conservée.
- Aucun classeur, base de données, projet, mot de passe ou clé dans les fichiers ni dans l'historique.

## Défauts trouvés et corrigés depuis la 0.9.0

| Défaut | Effet | Correction |
|---|---|---|
| Tri des combinaisons sans tenir compte de l'effort normal et de la flexion ensemble | Une interaction déterminante pouvait être écartée | Tri corrigé ; comparé à la vérification exhaustive |
| Barre en traction seule détendue sous dilatation | Effort faux dans cette barre | Corrigé |
| Assemblage soudé sans gorge saisie | Refusé au lieu d'être signalé | Corrigé |
| Second ordre lancé sur une charpente encore trop souple | Calcul interrompu pendant la conception | Appliqué au contrôle complet, barres instables renforcées d'abord |
| Lisses et pannes butant dans les congés ou les semelles du poteau | Aucune disposition constructible trouvée pour 48 barres d'un bâtiment à fermes | Barre arrêtée avant les congés ou hors des semelles |
| Unité du dessin perdue à la lecture d'un DWG | Échelle fausse à la reprise | Unité rétablie |
| Un outil d'essai sans deux dépendances | Trois comparaisons avec PyNite ne tournaient pas sous Windows | Dépendances ajoutées ; elles passent |
| Tableau 7.3a du vent (un versant) recopié d'une source peu lisible | Coefficients incertains | Recoupé valeur par valeur avec la norme publiée ; aucun n'a changé |

## Essais du dernier passage

Code essayé deux fois sous Windows, mêmes résultats : commit `11e6965`, puis `bf8adf4` après la fusion dans `main` (essai Windows n° 22). Les autres commits ne touchent que la documentation.

| Où | Résultat |
|---|---|
| Linux | 502 réussis, 1 non exécuté : il emploie PowerShell et passe sous Windows |
| Windows Server 2025, processeur AMD | 479 réussis, 24 non exécutés au premier passage |
| Même machine, comparaison avec PyNite | 67 réussis, dont 23 des 24 précédents |
| Windows Server 2025, logiciel installé | 16 contrôles réussis, réseau coupé ; mise à jour depuis la 0.1.0 et désinstallation réussies, données conservées |
| Windows 11 de bureau (version 10.0.26200), processeur ARM, logiciel exécuté par émulation | Mêmes 16 contrôles réussis, réseau coupé ; mise à jour et désinstallation réussies |

Le dernier essai non exécuté sous Windows emploie un script Unix ; il passe sous Linux.

Conception d'un petit bâtiment complet : 45 à 54 s sous Windows Server, 133 s sous Windows 11 par émulation.

Installateur livré, produit depuis `main` par l'essai n° 22 : `CalculCharpentes-0.10.0-installation.exe`, 136 Mo, téléchargeable jusqu'au 25/03/2027.
SHA-256 : `08a48648d546e00fd36908ab0043f510a19f405b35f07aff3e5425369063b1b1`

## Données d'une version précédente

- Projet créé par la 0.9.0 (37 barres, 222 combinaisons, un assemblage), relu par la 0.10.0 : mêmes efforts, mêmes taux, mêmes états ; sauvegarde faite avant la migration.
- Sous Windows, mise à jour depuis la 0.1.0 et désinstallation : données conservées.

## Risques restants

1. **Aucun ingénieur structure n'a relu les vérifications ni les règles de conception.** C'est le risque principal.
2. Jamais essayés : Windows 10, Windows 11 sur processeur Intel ou AMD, Excel, un vrai classeur, une carte graphique de PC, un scan ancien.
3. Aucun bâtiment complet publié n'a été comparé à la conception automatique : seuls ses éléments le sont (charges, solveur, vérifications).
4. Assemblages laissés « incomplet » : ancrage dans le béton, paroi d'un poteau recevant une membrure en tube, moment hors plan sur un encastrement à poteau intérieur, soudure bout à bout des membrures au faîtage.
5. Les valeurs réglementaires sont celles recommandées au niveau européen, tant que vous n'avez pas confirmé votre annexe nationale.
6. Un module local Python, C++ ou un classeur à macros s'exécute avec les droits de l'utilisateur. Le verrou réseau interne ne couvre pas les programmes externes.

## Retour arrière

- `main` avant la fusion : commit `bb8be88`.
- Fusion de la 0.10.0 : commit `bf8adf4`, un vrai commit de fusion. `git revert -m 1 bf8adf4` annule la 0.10.0 sans effacer l'historique. Essayé sur une copie : seul ce rapport, modifié après la fusion, demande une réponse (`git rm docs/REVUE_0.10.0.md`, puis `git revert --continue`).
- Les branches `v3/noyau-structure` et `claude/plan-et-interface` sont conservées.
- Aucune étiquette n'a été posée : l'environnement de développement n'a pas le droit d'en envoyer.
