# Recommandation : remettre le dépôt en privé

**Rien n'a été changé. La décision appartient au propriétaire.**

## Recommandation

**Oui, le remettre en privé**, dès qu'aucun examen extérieur n'a besoin du lien public.

| Pour | Contre |
|---|---|
| Tout le code et son historique sont copiables par n'importe qui | Un relecteur extérieur devra être invité, avec un compte GitHub |
| Les installateurs d'essai, non validés et non signés, sont téléchargeables par toute personne connectée | Les essais Windows et ARM consomment alors les minutes du compte. La machine ARM gratuite est réservée aux dépôts publics : à vérifier avant |
| Aucune licence n'est donnée : le droit d'auteur protège, mais un tiers peut croire le contraire | Ce qui a été copié pendant l'ouverture reste hors de contrôle |
| Les rapports nomment des défauts précis | |

Aucun secret, aucun classeur, aucune donnée de projet réel n'a été trouvé ([contrôle](SECURITE_DEPOT.md)). Le risque est donc surtout celui de la propriété intellectuelle et de la circulation de versions non validées.

## Avant

1. Vérifier que l'ami qui évalue la 0.17.1 a bien l'installateur sur son poste : le lien de téléchargement des essais GitHub demande l'accès au dépôt.
2. Noter les minutes GitHub Actions disponibles : un passage complet dure environ 1 h 35 sur deux machines Windows, comptées double.
3. Garder une copie locale du dépôt complet : `git clone --mirror`.

## Faire

*Settings, General, Danger Zone, Change repository visibility, Make private.*

## Après

1. *Settings, Collaborators* : inviter le relecteur, en lecture seule.
2. *Settings, Rules, Rulesets* : protéger `main` et `v5/corrections-normatives-d64-d56-d23`.
3. Relancer un essai Windows pour vérifier que tout fonctionne encore.

## Si le dépôt reste public

Ajouter un fichier de licence qui dit « tous droits réservés », activer l'analyse de secrets, effacer les installateurs d'essai anciens.
