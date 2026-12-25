# Revue de la version 0.2.0 (25/12/2026)

Revue faite par l'auteur du code, avec des essais destinés à le mettre en défaut. Ce n'est pas une revue indépendante par un ingénieur structure, toujours nécessaire.

**La version 0.2.0 ne doit pas servir à un calcul.** Les défauts ci-dessous sont corrigés dans la 0.2.1. Chacun est verrouillé par un test qui échoue sur la 0.2.0 et réussit sur la 0.2.1
(`tests/test_revue_020.py`).

## Résultats faux sans avertissement

| Défaut | Effet constaté | Correction |
|---|---|---|
| Section tournée d'un angle proche de 0° ou 90° en analyse plane | Flèche divisée par près de 2 à 0,4°, par 230 à 89,6° | Seules 0° et 90° exacts sont admis dans le plan |
| Charge répartie commençant au bout de la barre, ou longue de moins de 1 mm | Charge ignorée | Refus |
| Poteau 3D penché de 1 mm selon Y | Section pivotée de 90°, flèche multipliée par 13 | Orientation de poteau jusqu'à 1 mm/m, avertissement au-delà |
| Barres qui se recouvrent en partie | Rigidités additionnées | Refus |
| Moment posé sur l'about articulé d'une barre | Moment envoyé dans la barre voisine | Refus, avec explication |
| Même nom pour un cas et une combinaison | Le cas affichait les valeurs de la combinaison | Refus |
| Combinaison sans coefficient | Efforts nuls présentés comme une enveloppe | Refus |
| Structure presque instable | Déplacement de 595 m rendu sans alerte | Résultat « inexploitable », jamais transmis aux calculs ni aux rapports |
| Mécanisme presque singulier (1 cas sur 3 000 essais) | Accepté avec un simple avertissement | Seuil relevé, comparé au rang exact sur 5 000 ossatures : aucun désaccord |
| Élément resté sur l'ancien profilé après changement du modèle | Efforts du nouveau modèle, section de l'ancien | Calcul refusé |
| Effort facultatif d'un moteur, analyse périmée | Moteur lancé sans cet effort | Calcul refusé |
| Import d'un projet sur un poste où un profilé de même nom diffère | Le profilé local remplaçait celui d'origine | Le profilé d'origine est importé sous un nom distinct |

Signalés désormais : cas absent de toute combinaison, barres qui se croisent sans être reliées, charge projetée nulle, unités invraisemblables au catalogue, comparaison de profilés faite avec
des efforts d'un autre profilé.

## Données et sécurité

| Défaut | Correction |
|---|---|
| Migration interrompue : base inutilisable ensuite | Migration en une seule transaction |
| Restauration interrompue par un fichier ouvert : base et dossiers désaccordés | Tout ou rien |
| Sauvegarde d'avant migration refusée par la 0.1.0 | Le schéma réel est inscrit |
| Un export de projet falsifié pouvait écrire hors de son dossier | Identifiants et chemins contrôlés |
| Export incomplet : erreur technique ; export interrompu : fichier tronqué | Message clair, écriture atomique |
| Retour à une version sans structure : la structure restait | Modèle vide, révisions conservées |
| Le numéro d'un moteur supprimé pouvait resservir | Jamais redonné |
| Verrou réseau : quelques fonctions restaient ouvertes | Fermées |
| Textes de licence absents de l'installateur | Livrés dans le dossier « licences », la construction échoue s'il en manque un |

## Vérifié sans défaut

- Dépôt : aucun classeur, aucune base, aucun fichier compressé dans l'historique de toutes les branches. L'intégration continue n'utilise que des données fictives.
- Bibliothèque de moteurs : 1 200 emplacements créés, puis M10000. Aucun nombre fixe dans le code.
- Unités : conversions contrôlées, grandeurs différentes refusées.

## Comparaison à PyNite, reproductible

`tests/reference_pynite.json` contient les résultats de PyNite 3.3.0 pour 20 ossatures 3D : charges partielles, trapézoïdales, projetées, moments, liaisons, sections tournées. Le solveur leur est comparé
à chaque essai, avec les bibliothèques exactes de l'installateur. Pour recalculer la référence : `pip install -r tests/requirements-pynite.txt`, puis `python outils/generer_reference_pynite.py`.

## Limites de cette revue

- Le verrou réseau couvre Python. Un moteur C++ ou un programme externe que vous ajoutez n'y est pas soumis : n'intégrez que des fichiers de confiance, et bloquez-les au pare-feu si besoin.
- Un moteur Python local s'exécute avec vos droits.
- Aucun essai avec un vrai classeur, Excel lui-même, ni un PC Windows 10 ou 11 de bureau.
