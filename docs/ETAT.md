# État des fonctionnalités — version 0.1.0 (24/12/2026)

## Opérationnel

| Domaine | Contenu |
|---|---|
| Projets | Création, modification, duplication, archivage, corbeille, suppression confirmée, versions, historique, export et import complets |
| Hypothèses et normes | Valeurs avec unité, norme et origine obligatoire ; édition des normes ; refus de mêler Eurocodes et CM66/NV65 dans un calcul |
| Catalogues | Profilés et matériaux importés en Excel ou CSV, unités contrôlées, doublons refusés, source obligatoire |
| Moteurs | 17 emplacements, contrat commun, statuts, versions, empreinte, matrice de correspondance, fiche technique locale |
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
| Combinaisons de charges | Saisies comme hypothèses. Aucune génération automatique |
| Fonctions Excel | 124 fonctions reconnues. Une fonction absente est signalée et bloque l'intégration |

## En attente

| Fonction | Dépend de |
|---|---|
| Moteurs M01 à M17 | Intégration par vous, sur votre poste. **Aucun calcul métier n'existe aujourd'hui** |
| Catalogue de profilés | Votre catalogue. Aucune valeur n'est fournie |
| Analyse globale (structures hyperstatiques) | À développer. Le logiciel signale ces structures |
| OCR des plans numérisés, vision par IA | À développer si le besoin se confirme |
| Signature de l'installateur | Certificat payant. Sans elle, Windows affiche un avertissement |
| Chiffrement du dossier des moteurs | À développer si vous le souhaitez |

## Vérifications réalisées

- Suite de 91 tests automatisés, tous réussis sous Linux, dont l'interpréteur Excel comparé à LibreOffice sur plus de 180 formules.
- Même suite avec un Python Windows exécuté par Wine : aucun échec, 25 tests non exécutés faute de LibreOffice, de Git ou d'IfcOpenShell.
- Installateur essayé sous Wine : installation, lancement, contrôle `--essai`, refus d'installer si le logiciel est ouvert, mise à jour, désinstallation, données
  conservées.
- Toutes les données de test sont fictives.

**Non vérifié :** aucun essai sur un vrai poste Windows 10 ou 11, ni avec Excel lui-même, ni avec un classeur réel. Pour exécuter numpy sous Wine, une copie
d'essai a été adaptée ; l'installateur livré contient la version officielle, contrôlée par empreinte.

## Avant tout usage professionnel

Une revue indépendante par un ingénieur structure qualifié est nécessaire. La concordance avec les classeurs ne prouve pas la conformité réglementaire.
