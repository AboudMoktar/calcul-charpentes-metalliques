# Calcul Charpentes Métalliques

Logiciel de bureau Windows pour le calcul de charpentes métalliques. Il fonctionne entièrement sur le poste, sans Internet.

> **État : version 0.2.0.** Modélisation et analyse linéaire de structures 2D et 3D, bibliothèque de moteurs métier sans limite de nombre, vide à
> l'installation. Aucune vérification réglementaire n'est encore fournie. Voir [l'état des fonctionnalités](docs/ETAT.md).

## Confidentialité

Les classeurs Excel de référence ne quittent jamais le poste de leur propriétaire. Ils n'entrent ni dans ce dépôt, ni dans une
conversation, ni dans un service en ligne. Leurs formules sont reprises **par l'application installée**, sur ce poste
([procédure](docs/INTEGRATION_LOCALE.md)).

## Documentation

| Document | Pour |
|---|---|
| [Guide utilisateur](docs/GUIDE_UTILISATEUR.md) | Installer et utiliser le logiciel |
| [Intégration locale des classeurs](docs/INTEGRATION_LOCALE.md) | Ajouter un moteur sans rien transmettre |
| [Validation du solveur](docs/VALIDATION_SOLVEUR.md) | Ce qui est vérifié, comment, et ce qui ne l'est pas |
| [Architecture et licences](docs/ARCHITECTURE.md) | Noyaux, technologies, licences |
| [Feuille de route](docs/FEUILLE_DE_ROUTE.md) | Versions à venir |
| [Documentation technique](docs/TECHNIQUE.md) | Code, données, construction |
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
