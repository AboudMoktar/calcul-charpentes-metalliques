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

Cinq relectures séparées, toutes conclues par « refusé en l'état ».

| Relecture | Ce qui a été contrôlé | Défauts |
|---|---|---|
| Barres, EN 1993-1-1 | 69 300 cas de classe de section, 1 465 barres contre l'annexe B, 1 869 cornières, exemples SCI P364 et JRC | 12, et des remarques |
| Charges et combinaisons | Neige et vent par intégration à la main, combinaisons énumérées à part, ponts, séisme | 12 |
| Assemblages, ancrages, fondations | Composants refaits à la main, 2 234 semelles | 16 |
| Architecture, données, sécurité | Empreintes, imports piégés, restauration coupée, horloge reculée | 9 principaux, et des remarques |
| Contrôle qualité de la 0.25.1 | Réductions, ponts, flexion-torsion, annonces de la documentation | 8 |

Les exigences de la mission avaient désigné les mêmes zones : cornières, profilés en U, gauchissement, bifurcations, déversement, ponts roulants, φ3, maintiens.

## Registre des défauts

**Sens** : « non sûr » quand le logiciel pouvait dire qu'une pièce convient à tort. Chaque correction a un essai qui échouait avant elle, dans `tests/test_audit_0_26_0.py`, `test_torsion.py`, `test_grands_deplacements.py` ou `test_ponts.py`.

### Barres

| Défaut | Sens | État |
|---|---|---|
| Plat fléchi dans son plan : déversement jamais vérifié, « Contrôles satisfaits » à 0,80 pour un moment cinq fois supérieur à Mcr | **Non sûr** | Corrigé |
| Cornière : flambement par flexion et torsion ignoré par BB.1.2, 68 cas sur 1 869 jusqu'à 7 % | **Non sûr** | Corrigé, comparé à des coques |
| Profilé en U chargé hors de son centre de cisaillement : une réserve, la torsion n'étant pas calculée | **Non sûr** | Corrigé : torsion et gauchissement calculés, ou barre « Incomplet » si la position des charges est inconnue |
| Torsion d'un profilé ouvert : contrainte uniforme seule, sans gauchissement | **Non sûr** | Corrigé |
| Effort normal, flexion et cisaillement ensemble (6.2.10) : N non réduit par le cisaillement | **Non sûr** | Corrigé |
| Pièce saisie en plusieurs barres : longueurs de flambement et de déversement prises barre par barre | **Non sûr** | Corrigé : longueur entre points réellement tenus |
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
| (6.10a) avec charges permanentes favorables | Incomplet | Corrigé |
| Étages : orographie non transmise au vent | **Non sûr** | Corrigé |
| Masses du séisme : un pont compté plusieurs fois, ou absent | Variable | Corrigé |
| Réductions : calculées pour toutes les combinaisons ensemble ; poteau d'un seul tenant sur plusieurs étages | **Non sûr** | Corrigé ; poteau d'un seul tenant refusé, avec sa raison |
| Ponts : positions gardées alors que l'ossature avait changé | **Non sûr** | Corrigé : analyse bloquée |
| Poutre de roulement dite satisfaisante, pression des galets, fatigue et torsion en simple réserve | **Non sûr** | Corrigé : jamais satisfaisante ; torsion calculée si le rail est décrit |

### Assemblages, ancrages, fondations

| Défaut | Sens | État |
|---|---|---|
| Panneau d'âme : β saisi moins sévère que les moments du modèle | **Non sûr** | Corrigé |
| Raidisseur compté du côté où il n'est pas ; panneau trop élancé accepté | **Non sûr** | Corrigé |
| Nœud en K : membrures concourantes | **Non sûr** | Corrigé |
| Poinçonnement : contour coupé par le bord de la semelle | **Non sûr** | Corrigé. Reste 4 semelles sur 2 234 où le calcul séparé donne 1,005 à 1,006 pour 0,86 à 0,96 ici |
| Coefficient kj du béton, cordon d'âme du pied, gousset à deux plans, platine articulée étroite, limite de 20 % des tronçons épais | **Non sûr** | Corrigé |
| Tiges cisaillées dans un mortier épais : l'EN 1992-4 compte un bras de levier, l'EN 1993-1-8 non | **Non sûr selon la première** | **Bloqué** : « Partiel » au-delà de la valeur de l'EN 1992-4. Décision d'un ingénieur |
| Moment d'un pied de poteau : le tableau 6.7 donne jusqu'à 27 % de moins que l'exemple du JRC, suivi ici | **Non sûr selon le premier** | **Bloqué** : « Partiel » entre les deux valeurs. Décision d'un ingénieur |
| Rangée de boulons et âme comprimée au bout du poteau ; arrachement de bloc des semelles d’une éclisse | **Non sûr** | Corrigé |
| Joint de 0,8·n·Fv,Rd, excentricité d'un U attaché par l'âme, frottement déduit avant le béton | Soupçonné | **Ouvert, à instruire** |

### Données et sécurité

| Défaut | Effet | État |
|---|---|---|
| La version du logiciel n'entrait dans aucune empreinte | Après une mise à jour qui corrige un calcul, l'ancien résultat et son visa restaient « à jour » | Corrigé : tout est à refaire, et l'écran dit pourquoi |
| Profilé corrigé sous le même nom | αcr, combinaisons triées, maquette et plans gardaient l'ancienne valeur | Corrigé |
| Note et visa : désignation, normes, éléments hors de l'empreinte | Visa gardé sur une note changée | Corrigé |
| Import d'un projet | Un fichier piégé pouvait remplacer le modèle d'un autre projet ; nombre non fini, taille démesurée, format inconnu acceptés | Corrigé : refusés |
| Restauration coupée en route | Base vide ou dépareillée au démarrage suivant | Corrigé : reprise et annoncée. Essayée à chacune de ses quatre étapes |
| Horloge du poste reculée | Nouvelle analyse toujours « périmée » | Corrigé : ordre d'enregistrement |
| Écran Structure ouvert pendant une restauration | L'ancien modèle écrasait le nouveau | Corrigé |
| Fichiers NC1, IFC et STEP sans révision | Un fichier périmé ne se distinguait pas d'un bon | Corrigé : révision, empreinte et version dans le fichier |
| Programmes que vous intégrez (Python, C++, Excel) | Ils tournent avec vos droits | **Ouvert**, annoncé |
| PySide6 6.8.3 : failles publiées CVE-2025-5455 et CVE-2025-3512 dans Qt | Le logiciel ne lit ni page Web, ni adresse extérieure. Portée réelle non étudiée | **Ouvert** : changer de version de Qt demande de refaire tous les essais d'interface |

## Ce qui est nouveau dans la 0.26.0

| Sujet | Ce qui est fait | Preuve |
|---|---|---|
| Torsion avec gauchissement | Équation de Vlassov résolue exactement, quatre conditions de bout, contraintes en chaque point du profil, déversement avec torsion marqué « Partiel » | B : coques OpenSees, 7 cas, 6 % au plus ; exemples 1 et 4 du guide SCI P385 |
| Cornières | Flambement par flexion et torsion, déversement, parties efficaces | B : coques, 1,1 % |
| **Seuils d'instabilité** en grands déplacements | Rigidité restante suivie pas à pas ; seuil franchi dit même si un équilibre existe ensuite ; bifurcation et point limite distingués ; échec du calcul dit comme tel | B : barre d'Euler (0,4 %), bielles, six bâtiments OpenSees (seuil 3 % sous le sien, à maillage égal) |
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
| P1 | 1, 2, 3, 5, 14 | Diagnostic, solveur et stabilité, charges, normes, sécurité | Défauts non sûrs corrigés ou bloqués ; seuils détectés ; empreintes complètes | **Fait, sauf points ouverts ci-dessus** |
| P2 | 2, 4, 5 | Cornières, U, gauchissement, bifurcations, ponts, φ3, maintiens | Comparaison indépendante, ou déclaration bloquée | **Fait** ; fatigue et pression des galets bloquées |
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
