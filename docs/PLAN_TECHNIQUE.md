# Plan technique — Logiciel de calcul de charpentes métalliques

Version du plan : 1.0, du 24/12/2026. Il s'appuie sur le cahier des charges « Prompt maître » et sur les
consignes complémentaires du maître d'ouvrage.

---

## 0. Exigences impératives

Ces règles s'imposent à toutes les décisions de ce plan.

| N° | Exigence | Traduction technique |
|----|----------|----------------------|
| I1 | Application de bureau Windows 10/11, 100 % locale | Python + PySide6, exécutable PyInstaller, installateur Inno Setup. Le verrou réseau est actif au démarrage. |
| I2 | Jamais d'application web | Aucun serveur HTTP, aucun navigateur embarqué, aucune interface servie par le réseau. |
| I3 | Architecture générique pour 17 moteurs | Un contrat unique `Moteur`, un registre M01 à M17 et des paquets moteurs locaux. Le reste du logiciel ignore le contenu d'un moteur. |
| I4 | Les 17 classeurs Excel restent hors du dépôt | Leur intégration se fait sur le poste de l'utilisateur. L'interpréteur de formules est local. Le `.gitignore` et un hook pre-commit bloquent les fichiers confidentiels. Aucun classeur n'est simulé. |
| I5 | Périmètre complet, jamais réduit à un portique 2D | Les 12 modules du cahier des charges sont tous livrés. L'analyse globale est **un** module parmi d'autres, et elle reste optionnelle. |
| I6 | Normes, méthodes et hypothèses non validées d'office | Le logiciel ne pré-remplit aucun coefficient. Chaque valeur porte son origine. Les référentiels fournis sont marqués « à vérifier » et ne s'activent qu'à la demande de l'utilisateur. |
| I7 | Le plan avant le code | Ce document. |

---

## 1. Capacités réelles de l'environnement de développement

| Élément | Constat | Conséquence |
|---------|---------|-------------|
| Système | Conteneur Linux, Python 3.13, aucun Windows ni Wine | Le code est développé et testé ici. Qt tourne en mode hors écran (`offscreen`), et les captures d'écran servent à vérifier l'interface. |
| Dépôt Git | `aboudmoktar/calcul-charpentes-metalliques`, **privé**, accès en lecture et en écriture | Le travail se fait sur une branche `claude/...`. Aucune publication publique. |
| GitHub Actions | Le workflow peut être poussé, mais l'API Actions est fermée depuis cet environnement | La construction Windows (exe + installateur) est confiée à un workflow `windows-latest`. Je ne peux pas suivre son exécution d'ici. Son résultat se consulte dans l'onglet *Actions* du dépôt. |
| LibreOffice | Présent | Il sert de **référence de calcul indépendante** dans les tests de l'interpréteur de formules. Il n'est pas embarqué dans le logiciel. |
| Tesseract (OCR), ODA File Converter (DWG), IfcOpenShell | Absents | Ce sont des composants optionnels, détectés à l'exécution. Le logiciel ne prétend jamais les avoir. |

---

## 2. État du socle existant (commit `51de01b`)

Le socle actuel compte environ 7 000 lignes et 82 tests, qui passent tous (un test est ignoré faute d'IfcOpenShell). Il couvre déjà
une grande partie du cœur métier, sans aucune interface graphique.

| Module du cahier des charges | État constaté | Écarts à combler |
|------------------------------|---------------|------------------|
| 1. Gestion des projets | Service complet : créer, modifier, dupliquer, archiver, corbeille, suppression avec saisie de la référence, versions, instantanés, export et import `.ccproj` | Interface. Historique des modifications à afficher. |
| 2. Plans | DXF : lecture, barres candidates, textes, incohérences. DWG via ODA File Converter. PDF : textes et aperçu, distinction vectoriel ou numérisé. IFC optionnel. Validation explicite. | Visionneuse 2D, édition manuelle et création d'éléments dans l'interface. OCR local optionnel. Emplacement « vision IA » **désactivé par défaut**. |
| 3. Hypothèses | Table d'hypothèses avec origine obligatoire, normes par projet, alerte en cas de familles de normes mélangées | Modèle des cas de charge et des **combinaisons** (mécanisme seul, coefficients saisis ou référentiel importé avec sa source). Interface. |
| 4. Matériaux et profilés | Catalogues importés (Excel/CSV) avec source, désignations normalisées, refus des doublons, modèle d'import | Interface : recherche, filtre, fiche détaillée. **Aucune valeur de profilé n'est fournie** (voir §9). |
| 5. Les 17 moteurs | Contrat, statuts et transitions contrôlées, registre M01 à M17, paquets locaux avec empreinte, `MoteurClasseur` (formules Excel exécutées telles quelles), `MoteurPython`, analyse de classeur, concordance avec seuil de 0,01 % | **Fiches documentaires M01 à M17**, matrice de correspondance, assistant d'intégration dans l'interface, gabarit de moteur Python. |
| 6. Dispatcher | Matrice de routage stockée en base et vide à l'installation, dépendances avec détection de cycle, contrôle du statut, point d'accroche `AnalyseGlobale` | Une implémentation réelle d'analyse globale (§5.3). Affichage de l'ordre d'exécution. |
| 7. Calculs et vérifications | Six niveaux de résultat distincts, résultats figés par déclencheurs SQLite, empreinte « à jour / périmé », validation humaine à part | Interface des résultats, avec une fiche détaillée par résultat. |
| 8. Optimisation | Comparaison de profilés recalculée par les moteurs, rappel « pas une validation » | Interface. Prise en compte de la masse et de la flèche dans le classement. |
| 9. Interface | **Absente.** Le point d'entrée `charpente.__main__` déclaré dans `pyproject.toml` n'existe pas. | **Chantier principal** (§6). |
| 10. Rapports | PDF (ReportLab, polices DejaVu), Excel, CSV, mention de revue indépendante, empreinte des rapports | Ajouter au PDF la description de la structure et le métré. Interface. |
| 11. Base et sauvegardes | SQLite en WAL, versions de schéma, sauvegarde avant migration, sauvegarde automatique et manuelle, contrôle d'intégrité, journal | Restauration et liste des sauvegardes dans l'interface. Sauvegarde automatique périodique pendant l'utilisation. |
| 12. Sécurité | Verrou réseau écrit, `.gitignore` et hook pre-commit, moteurs exclus des sauvegardes et des exports de projet | **Le verrou n'est jamais activé** faute de point d'entrée. Le hook n'est pas installé (`core.hooksPath` vide). |
| Livraison | — | PyInstaller, Inno Setup, workflow Windows, documentation utilisateur et technique, état des fonctionnalités. |

**Décision :** je conserve le socle. Il respecte déjà les règles de sûreté du §18 : aucune formule inventée, des résultats
figés, des niveaux distincts, une concordance avec Excel. Je ne supprime aucune fonction sans le justifier.

---

## 3. Architecture cible

```
src/charpente/
  __main__.py          point d'entrée : verrou réseau, journal, Qt, gestion des erreurs fatales
  noyau.py             assemblage des services (sans interface) : seul point d'appel de l'interface
  domaine/             statuts, erreurs, unités (Pint)                              → aucun import Qt
  donnees/             SQLite, projets, catalogues, sauvegardes, journal
  hypotheses/          [NOUVEAU] cas de charge, combinaisons (mécanisme), référentiels importables
  structure/           [NOUVEAU] modèle nœuds/barres/appuis + analyse globale linéaire 2D (option)
  moteurs/             contrat, registre, paquets, classeur, formules, concordance
  repartition/         dispatcher, matrice de routage
  calculs/             service de calcul, optimisation
  plans/               DXF, DWG, PDF, IFC, reconnaissance, [NOUVEAU] OCR optionnel
  rapports/            PDF, Excel, CSV
  securite/            verrou réseau
  interface/           [NOUVEAU] PySide6 : fenêtre, navigation, pages, modèles de tables, travaux en arrière-plan
docs/                  plan, architecture, guide utilisateur, procédures, fiches moteurs M01 à M17
installateur/          [NOUVEAU] PyInstaller (.spec), Inno Setup (.iss), icône
.github/workflows/     [NOUVEAU] tests + construction Windows
```

Règles de dépendance, vérifiées par un test automatique :
- `interface` → `noyau` → services. Aucun service n'importe `PySide6`.
- L'interface ne contient **aucune formule de calcul**. Elle affiche ce que les services renvoient.
- Un moteur ne connaît que `DemandeCalcul` et `ResultatCalcul`.

### Séparation des emplacements (rappel, déjà en place)
- Code : le dossier d'installation (`%LOCALAPPDATA%\Programs\CalculCharpentes`), en lecture seule pour le logiciel.
- Données : `%LOCALAPPDATA%\CalculCharpentes\` avec les sous-dossiers `base/`, `projets/`, `moteurs/` (confidentiel), `sauvegardes/`,
  `journaux/`. Ce dossier n'est ni itinérant ni synchronisé par OneDrive.

---

## 4. Choix techniques et écarts avec les technologies recommandées

| Sujet | Choix | Justification |
|-------|-------|---------------|
| Langage et interface | Python 3.12, PySide6 6.8 (Essentials) | Ce sont les recommandations. La version 3.12 est figée pour la construction Windows, car c'est la plus éprouvée avec PyInstaller. |
| Numérique | NumPy | Il suffit pour l'analyse linéaire 2D en matrices pleines (quelques centaines de degrés de liberté). **SciPy n'est pas ajouté** tant qu'aucun besoin démontré n'existe : un modèle creux ou une analyse non linéaire. |
| PDF | **pypdfium2** au lieu de PyMuPDF | PyMuPDF est sous licence AGPL, incompatible avec un logiciel professionnel diffusé sans publier son code, sauf licence commerciale. pypdfium2 (Apache/BSD) couvre les textes, le rendu et la détection des pages numérisées. |
| OCR | Tesseract **optionnel**, détecté localement | Il n'est jamais téléchargé automatiquement. Sans lui, le logiciel indique que le PDF est numérisé et que les données restent à saisir. |
| Vision IA | **Emplacement seul, désactivé** | Il faudrait une configuration explicite, ainsi qu'une levée du verrou réseau pour un seul hôte déclaré. Elle n'est pas implémentée dans cette version. Le cahier des charges l'admet « uniquement si un service est explicitement configuré ». |
| DWG | ODA File Converter, s'il est installé | Aucun lecteur DWG n'est supposé (exigence §6). |
| IFC | IfcOpenShell optionnel, non embarqué | Son poids (≈ 100 Mo) et sa compatibilité varient selon les versions. Le logiciel le détecte s'il est présent. |
| Excel | openpyxl (lecture seule), interpréteur de formules local | L'original n'est jamais modifié. Une fonction non prise en charge **bloque** l'intégration au lieu d'être approchée. |
| Base | SQLite en WAL + SQLAlchemy 2 | Déjà en place. |
| Rapports | ReportLab | Déjà en place. |
| Tests d'interface | pytest + Qt hors écran, sans pytest-qt | Cela évite une dépendance de plus : `QApplication` et `QTest` suffisent. |
| Emballage | PyInstaller en mode `onedir` + Inno Setup, installation par utilisateur | Pas de droits administrateur. Le mode `onedir` démarre plus vite qu'un fichier unique et déclenche moins de faux positifs antivirus. |
| Signature de code | Non disponible | SmartScreen affichera un avertissement au premier lancement. La signature exigera un certificat (décision ultérieure, §9). |

---

## 5. Modules nouveaux ou complétés

### 5.1 Hypothèses : cas de charge et combinaisons (`hypotheses/`)
- Cas de charge élémentaires : code, libellé, nature (permanente, exploitation, neige, vent, accidentelle, autre) et origine.
- Combinaisons : **générateur générique** fondé sur des coefficients γ et ψ que le moteur **lit dans les hypothèses du
  projet**. Chaque coefficient porte son origine. Un coefficient manquant bloque la génération et le logiciel le signale.
  Aucune valeur par défaut n'est codée en dur.
- Référentiels importables (JSON/CSV) : par exemple « EN 1990 + AN France », « CM66 », « NV65 ». Chacun porte le code de
  la norme, son édition et la source de chaque valeur, avec la mention « à vérifier par l'ingénieur ». Ils ne s'appliquent qu'à la demande et sont
  journalisés. Une famille de normes ne se mélange pas avec une autre : l'alerte existe déjà et sera étendue aux combinaisons.

### 5.2 Modèle de structure (`structure/`)
- Nœuds, barres reliées à un `Element`, appuis (blocage par degré de liberté), relâchements de barres, charges par cas.
- Il peut être alimenté par un plan DXF validé ou saisi à la main. Il est représenté en 2D dans l'interface.

### 5.3 Analyse globale (option, accrochée au dispatcher par `AnalyseGlobale`)
- **Ce qu'elle fait :** une analyse élastique linéaire au premier ordre d'ossatures planes (méthode des déplacements). Elle donne les efforts
  N, V et M aux extrémités et le long des barres, les déplacements et les réactions, par cas puis par combinaison.
- **Ce qu'elle déclare non traité :** les effets du second ordre (P-Δ), les imperfections, la plasticité, le flambement global, les
  assemblages semi-rigides et le 3D. Le dispatcher refuse de transmettre ses efforts à un moteur dont les données exigent un
  second ordre que l'analyse ne fait pas. Il le signale au lieu de produire un résultat trompeur (exigence §10).
- **Comment elle est validée :** par des comparaisons avec des solutions analytiques connues (poutre bi-appuyée, console, poutre
  continue sur trois appuis, portique encastré), puis par des contrôles d'équilibre global (somme des réactions égale à la somme des charges). Son statut reste **« En cours de validation »**
  tant qu'un ingénieur ne l'a pas revue. Ses résultats portent alors la mention « Essai ».
- Elle **ne remplace aucun moteur Excel**. Elle fournit des sollicitations que les moteurs peuvent lire par leurs liaisons
  `source` (par exemple `analyse.M_Ed`).

### 5.4 Moteurs M01 à M17 : documentation et outillage
- `docs/moteurs/M01.md` à `M17.md` : des fiches vierges structurées selon le §17 (feuilles, entrées, sorties, formules, constantes,
  unités, hypothèses, dépendances, contrôles, domaine de validité, cas de concordance, écarts, décision de validation).
  **Elles ne contiennent aucun contenu confidentiel** : les fiches remplies sont générées sur le poste, dans `moteurs/`, et pas dans le dépôt.
- `docs/moteurs/MATRICE_CORRESPONDANCE.md` : un tableau M01 à M17 à compléter (fichier Excel source, nom, catégorie, éléments concernés, sollicitations, normes, dépendances, statut).
- La fiche technique d'un classeur est générée automatiquement à partir de l'analyse (`classeur.analyser`) et exportée en PDF ou Markdown, localement.
- Un gabarit de moteur Python sert aux cas où une formule Excel ne serait pas interprétable. La transcription doit alors être
  validée par concordance, comme pour tout moteur.

### 5.5 Sécurité
- Verrou réseau activé dans `__main__`, avant tout chargement.
- Un script installe le hook pre-commit (`outils/installer_hooks.*`).
- Un test vérifie que le `.gitignore` couvre `xls*`, `db` et `sqlite`, et qu'aucun fichier de ce type n'est suivi par Git.
- Aucune télémétrie. Un test interdit les imports `requests`, `urllib.request` et `http.client` dans le code de production.

---

## 6. Interface graphique

Fenêtre principale : une barre de navigation à gauche, une page à droite et une barre d'état (projet courant, utilisateur, état
des moteurs). Elle est conçue pour un écran de 1366 × 768 au minimum.

| Page | Contenu |
|------|---------|
| Tableau de bord | Projets récents, état des 17 moteurs (pastilles de couleur), dernières sauvegardes, alertes de démarrage |
| Projets | Table filtrable et triable, fiche projet, création, duplication, archivage, corbeille, versions, historique, export et import |
| Plans | Import, visionneuse 2D (DXF), liste des barres candidates, incohérences, correction, création d'éléments, validation |
| Hypothèses | Normes du projet, hypothèses avec origine, cas de charge, combinaisons |
| Matériaux et profilés | Catalogues avec recherche, famille et fiche détaillée (valeur, unité, source), import Excel/CSV, modèle vierge |
| Éléments | Table des éléments, fiche (géométrie, profil, matériau, paramètres des moteurs), validation |
| Moteurs | Registre M01 à M17 (statut, version, concordance), assistant d'intégration d'un classeur, cas de référence, validation et suspension |
| Résultats | Résultats par élément avec niveau, taux, contrôles et mention « à jour / périmé », fiche détaillée, historique, validation humaine |
| Optimisation | Choix des profilés candidats, tableau comparatif recalculé, export |
| Rapports | Génération PDF, Excel et CSV, liste des rapports produits, ouverture |
| Sauvegardes | Liste, création, vérification, restauration avec confirmation, contrôle d'intégrité |
| Paramètres | Utilisateur, société, outils externes (ODA, Tesseract), dossier des données |

Principes :
- Les couleurs de statut sont centralisées dans `interface/style.py`. Le vert est réservé à « Validé » ou « Satisfait », jamais à un essai.
- Toute action longue (calcul, import, rapport) passe par `QThreadPool` et affiche une progression. L'interface ne se fige jamais.
- Toute suppression ou restauration demande une confirmation. Une suppression définitive exige la saisie de la référence.
- Les unités sont affichées dans chaque en-tête de colonne et chaque champ de saisie.
- Les erreurs des services (`ErreurCharpente`) sont affichées en français. Une erreur inattendue est journalisée et affichée
  sans perte de données.

---

## 7. Stratégie de tests

| Catégorie | Contenu |
|-----------|---------|
| Unitaires | Unités, formules Excel (comparées à LibreOffice), contrat moteur, statuts, combinaisons, solveur 2D |
| Plugins | Chargement, empreinte, intégrité, refus d'un paquet altéré, moteur en attente |
| Routage | Correspondance des règles, dépendances, cycles, refus des moteurs non validés |
| Base | Schéma, déclencheurs de résultats figés, migrations, intégrité |
| Sauvegardes | Création, vérification, restauration, exclusion des moteurs |
| Interface | Ouverture de chaque page, navigation, création d'un projet par l'interface, confirmations (mode hors écran) |
| Rapports | Génération PDF, Excel et CSV, présence obligatoire des réserves et des vérifications non faites |
| Architecture | Aucun import Qt hors de `interface/`, aucune bibliothèque réseau dans le code de production, `.gitignore` des fichiers confidentiels |
| Non-régression | Cas de référence figés pour le solveur et pour les moteurs intégrés (une fois les Excel fournis) |

Les données synthétiques portent la mention `DONNÉES DE TEST SYNTHÉTIQUES`. Elles ne servent jamais à valider un calcul métier.
Le workflow CI exécute la suite sous Linux **et** sous Windows.

---

## 8. Ordre de réalisation (lots)

Chaque lot laisse le logiciel fonctionnel, testé, committé et poussé.

| Lot | Contenu | Critère d'acceptation |
|-----|---------|-----------------------|
| L1 | `__main__`, verrou réseau, fenêtre principale, navigation, tableau de bord, projets, paramètres, sauvegardes | L'application démarre hors écran, chaque page s'ouvre, un projet se crée par l'interface et les tests passent |
| L2 | Pages hypothèses, matériaux et profilés, éléments | Saisie, import d'un catalogue de test, validation d'un élément |
| L3 | Pages moteurs (registre + assistant d'intégration), résultats, optimisation, rapports | Un classeur synthétique est intégré, contrôlé, calculé et restitué en PDF, entièrement par l'interface (tests) |
| L4 | Page plans : visionneuse 2D DXF, création d'éléments, OCR optionnel | Un DXF de test donne des éléments validés |
| L5 | `hypotheses/` (cas, combinaisons, référentiels) et `structure/` (modèle + analyse linéaire 2D en option) | Concordance avec les solutions analytiques à 1e-9 près, équilibre vérifié, limites déclarées |
| L6 | Fiches M01 à M17, matrice de correspondance, procédure d'intégration Excel, documentation utilisateur et technique, état des fonctionnalités | Documents relus et liens valides |
| L7 | PyInstaller, Inno Setup, workflow Windows, procédures de sauvegarde et de mise à jour | Construction réussie sous Linux pour le contrôle, sous Windows par la CI (à constater dans l'onglet Actions) |
| L5 bis | **À l'arrivée des Excel (phase 5)** : analyse, fiche, intégration, concordance et validation, moteur par moteur | Écart inférieur à 0,01 % ou justification documentée, puis validation humaine |

---

## 9. Décisions métier en attente (aucune ne bloque le socle)

1. **Catalogue de profilés :** le logiciel ne doit pas inventer de caractéristiques. Deux options : (a) vous fournissez
   votre catalogue en Excel ou CSV (celui de vos fichiers, ou celui d'un fabricant), (b) je constitue un catalogue à partir d'une
   source publique nommée, avec un contrôle de transcription. **L'option (a) est recommandée.** Dans les deux cas, la source est enregistrée profilé par profilé.
2. **Normes à activer :** Eurocode 3 + AN française, et/ou CM66 et NV65 ? Le logiciel les gère toutes séparément. La question
   porte seulement sur les référentiels de combinaisons à préparer.
3. **Signature de code de l'installateur :** elle exige un certificat de signature, payant et lié à votre société. Sans lui, Windows affiche un
   avertissement au premier lancement.
4. **Routage éléments → moteurs :** il ne pourra être défini qu'à la réception des classeurs. La matrice reste vide d'ici là.

---

## 10. Réserve permanente

La concordance avec les classeurs Excel ne prouve pas la conformité réglementaire. Avant toute utilisation des résultats pour
un dimensionnement réel, une revue indépendante par un ingénieur structure qualifié est nécessaire. Cette mention figure dans
chaque rapport produit par le logiciel.
