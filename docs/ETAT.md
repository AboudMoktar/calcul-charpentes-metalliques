# État des fonctionnalités — version 0.9.0

Trois mots sont employés avec un sens précis :

- **Implémenté** : la fonction existe et s'utilise.
- **Testé** : des essais automatiques la contrôlent, à chaque envoi, sous Linux et sur un Windows réel.
- **Validé** : une personne qualifiée et indépendante l'a contrôlée. **Rien n'est validé dans ce sens à ce jour.**

La version portera le numéro 1.0.0 après un essai sur un poste de bureau et une relecture par un ingénieur structure.

## Implémenté et testé

| Domaine | Contenu |
|---|---|
| Projets | Création, modification, duplication, archivage, corbeille, versions, historique, export et import complets |
| Dessin 2D | Plus de 40 outils : lignes, arcs, polylignes, hachures, blocs, calques, cotes, accrochages, ajuster, prolonger, décaler, raccorder, réseaux ; outils de charpente (profilés en coupe et en élévation, perçages, soudures, repères, cartouche) ; annulation illimitée ; DXF et PDF à l'échelle |
| Reprise de plans | DXF ; PDF vectoriel converti en dessin modifiable ; PDF numérisé et images posés en fond, calés sur une cote connue, puis redessinés |
| Structure | Points, barres, liaisons, appuis, excentricités, barres en traction seule, générateurs (portiques, ferme, poutre continue), transformations (déplacer, tourner, symétrie, couper, fusionner, aligner, grouper) |
| Charges | Ponctuelles, réparties, partielles, de surface, thermiques, poids propre ; neige et vent selon l'EN 1991 pour un bâtiment à deux versants ou une toiture-terrasse ; combinaisons EN 1990 |
| Analyse | Linéaire 2D et 3D, second ordre, charge critique αcr, modes propres, plaques (flexion, membrane, voilement). [Validation](VALIDATION_SOLVEUR.md) |
| Vérification des barres | EN 1993-1-1 : classes 1 à 4, traction, compression, flexion, cisaillement, interactions, flambement, flambement par torsion, déversement, flèches |
| Assemblages | EN 1993-1-8 : platine articulée, plat d'âme, gousset, encastrement par platine, continuité par platines, éclissage, barre soudée, pied de poteau |
| Maquette 3D | Solides exacts avec coupes, trous, platines, boulons et soudures ; interférences ; export STEP |
| BIM | Import IFC2x3 et IFC4, export IFC4, identifiants conservés |
| Optimisation | Structure entière avec réanalyse complète à chaque étape, ou élément seul |
| Plans d'exécution | Ensemble, façades, coupes, ancrages, assemblages, fabrication, plats ; DXF et PDF |
| Quantités | Ensembles, profilés, plats, boulonnerie, soudures, débit en barres, métré |
| Matériaux et profilés | 773 profilés européens et aciers EN 10025, 10210 et 10219, caractéristiques calculées et recoupées ; import de vos catalogues |
| Moteurs métier | Nombre illimité ; formules de classeur reprises, classeur exécuté par Excel ou LibreOffice, Python, C++ ou programme local ; versions, concordance, validation nominative |
| Rapports | Note de calcul PDF, Excel, CSV, avec réserves et vérifications non traitées |
| Sauvegardes | Automatique, manuelle, restauration, contrôle d'intégrité |
| Installation | Installateur sans droits d'administrateur ; la mise à jour et la désinstallation conservent les données |

## Implémenté, mais jamais essayé dans les conditions réelles

| Fonction | Ce qui manque |
|---|---|
| Exécution d'un classeur par **Excel** | Excel est absent des machines d'essai. Le même mécanisme est essayé avec LibreOffice |
| **Vos classeurs** | Aucun ne sera transmis. Seul votre poste peut le dire |
| Conversion **DWG** | Demande ODA File Converter, à installer vous-même. **Jamais essayée** avec lui |
| Affichage 3D par la **carte graphique d'un PC** | Essayé en rendu logiciel |
| **Windows 10 et 11 de bureau** | Essayé sur Windows Server 2025, qui partage leur base |

## Limites dans les fonctions disponibles

| Domaine | Non traité |
|---|---|
| Vent | Pignons (résultante donnée, à poser vous-même), ouvertures dominantes, frottement, débords, acrotères, toitures à un versant ou multiples |
| Neige | Accumulations locales, neige exceptionnelle |
| Annexes nationales | Aucune n'est fournie. Les valeurs sont celles recommandées par les normes européennes, modifiables |
| Barres | Fatigue, incendie, séisme, rupture fragile, charges concentrées sur l'âme, sections variables |
| Assemblages | Tubes soudés entre eux (section 7), boulons précontraints, rigidité en rotation, gousset comprimé, ancrage dans le béton, encastrement sur l'âme d'un poteau |
| Analyse | Plasticité, assemblages semi-rigides, appuis élastiques, coques, plaques couplées aux barres |
| Plaques | Post-voilement, contact, grandes flèches |
| Maquette | Grugeages et coupes en gueule de loup |

Ces points apparaissent « non traité » ou « incomplet » dans le logiciel et dans les rapports, jamais « satisfait ».

## Non réalisé, et pourquoi

| Fonction | Raison |
|---|---|
| **Moteurs métier** | Ils viennent de vos classeurs, intégrés par vous. La bibliothèque est vide à l'installation |
| **CM66 et NV65** | Je ne dispose pas du texte de ces règles ; leurs formules ne seront pas écrites de mémoire. Elles peuvent être ajoutées par vos moteurs. Le logiciel refuse déjà de les mêler aux Eurocodes |
| **Reconnaissance de texte (OCR)** des plans numérisés | Un chiffre mal lu deviendrait une cote fausse. Le plan se cale et se redessine |
| **Lecture directe du DWG** | Format fermé. Les bibliothèques libres sont sous GPL, les autres sont payantes |
| **Signature de l'installateur** | Certificat payant, à votre nom. Sans elle, Windows affiche un avertissement |
| **Interface en C++** | L'interface est en Python avec Qt 6 ; géométrie, matrices et rendu passent par du code compilé. Aucune mesure ne justifie une réécriture |
| **Chiffrement du dossier des moteurs** | Protégez la session Windows et le disque (BitLocker) |

## Essais réalisés (25/12/2026)

- **Linux** : 458 essais réussis, 1 sans objet (PowerShell).
- **Windows réel** (Windows Server 2025, GitHub Actions) : 438 réussis, 21 non exécutés dans cette passe. 20 d'entre eux, les comparaisons à PyNite, réussissent juste après dans une passe séparée ; le
  dernier est propre à Unix.
- **Installateur de 97 Mo, sur ce même Windows** : installation, contrôle complet et lancement avec le réseau coupé par le pare-feu, aucune connexion ouverte, mise à jour depuis la 0.1.0 avec
  conservation des données, refus d'installer si le logiciel est ouvert, désinstallation sans perte.
- Des données créées par la 0.2.1 sont relues, avec les mêmes efforts.
- Toutes les données d'essai sont fictives.

## Avant tout usage professionnel

Une revue indépendante par un ingénieur structure qualifié est nécessaire. La concordance avec un classeur ne prouve pas la conformité réglementaire, et un contrôle satisfait ne vaut que pour ce
qu'il contrôle.
