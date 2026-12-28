# Calcul Charpentes Métalliques

Logiciel de bureau Windows pour le calcul de charpentes métalliques. Il fonctionne entièrement sur le poste, sans Internet.

Conception automatique de charpentes (portiques, fermes, plusieurs nefs, mezzanine, pont roulant), dessin 2D, modélisation et maquette 3D, DWG, IFC, analyse de structure, neige et vent, vérifications Eurocode 3 des barres et des assemblages, optimisation, plans d'exécution, nomenclatures et notes de
calcul, bibliothèque de moteurs métier sans limite de nombre.

> **État : version 0.15.2, correctif candidat, non publiée.** Une seule correction depuis la 0.15.1 : le défaut D67 de l'installateur. Testée automatiquement sous Linux, sur Windows Server 2025 et sur un Windows 11 à processeur ARM, par émulation. Jamais essayée sur Windows 10, ni sur un Windows 11 à processeur Intel ou AMD. **Aucun ingénieur structure n'a encore relu ses résultats** : ne l'utilisez pas seule pour un projet réel. Dans les trois halls d'exemple, aucune pièce n'en traverse une autre et chaque boulon peut se monter, d'après la maquette ; leurs plans et leurs fichiers de fabrication restent à relire et à essayer avant tout usage. La
> bibliothèque de moteurs est vide à l'installation. Voir [l'état des fonctionnalités](docs/ETAT.md), limites comprises.

## Confidentialité

Les classeurs Excel de référence ne quittent jamais le poste de leur propriétaire. Ils n'entrent ni dans ce dépôt, ni dans une
conversation, ni dans un service en ligne. Leurs formules sont reprises **par l'application installée**, sur ce poste
([procédure](docs/INTEGRATION_LOCALE.md)).

## Documentation

| Document | Pour |
|---|---|
| [Guide utilisateur](docs/GUIDE_UTILISATEUR.md) | Installer et utiliser le logiciel |
| [Intégration locale des classeurs](docs/INTEGRATION_LOCALE.md) | Ajouter un moteur sans rien transmettre |
| [Validation des calculs](docs/VALIDATION_SOLVEUR.md) | Ce qui est vérifié, comment, et ce qui ne l'est pas |
| [Âme tirée par un plat, comparaison à OpenSees](docs/VALIDATION_PAROIS.md) | La règle hors Eurocode la plus sensible, et sa comparaison extérieure |
| [Architecture et licences](docs/ARCHITECTURE.md) | Noyaux, technologies, licences |
| [Matrice des exigences](docs/MATRICE_V3.md) | Chaque chapitre du cahier des charges, et ce qui y répond |
| [Feuille de route](docs/FEUILLE_DE_ROUTE.md) | Phases réalisées et suite |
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
