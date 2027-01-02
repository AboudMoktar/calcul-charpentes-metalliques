# Sauvegarder et restaurer

| Action | Où | Ce qu'elle garde |
|---|---|---|
| Automatique | Premier démarrage du jour, 15 dernières | Tous les projets, catalogues, réglages |
| Manuelle | Écran **Sauvegardes** | Idem |
| Grosses analyses (0.25.0) | Dossier `resultats` | **Ni sauvegardées, ni exportées** : elles pèsent jusqu'à plusieurs gigaoctets et se refont. Après une restauration, ou sur un autre poste, le projet redemande l'analyse. **Un projet importé redemande toujours la sienne** (0.26.0) : rien ne prouve qu'un fichier reçu porte les résultats que le calcul a rendus |
| Copie | **Enregistrer une copie** | À mettre sur un autre disque : les sauvegardes automatiques sont sur le même |
| Un projet | **Projets > Exporter** (`.ccproj`) | Ce projet, ses révisions, ses plans et son catalogue |
| Moteurs | **Sauvegarder les moteurs** | À part : une sauvegarde ordinaire ne contient aucune formule |

**Restaurer** remplace toutes les données. L'état actuel est sauvegardé d'abord. Chaque sauvegarde porte l'empreinte de ses fichiers, contrôlée avant de toucher à quoi que ce soit.

**Après une coupure de courant.** Chaque modification est écrite d'un bloc, ou pas du tout. Le modèle en cours s'enregistre 20 s après chaque changement et à chaque changement d'écran : au pire, vingt secondes de saisie sont à refaire. Un calcul interrompu ne laisse aucun résultat partiel.

**Passer à la 0.21.0, ou à la 0.23.0.** La base est mise à niveau au premier démarrage, après une sauvegarde automatique. Une version antérieure ne peut plus l'ouvrir ensuite. Pour garder les deux versions, exportez vos projets (`.ccproj`) d'abord, ou essayez la 0.21.0 sur un autre poste.

**Historique.** Chaque enregistrement du modèle crée une révision, consultable dans l'explorateur. Une analyse porte la révision qu'elle a calculée.

**Conseil** : une copie par semaine sur un autre support, et un essai de restauration par trimestre.
