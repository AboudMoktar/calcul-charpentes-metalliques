# Sécurité du dépôt

Contrôle fait le 01/01/2027 sur tout l'historique publié : toutes les branches, 198 commits, 1 537 versions de fichiers et les messages de commit, puis les modifications de la 0.25.0. Aucun historique n'a été réécrit, aucune branche supprimée.

## Ce qui a été trouvé

| Recherché | Résultat |
|---|---|
| Jetons, mots de passe, clés privées, fichiers d'environnement | Aucun |
| Classeurs Excel de calcul, projets `.ccproj`, bases de données | Aucun. Les seuls classeurs sont fabriqués par les essais, au moment où ils tournent |
| Données d'un client ou d'un ouvrage réel | Aucune. Les projets de démonstration et les DWG d'essai sont fictifs |
| Données personnelles | Le nom du propriétaire dans le PDF d'audit, et une adresse d'auteur dans les métadonnées d'un commit. Choix du propriétaire ; les retirer demanderait de réécrire l'historique |
| Métadonnées des captures d'écran | Aucune (ni position, ni appareil) |

Cette recherche voit les formes connues de secrets. Elle ne prouve pas qu'un texte anodin n'a aucune valeur pour un tiers.

## Ce qui reste exposé tant que le dépôt est public

1. **Tout le code et toute la documentation**, historique compris. Il n'y a pas de fichier de licence : le droit d'auteur s'applique, mais rien n'empêche techniquement la copie. 436 clonages et 98 origines différentes sont comptés sur quatorze jours ; la plupart viennent des essais automatiques, sans qu'on puisse le dire de tous.
2. **Les installateurs d'essai.** Chaque essai Windows garde un installateur téléchargeable par toute personne connectée à GitHub, jusqu'à sa date d'expiration (trois mois). Ce sont des versions candidates non validées, non signées.
3. **Aucune branche n'est protégée**, `main` comprise : un compte qui a le droit d'écrire peut la modifier, la fusionner ou l'effacer.
4. **L'analyse de secrets et le blocage à l'envoi de GitHub sont désactivés**, de même que les alertes de dépendances.

Une copie faite pendant que le dépôt est public reste hors de contrôle : le remettre en privé n'efface pas ce qui a été pris.

## Ce qui est recommandé

[Recommandation détaillée pour le passage en privé](PASSAGE_EN_PRIVE.md). À faire par le propriétaire, dans les réglages de GitHub. Rien de cela n'a été fait à sa place.

1. **Remettre le dépôt en privé**, dès que l'examen extérieur qui avait justifié son ouverture est terminé : *Settings, General, Danger Zone, Change visibility*. Les essais Windows restent possibles ; ils consomment alors les minutes gratuites du compte.
2. **Protéger `main` et la branche 0.17.1** : *Settings, Rules, Rulesets*, interdire la suppression et l'envoi forcé, exiger une demande de fusion. C'est la seule protection qui vaille aussi pour un autre poste ou un autre outil.
3. **Activer l'analyse de secrets et le blocage à l'envoi** : *Settings, Advanced Security*. Gratuit pour un dépôt public.
4. **Effacer les artefacts d'essais anciens** si des versions candidates ne doivent plus circuler.
5. Ne jamais mettre dans le dépôt les 17 classeurs Excel, un projet `.ccproj` réel ou une base du logiciel. Un essai de la suite refuse ces extensions (`tests/test_confidentialite.py`).

## Ce que le logiciel ne fait pas

Aucune connexion au réseau, aucune télémétrie, aucune mise à jour automatique. Les données restent dans le dossier de l'utilisateur. Les états complets des grosses analyses (0.25.0) y sont aussi, dans `resultats/`, non chiffrés, et s'effacent avec le projet.

## Données du logiciel (0.26.0)

- **Import d'un projet** : un fichier qui désigne un autre projet, contient un nombre non fini, un modèle illisible, un format inconnu ou une taille démesurée est refusé avant toute écriture.
- **Restauration** coupée en route : terminée au démarrage suivant, et annoncée.
- **Qt 6.8.3** porte deux failles publiées (CVE-2025-5455, CVE-2025-3512). Le logiciel n'ouvre ni page Web ni adresse extérieure ; leur portée ici n'a pas été étudiée plus loin.

## Limites de ce contrôle

Il n'a pas porté sur le compte GitHub lui-même (double authentification, appareils connectés, applications autorisées), ni sur les copies déjà faites. Les versions des dépendances de l'installateur sont figées (`packaging/requirements-windows.txt`), mais leurs empreintes ne sont pas contrôlées au téléchargement, et leur code n'a pas été audité.
