# Calcul Charpentes Métalliques

Logiciel de bureau Windows pour le calcul de charpentes métalliques. Il fonctionne entièrement sur le poste, sans Internet.

Conception automatique de charpentes (portiques, fermes, plusieurs nefs, mezzanine, pont roulant), dessin 2D, modélisation et maquette 3D, DWG, IFC, analyse de structure, neige et vent, vérifications Eurocode 3 des barres et des assemblages, optimisation, plans d'exécution, nomenclatures et notes de
calcul, bibliothèque de moteurs métier sans limite de nombre.

> **État : version 0.26.0, candidate, non publiée.** La 0.17.1 reste la version de référence, remise pour évaluation. Testée automatiquement sous Linux, sur Windows Server 2025 et sur un Windows 11 à processeur ARM, par émulation, toujours sur des machines virtuelles. Jamais essayée sur Windows 10, ni sur un Windows 11 à processeur Intel ou AMD.
> **Aucun ingénieur structure n'a relu ses résultats** : à évaluer, pas à employer pour un ouvrage réel. Les plans et fichiers de fabrication restent à relire et à essayer. La bibliothèque de moteurs est vide à l'installation. Limites : [état des fonctionnalités](docs/ETAT.md).

**Bureau d'études, commencez ici : [dossier d'évaluation](docs/DOSSIER_BUREAU_ETUDES.md).**

## Confidentialité

Les classeurs Excel de référence ne quittent jamais le poste de leur propriétaire. Ils n'entrent ni dans ce dépôt, ni dans une
conversation, ni dans un service en ligne. Leurs formules sont reprises **par l'application installée**, sur ce poste
([procédure](docs/INTEGRATION_LOCALE.md)).

## Documentation

| Document | Pour |
|---|---|
| [Guide utilisateur](docs/GUIDE_UTILISATEUR.md) | Installer et utiliser le logiciel |
| [Installation](docs/INSTALLATION.md), [sauvegarde](docs/SAUVEGARDE.md) | Poste, mise à jour, compatibilité, données |
| [Matrice normative](docs/MATRICE_NORMATIVE.md) | Chaque règle : norme, article, domaine, ce qui manque |
| [Bibliothèque de références](docs/BIBLIOTHEQUE_REFERENCES.md) | Dix-neuf familles de cas, comparés à l'extérieur |
| [Assemblages](docs/VALIDATION_ASSEMBLAGES.md), [deux moments, D23](docs/VALIDATION_D23.md) | Ce qui appuie chaque famille |
| [Protocole d'essais indépendants](docs/PROTOCOLE_ESSAIS_INDEPENDANTS.md) | Essais, fiches d'anomalie, grille |
| [Rapport de qualification](docs/RAPPORT_QUALIFICATION.md) | Verdict, changements, essais de la version |
| [Défauts](docs/ETAT_DEFAUTS.md), [registre détaillé](docs/REGISTRE_CORRECTIONS.md), [risques](docs/REGISTRE_RISQUES.md) | Ce qui a été corrigé, ce qui reste |
| [Performances](docs/PERFORMANCES.md) | Durées et mémoire mesurées |
| [Intégration locale des classeurs](docs/INTEGRATION_LOCALE.md) | Ajouter un moteur sans rien transmettre |
| [Validation des calculs](docs/VALIDATION_SOLVEUR.md) | Ce qui est vérifié, comment, et ce qui ne l'est pas |
| [Âme tirée par un plat, comparaison à OpenSees](docs/VALIDATION_PAROIS.md) | La règle hors Eurocode la plus sensible, et sa comparaison extérieure |
| [Architecture et licences](docs/ARCHITECTURE.md) | Noyaux, technologies, licences |
| [Matrice des exigences](docs/MATRICE_V3.md) | Chaque chapitre du cahier des charges, et ce qui y répond |
| [Charges industrielles et variantes](docs/CHARGES_INDUSTRIELLES.md) | Ponts roulants, machines, cuves, tuyauteries, réductions, comparaison de solutions |
| [Qualification de la 0.26.0](docs/QUALIFICATION_0.26.0.md) | **Diagnostic, défauts trouvés, matrices, plan, décisions attendues** |
| Études : [gauchissement](docs/ETUDE_GAUCHISSEMENT.md), [Eurocodes 2026](docs/MIGRATION_EUROCODES_2026.md), [dépôt privé](docs/PASSAGE_EN_PRIVE.md) | Décisions à préparer |
| [Sécurité du dépôt](docs/SECURITE_DEPOT.md) | Ce qui est exposé, ce qui est recommandé |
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
