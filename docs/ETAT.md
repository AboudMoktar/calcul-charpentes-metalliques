# État des fonctionnalités — version 0.2.0 (24/12/2026)

## Opérationnel

| Domaine | Contenu |
|---|---|
| Projets | Création, modification, duplication, archivage, corbeille, suppression confirmée, versions, historique, export et import complets |
| Hypothèses et normes | Valeurs avec unité, norme et origine obligatoire ; édition des normes ; refus de mêler Eurocodes et CM66/NV65 dans un calcul |
| Catalogues | Profilés et matériaux importés en Excel ou CSV, unités contrôlées, doublons refusés, source obligatoire |
| Structure | Points, barres, liaisons, appuis, cas, charges ponctuelles et réparties, poids propre, combinaisons saisies, générateurs (portiques, poutre continue, ferme), annuler et rétablir |
| Analyse | Linéaire statique 2D et 3D : efforts, réactions, déformée, enveloppes. [Validation](VALIDATION_SOLVEUR.md) |
| Moteurs | Nombre illimité, classeur, Python, C++ ou programme local, contrat commun, statuts, versions, empreinte, matrice de correspondance, fiche technique locale |
| Intégration locale | Analyse d'un classeur, assistant, brouillon, exécution des formules sans Excel, concordance, validation nominative |
| Dispatcher | Matrice de routage, dépendances ordonnées, cycles détectés, moteurs non validés refusés |
| Calculs | Six niveaux de résultat, historique inaltérable, résultats périmés signalés, validation nominative |
| Optimisation | Comparaison de profilés recalculés, classement par masse, export Excel |
| Plans DXF | Import, vue 2D, barres, longueurs, profilés écrits, anomalies, création d'éléments, validation |
| Rapports | Note de calcul PDF, Excel, CSV, avec réserves et vérifications non traitées |
| Sauvegardes | Automatique quotidienne, manuelle, restauration, contrôle d'intégrité, sauvegarde séparée des moteurs |
| Installation | Installateur sans droits d'administrateur, mise à jour et désinstallation qui conservent les données |

## Partiel

| Fonction | Limite actuelle |
|---|---|
| Optimisation et flèche | La limite de flèche n'est vérifiée que si un moteur la calcule |
| PDF | Aperçu, textes et profilés cités. Aucune longueur n'en est extraite |
| DWG | Conversion par ODA File Converter, à installer soi-même. **Non essayée** avec le convertisseur réel |
| IFC | Lecture simple des poutres, poteaux et barres dans le code ; composant absent de l'installateur |
| Combinaisons de charges | Saisies par vous, avec leur origine. Aucune génération automatique, aucun coefficient proposé |
| Vue 3D | Filaire. Pas de solides ni d'assemblages |
| Fonctions Excel | 124 fonctions reconnues. Une fonction absente est signalée et bloque l'intégration |

## En attente

| Fonction | Dépend de |
|---|---|
| Moteurs métier | Intégration par vous, sur votre poste. **Aucun n'est fourni** |
| Vérifications réglementaires (résistance, flambement, déversement) | Vos moteurs, ou la version 0.6 |
| CAO 2D, solides 3D, BIM, assemblages, plans d'exécution | [Feuille de route](FEUILLE_DE_ROUTE.md) |
| Second ordre, modes propres, plaques | Suite du solveur |
| Exécution des classeurs par Excel ou LibreOffice | À étudier avec un vrai Excel |
| Catalogue de profilés | Votre catalogue. Aucune valeur n'est fournie |
| OCR des plans numérisés, vision par IA | À développer si le besoin se confirme |
| Signature de l'installateur | Certificat payant. Sans elle, Windows affiche un avertissement |
| Chiffrement du dossier des moteurs | À développer si vous le souhaitez |

## Vérifications réalisées

- **Linux** : 143 tests réussis.
- **Windows réel** (Windows Server 2025, GitHub Actions) : 135 tests réussis, 8 non exécutés dans cette passe, dont les 6 comparaisons à PyNite, réussies juste après dans une passe
  séparée. Les 2 autres : un test propre à Unix, et l'IFC faute d'IfcOpenShell.
- **Installateur, sur ce même Windows** : installation, contrôle `--essai`, lancement, refus d'installer si le logiciel est ouvert, mise à jour, désinstallation, données conservées.
- Interpréteur Excel comparé à LibreOffice sur plus de 180 formules, sous Linux et Windows.
- Une base de la vraie version 0.1.0 est migrée sans perte.
- Toutes les données de test sont fictives.

**Non vérifié :** poste de bureau Windows 10 ou 11, aspect des écrans sous Windows (relus sous Linux seulement), Excel lui-même, classeur réel, DWG réel, grande structure réelle.

## Avant tout usage professionnel

Une revue indépendante par un ingénieur structure qualifié est nécessaire. La concordance avec les classeurs ne prouve pas la conformité réglementaire.
