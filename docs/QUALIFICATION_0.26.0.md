# Qualification de la version 0.26.0

Mission du 01/01/2027, « transformation, fiabilisation et qualification professionnelle ». Référence : 0.25.1, branche `v6/qualification-0.25.1`, commit `822d49a`. Travail fait sur `v6/stabilite-profils-ouverts`. `main` et la 0.17.1 n'ont pas changé.

**Périmètre de cette version : priorités 1 et 2 de la mission** (audit, sécurité, solveurs, stabilité, charges, normes, puis limites critiques de la 0.25.1). Les priorités 3 à 7 ne sont pas commencées, sauf ce que les audits imposaient. Voir le [plan](#plan-dexécution).

## Comment c'est jugé

| Statut | Sens | Où on en est |
|---|---|---|
| A | Implémenté et essayé par les essais du projet | La plupart des fonctions |
| B | Comparé à une référence que le logiciel n'a pas produite : solution exacte, exemple publié, autre logiciel | Voir la [matrice](#matrice-de-couverture) |
| C | Vérifié sur le texte de la norme, preuve à l'appui | Presque rien : les textes officiels ne sont pas accessibles ici. Les articles viennent surtout de guides publics qui les citent ([matrice normative](MATRICE_NORMATIVE.md)) |
| D | Revu ou validé par un ingénieur indépendant | **Rien** |

**« Audit séparé » veut dire : un autre agent d'intelligence artificielle, avec des consignes de relecteur, sans avoir écrit le code ni vu le raisonnement de l'auteur. Ce n'est ni une revue par un ingénieur, ni un organisme indépendant.** Il a refait des calculs par ses propres moyens et a trouvé de vrais défauts ; il peut en avoir manqué.

## Diagnostic de la 0.25.1

Cinq relectures séparées de la 0.25.1, toutes conclues par « refusé en l'état ».

| Relecture | Ce qui a été contrôlé | Défauts |
|---|---|---|
| Barres, EN 1993-1-1 | 69 300 cas de classe de section, 1 465 barres contre l'annexe B, 1 869 cornières, exemples SCI P364 et JRC | 12, et des remarques |
| Charges et combinaisons | Neige et vent par intégration à la main, combinaisons énumérées à part, ponts, séisme | 12 |
| Assemblages, ancrages, fondations | Composants refaits à la main, 2 234 semelles | 16 |
| Architecture, données, sécurité | Empreintes, imports piégés, restauration coupée, horloge reculée | 9 principaux, et des remarques |
| Contrôle qualité de la 0.25.1 | Réductions, ponts, flexion-torsion, annonces de la documentation | 8 |

**Les relectures séparées de la 0.26.0 elle-même, avant livraison, ont de nouveau conclu « refusé en l'état »** : vingt défauts non sûrs de plus aux deux premières, cinq aux suivantes, et des refus à tort. Certains étaient d'anciens défauts corrigés à moitié ; d'autres venaient des corrections elles-mêmes. Ils sont dans le registre, marqués ◆. Le verdict de chacune est [en bas du registre](#relectures-de-la-0260).

Les exigences de la mission avaient désigné les mêmes zones : cornières, profilés en U, gauchissement, bifurcations, déversement, ponts roulants, φ3, maintiens.

## Registre des défauts

**Sens** : « non sûr » quand le logiciel pouvait dire qu'une pièce convient à tort. ◆ : trouvé par une relecture de la 0.26.0, avant livraison.

Les essais sont dans `tests/test_audit_0_26_0.py`, `test_torsion.py`, `test_grands_deplacements.py` et `test_ponts.py`. **Ce qu'ils prouvent, et ne prouvent pas.** Ceux des défauts ◆ ont été lancés sur le code d'avant leur correction (commits `6ff2891`, `4b7b38f`, `f67ff58` et `d0a4372`) : ils y échouent. N'ont pas d'essai propre, et ont seulement été rejoués avec les scripts des relecteurs : les phrases de la note, de l'écran de conception et de l'enchaînement sur les poutres de roulement ; un résultat de moteur ajouté après un visa ; le balayage des 114 claquages. Dans `test_audit_0_26_0.py`, sept essais réussissent déjà avec le code de la 0.25.1 : ils gardent une règle, ils ne prouvent pas une correction. Beaucoup d'autres y échouent faute de la fonction appelée, ce qui ne prouve pas non plus le défaut d'origine : celui-ci a été montré par les relecteurs.

### Barres

| Défaut | Sens | État |
|---|---|---|
| Plat fléchi dans son plan : déversement jamais vérifié, « Contrôles satisfaits » à 0,80 pour un moment cinq fois supérieur à Mcr | **Non sûr** | Corrigé |
| Cornière : flambement par flexion et torsion ignoré par BB.1.2, 68 cas sur 1 869 jusqu'à 7 % | **Non sûr** | Corrigé, comparé à des coques |
| Profilé en U chargé hors de son centre de cisaillement : une réserve, la torsion n'étant pas calculée | **Non sûr** | Corrigé : torsion et gauchissement calculés, ou barre « Incomplet » si la position des charges est inconnue |
| Torsion d'un profilé ouvert : contrainte uniforme seule, sans gauchissement | **Non sûr** | Corrigé |
| Effort normal, flexion et cisaillement ensemble (6.2.10) : N non réduit par le cisaillement | **Non sûr** | Corrigé |
| Pièce saisie en plusieurs barres : longueurs de flambement et de déversement prises barre par barre | **Non sûr** | Corrigé : longueur entre points tenus |
| ◆ **Points crus tenus.** Deux poteaux liés par une entretoise que rien d'autre ne tient : 0,57 au lieu de 1,30. Poteau encastré à tête libre portant un bras : 0,39 au lieu de 1,13. Arc sans maintien latéral : 0,31 pour un αcr de 0,18. Poutre à peine brisée, entretoise qui coulisse, appui dans l'autre direction, ressort mou : de même | **Non sûr** | Corrigé : la fixité des points est **calculée** ([méthode](VALIDATION_SOLVEUR.md#points-réellement-tenus)). Ncr retenu de 0 à 7 % sous la valeur exacte dans ces cas ; jamais au-dessus sur 2 176 ossatures tirées au hasard dont des points bougent |
| ◆ **La première correction des points tenus, refusée par la troisième relecture.** Au second ordre, un balancement cachait le flambement de deux poteaux liés (0,45 au lieu de 1,08) ; un défaut d'aplomb selon X dispensait de tout contrôle selon Y (0,46 au lieu de 1,06), ou de biais, des deux ; console sur un pied souple ; plus de 64 modes | **Non sûr** | Corrigé |
| ◆ **La seconde, de même.** Ncr formé du αcr d'une combinaison et de l'effort d'une autre : un refus à 1,05 devenait une acceptation à 0,92 quand on ajoutait deux combinaisons | **Non sûr** | Corrigé : un Ncr par combinaison |
| ◆ **Poteau peu chargé qui retient seul l'ossature** : au premier ordre, ses moments n'étaient pas amplifiés. 0,87 « satisfait », 3,78 au second ordre (αcr = 1,29) | **Non sûr** | Corrigé par l'auteur, **non relu** : efforts × 1/(1 - 1/αcr) si αcr ≥ 3 (5.2.2(5)B), sinon « Incomplet » |
| ◆ Le tri des combinaisons ignore l'Ncr propre à chacune : au pire -7 % sur un taux, 3 barres sur 3 418, aucun verdict changé | **Non sûr**, faible | **Ouvert** |
| ◆ Les mêmes : fermes courantes refusées (12,5 au lieu de 0,79) ; 28 poteaux sur 64 d'un immeuble contreventé « Incomplet » alors que la formule (5.2) donne 11,5 et plus | Refus à tort | Corrigé |
| **Poutres liées seulement entre elles** : longueur de déversement prise entre des pannes que rien ne tient. 0,97 « satisfait », pour un moment presque trois fois supérieur au moment critique de l'ensemble | **Non sûr** | Corrigé : « Incomplet », trouvé pendant la clôture |
| ◆ Cornière fléchie : contrainte prise au milieu de l'épaisseur, 12 à 16 % trop faible au pire. Régression de la 0.26.0 | **Non sûr** | Corrigé : aux sommets |
| ◆ Couple posé sur un profilé ouvert : partagé entre les appuis comme si le gauchissement était libre, 16 % de moins | **Non sûr** | Corrigé : le partage suit les bouts ; 0,904 contre 0,904 par une intégration à part |
| ◆ État « Partiel » absent de la conclusion de la note | Muet | Corrigé |
| Console : longueur de flambement et charge au bout libre | **Non sûr** | Corrigé |
| Tube de fabrication inconnue : courbe des tubes à chaud | **Non sûr** | Corrigé : courbe c |
| Semelles inégales : (6.30), courbe de déversement ; facteur kc hors de son domaine | **Non sûr** | Corrigé |
| Réduction αn appliquée aussi aux moments | **Non sûr** | Corrigé : effort normal seul |
| 6.3.3 pour une section à un seul axe de symétrie | — | **Non fait : « Incomplet »** |

### Charges et combinaisons

| Défaut | Sens | État |
|---|---|---|
| Neige et vent : bandes de toiture à un seul pas, faux pour des travées inégales | **Non sûr** | Corrigé |
| Cas liés en chaîne, groupes de ponts de plusieurs nefs, mélange d'états du séisme | **Non sûr** | Corrigé |
| (6.10a) avec charges permanentes favorables ; ◆ et quand bureaux et stockage forment une seule action | Incomplet | Corrigé |
| ◆ Façade sans tous ses poteaux, arbalétrier interrompu : vent 46,6 kN au lieu de 72,3, neige 124,8 au lieu de 153,6, sans un mot | **Non sûr** | Corrigé : les barres présentes se partagent toute la façade et toute la toiture, ou refus |
| ◆ Séisme avec deux ponts : au-delà de 48 situations, les positions n'étaient plus croisées, 153 kN au lieu de 210 | **Non sûr** | Corrigé : toutes, ou refus |
| ◆ Neige, vent et séisme posés par une version antérieure dont la règle a été corrigée | **Non sûr** | Corrigé : signalés au contrôle, au bilan et dans la note ; les hypothèses ne peuvent pas être visées |
| ◆ Combinaison modifiée ou ajoutée par l'utilisateur, effacée par une régénération | Données | Corrigé : gardée, renumérotée si besoin, et c'est dit |
| ◆ Glissement d'ensemble : les autres poussées horizontales manquaient, puis la recherche pas à pas manquait la pire (13 % au plus) | **Non sûr** | Corrigé : toutes les compositions sont essayées, tant qu'elles sont moins de 20 000 |
| Étages : orographie non transmise au vent | **Non sûr** | Corrigé |
| Masses du séisme : un pont compté plusieurs fois, ou absent | Variable | Corrigé |
| Réductions : calculées pour toutes les combinaisons ensemble ; poteau d'un seul tenant sur plusieurs étages | **Non sûr** | Corrigé ; poteau d'un seul tenant refusé, avec sa raison |
| Ponts : positions gardées alors que l'ossature avait changé | **Non sûr** | Corrigé : analyse bloquée |
| Poutre de roulement dite satisfaisante, pression des galets, fatigue et torsion en simple réserve | **Non sûr** | Corrigé : jamais satisfaisante ; torsion calculée si le rail est décrit |
| ◆ La même, encore dite satisfaisante par l'optimiseur, l'enchaînement, la conception et la note ; ou quand les galets sont posés sur des points, ou la poutre saisie en deux morceaux | **Non sûr** | Corrigé : « Contrôles calculés satisfaits, vérification incomplète », avec ce qui manque |
| ◆ Pont au bord du basculement accepté : 0,03 kN de reste en valeurs caractéristiques, 9 kN de soulèvement sous 0,9 fois le poids et 1,5 fois le vent | **Non sûr** | Corrigé : refusé |
| ◆ Rail décalé : côté choisi galet par galet, 15 % de couple en moins ; vent hors service sous 1,35 au lieu de 1,5 | **Non sûr** | Corrigé |

### Assemblages, ancrages, fondations

| Défaut | Sens | État |
|---|---|---|
| Panneau d'âme : β saisi moins sévère que les moments du modèle | **Non sûr** | Corrigé |
| Raidisseur compté du côté où il n'est pas ; panneau trop élancé accepté | **Non sûr** | Corrigé |
| Nœud en K : membrures concourantes ; ◆ écart minimal et largeur des barres du tableau 7.8 non contrôlés | **Non sûr** | Corrigé. Décalage des axes de plus de 0,25·h0 : « Incomplet », le moment n'est pas calculé |
| Poinçonnement : contour coupé par le bord de la semelle ; ◆ maille trop grosse (2,6 %), poteau de rive, et semelle trapue refusée à tort (1,67 au lieu de 0,29) | **Non sûr**, puis refus à tort | Corrigé. 333 semelles contre un calcul à part : 1,5 % en dessous au pire |
| Coefficient kj du béton, cordon d'âme du pied, gousset à deux plans, platine articulée étroite, limite de 20 % des tronçons épais | **Non sûr** | Corrigé |
| Tiges cisaillées dans un mortier épais : l'EN 1992-4 compte un bras de levier, l'EN 1993-1-8 non | **Non sûr selon la première** | **Bloqué** : « Partiel » au-delà de la valeur de l'EN 1992-4. Décision d'un ingénieur |
| Moment d'un pied de poteau : le tableau 6.7 donne jusqu'à 27 % de moins que l'exemple du JRC, suivi ici | **Non sûr selon le premier** | **Bloqué** : « Partiel » entre les deux valeurs. Décision d'un ingénieur |
| Rangée de boulons et âme comprimée au bout du poteau ; arrachement de bloc des semelles d’une éclisse | **Non sûr** | Corrigé |
| Platine articulée : le guide SCI P358 limite l'effort à 0,8·n·Fv,Rd, l'exemple du JRC non, l'EN 1993-1-8 n'en dit rien | Sources en désaccord | **Bloqué** : « Partiel » entre 0,8 et 1 |
| Profilé en U attaché par l'âme : le moment dû à l'excentricité n'était ni calculé ni dit | **Non sûr** | Corrigé : « Incomplet » |
| Pied de poteau : béton contrôlé avec l'effort tranchant réduit du frottement, que l'EN 1992-4 ne compte pas | **Non sûr** | Corrigé : tout l'effort, dès que les tiges en reprennent une part |
| Assemblage ou semelle contrôlé avec des efforts du premier ordre quand l'ossature flambe d'ensemble sous 10 | **Non sûr** | Corrigé : « Incomplet » |

### Données et sécurité

| Défaut | Effet | État |
|---|---|---|
| La version du logiciel n'entrait dans aucune empreinte | Après une mise à jour qui corrige un calcul, l'ancien résultat et son visa restaient « à jour » | Corrigé : tout est à refaire, et l'écran dit pourquoi |
| Profilé corrigé sous le même nom | αcr, combinaisons triées, maquette et plans gardaient l'ancienne valeur | Corrigé |
| Note et visa : désignation, normes, éléments hors de l'empreinte | Visa gardé sur une note changée | Corrigé |
| Import d'un projet | Un fichier piégé pouvait remplacer le modèle d'un autre projet ; nombre non fini, taille démesurée, format inconnu acceptés | Corrigé : refusés |
| ◆ Import : résultats d'analyse modifiés dans le fichier | Toutes les barres « satisfaites » | Corrigé : **une analyse importée est toujours à refaire**. Les résultats et validations de vos moteurs importés restent ceux du fichier : rien ne le prouve, et c'est écrit |
| ◆ Équipement corrigé sans régénérer ses charges, hypothèse changée, résultat de moteur après visa | Étapes « À jour », dossier « Visé » | Corrigé : l'analyse est périmée, les visas tombent |
| Restauration coupée en route ; ◆ fichiers pas encore sur le disque, ou retour en arrière refusé par Windows | Base vide ou dépareillée ; travail suivant effacé | Corrigé : chaque fichier est contrôlé avant de terminer, sinon l'état d'avant est remis ; l'état trouvé est sauvegardé d'abord. **Coupure simulée, jamais de vraie coupure de courant** |
| ◆ Écran Structure : modification non enregistrée jetée sans message | Travail perdu | Corrigé : dit, et « Annuler » la remet |
| Horloge du poste reculée | Nouvelle analyse toujours « périmée » | Corrigé : ordre d'enregistrement |
| Écran Structure ouvert pendant une restauration | L'ancien modèle écrasait le nouveau | Corrigé |
| Fichiers NC1, IFC et STEP sans révision | Un fichier périmé ne se distinguait pas d'un bon | Corrigé : révision, empreinte et version dans le fichier |
| Programmes que vous intégrez (Python, C++, Excel) | Ils tournent avec vos droits, sauf les exécutables, isolés sous Windows : [détail](SECURITE_DEPOT.md#programmes-que-vous-ajoutez) | **Ouvert**, annoncé |
| PySide6 6.8.3 : failles publiées CVE-2025-5455 et CVE-2025-3512 dans Qt | Étudiées : [sécurité](SECURITE_DEPOT.md#failles-connues-de-qt). Le code vulnérable est embarqué mais n'est pas appelé | **Ouvert**, exposition faible. Changer de version de Qt demande de refaire tous les essais d'interface |

### Stabilité en grands déplacements

| Défaut | Sens | État |
|---|---|---|
| ◆ Claquage sauté : poutre cintrée rendue, sans alerte, à 2,1 fois sa charge limite | **Non sûr** | Corrigé : 1 cas sur 114 passe encore sans blocage, avec l'alerte « peu de marge », contre 20. Limite d'OpenSees retrouvée à 2 % quelle que soit la charge |
| ◆ Deux parties sans lien : la seconde cachait le seuil franchi par la première, 29 cas sur 45 | **Non sûr** | Corrigé : les modes proches du plus faible sont suivis, de 3 à 24. Au-delà de 3 % d'excentricité, le seuil peut encore être annoncé trop haut, avec l'alerte |
| ◆ Plusieurs éléments presque identiques : pourcentage du seuil annoncé jusqu'à 6 % trop tôt, et nom d'une barre voisine, selon l'arrondi du poste. Le franchissement est bien détecté | Imprécis, côté sûr | **Ouvert** |
| ◆ Barre très déformée dès le départ : aucun seuil à annoncer | Muet | Dit : « se déplace de … m » |
| Poutre cintrée sans claquage en théorie, mais dont la rigidité tombe à moins de 10 % : bloquée | Refus à tort | **Ouvert**. Le message donne la rigidité restante |

### Relectures de la 0.26.0

Rapports non versés au dépôt : ce sont des documents de travail. Faites par des agents d'intelligence artificielle distincts de l'auteur, sans ingénieur.

| Relecture | Commit | Verdict |
|---|---|---|
| Données, charges, assemblages | `bd1529e` | Refusé : 10 défauts majeurs ou bloquants, 4 pertes de données, 3 refus à tort |
| Stabilité, torsion, ponts | `bd1529e` | Refusé : 8 défauts, 4 refus à tort |
| Corrections des deux précédentes | `f67ff58` | Refusé : une régression bloquante (fermes refusées à tort), 4 défauts non sûrs, 5 mineurs |
| Corrections de la troisième | `d0a4372` | Refusé pour les points tenus seulement : un défaut non sûr, un refus à tort, 3 mineurs. Le reste n'a plus montré de défaut majeur |
| Corrections de la quatrième | `a714737` | Refusé pour un seul point, non sûr : poteau peu chargé qui retient l'ossature. Trois mineurs |
| Corrections de la cinquième | Après `a714737` | **Non relues par un tiers.** Essais de l'auteur et tirages écrits par le relecteur, rejoués par l'auteur |

## Ce qui est nouveau dans la 0.26.0

| Sujet | Ce qui est fait | Preuve |
|---|---|---|
| Torsion avec gauchissement | Équation de Vlassov résolue exactement, quatre conditions de bout, contraintes en chaque point du profil, déversement avec torsion marqué « Partiel » | B : coques OpenSees, 7 cas, 6 % au plus ; exemples 1 et 4 du guide SCI P385 |
| Cornières | Flambement par flexion et torsion, déversement, parties efficaces | B : coques, 1,1 % |
| **Seuils d'instabilité** en grands déplacements | Rigidité restante suivie pas à pas ; seuil franchi dit même si un équilibre existe ensuite ; trois modes suivis ; bifurcation et point limite distingués ; échec du calcul dit comme tel | B : barre d'Euler (0,4 %), bielles, six bâtiments OpenSees (seuil 3 % sous le sien, à maillage égal) |
| Ponts roulants | Vent en service et hors service, épreuves, φ3 du constructeur, soulèvement d'un galet, torsion des rails et ses positions | A, et statique à la main |

Le détail : [solveur](VALIDATION_SOLVEUR.md), [charges industrielles](CHARGES_INDUSTRIELLES.md), [étude du gauchissement](ETUDE_GAUCHISSEMENT.md).

## Matrice de couverture

| Famille | Modélisation | Analyse | Vérification des barres | Assemblages | Fondations | Plans | Plus haut statut | Ce qui interdit de conclure |
|---|---|---|---|---|---|---|---|---|
| Hall à portiques en I ou H | Oui | Premier et second ordre | Oui | Oui, méthodes « Partiel » | Semelles | Oui | B | Revue d'un ingénieur ; annexe nationale |
| Hall à fermes | Oui | Oui | Cornières et tubes | Goussets, nœuds de tubes sans recouvrement | Semelles | Oui | B | Recouvrement, gousset comprimé |
| Bâtiment à étages, trames droites | Générateur | Oui | Oui | **Non créés** | **Non créées** | Ensemble | B | Assemblages, diaphragmes, vibrations |
| Hall avec pont roulant | Oui | Positions cherchées | **Toujours « Incomplet »** | Oui | Oui | Oui | A, B pour les positions | Fatigue, pression des galets |
| Racks, silos, escaliers, passerelles, pylônes | Barre par barre, sans générateur | Barres | Barres | Un par un | — | Génériques | A | Règles propres à ces ouvrages non programmées |
| Câbles et haubans | Oui | Grands déplacements | **Câbles non vérifiés** | Non | Non | — | B pour l'analyse | Résistance, vibrations |
| Structures en zone sismique | Oui | Forces latérales, modal | DCL seulement | — | — | — | B | Zones dissipatives, déplacements entre étages |
| Sections variables, profils à froid, mixte acier-béton, aluminium | — | — | — | — | — | — | Non couvert | Tout |

## Matrice de risques

Les risques permanents et leurs parades sont dans le [registre](REGISTRE_RISQUES.md). Ceux qui comptent le plus aujourd'hui :

| Risque | Gravité | Ce qui le réduit | Ce qui manque |
|---|---|---|---|
| Une erreur commune au code, aux essais et aux relectures, tous faits par une intelligence artificielle | Critique | Références extérieures, relectures séparées | **Un ingénieur** |
| Cinquante défauts trouvés en une relecture : il en reste probablement | Critique | Nouvelle relecture à chaque version | Campagne extérieure |
| Texte officiel des normes non lu sur plusieurs points (φ3, épreuves, excentrement du galet, EN 1993-6) | Majeure | Aucun coefficient inventé ; valeurs demandées | Accès aux textes |
| Poutre de roulement : fatigue et pression locale | Majeure | « Incomplet » | EN 1993-6 et EN 1993-1-9 |
| Assemblages : points ouverts ci-dessus | Majeure | Réserves affichées | Décision d'un ingénieur |
| Deuxième génération des Eurocodes | Modérée, croissante | Édition écrite partout | [Étude de migration](MIGRATION_EUROCODES_2026.md) |
| Dépôt public | Modérée | Aucun secret, aucun classeur | [Décision du propriétaire](PASSAGE_EN_PRIVE.md) |

## Plan d'exécution

Ordre imposé par les dépendances. Une phase n'est close que si ses critères sont remplis et qu'une relecture séparée n'y trouve plus de défaut non sûr.

| Priorité | Phases de la mission | Contenu | Critère de fin | État |
|---|---|---|---|---|
| P1 | 1, 2, 3, 5, 14 | Diagnostic, solveur et stabilité, charges, normes, sécurité | Défauts non sûrs corrigés ou bloqués ; seuils détectés ; empreintes complètes | **Programmé, non clos** : points ouverts ci-dessus, et dernière correction non relue |
| P2 | 2, 4, 5 | Cornières, U, gauchissement, bifurcations, ponts, φ3, maintiens | Comparaison indépendante, ou déclaration bloquée | **Programmé, non clos** : même raison ; fatigue et pression des galets bloquées |
| P3 | 1 | Modèle central : comparaison de deux révisions, historique lisible, éléments sans doublon | Un changement quelconque signale tout ce qu'il touche | À faire ; base en place |
| P4 | 6, 9 | Modélisation 2D et 3D, import, du plan au modèle proposé | Aucune section, liaison ou appui sans accord écrit de l'utilisateur | À faire |
| P5 | 7, 8 | Assemblages par famille, platines, ancrages, longrines, pieux | Tous les modes de ruine, ou « Incomplet » | À faire ; points ouverts d'abord |
| P6 | 9 | Plans, nomenclatures, NC1 | Essai sur une machine ou un logiciel d'atelier | À faire ; demande un atelier |
| P7 | 10, 12, 13 | Optimisation, interface, performances | Mesures publiées, essai sur des postes réels | À faire |
| P8 | 11 | Qualification complète | Ouvrages calculés par d'autres, revue signée | **Demande des personnes extérieures** |

## Décisions attendues du propriétaire

1. **Un ingénieur structure** pour les points « à trancher » et la revue.
2. **Les textes officiels** : EN 1991-3, EN 1993-6, EN 1993-1-9 d'abord.
3. **Le dépôt** : public ou privé.
4. **Un atelier** pour essayer un fichier NC1, et un poste Windows 10 ou 11 ordinaire.
5. **Les branches** : `main` contient toujours la 0.15.1 et ses défauts connus.
