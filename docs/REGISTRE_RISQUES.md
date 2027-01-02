# Registre des risques et des travaux restants

## Risques

| N° | Risque | Gravité | Probabilité | Ce qui le réduit | Ce qui manque |
|---|---|---|---|---|---|
| R1 | Même auteur pour le code, les essais et l'audit : une erreur de compréhension peut tout traverser | Critique | Moyenne | Références extérieures, double modélisation, essais publiés | **Revue par un ingénieur structure** |
| R2 | Un utilisateur prend « Contrôles satisfaits » pour une justification d'ouvrage | Critique | Moyenne | Mentions à l'écran et dans la note, bilan du projet | Formation, notice contractuelle |
| R3 | Méthodes hors norme : D22, D23, pied sous deux moments, platine prolongée | Majeure | Moyenne | État « Partiel » partout, depuis la 0.17.2 pour D22, D32 et la platine prolongée | Éléments finis d'un tiers : [protocole D23](protocole_d23/README.md) prêt |
| R4 | Annexe nationale non appliquée | Majeure | Forte si l'utilisateur l'oublie | Avertissement permanent | Annexes à intégrer, textes nécessaires |
| R5 | Formule (6.24) contestée | Majeure | Faible | Annoncée | Autre interaction, à documenter |
| R6 | Gauchissement et flambement par torsion absents de l'analyse | Modérée | Moyenne | Torsion avec gauchissement vérifiée barre par barre ; seuils d'instabilité détectés en grands déplacements (0.26.0) | Septième degré de liberté, [étude](ETUDE_GAUCHISSEMENT.md) |
| R7 | NC1 jamais essayé sur machine | Majeure pour l'atelier | Inconnue | Avertissement, [protocole](PROTOCOLE_ESSAIS_INDEPENDANTS.md) | Un atelier |
| R8 | Windows 10 et Windows 11 Intel ou AMD jamais essayés | Modérée | Faible | Windows Server 2025 (même famille) et Windows 11 ARM | Deux postes |
| R9 | Installateur non signé : alerte de Windows, substitution possible | Modérée | Moyenne | Empreinte SHA-256 publiée | Certificat de signature, payant : décision du propriétaire |
| R10 | Mémoire : 5,2 Go à 50 000 barres au premier ordre, environ 12 Go au second | Modérée | Forte à cette taille | Mesuré, annoncé | Autre factorisation |
| R11 | Dépendances sous LGPL : obligations en cas de vente. **`cadquery-ocp-proxy` 8.0.1.1.0 a été retirée par ses auteurs : « License fixes in newer release »** | Juridique | À étudier | Liste et textes livrés, bibliothèques séparées | Passer à la version suivante et refaire les essais ; avis d'un juriste |
| R13 | Le logiciel installé diffère du code essayé (D67) | Majeure | Réduite | Recette comparée au code à chaque essai ; auto-contrôle de l'installation | Rejouer toute la suite dans le logiciel installé |
| R12 | Un seul poste de sauvegarde | Modérée | Moyenne | Sauvegarde quotidienne, copie proposée | Copie extérieure par l'utilisateur |

| R14 | **`main` (0.15.1) garde D67, D69 et D70, et tous les défauts corrigés depuis** | Majeure | Certaine pour qui l'installe | Correctif 0.15.2 prêt pour D67 seul | Décision du propriétaire sur les deux branches |
| R15 | Le maintien des bouts d'une cornière est déclaré, non vérifié : une déclaration à tort rend le taux trop favorable | Majeure | Moyenne | Inconnu par défaut ; justification obligatoire, reprise dans la note | Relecture de chaque déclaration |
| R16 | Longueur « entre points tenus » du défaut en arc : interprétation de l'auteur | Modérée | Faible | Écrite dans la justification | Avis d'un ingénieur |

| R17 | **Cinq relectures séparées de la 0.25.1 ont trouvé une cinquantaine de défauts, et deux relectures de la 0.26.0 une vingtaine d'autres, dont beaucoup du côté non sûr** : d'autres restent probablement | Critique | Forte | [Registre](QUALIFICATION_0.26.0.md#registre-des-défauts), nouvelle relecture à chaque version | Ingénieur, ouvrages calculés par d'autres |
| R18 | Poutre de roulement : fatigue et pression des galets non calculées | Majeure | Certaine dès qu'il y a un pont | Jamais dite satisfaisante (0.26.0) | EN 1993-6 et EN 1993-1-9 |
| R19 | Assemblages : bras de levier des pieds, tiges à mortier épais, deux sources contradictoires | Majeure | Moyenne | État « Partiel » dans l'intervalle ; [points ouverts](QUALIFICATION_0.26.0.md#assemblages-ancrages-fondations) | Décision d'un ingénieur |
| R20 | Qt 6.8.3 : deux failles publiées (CVE-2025-5455, CVE-2025-3512) | Modérée | Faible : aucune page Web lue | Aucune connexion au réseau | Passer à une version corrigée et refaire les essais d'interface |
| R21 | Deuxième génération des Eurocodes : éditions 2006 retirées en mars 2028 au plus tard pour l'EN 1991-3 | Majeure à terme | Certaine | Édition écrite partout | [Étude](MIGRATION_EUROCODES_2026.md), textes |

## Travaux restants

| N° | Exigence | Cause | Risque | Dépend de | Étapes |
|---|---|---|---|---|---|
| T1 | Revue indépendante | Personne extérieure requise | Critique | Un ingénieur | [Protocole](PROTOCOLE_ESSAIS_INDEPENDANTS.md), fiches, corrections |
| T2 | D23 : rigidité et résistance fine | Pas d'exemple chiffré publié | Majeur | Un tiers et ses éléments finis | [Protocole](protocole_d23/README.md), 70 cas ; raideur Mz par composants ; relâcher la limite de torsion |
| T3 | D22, D32 : second modèle | Un seul modèle numérique | Majeur | Un tiers | Refaire six parois ailleurs |
| T4 | Tableau 7.13 | Texte officiel non lu | Majeur | Accès à la norme | Lire, corriger le domaine |
| T5 | Annexes nationales | Textes non disponibles | Majeur | Choix du pays, textes | Une annexe à la fois, valeurs citées |
| T6 | Défaut en arc : relire le choix des sens, traiter les cornières, l'employer dans la conception automatique | Programmé en 0.17.2, sur option | Modéré | — | Avis d'un ingénieur ; second cas de référence, dans l'espace |
| T7 | Cornière à un boulon | 6.2.9 avec excentricité | Modéré | — | N + M selon les axes principaux |
| T8 | Gauchissement dans l'analyse | Élément à 14 degrés de liberté, et continuité du gauchissement aux assemblages | Modéré | T1 | [Étude et critères](ETUDE_GAUCHISSEMENT.md) |
| T9 | Sections variables, plasticité, contact, grandes rotations, temporel, coques couplées | Non développés | — | T1, T8 | Un par un, avec validation |
| T10 | Second ordre au-delà de 25 000 barres | Mémoire : environ 12 Go à 50 000 barres | Performance | — | Condenser les nœuds intermédiaires des barres ; ordre d'élimination par dissection ; diagonale de la factorisation sans copie |
| T11 | Assemblages des structures à plusieurs niveaux | La conception automatique ne connaît que les halls | Fonctionnel | — | Attribution automatique poutre-poteau par rôle |
| T12 | Windows 10, Windows 11 Intel ou AMD, Excel réel | Aucun poste d'essai | Modéré | Un poste | `--essai`, puis le protocole |
| T13 | Signature | Certificat payant | Modéré | Décision du propriétaire | Achat, `signtool` dans la construction |
| T14 | NC1 et DWG relus par un tiers | Aucun outil autorisé ici | Majeur pour l'atelier | Un atelier, ODA | Protocole NC1 |
| T15 | Trois soudures de faîtage d'EXEMPLE-3 | Type d'assemblage absent | Annoncé | — | Soudure bout à bout à pleine pénétration, 4.7.1 |
