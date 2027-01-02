# Guide utilisateur

## Installer

1. Copiez l'installateur `CalculCharpentes-0.26.0-installation.exe` sur le PC (Windows 10 ou 11, 64 bits) et ouvrez-le.
2. Windows peut afficher « Windows a protégé votre ordinateur », car l'installateur n'a pas de signature payante. Cliquez sur **Informations complémentaires**, puis **Exécuter quand même**.
3. Suivez l'assistant. Ni droit d'administrateur, ni connexion Internet, ni autre logiciel ne sont nécessaires.

**Version portable** : copiez le dossier installé (`%LOCALAPPDATA%\\Programs\\CalculCharpentes`) sur une clé ou un autre PC, puis créez à côté de `CalculCharpentes.exe` un fichier vide nommé `portable.txt`. Les données restent alors dans le
sous-dossier `donnees`. Ne l'ouvrez pas sur deux postes à la fois.

Au premier lancement, renseignez votre nom dans **Paramètres** : il signe les validations et l'historique.

## Ordre de travail

| Étape | Écran | À faire |
|---|---|---|
| 1 | Matériaux et profilés | **Bibliothèque européenne** installe les profilés et aciers fournis, ou importez votre catalogue |
| 2 | Projets, Hypothèses | Créez le projet, retenez les normes, renseignez l'**Annexe nationale** |
| 3 | Conception | Décrivez l'ouvrage, **Concevoir**, relisez, puis **Adopter dans la structure**. Les étapes 4 à 6 sont alors faites, à relire |
| 3 bis | Structure | Ou bien modélisez vous-même : chargez, combinez, **Contrôler**, **Analyser** |
| 4 | Vérification EC3 | Réglez longueurs de flambement et maintiens, puis **Vérifier** |
| 5 | Assemblages | Ajoutez les assemblages, **Proposer des dimensions**, puis **Vérifier** |
| 5 bis | Fondations | **Sols** d'après le rapport géotechnique, puis **Proposer pour tous les appuis** et **Vérifier** |
| 6 | Optimisation (facultatif) | Réduisez la masse, puis relancez les vérifications |
| 7 | Maquette 3D | Contrôlez l'aspect, les interférences et le montage, exportez IFC ou STEP |
| 8 | Plans d'exécution | Produisez les plans et les nomenclatures |
| 9 | Rapports | Note de calcul PDF, Excel, CSV. **Note complète PDF** : tous les tableaux, sans coupure, en annexe |

Une fois le modèle fait, l'écran **Automatisation** enchaîne les étapes 3 bis à 9 d'un seul bouton.

Vos propres calculs passent par **Moteurs de calcul** ([procédure](INTEGRATION_LOCALE.md)), **Éléments structurels** et **Résultats**.

Le bouton ☰ ou Ctrl+B masque le menu. La taille des volets et de la fenêtre est retenue. Un travail long s'arrête avec **Interrompre**, en haut à droite.

## Automatisation

L'écran liste douze étapes, des hypothèses à la relecture finale, avec leur état.

| Bouton | Effet |
|---|---|
| **Tout mettre à jour** | Fait dans l'ordre tout ce qui n'est pas à jour. Ce qui n'a pas changé n'est pas refait |
| **Jusqu'à cette étape** | S'arrête à l'étape choisie |
| **Accepter**, **Écarter** | Des barres ne passent pas : le logiciel propose d'autres profilés. Rien ne change sans votre accord |
| **Viser** | Vous avez relu les hypothèses, ou le dossier. Votre nom et la date sont inscrits. Le visa tombe dès qu'une donnée change |

| État | Sens |
|---|---|
| À jour | Le résultat correspond au modèle. **Cela ne veut pas dire qu'il est bon** : « à relire » signale un échec ou un contrôle incomplet |
| À refaire | Le modèle a changé depuis |
| À compléter | Il manque une donnée que vous seul connaissez ; le détail dit laquelle |
| En erreur | L'étape a échoué ; les suivantes n'ont pas été faites |

Les plans et la note sont rangés dans le dossier du projet ; un clic les ouvre. Le logiciel n'ajoute ni charge, ni assemblage, ni fondation : il vérifie ceux que vous avez définis.

## Chargements

1. **Ajouter** une surface : un niveau entier, ou les barres choisies dans la vue (celles qui portent et celles qui bordent).
2. Dites comment elle porte : **une direction** (bac, plancher sur solives) ou **deux** (dalle sur quatre côtés).
3. Ajoutez ses charges en kN/m², couche par couche, avec leur origine. Vers le bas : valeur négative.
4. **Trémie** : choisissez au moins trois points de la maille à vider. Le même bouton la remplit.

Le logiciel reporte les charges sur les barres à chaque analyse. Une barre ajoutée au plancher doit être ajoutée à la surface : **Modifier**. Ne saisissez pas en plus la même charge sur les barres.

**Par travées** : une charge d'exploitation peut n'occuper qu'une partie du plancher. Ce bouton la partage en un cas par travée, que les combinaisons chargent tour à tour.

**Doubles comptages** : le logiciel cherche les charges qui semblent entrées deux fois.

| Certitude | Effet |
|---|---|
| Certain | L'analyse est refusée |
| Probable | L'enchaînement automatique s'arrête et attend votre réponse |
| Possible | Simple avertissement |

Vous pouvez retirer la charge directe, lui donner une **désignation** (cloison, équipement…), ou dire pourquoi les deux sont distinctes. Votre réponse tombe si l'une des deux charges change. Le logiciel ne supprime jamais une charge de lui-même.

**Groupes de charges** : quels cas peuvent agir ensemble. Un cas entre dans un groupe par sa fiche, ou par celle du groupe.

**Origine des charges** : toutes les charges, ce qui les a créées, leur document, et les barres qui les reçoivent.

**Descente de charges**, après l'analyse : charges appliquées contre réactions pour chaque cas, effort dans chaque poteau, réaction de chaque appui. **Exporter en Excel** garde les tableaux.

**Équilibre EQU** : la structure tient-elle par son seul poids, posée sur ses appuis ? Pour chaque côté du contour des appuis, le moment qui retient est comparé à celui qui renverse. « Ancrages nécessaires » est courant pour un bâtiment léger au vent : cela veut dire que tiges et massifs sont indispensables, et doivent être vérifiés.

**Charges permanentes par origine** : dans la fiche d'un cas permanent, dites ce qu'il représente (planchers, bardages, réseaux…). La descente de charges en fait le total. **Origine distincte** : cochez-la si ce poids peut être absent ou plus léger alors que le reste ne l'est pas.

**Réduire l'exploitation (αA, αn)** : écran Vérification EC3, choisissez des barres, puis **Réductions αA et αn**. Le logiciel dit ce que la norme permet, et pourquoi elle refuse. Pour l'appliquer : **Paramètres des barres choisies**, *Charges d'exploitation*.

## Équipements

Ponts roulants, machines, cuves, tuyauteries. Les valeurs viennent du document du constructeur ; le logiciel n'en propose aucune.

1. Choisissez dans la vue les barres ou les points qui portent l'équipement. Pour un pont : toutes les poutres de roulement, des deux côtés.
2. Choisissez le genre, puis **Ajouter**. Recopiez les données. S'il en manque, le logiciel les nomme.
3. **Générer les charges**. Elles deviennent des cas ordinaires du projet.
4. Lisez le **compte rendu** : il dit ce que ces charges supposent et ce qui n'est pas étudié.
5. **Données vérifiées** inscrit votre nom, une fois chaque valeur comparée au document.

**Pont roulant** : le logiciel essaie toutes les positions, les deux côtés du chariot et tous les sens, puis garde les états qui donnent les plus forts efforts. *Positions retenues* dit pourquoi chacun est là. *Enveloppe* donne les extrêmes sous le pont seul : ce n'est pas une combinaison. Deux ponts sur la même voie : ajoutez-les tous les deux, ils seront étudiés ensemble. Analyse au second ordre ou barres en traction seule : choisissez ces options **avant** de générer, les positions en dépendent ; sinon le contrôle vous demande de générer de nouveau.

- **Pont extérieur** : donnez le vent en service et hors service, et la hauteur de sa résultante. Sans cela, ils ne sont pas étudiés, et le compte rendu le dit. Si un galet se soulève, la génération s'arrête : le pont basculerait.
- **Torsion de la poutre** : donnez la hauteur du rail et l'excentrement du galet. Le logiciel ne propose aucune valeur : lisez-la dans votre édition de la norme.
- **Une poutre de roulement reste toujours « Incomplet »** : la pression des galets et la fatigue ne sont pas calculées. Faites-les vérifier à part.

Après un changement de la structure, des données ou des charges d'un équipement, l'analyse est bloquée tant que vous ne les avez pas générées de nouveau.

**Bibliothèque** : *Ranger* garde une fiche pour d'autres projets, avec son document et sa vérification. Elle est vide à l'installation.

## Bâtiment à étages

Écran **Structure**, bouton **Générer**, puis **Bâtiment à étages**, dans un projet sans structure.

1. **Axes et niveaux.** `6 ; 6 ; 7,5`, ou `4 x 6`. Les axes selon X s'appellent A, B, C ; selon Y, 1, 2, 3. Les solives portent selon Y.
2. **Stabilité.** Contreventé dans les deux directions, portiques selon X et palées selon Y, ou portiques dans les deux.
3. **Raideur des planchers.** *Poutre au vent* : des diagonales dans chaque plancher. *Membrane* : une tôle calculée, à justifier par écrit. *Aucune* : seulement avec des portiques dans les deux directions. Un plancher n'est jamais pris pour rigide.
4. **Profilés et charges.** Vous les donnez, avec leur origine. Une ligne par couche : `Dalle ; 2,5 ; note 12`.
5. **Trémies.** Une ligne : `1-2 ; B1 ; 1 ; 3,5 ; 1 ; 4 ; 1,5 ; 2,5`. Niveaux 1 et 2, travée entre B et C, entre 1 et 2 ; de 1 à 3,5 m selon X, de 1 à 4 m selon Y ; puis, pour un escalier, sa charge permanente et d'exploitation, en kN/m².
6. **Zones.** Une ligne : `1 ; C1 à C2 ; 7,5 ; E ; Archives ; programme`.
7. **Vent et neige.** vb et sk viennent de votre carte. Laissés vides, ils ne sont pas posés.

Le logiciel crée le modèle, les défauts d'aplomb de chaque étage et les combinaisons, puis dit ce qu'il a supposé. Lisez cette liste : elle signale aussi une trémie que les diagonales n'ont pas pu éviter. Ensuite, **Automatisation** : analyse, vérification, proposition de profilés plus forts, note et plans.

Rouvrir l'assistant reprend vos données. **Générer de nouveau remplace le bâtiment, avec vos retouches à la main** ; le bouton Annuler les rend.

**Non fait** : choix des profilés, action mixte avec la dalle, assemblages, fondations.

## Conception automatique

1. Écran **Conception**. Remplissez les rubriques de la liste : Bâtiment, Éléments, Charges, Fondations, Critères, Ouvrages (portes, mezzanines, ponts roulants), Profilés.
2. **Aperçu** montre la charpente et ses charges sans la calculer.
3. **Concevoir** choisit les profilés, calcule, vérifie, dimensionne les assemblages, et recommence jusqu'à ce que tout passe. Comptez une à deux minutes pour un petit hall, trois à six pour un hall de 20 m, un quart d'heure pour un hall à fermes, davantage pour un pont
   roulant : le calcul au second ordre, plus long, est employé dès que la méthode simple n'est pas justifiée. **Interrompre** arrête la recherche.
4. Lisez **Solution** (profilés, critères d'ensemble, assemblages), **Étapes** et surtout **Hypothèses et limites**.
5. **Adopter dans la structure** enregistre la solution, l'analyse et la vérifie. L'ancienne structure reste dans les révisions.

| À savoir | |
|---|---|
| Données obligatoires | L'origine des charges, de **vb** et de **sk**. Aucune valeur nationale n'est proposée |
| Changer une dimension | Modifiez le programme et relancez : géométrie, charges, calculs, assemblages et plans suivent. Ce que vous aviez modifié à la main dans « Structure » n'est pas repris |
| Imposer un profilé | Rubrique **Profilés**, colonne « Imposé ». Il n'est jamais remplacé, même s'il ne convient pas : c'est alors signalé |
| Solution non satisfaisante | Bandeau rouge, et la cause est écrite. Changez de famille, d'acier, de trame ou de pied |
| Pieds de poteaux | Rubrique **Fondations** : cotes du massif et des tiges. Sans elles, l'ancrage n'est pas vérifié et le pied reste « Incomplet ». Le massif et le sol se calculent ensuite à l'écran **Fondations** |
| Rigidité des assemblages | Rubrique **Critères** : la rigidité de chaque encastrement est calculée et reprise dans l'analyse. Décochez pour aller plus vite ; le bilan le signale alors |
| Bracons | Créés et vérifiés avec les arbalétriers et les pannes, si la rubrique **Éléments** les demande |

**Comparer des variantes** propose d'autres trames, pieds, ossatures ou aciers. Chacune est entièrement conçue. Le tableau donne masse, nombre de pièces, d'assemblages et de boulons, déplacements, stabilité,
et coût si vous avez saisi vos prix. Le logiciel ne désigne pas de gagnante.

> Une solution proposée n'est **pas** une structure validée. Elle doit être relue par un ingénieur structure qualifié.

## Fichiers de fabrication (NC1)

**Plans d'exécution > Fichiers NC1** écrit un fichier DSTV par repère, relu et comparé à la maquette, et un relevé. Plats, I, U, cornières et tubes, percés ou à coupe biaise, sont écrits ; une pièce qui ne peut pas l'être (section ronde percée, par exemple) est nommée avec la raison.

> Ces fichiers n'ont **jamais** été essayés sur une machine. Contrôlez-les dans votre logiciel d'atelier et faites une pièce d'essai.

## Qualification du projet

L'**Explorateur** et les rapports disent ce qui est vérifié, ce qui échoue et ce que rien ne vérifie : annexe non confirmée, sol sans origine, appuis sans fondation, bouts sans assemblage. Un projet n'est jamais déclaré conforme par le logiciel.

## Annexe nationale

**Hypothèses > Annexe nationale**. Les coefficients affichés sont les valeurs recommandées au niveau européen. Relevez dans l'annexe de votre pays ceux qui diffèrent, écrivez son titre exact, puis cochez la
confirmation. Tant qu'elle n'est pas confirmée, un avertissement figure dans les vérifications et dans la note de calcul. **Référentiels** liste les textes programmés et ceux qui ne le sont pas.

## Structure

L'onglet **Explorateur** montre tout le modèle en arborescence : barres par rôle et profilé, appuis, charges, combinaisons, assemblages, résultats, alertes, révisions. Un clic montre les barres dans la vue.

Coordonnées en m, Z vers le haut, forces en kN, moments en kN.m.

1. **Générer** crée portiques, poutre continue ou ferme. Sinon, ajoutez points et barres dans les onglets, ou cochez **Dessiner** et cliquez dans une vue à plat.
2. **Appui** se pose sur des points choisis, bloqué ou élastique. **Tassement** impose un déplacement à un appui. Un double clic sur une barre règle ses liaisons, leur raideur, son orientation et son décalage.
3. Onglet **Cas** : créez G, Q… Cochez « poids propre » dans un seul cas.
4. **Charger** les barres ou les points choisis. Vers le bas : valeur négative.
5. **Générer > Neige et vent** : voir plus bas.
6. Onglet **Combinaisons** : **Générer EN 1990**. Les coefficients proposés sont ceux recommandés par la norme ; votre annexe nationale peut en fixer d'autres.
   - **Choc, engin, explosion** : créez un cas de nature « Accidentelle ». Il est combiné seul avec le poids et les autres actions réduites (6.11b). La valeur du choc est à saisir par vous.
   - **En damier** : avec plusieurs cas d'exploitation, un par travée ou par niveau, chacun peut être présent ou absent. Sans l'option, ils sont toujours pris ensemble, ce qui peut être moins sévère. Les groupes de charges de l'écran Chargements sont plus précis.
   - **Composition** : choisissez une combinaison pour lire d'où vient chaque coefficient, et pourquoi telle charge n'y est pas.
7. **Options** : second ordre, **grands déplacements et câbles**, défaut d'aplomb, charge critique, modes propres, déformation d'effort tranchant.
   - **Câble** : dans la fiche de la barre, cochez « Câble », puis donnez sa tension de pose (kN) ou sa surlongueur (%). L'effort est calculé, la résistance du câble et de ses ancrages ne l'est pas : la barre reste « Incomplet ».
   - **Grands déplacements** : pour une structure très souple ou haubanée, ou pour voir l'effet de la torsion des lisses. Comptez 2 à 10 secondes par combinaison pour un petit hall : ne gardez que les combinaisons utiles. Si la structure ne tient pas, le logiciel dit à quelle part de la charge.
8. **Contrôler** signale les oublis, **Analyser** calcule. Choisissez la combinaison et le diagramme sous la vue.

**Transformer** déplace, tourne, copie en miroir, coupe, réunit ou groupe la sélection. Souris : molette pour zoomer, glisser pour tourner (3D) ou déplacer, Maj + glisser pour déplacer en 3D. Ctrl+Z annule.
Le modèle est enregistré tout seul, et chaque enregistrement est conservé.

### Se déplacer et choisir

| Geste | Effet |
|---|---|
| Molette, + et − | Zoomer |
| Flèches | Déplacer la vue |
| F | Tout cadrer |
| 1 à 4 | Vues 3D, face, dessus, côté |
| Ctrl + glisser | Choisir par un cadre |
| I, H, A | Isoler la sélection, la masquer, tout remontrer |
| Échap | Annuler |
| Ctrl+F | Choisir par identifiant, groupe, nature, niveau, profilé ou matériau |
| Ctrl+K | Rechercher un écran, une barre, un point, une commande |
| Clic droit | Actions sur la sélection |

Menu **Affichage** : **Trancher le modèle** ne garde qu'une épaisseur de la structure. **Enregistrer cette vue** garde l'angle, le zoom, les barres isolées et la tranche.

### Lire les résultats

- Un clic sur une barre ou un point ouvre le **volet de détail** : profilé, efforts, combinaison qui gouverne, taux, article. Un lien montre la combinaison dans la vue.
- **Combinaison « ≡ »** : l'enveloppe, c'est-à-dire les extrêmes de toutes les combinaisons.
- **Couleur** : taux, état, profilé, contrainte ou déplacement. Gris : aucun résultat à jour.
- Une analyse longue s'**interrompt** entre deux combinaisons. Rien n'est enregistré ; elle repart du début.

### Grandes structures

Voir les [durées mesurées](PERFORMANCES.md). Au-delà de 10 000 barres : ne gardez que les combinaisons utiles, et calculez la charge critique à part.

### Neige et vent

Pour un bâtiment fermé, à deux versants symétriques ou en terrasse, faîtage selon Y. Le logiciel lit la géométrie dans le modèle, puis crée tous les cas utiles.

- La vitesse du vent **vb** et la neige au sol **sk** se lisent sur la carte de votre pays. Rien n'est proposé, et leur origine est obligatoire.
- Le compte rendu donne la pression, les zones et les coefficients retenus. Relisez-le.
- **Le vent sur les pignons n'est pas posé** ici : sa résultante est donnée, à appliquer sur votre contreventement. L'écran « Conception », lui, le pose.
- Les combinaisons déjà générées par le logiciel sont refaites à la prochaine analyse, avec les nouveaux cas. Celles que vous avez saisies sont gardées telles quelles : relisez-les.

### Séisme

**Générer > Séisme** : donnez **ag** (coefficient d'importance compris), la classe de sol et leur origine. Le logiciel calcule les périodes, l'effort à la base et pose les cas SX et SY ; les combinaisons sismiques, huit par situation de charge (positions des ponts, neiges), suivent à la prochaine
analyse, et barres, assemblages et fondations sont vérifiés avec elles. Domaine : acier peu dissipatif, q de 1 à 2, bâtiment régulier. Les charges permanentes et d'exploitation doivent être saisies avant.

**Méthode « Analyse modale »** : pour tout bâtiment, régulier ou non. Le logiciel combine tous les modes de vibration utiles, la torsion accidentelle de 5 % et, si vous donnez **avg**, la composante verticale. Il crée 100 à 400 combinaisons « SIS » : comptez une minute pour un hall de 240 barres.
Si vous changez ensuite la structure ou ses charges, le logiciel demande de refaire **Générer > Séisme**. Pour un bâtiment irrégulier en élévation, la norme réduit q de 20 % : c'est à vous de le faire.

### Phases de montage

**Générer > Phases de montage**, une phase à la fois. Choisissez les barres que la phase pose (la sélection en cours est reprise ; un nom de groupe convient aussi), les étais ou appuis provisoires qu'elle retire, et les charges qu'elle applique.
Ce qui n'est cité nulle part arrive à la fin. Après l'analyse, chaque état provisoire s'affiche comme une combinaison et toutes les barres y sont vérifiées.
Comptez une minute pour un hall de 240 barres et 320 combinaisons.
À savoir : calcul au premier ordre ; le vent ou les engins pendant le chantier sont à ajouter dans des cas à vous ; **les longueurs de flambement restent celles de l'ouvrage terminé**. Si une barre est moins bien tenue pendant le montage, vérifiez-la à part.

### Panneaux reliés aux barres

Pour un plancher en tôle, un voile, un diaphragme ou une grande tôle. Écran **Structure**, onglet **Panneaux**.

1. Dans la vue, choisissez les **quatre coins** du panneau (touche Ctrl), puis **Ajouter**. Donnez l'épaisseur et le matériau. Un côté posé au sol se tient dans la même fenêtre.
2. **Charger** : charge uniforme en kN/m², verticale, horizontale ou normale au panneau. Vers le bas, la valeur est négative.
3. Analysez au premier ordre. Dans la liste des diagrammes, les lignes « Panneaux : … » colorent la contrainte, les efforts ou les moments. L'onglet donne la contrainte la plus forte de chaque panneau.
4. Refaites le calcul avec une **taille de maille** deux fois plus petite. Si la contrainte change beaucoup, réduisez encore.

Le panneau est relié à toutes les barres posées le long de ses bords ou de ses lignes de maillage, et à tous les points posés sur lui. Une barre reliée par un about articulé reste articulée.
Si le logiciel signale un panneau qui se creuse de plus de son épaisseur, la tôle est trop souple pour ce calcul : raidissez-la.
**À vérifier à part** : le voilement du panneau et ses attaches (soudures, vis, boulons). Une tôle nervurée ou un bac n'est pas une tôle plane : ne l'entrez pas avec son épaisseur réelle.

### Travailler sur une partie de la structure

Analysez d'abord la structure complète, sélectionnez des barres, puis **Transformer > Extraire la sélection dans un projet**. Le nouveau projet ne contient que ces barres, avec leurs charges, et retrouve les mêmes efforts ; l'écart mesuré s'affiche.
Les bords de la partie gardent les déplacements de la structure complète. Après une modification importante de la partie, revenez à la structure complète.

Si la structure peut bouger librement, l'analyse est refusée et le message nomme les points concernés. Dès que le modèle ou le catalogue change, l'analyse devient périmée et n'est plus imprimée.

## Vérifier les barres et les assemblages

Chaque contrôle montre son article, sa formule, ses valeurs et la combinaison la plus défavorable.

| État | Signification |
|---|---|
| Contrôles satisfaits | Tous les contrôles **réalisés** passent. Lisez aussi ce qui n'est pas traité |
| Non satisfait | Au moins un taux dépasse 1 |
| Incomplet | Un contrôle nécessaire n'est pas programmé, ou une donnée manque. Ne pas conclure |
| **Partiel** | Un taux vient d'une méthode hors norme (deux moments sur une platine ou un pied, plat ou gousset soudé sur l'âme d'un I, attaches proches, platine prolongée au droit d'un joint). **Fréquent** : 113 attaches sur 143 dans le petit hall d'exemple. Ce n'est pas une vérification : à justifier autrement |
| Impossible | Donnée manquante ou cas hors du domaine |

**Cornière de contreventement comprimée** : elle est calculée si elle va d'une barre à une autre, avec deux boulons au moins à chaque bout, **et si vous déclarez le maintien en rotation de ses bouts, avec sa justification** (**Vérification EC3 > Paramètres**, « Cornière, bouts tenus »). Sinon elle reste « Incomplet », sans taux.

**Défaut en arc** : une barre très comprimée et encastrée peut rester « Incomplet ». Écran **Structure**, **Options** : cochez « Second ordre » et « Défaut en arc », puis relancez l'analyse et la vérification. Le calcul est plus long. À défaut, maintenez-la mieux, renforcez-la, ou justifiez-la à part. Une cornière n'est pas traitée. Réduire la longueur de flambement saisie n'y change rien.

**Poutre de roulement** : dans **Vérification EC3 > Paramètres**, la case « Mz repris par la semelle supérieure seule » compte Mz deux fois. Laissez-la cochée. **Projet enregistré avant la 0.17.1 : contrôlez-la**, elle a pu être effacée.

**Longueur de flambement** : si vous ne la donnez pas, elle va d'un point tenu à l'autre : un appui, ou une barre qui empêche le mouvement. Une pièce dessinée en plusieurs morceaux compte donc en entier. Le logiciel calcule ensuite si l'ossature tient vraiment ces points. Sinon, il allonge la longueur et le dit : « l'ossature les laisse se déplacer ». Ajoutez alors un contreventement, ou passez au second ordre avec défaut d'aplomb. Une longueur que vous saisissez n'est jamais changée.

**Profilé en U** : dites où passent les charges (**Paramètres**, « Position des charges »). Un U chargé sur son âme ou sa semelle se tord, et le logiciel calcule cette torsion. Si vous déclarez la barre tenue, donnez la raison. Sans réponse, la barre est « Incomplet ».

**Tube** : sa fabrication, à chaud ou à froid, change sa résistance au flambement. Renseignez-la dans **Catalogues** ; à défaut, le cas le moins favorable est pris.

**Assemblages > Reprendre les rigidités** calcule la rigidité en rotation de chaque encastrement (EN 1993-1-8, 6.3), la compare aux limites « rigide » et « articulé », et la reprend dans l'analyse.
**Vérification EC3 > Créer les bracons** place un bracon à chaque maintien de semelle inférieure déclaré. Un maintien sans bracon rend l'arbalétrier « Incomplet ».

Un bout de barre sans assemblage défini est signalé « non vérifié ». Les dimensions proposées sont un point de départ.

## Fondations

1. **Sols** : recopiez le rapport géotechnique et donnez sa référence. Une valeur laissée vide n'est jamais supposée : les contrôles qui en dépendent restent « non vérifiés ». Si le rapport donne directement une résistance à l'ELU,
   saisissez-la ; elle remplace le calcul de portance.
2. Choisissez l'**approche** (2 ou 3) fixée par votre annexe nationale.
3. **Proposer pour tous les appuis** : profondeur, hauteur du fût, béton. Le logiciel cherche la plus petite semelle, son épaisseur, ses nappes et le ferraillage du fût, un type par famille de poteaux.
4. **Vérifier**, puis lisez chaque contrôle. **Modifier** change une cote ou une armature, **Redimensionner** relance la recherche.

L'ancrage des tiges reprend le béton de la fondation. Un fût étroit réduit beaucoup la résistance des tiges : regardez de nouveau l'écran **Assemblages**. Les plans 040 et suivants donnent l'implantation, le coffrage et le ferraillage de principe.

> Le sol réel décide. Faites confirmer les valeurs et le fond de fouille par un géotechnicien.

## Dessin 2D

Choisissez un outil, ou tapez son nom ou son raccourci. Le logiciel demande chaque point ou valeur sous le dessin.

| Saisie | Effet |
|---|---|
| `100;50` | Point de coordonnées 100 ; 50 |
| `@100;0` | 100 mm à droite du point précédent |
| `@100<45` | 100 mm à 45° |
| `100` | 100 mm vers le curseur |
| Entrée, clic droit | Terminer |
| Échap | Abandonner |
| F3, F7, F8 | Accrochage, grille, orthogonal |

L'échelle du plan règle la taille des textes et des cotes ; les objets sont toujours dessinés en vraie grandeur, en mm.

### Partir d'un DWG, d'un PDF, d'une photo ou d'un scan

Un **DWG** s'importe directement, sans autre logiciel. Les objets non repris sont listés. Contrôlez toujours une cote connue.

1. **Plans > Importer un plan**, puis **Convertir en dessin** avec l'échelle écrite sur le plan. Pour une image ou une page numérisée, cochez **Reconnaître les textes de l'image** si vous le souhaitez.
2. Dans **Dessin 2D**, prenez **Caler sur une cote** : cliquez les deux bouts d'une cote connue, tapez sa vraie longueur.
3. Mesurez une **autre** cote pour contrôler.

Un PDF tracé donne des lignes modifiables. Une photo ou un scan reste une image de fond, à redessiner. Verrouillez ensuite le calque FOND.

Les textes reconnus vont sur le calque « TEXTE RECONNU A VERIFIER ». Ce sont des lectures automatiques : un chiffre peut être faux. Comparez chacun à l'image. Aucun ne sert de cote dans un calcul.

## Lire un résultat de moteur

| Niveau | Signification |
|---|---|
| Calcul impossible | Donnée manquante, moteur indisponible ou unité incompatible. Aucun chiffre |
| Résultat non concluant | Hors du domaine de validité, ou contrôle non évalué. À ne pas utiliser |
| Calcul numérique effectué | Des valeurs, mais aucune vérification |
| Vérification structurelle effectuée | Les contrôles du moteur ont été faits |
| Vérification réglementaire effectuée | Tous les contrôles portent une référence normative |
| Résultat validé | Une personne l'a validé en son nom |

« Vérification effectuée » ne veut pas dire « satisfaite » : regardez l'état de chaque contrôle. Un résultat **périmé** ne correspond plus aux données actuelles. Le **mode essai** autorise les
moteurs non validés ; ses résultats sont marqués partout et ne peuvent pas être validés.

## Optimisation

**Structure entière** : choisissez les groupes de barres et les familles de profilés. À chaque étape, la structure complète est réanalysée et revérifiée. La proposition n'est appliquée que si vous
l'acceptez ; les assemblages sont alors à revoir. Ce n'est pas toujours le minimum absolu.

## Variantes

Plusieurs solutions pour le même projet, recalculées en entier.

1. **Ajouter** : changez seulement ce que la variante modifie (profilés, pieds de poteau et, pour un bâtiment à étages, travées, contreventements, planchers). Pour une autre géométrie, créez-la dans un autre projet, puis **Reprendre un autre projet**.
2. **Calculer**. Seules celles qui ne sont pas à jour sont refaites.
3. Lisez le tableau. « Non admissible » : une barre ne passe pas, ou αcr demande le second ordre. « Battue » : une autre variante fait au moins aussi bien partout.
4. **Poids des critères** donne une note selon vos priorités. **Prix** ajoute un coût, avec vos prix et leur origine.
5. **Retenir cette variante** remplace le modèle du projet. Le logiciel n'en choisit jamais une à votre place.

## Plaques

Calcul séparé d'une plaque rectangulaire, avec ouvertures, appuis et charges : flèche, moments, contraintes, voilement. Rien n'est repris de la structure ni enregistré dans le projet. Pour une tôle, un voile ou un plancher relié aux barres, voyez [Panneaux](#panneaux-reliés-aux-barres).

## Sauvegarder

- Une sauvegarde automatique est faite chaque jour, au premier démarrage. Les 15 dernières sont gardées.
- Elles sont sur le même disque : copiez-en régulièrement une sur une clé ou un autre disque (**Enregistrer une copie**).
- Sauvegardez vos moteurs à part (**Sauvegarder les moteurs**).
- **Restaurer** remplace toutes les données, après avoir sauvegardé l'état actuel.

## Mettre à jour ou désinstaller

Fermez le logiciel et lancez le nouvel installateur : projets, moteurs et sauvegardes sont conservés. **Après une mise à jour, tous les calculs sont à refaire et les visas tombent** : une version peut corriger une formule. L'écran Automatisation dit avec quelle version chaque étape a été faite. La désinstallation ne supprime pas non plus vos données, qui restent dans
`%LOCALAPPDATA%\CalculCharpentes`.

## En cas de problème

| Message | Que faire |
|---|---|
| La charge critique est dépassée | La structure flambe dans l'analyse : renforcez ou maintenez les barres citées |
| Seuil d'instabilité franchi | Grands déplacements : la structure a cédé à cette part de la charge, même si un équilibre existe ensuite. Maintenez ou renforcez la barre citée |
| Le pont basculerait | Le vent ou la charge soulève un galet, ou le ferait sous 0,9 fois le poids et 1,5 fois le vent. Vérifiez les données ; sinon le pont doit être ancré |
| Export de projet refusé | Le fichier est abîmé, modifié, ou vient d'une version plus récente |
| Une restauration avait été interrompue | Elle vient d'être terminée. L'état précédent reste dans la sauvegarde citée |
| Une restauration n'a pas pu être menée à bien | Vos données d'avant sont revenues. Recommencez la restauration |
| Charges générées par une version antérieure | Une règle a été corrigée depuis. Générez de nouveau la neige, le vent ou le séisme : les charges ne se refont pas seules, car vous avez pu les retoucher |
| Contrôles calculés satisfaits, vérification incomplète | Ce que le logiciel sait calculer passe, mais un contrôle reste à faire à part : il est nommé. Ce n'est pas une barre vérifiée |
| Vue solide indisponible | Le pilote graphique ne suffit pas. La vue filaire reste utilisable ; mettez le pilote à jour |
| Données non validées | Éléments structurels > Valider les données |
| Aucun moteur affecté | Moteurs de calcul > Matrice de routage |
| Seul un moteur validé peut être utilisé | Contrôlez puis validez le moteur, ou passez en mode essai |
| La définition a été modifiée | Le fichier du moteur a changé sur le disque : réintégrez le classeur |
| Cette sauvegarde contient des programmes | N'autorisez que ce que vous avez écrit, ou dont vous connaissez l'auteur |
| La base de données est endommagée | Restaurez une sauvegarde |

Pour contrôler l'installation, ouvrez une invite de commandes dans le dossier d'installation et lancez `CalculCharpentes.exe --essai rapport.txt`. Le test utilise des données fictives, dans un dossier
temporaire.
