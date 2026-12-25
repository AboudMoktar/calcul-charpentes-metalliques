# État des fonctionnalités — version 0.10.0

Trois mots sont employés avec un sens précis :

- **Implémenté** : la fonction existe et s'utilise.
- **Testé** : des essais automatiques la contrôlent, à chaque envoi, sous Linux et sur des Windows réels.
- **Validé** : une personne qualifiée et indépendante l'a contrôlée. **Rien n'est validé dans ce sens à ce jour.**

La version portera le numéro 1.0.0 après une relecture par un ingénieur structure et un essai avec vos classeurs, sur votre poste.

## Implémenté et testé

| Domaine | Contenu |
|---|---|
| **Conception automatique** | Du programme (dimensions, nefs, toiture, ossature, ouvertures, mezzanine, pont roulant, charges, critères) à une charpente complète : géométrie, charges, combinaisons, choix des profilés, stabilité d'ensemble, assemblages. Portiques ou fermes, un ou deux versants, terrasse, plusieurs nefs |
| **Variantes** | Conçues et vérifiées entièrement, comparées sur 14 mesures. Aucune n'est désignée comme la meilleure |
| Projets | Création, modification, duplication, archivage, corbeille, versions, historique, export et import complets |
| Dessin 2D | Plus de 40 outils, calques, blocs, cotes, accrochages, outils de charpente, annulation illimitée, DXF et PDF à l'échelle |
| Reprise de plans | DXF ; **DWG lu directement**, de R11 à 2018 et suivantes ; PDF vectoriel converti en dessin ; scans et photos calés sur une cote, **textes reconnus sur le poste** |
| Structure | Points, barres, liaisons, appuis, excentricités, traction seule, générateurs, transformations, **explorateur en arborescence** |
| Charges | Ponctuelles, réparties, partielles, de surface, thermiques, poids propre ; neige et vent selon l'EN 1991 ; combinaisons EN 1990 |
| Analyse | Linéaire 2D et 3D, second ordre, charge critique αcr, modes propres, plaques. [Validation](VALIDATION_SOLVEUR.md) |
| Vérification des barres | EN 1993-1-1 : classes 1 à 4, traction, compression, flexion, cisaillement, interactions, flambement, déversement, flèches |
| Assemblages | EN 1993-1-8 : platine articulée, plat d'âme (effort normal compris), gousset, encastrement par platine (moment et effort normal), continuité, éclissage, barre soudée, pied de poteau, **barre de treillis en tube carré** |
| **Annexe nationale** | 14 coefficients et les ψ réglables par projet, avec le nom du document et de la personne qui confirme. Non confirmée : avertissement dans les vérifications et les notes de calcul |
| Maquette 3D | Solides exacts avec coupes, trous, platines, boulons et soudures ; interférences ; export STEP |
| BIM | Import IFC2x3 et IFC4, export IFC4, identifiants conservés |
| Optimisation | Structure entière avec réanalyse complète à chaque étape, ou élément seul |
| Plans d'exécution | Ensemble, façades, coupes, **toiture, phases de montage, listes de perçage**, ancrages, assemblages, fabrication, plats ; DXF et PDF |
| Quantités | Ensembles, profilés, plats, boulonnerie, soudures, débit en barres, métré |
| Matériaux et profilés | 773 profilés européens et aciers EN 10025, 10210 et 10219 ; import de vos catalogues |
| Moteurs métier | Nombre illimité ; formules de classeur reprises, classeur exécuté par Excel ou LibreOffice, Python, C++ ou programme local ; versions, concordance, validation nominative |
| Rapports | Note de calcul PDF avec l'origine de la solution conçue, Excel, CSV, réserves et vérifications non traitées |
| Sauvegardes | Automatique, manuelle, restauration, contrôle d'intégrité |
| Installation | Installateur sans droits d'administrateur ; la mise à jour et la désinstallation conservent les données |

## Implémenté, mais jamais essayé dans les conditions réelles

| Fonction | Ce qui manque |
|---|---|
| Exécution d'un classeur par **Excel** | Excel est absent des machines d'essai. Le même mécanisme est essayé avec LibreOffice |
| **Vos classeurs** | Aucun ne sera transmis. Seul votre poste peut le dire |
| **Windows 10** | Aucune machine d'essai disponible. L'installateur n'emploie rien qui lui soit étranger, mais ce n'est pas une preuve |
| **Windows 11 sur processeur Intel ou AMD** | Essayé sur un vrai Windows 11 de bureau, à processeur ARM, qui exécute le logiciel par émulation ; et sur Windows Server 2025 à processeur AMD |
| Affichage 3D par la **carte graphique d'un PC** | Essayé en rendu logiciel |
| Écriture **DWG** | Demande ODA File Converter. Jamais essayée avec lui |

## Limites dans les fonctions disponibles

| Domaine | Non traité |
|---|---|
| Conception | Structures spéciales (courbes, tours, passerelles), croupes, débords, bâtiments accolés de hauteurs différentes, jarrets, escaliers, planchers comptés comme diaphragmes. Bracons supposés, ni modélisés ni comptés |
| Dimensionnement | Le plus léger absolu n'est pas garanti. La vérification finale porte, pour chaque barre, sur les combinaisons les plus sévères parmi toutes celles analysées |
| Pont roulant | Fatigue, pression des galets sur l'âme, torsion de la poutre ; positions : milieu de travée et droit de portique |
| Vent | Débords, acrotères, effets dynamiques (hauteur de plus de 15 m), petits éléments (cpe,1). Écran « Structure » : pignons et un versant non posés, passez par « Conception » |
| Neige | Accumulation contre un obstacle, neige exceptionnelle |
| Annexes nationales | Aucune n'est fournie |
| Barres | Fatigue, incendie, séisme, rupture fragile, charges concentrées sur l'âme, sections variables |
| Assemblages | Tubes à recouvrement, gousset fendu dans un tube, boulons précontraints, rigidité en rotation, gousset comprimé, ancrage dans le béton, encastrement sur l'âme d'un poteau, paroi d'un support en tube |
| Analyse | Plasticité, assemblages semi-rigides, appuis élastiques, coques, plaques couplées aux barres |
| Reprise de plans | Un texte reconnu est une lecture à vérifier, jamais une cote. Dans un DWG : solides 3D, tableaux, repères multiples et objets métier non repris, et signalés |
| Maquette | Grugeages et coupes en gueule de loup |

Ces points apparaissent « non traité », « incomplet » ou en note, jamais « satisfait ».

## Non réalisé, et pourquoi

| Fonction | Raison |
|---|---|
| **Moteurs métier** | Ils viennent de vos classeurs, intégrés par vous. La bibliothèque est vide à l'installation |
| **CM66 et NV65** | Je ne dispose pas du texte de ces règles ; leurs formules ne seront pas écrites de mémoire. L'emplacement est prévu et refuse tout calcul |
| **Fatigue, incendie, séisme, ancrages dans le béton** | Emplacements prévus dans l'architecture, sans aucun calcul. L'écran « Hypothèses », bouton **Référentiels**, le dit |
| **Signature de l'installateur** | Certificat payant, à votre nom. Sans elle, Windows affiche un avertissement |
| **Interface en C++** | L'interface est en Python avec Qt 6 ; géométrie, matrices et rendu passent par du code compilé. Aucune mesure ne justifie une réécriture |
| **Chiffrement du dossier des moteurs** | Protégez la session Windows et le disque (BitLocker) |

## Essais réalisés

Le détail et les chiffres du dernier passage sont dans la [revue de la 0.10.0](REVUE_0.10.0.md). Toutes les données d'essai sont fictives.

## Avant tout usage professionnel

Une revue indépendante par un ingénieur structure qualifié est nécessaire. La conception automatique propose ; elle ne valide pas. La concordance avec un classeur ne prouve pas la conformité
réglementaire, et un contrôle satisfait ne vaut que pour ce qu'il contrôle.
