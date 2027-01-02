# État des fonctionnalités — version 0.26.0

En gras : ce qui est nouveau ou a changé dans cette version.

| Marque | Sens |
|---|---|
| **[I]** | Implémentée et testée par des essais automatiques |
| **[P]** | Partielle : utilisable dans le domaine indiqué |
| **[E]** | Expérimentale : calculée ou produite, mais méthode hors norme ou jamais essayée dans les conditions réelles |
| **[R]** | Représentée (saisie, dessin) sans être calculée |
| **[N]** | Non développée |

**Niveau de preuve** : **A** testée automatiquement ; **B** vérifiée analytiquement (solution exacte ou calcul à la main) ; **C** comparée à une référence extérieure (exemple ou essai publié, autre logiciel) ; **D** revue indépendamment, par un ingénieur.
**Rien n'a le niveau D à ce jour.** Diagnostic, défauts ouverts et matrice par famille d'ouvrages : [qualification de la 0.26.0](QUALIFICATION_0.26.0.md). Aucune fonction n'est donc « validée », et aucune conformité n'est déclarée.

Règle commune : un contrôle obligatoire absent, incomplet ou non exécuté rend l'élément « Incomplet » et le projet « Non vérifié », quels que soient les taux.

## Analyse

| Fonction | | Preuve |
|---|---|---|
| Barres 2D et 3D, premier ordre | [I] | B, C (PyNite, dont trois bâtiments entiers ; **OpenSees, sept structures modélisées deux fois**, [bibliothèque](BIBLIOTHEQUE_REFERENCES.md)) |
| Second ordre P-Δ et P-δ, charge critique αcr, modes propres | [I] **sans couplage de la flexion avec la torsion : l'option « grands déplacements » l'a**, [qui calcule quoi](VALIDATION_SOLVEUR.md#flexion-torsion-et-stabilité-qui-calcule-quoi) | B, **C (OpenSees, trois bâtiments entiers : 0,07 % sur les déplacements, 0,02 % sur les fréquences)** |
| Déformation d'effort tranchant (Timoshenko) | [I] | B |
| Appuis élastiques, tassements d'appui | [I] linéaires ; **tassement sans effort accepté (D63)** | B, **C** |
| Grandes structures | [P] 50 000 barres **au premier ordre** ; second ordre mesuré jusqu'à 25 000, une combinaison à la fois ; **du modèle à la note, second ordre et 344 combinaisons : 9 720 barres sur un poste de 8 Go**, en 71 minutes ; refus avant de commencer si la place ou la mémoire manque. [Mesures](PERFORMANCES.md) | A |
| Analyse interruptible entre deux combinaisons ; rien n'est enregistré, elle repart du début | [I] | A |
| Câbles, grands déplacements, **et seuils d'instabilité** | [P] sur option : équilibre sur la structure déformée, câbles posés tendus ou avec du mou, bras rigides, abouts coulissants, charge limite annoncée en pourcentage. Flexion et torsion couplées, donc déversement élastique, mais sans gauchissement ni flambement par torsion. **Seuil franchi annoncé avec sa part de charge et son lieu ; bifurcation, point limite et échec du calcul distingués.** Résistance des câbles et de leurs ancrages **non vérifiée**. Plasticité, gauchissement et charges suiveuses non traités. [Contrôles](VALIDATION_SOLVEUR.md#câbles-et-grands-déplacements) | A, C (OpenSees) |
| Défaut en arc des barres (5.3.2(6)) | [P] **introduit dans l'analyse au second ordre, sur option**, par charges équivalentes : d'un côté, de l'autre, puis du côté de la déformée. Sans l'option, la barre concernée est « Incomplet ». Cornières non traitées, conception automatique sans l'option (D64) | B, **C (OpenSees, un portique aux poteaux réellement courbés)** |
| Liaisons semi-rigides | [P] raideur linéaire, saisie par vous ou calculée à partir de l'assemblage | B, **C** |
| Barres en traction seule, températures, excentricités | [I] | B, **C** |
| Plaques | [P] calculées à part, avec voilement | B |
| Panneaux reliés aux barres | [P] tôles, voiles et planchers plans à quatre coins, **au premier ordre** : coque plane, maillages raccordés nœud à nœud, bords tenus, charges de surface, séisme, tirants détendus. Contrainte de von Mises donnée. **Voilement et attaches non vérifiés**. [Contrôles](VALIDATION_SOLVEUR.md#panneaux-reliés-aux-barres) | B, **C (OpenSees)** |
| Gauchissement **dans l'analyse** ([étude](ETUDE_GAUCHISSEMENT.md)), sections variables, plasticité, contact, appuis non linéaires, coques, analyse temporelle, flambement local par éléments finis | [N] | |

## Actions et normes

| Fonction | | Preuve |
|---|---|---|
| Surfaces de charge (planchers, toitures, façades) | [P] surfaces planes bordées et portées par des barres ; report dans une direction (force et moment exacts) ou deux (**bissectrices : règle d'usage, non un calcul de dalle**) ; trémies, charge projetée, pression normale. Refaites à chaque analyse d'après la géométrie. Origine demandée pour chaque charge. [Contrôles](VALIDATION_SOLVEUR.md#surfaces-de-charge-et-descente-de-charges) | A, B |
| Descente de charges : charges appliquées contre réactions, cas par cas ; poteaux et appuis | [I] charges recalculées depuis les données, réactions prises dans l'analyse | A, B |
| Équipements industriels : machines, cuves, tuyauteries | [P] répartition sur appuis de même raideur, ou parts du constructeur ; contenu vide, plein ou en épreuve ; dilatation par frottement. **Ni vibrations, ni ballottement, ni coup de bélier.** [Détail](CHARGES_INDUSTRIELLES.md) | A, B |
| Ponts roulants, EN 1991-3:2006 | [P] groupes 1 à 6 et butées ; **vent en service, vent hors service et épreuves (groupes 7 et 8) d'après vos valeurs ; torsion des rails ; galet qui se soulève refusé** ; un ou plusieurs ponts sur deux files droites ; positions défavorables cherchées par lignes d'influence, puis jugées au second ordre si le modèle l'est ; perte mesurée et écrite. **Ni fatigue, ni pression locale des galets : la poutre de roulement n'est jamais dite satisfaisante.** [Détail](CHARGES_INDUSTRIELLES.md#ponts-roulants) | A, B |
| Bibliothèque d'équipements : données, document, indice, vérification nominative | [I] vide à l'installation | A |
| Réductions αA et αn (EN 1991-1-1, 6.3.1.2) | [P] barre par barre, à votre demande, domaine contrôlé ; premier ordre seulement ; aire géométrique par travée, étages comptés au-dessus du poteau | A, B |
| Charges permanentes d'origines distinctes | [P] total par origine ; une origine à la fois au coefficient contraire | A, B |
| EN 1990, combinaisons : (6.10), ou (6.10a) et (6.10b), ELS, jeu C pour le sol | [I] [détail et limites](COMBINAISONS.md) | B, exemple publié |
| Groupes de charges : ensemble, un seul, indépendants, travées alternées, cas liés, incompatibles | [I] règles choisies par vous ; composition de chaque combinaison expliquée | B, contre toutes les dispositions |
| Doubles comptages : surface et barre, deux surfaces, panneau, poids propre, réaction reportée à la main | [P] indices pesés en trois niveaux, jamais une preuve. **Deux désignations différentes ne sont jamais rapprochées ; une valeur recalculée à plus de 1 % près et sans désignation n'est que « possible »** | A |
| Origine et trajet des charges | [I] pour les charges créées depuis la 0.23.0 ; celles des anciens projets sont « non connues » | A |
| Situations accidentelles (6.11b) | [P] une action accidentelle à la fois, action dominante à ψ1. **Valeur du choc saisie par vous** ; ni feu, ni situation après accident (perte d'un poteau) ; coefficients γM durables gardés, côté sûr | B |
| Équilibre statique EQU (6.7) | [P] corps rigide posé sur ses appuis, arête par arête, part favorable et défavorable de chaque charge séparées. Ancrages et encastrements non comptés ; massifs définis donnés à part ; glissement d'ensemble donné comme une demande, sans résistance supposée. **Ne vérifie ni le sol, ni l'interaction avec lui** ; combiné EQU et résistance non fait. [Contrôles](VALIDATION_SOLVEUR.md#surfaces-de-charge-et-descente-de-charges) | B |
| EN 1991-1-3 neige, EN 1991-1-4 vent | [P] bâtiments fermés courants ; voir les limites plus bas | B, C |
| EN 1993-1-1, barres | [P] sections courantes ; **plats et cornières au déversement ; pièces en plusieurs morceaux et consoles prises en entier ; N, M et V ensemble** | B, C (JRC, SOFiSTiK, ECCS) |
| **Torsion avec gauchissement (6.2.7)** | [P] profilés ouverts, quatre conditions de bout ; charges d'un U hors de son centre de cisaillement ; **déversement avec torsion : « Partiel »** | B, C (SCI P385, coques OpenSees) |
| **Cornières : flambement par flexion et torsion** | [I] ajouté à BB.1.2 | C (coques) |
| Cornière comprimée attachée par une aile (BB.1.2) | [P] **deux boulons au moins à chaque bout, entre deux membrures, maintien des bouts déclaré et justifié** ; sinon « Incomplet », sans taux | B |
| EN 1993-1-8, assemblages | [P] dix types ; **sens du plat, extrémité libre du support, goussets voisins** pris en compte | B, C selon le type. **Âme tirée par un plat : C, OpenSees** ([détail](VALIDATION_PAROIS.md)) |
| Platine d'encastrement sous deux moments (hors EN 1993-1-8) | [E] **état « Partiel », jamais « Contrôles satisfaits »** : équilibre optimal sur 800 cas, quatre essais publiés, côté sûr. Rigidité autour de l'axe faible non traitée. [Dossier](VALIDATION_D23.md) | B, C pour la torsion de semelle |
| Pied de poteau sous N, My, Mz et torsion (My : 6.2.8 ; Mz, Mt : hors EN) | [E] profilés en I ou H, tiges à l'extérieur des semelles, **en nombre pair** | B ; C pour My seul |
| EN 1992-4, tiges à tête dans le béton | [P] béton non armé pour l'effort, massif à saisir | C (trois exemples publiés) |
| Rigidité des assemblages, courbe moment-rotation, classement (EN 1993-1-8, 5.2 et 6.3) | [P] encastrements et continuités par platine, pieds, barres soudées, sur profilés en I ou H | B, C (Weynand et Jaspart, SCIA) |
| EN 1997-1, semelles isolées et massifs : portance, glissement, renversement, soulèvement, excentricité, tassement élastique | [P] sol homogène, terrain horizontal, approches 1, 2 et 3. Aucune valeur de sol n'est supposée | B, C (Dlubal, SkyCiv) |
| EN 1992-1-1, semelles et fûts : flexion, effort tranchant, poinçonnement, ancrage des barres, dispositions | [P] section rectangulaire, sans étriers dans la semelle | B, C (SkyCiv) pour la flexion, l'effort tranchant et l'armature minimale |
| Annexes nationales | [P] coefficients réglables et tracés ; aucune annexe n'est fournie | A |
| EN 1998-1, forces latérales | [P] acier peu dissipatif (DCL, q de 1 à 2), bâtiments réguliers ; effort à la base contrôlé par la réponse modale (CQC) ; combinaisons (6.12b) | B, C (exemple du JRC) |
| EN 1998-1, analyse modale spectrale | [P] acier peu dissipatif (DCL), bâtiments irréguliers compris ; CQC, masse résiduelle, torsion accidentelle de 5 %, composante verticale sur demande. Les efforts restent simultanés : chaque répartition de forces est un équilibre. [Contrôles](VALIDATION_SOLVEUR.md#analyse-modale-phases-et-parties) | B, **C (OpenSees)** |
| Calcul par phases de montage | [P] **premier ordre** : barres et appuis posés ou retirés, charges à leur date, tirants détendus ou retendus à chaque étape, états provisoires vérifiés. Longueurs de flambement de l'ouvrage terminé ; charges d'exécution à saisir par vous | B, **C (OpenSees)** |
| Calcul par parties | [P] extraction de barres dans un projet à part, bords tenus aux déplacements de la structure complète, écart vérifié. Pas de retour automatique vers la structure complète | A, B |
| Incendie, fatigue, zones dissipatives sismiques, AISC, ASCE, CSA, AS, IS, CM66, NV65 | [N] | |

## Conception, détail et fabrication

| Fonction | | Preuve |
|---|---|---|
| Bâtiments à étages, générés d'après vos axes, niveaux, profilés et charges | [P] trames droites, poteaux filants, solives selon Y ; contreventé, à portiques, ou les deux ; trémies et chevêtres, zones, damier, vent, neige uniforme, défauts d'aplomb par étage. **Ne choisit aucun profilé, aucune charge** ; **un plancher n'est jamais supposé rigide**. Action mixte, noyau, assemblages et fondations non créés. [Contrôles et limites](VALIDATION_SOLVEUR.md#bâtiments-à-étages) | B, **C (OpenSees, deux bâtiments entiers)** |
| Variantes de tout projet : sections, implantation, contreventements, planchers, pieds ; résistance, stabilité, déplacements, masse, pièces, coût si vos prix sont donnés | [P] géométrie modifiable pour les bâtiments à étages seulement, sinon par un autre projet ; indices de fabrication et de montage : des comptes, non des durées. **Aucune variante n'est choisie par le logiciel** | A, B |
| Conception automatique de bâtiments à portiques ou fermes, variantes, optimisation | [P] halls ; ni croupes, ni débords, ni structures spéciales | A, B |
| Efforts de stabilisation et justification des maintiens | [P] sauf butons de membrure inférieure | B |
| Bracons : créés, dimensionnés, vérifiés, **avec leurs pattes, boulons et trous** | [P] cornière à un boulon ; leur raideur n'entre pas dans l'analyse d'ensemble | B |
| Dimensionnement des fondations, plans de coffrage et de ferraillage | [P] semelles isolées et massifs | A, B |
| Combinaisons recherchées pour chaque assemblage et chaque appui fondé, refaites quand le modèle change | [I] | A, contre-épreuve exhaustive |
| Longrines, pieux, radiers | [N] | |
| Dessin 2D, import DXF, DWG, PDF, images | [I] | A, C |
| Maquette 3D, STEP, IFC2x3 et IFC4 | [I] | C (IfcOpenShell) |
| Plans, nomenclatures, débit | [I] | A |
| Fichiers de fabrication DSTV (NC1) | [E] plats, I, U, **cornières et tubes, percés ou à coupe biaise**. **Jamais essayés sur une machine** | A |
| Jeux de montage : rondelles, douille, mise en place des vis, 5 mm entre pièces sans lien | [P] douille supposée de 1,5 fois le surplat, à confirmer | A |
| Grugeages, marquage, cordons dans les fichiers NC1, imbrication des plats | [N] | |

## Logiciel

| Fonction | | Preuve |
|---|---|---|
| Enchaînement automatique : douze étapes, du modèle à la note de calcul et aux plans ; seul ce qui a changé est refait | [P] chaque étape porte l'empreinte de ce qu'elle lit, **et la version du logiciel : une mise à jour remet tout à faire**. **Ne crée ni assemblage, ni fondation, ni charge** : il vérifie ceux du modèle. N'inclut pas les fichiers NC1, l'IFC, ni les moteurs de vos classeurs | A |
| Propositions : profilés à renforcer, à accepter ou à écarter | [P] profilés seulement ; recherche approchée | A |
| Visas : une personne nommée a relu les hypothèses, puis le dossier. Le visa tombe dès que change une donnée que les hypothèses, la note ou les plans emploient | [I] **un visa dit qu'une personne a relu ; il n'est ni une signature, ni une validation par le logiciel** | A |
| Vue 3D : files et niveaux, isoler, masquer, couper, vues enregistrées, sélection par cadre, clavier, diagrammes et enveloppes tirés de l'analyse à jour | [I] | A |
| Volet de détail d'une barre ou d'un point : efforts, combinaison, longueurs de flambement, taux, article, état | [I] | A |
| Couleurs par taux, état, profilé, contrainte ou déplacement, avec légende | [I] | A |
| Recherche (Ctrl+K) et sélection par critères (Ctrl+F) | [I] | A |
| Tableaux sans limite de lignes ; note de calcul complète et Excel sans coupure | [I] | A, 50 000 lignes |
| Projets, révisions, sauvegardes, rapports PDF et Excel | [I] **restauration reprise après une coupure ; import contrôlé ; fichiers exportés marqués de leur révision** | A |
| Qualification du projet : ce qui est vérifié, ce qui échoue, ce qui manque, dans l'explorateur et les rapports | [I] | A |
| Moteurs de vos classeurs, intégrés par vous | [I] bibliothèque vide à l'installation | A, données fictives |
| Accord demandé avant d'exécuter un programme importé | [I] | A |
| Calcul réparti sur plusieurs processeurs | [I] | A |
| Programmes externes isolés : conteneur d'application et objet travail de Windows. Ni réseau, ni documents, ni registre ; mémoire, processus et durée bornés. Sans isolement possible, le programme n'est pas lancé | [P] programmes exécutables seulement | B, programme hostile essayé sous Windows |
| Isolement des modules Python et C++ intégrés par vous, et d'Excel : ils tournent avec vos droits | [N] | |
| Signature de l'installateur, chiffrement des moteurs | [N] | |

## Implémenté, mais jamais essayé dans les conditions réelles

| Fonction | Ce qui manque |
|---|---|
| Exécution d'un classeur par **Excel** | Excel est absent des machines d'essai. Le même mécanisme est essayé avec LibreOffice |
| Vos classeurs | Aucun ne sera transmis. Seul votre poste peut le dire |
| Windows 10 | Aucune machine d'essai disponible. L'installateur n'emploie rien qui lui soit étranger, mais ce n'est pas une preuve |
| Windows 11 sur processeur Intel ou AMD | **Jamais essayé.** Essais faits : Windows Server 2025 sur processeur Intel ou AMD ; Windows 11 sur processeur ARM, par émulation |
| Affichage 3D par la **carte graphique d'un PC** | Essayé en rendu logiciel |
| Fichiers **NC1** sur une machine de perçage ou de découpe | Repère des vues tiré de deux logiciels libres et du texte de la norme DSTV, sans ses figures ; essayez d'abord une pièce sans valeur |
| Écriture **DWG** | Demande ODA File Converter. Jamais essayée avec lui |

## Limites dans les fonctions disponibles

| Domaine | Non traité |
|---|---|
| Bâtiments à étages | Trames biaises, retraits, niveaux partiels, poteaux interrompus ; **palées en façade seulement : un bâtiment long demande des palées intérieures ou un joint, à ajouter à la main** ; noyau en béton ; action mixte acier et béton ; acrotères, frottement du vent, accumulation de neige ; vibrations des planchers ; plusieurs trémies dans une même travée ; volées d'escalier : seule leur charge est posée |
| Conception | Structures spéciales (courbes, tours, passerelles), croupes, débords, bâtiments accolés de hauteurs différentes, jarrets, escaliers, planchers comptés comme diaphragmes. Raideur des bracons non reprise dans l'analyse |
| Dimensionnement | Le plus léger absolu n'est pas garanti. La vérification finale porte, pour chaque barre, sur les combinaisons les plus sévères parmi toutes celles analysées |
| Pont roulant | Fatigue, pression des galets sur l'âme, force de basculement d'un pont à charge guidée. Torsion, vent et épreuves seulement si vous donnez leurs valeurs. Ponts posés sur deux files droites seulement. Dans la conception automatique des halls : milieu de travée et droit de portique seulement ; l'écran Équipements cherche toutes les positions |
| Vent | Débords, acrotères, effets dynamiques (hauteur de plus de 15 m), petits éléments (cpe,1). Écran « Structure » : pignons et un versant non posés, passez par « Conception » |
| Neige | Accumulation contre un obstacle, neige exceptionnelle |
| Annexes nationales | Aucune n'est fournie |
| Surfaces de charge | Réductions αA et αn : étages de catégories différentes, second ordre, assemblages et fondations ; charges concentrées de plancher ; continuité du bac ou de la dalle sur plusieurs portées ; **« tous les cas ensemble » reste la règle sans groupe** ; surfaces courbes ; neige et vent non posés sur les surfaces par le logiciel |
| Combinaisons | Plusieurs permanentes distinctes au coefficient contraire à la fois, ψ2 propre à chaque pont, situation après accident. [Liste complète](COMBINAISONS.md#non-fait) |
| Séisme | Zones dissipatives (q > 2), réduction de q des bâtiments irréguliers, contrôle des déplacements entre étages, effets P-Δ sismiques (4.4.2.2(2)), interaction sol-structure. Forces latérales : composante verticale, bâtiments irréguliers |
| Panneaux | Second ordre, αcr, grands déplacements, phases, extraction d'une partie ; voilement, résistance post-critique, attaches ; ouvertures, triangles, épaisseur variable, tôles nervurées ; température ; plans, maquette et export IFC. Contraintes lues au centre des mailles : le pic à un angle ou sous une charge ponctuelle dépend du maillage |
| Phases de montage | Second ordre et câbles pendant le montage ; reprise de la géométrie ; vérins ; longueurs de flambement et actions propres aux états provisoires (EN 1991-1-6) |
| Barres | Défaut de rectitude dans l'analyse : couvert par les courbes de flambement (6.3), **sauf si 5.3.2(6) l'exige : barre « Incomplet »**, fatigue, incendie, rupture fragile, charges concentrées sur l'âme, sections variables |
| Assemblages | Âme de profilé tirée par un plat : règle calée sur des éléments finis, sans essai de laboratoire ; cordons des raidisseurs ; continuité de membrure par soudure bout à bout, à faire à pleine pénétration (4.7.1). Tubes à recouvrement, gousset fendu dans un tube, boulons précontraints, gousset comprimé, encastrement sur l'âme d'un poteau, soulèvement d'une platine à tiges intérieures |
| Ancrages | Armatures d'ancrage, tiges collées, chevilles, séisme |
| Fondations | Sols stratifiés, pentes, butée, consolidation, tassements différentiels, séisme, recouvrement des tiges avec les barres du fût, étriers de poinçonnement |
| Reprise de plans | Un texte reconnu est une lecture à vérifier, jamais une cote. Dans un DWG : solides 3D, tableaux, repères multiples et objets métier non repris, et signalés |
| Maquette | Grugeages et coupes en gueule de loup |
| Conception automatique | **Les plans de fabrication restent à relire avant tout usage.** Ni interférence ni défaut de montage dans les trois exemples ; une autre géométrie peut en produire : ils sont comptés et annoncés, et l'état devient « Incomplet » |
| Cornières de contreventement | La file de boulons est sur l'axe du modèle. Le centre de gravité en est écarté de 10 à 25 mm : couvert par 3.10.3 pour une cornière **tendue** ; pour une diagonale unique, qui peut être comprimée, **calculée par BB.1.2(1)B dans son domaine, « Incomplet » au-delà** |
| Jambages de long pan | L'appui est modélisé à sa vraie place, mais la fondation reste centrée sur la ligne des poteaux : elle reçoit le moment N·e |
| Panne ou potelet au droit d'un joint de continuité | Platine du joint prolongée, si la barre est dans le plan des platines ; sinon la barre reste sans assemblage défini. Les cordons sont vérifiés en élastique, sans référence publiée pour cette disposition. L'âme de la barre et la platine peuvent être écartées de 2 mm au plus |

**Tout taux tiré d'une méthode hors norme donne l'état « Partiel »** : deux moments, âme de support sous un plat, attaches proches, platine prolongée.

Ces points apparaissent « non traité », « incomplet » ou en note, jamais « satisfait ».

## Non réalisé, et pourquoi

| Fonction | Raison |
|---|---|
| Moteurs métier | Ils viennent de vos classeurs, intégrés par vous. La bibliothèque est vide à l'installation |
| CM66 et NV65 | Je ne dispose pas du texte de ces règles ; leurs formules ne seront pas écrites de mémoire. L'emplacement est prévu et refuse tout calcul |
| Fatigue, incendie | Emplacements prévus dans l'architecture, sans aucun calcul. L'écran « Hypothèses », bouton **Référentiels**, le dit |
| Signature de l'installateur | Certificat payant, à votre nom. Sans elle, Windows affiche un avertissement |
| Interface en C++ | L'interface est en Python avec Qt 6 ; géométrie, matrices et rendu passent par du code compilé. Aucune mesure ne justifie une réécriture |
| Chiffrement du dossier des moteurs | Protégez la session Windows et le disque (BitLocker) |

## Essais réalisés

Le détail et les chiffres de chaque passage sont dans le [journal](JOURNAL.md), la [revue de la 0.12.0](REVUE_0.12.0.md) et l'[audit révisé 0.12.1](AUDIT_0.12.1.md) ; les défauts corrigés, dans le [registre](REGISTRE_CORRECTIONS.md). Toutes les données d'essai sont fictives.

## Avant tout usage professionnel

Une revue indépendante par un ingénieur structure qualifié est nécessaire. La conception automatique propose ; elle ne valide pas. La concordance avec un classeur ne prouve pas la conformité
réglementaire, et un contrôle satisfait ne vaut que pour ce qu'il contrôle.
