# Calcul Charpentes Métalliques

Logiciel de bureau Windows pour le calcul de charpentes métalliques. Il fonctionne entièrement sur le poste, sans Internet.

> **État : version 0.1.0.** Le logiciel est prêt à recevoir 17 moteurs de calcul (M01 à M17). Aucun n'est fourni : chaque
> emplacement affiche « En attente d'intégration » et ne produit aucun résultat. Voir [l'état des fonctionnalités](docs/ETAT.md).

## Confidentialité

Les 17 classeurs Excel de référence ne quittent jamais le poste de leur propriétaire. Ils n'entrent ni dans ce dépôt, ni dans une
conversation, ni dans un service en ligne. Leurs formules sont reprises **par l'application installée**, sur ce poste
([procédure](docs/INTEGRATION_LOCALE.md)).

## Documentation

| Document | Pour |
|---|---|
| [Guide utilisateur](docs/GUIDE_UTILISATEUR.md) | Installer et utiliser le logiciel |
| [Intégration locale des classeurs](docs/INTEGRATION_LOCALE.md) | Ajouter un moteur sans rien transmettre |
| [Documentation technique](docs/TECHNIQUE.md) | Architecture, choix, construction |
| [État des fonctionnalités](docs/ETAT.md) | Ce qui marche, ce qui est partiel, ce qui manque |

## Développer

```
python -m venv .venv
.venv\Scripts\pip install -e .[dev]
git config core.hooksPath outils/git-hooks
.venv\Scripts\python -m pytest
.venv\Scripts\python -m charpente
```

La commande `git config` active la protection qui refuse tout classeur, base ou moteur dans un commit.
