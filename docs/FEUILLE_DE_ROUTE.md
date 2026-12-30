# Feuille de route

| Phase du cahier des charges | État | Version |
|---|---|---|
| 0 Audit | [Fait](AUDIT_V3.md) | 0.2.0 |
| 1 Architecture, licences | [Fait](ARCHITECTURE.md) | 0.2.0 |
| 2 Socle Windows | Fait | 0.1.0 |
| 3 CAO 2D | Fait | 0.9.0 |
| 4 Modélisation 3D | Fait | 0.9.0 |
| 5 Modèle structurel | Fait | 0.2.0, excentricités en 0.9.0 |
| 6 Analyse et éléments finis | Fait. Plaques calculées à part, et panneaux couplés aux barres depuis la 0.20.0 | 0.9.0 |
| 7 BIM et échanges | Fait. DWG direct et textes reconnus en 0.10.0 | 0.10.0 |
| 8 Normes et dimensionnement | Eurocodes 0, 1 et 3 dans le domaine décrit, annexe nationale réglable. CM66 et NV65 non réalisés | 0.10.0 |
| 9 Bibliothèque de moteurs | Fait | 0.2.0, exécution par tableur en 0.9.0 |
| 10 Optimisation et assemblages | Fait dans le domaine décrit | 0.10.0 |
| Extension : conception automatique | Fait dans le domaine décrit | 0.10.0 |
| 11 Documentation | Fait | 0.10.0 |
| 12 Livraison | Installateur essayé sur Windows Server 2025 et Windows 11. Reste : Windows 10, signature | 0.10.0 |

Le détail et les limites sont dans [l'état des fonctionnalités](ETAT.md).

## Programme « logiciel professionnel d'ingénierie », par ordre de dépendance

| Étape | État |
|---|---|
| Défauts D1 à D10, règle de qualification | Fait en 0.11.0, [registre](REGISTRE_CORRECTIONS.md) |
| Solveur : effort tranchant, appuis élastiques, tassements, semi-rigide | Fait en 0.11.0 |
| Ancrages dans le béton | Fait en 0.11.0 pour les tiges à tête |
| Fabrication NC1 | Commencé en 0.11.0 |
| Raideur des assemblages par la méthode des composants (6.3), reprise dans l'analyse | Fait en 0.12.0 pour les assemblages par platine, soudés et les pieds |
| Bracons, semelles et massifs de fondation | Fait en 0.12.0 |
| Isolement des programmes externes | Fait en 0.12.0 |
| Disposition des pièces aux nœuds : croix décalées, goussets et plats (D21) | Fait en 0.13.0 |
| Poutre au vent maillée sur les pannes, lisses posées sur les poteaux, nœuds de ferme avec écart | Fait en 0.14.0 |
| Âme sous un plat comparée à OpenSees, pieds sous deux moments, coupe en V, bracons complets, jeux de montage, NC1 de toutes les pièces | Fait en 0.15.0 |
| Coupe en V du montant de faîtage ; pied de poteau sous Mz ; tête du bardage | Fait en 0.15.0 |
| Audit contradictoire, exports relus pièce par pièce | Fait en 0.16.0 |
| Grandes structures jusqu'à 50 000 barres, double modélisation, dossier du bureau d'études | Fait en 0.17.0 |
| **Revue par un ingénieur indépendant** | **À faire en premier**, voir le [registre des risques et travaux restants](REGISTRE_RISQUES.md) |
| Pannes posées sur les arbalétriers, en option : demande la torsion de l'arbalétrier et des raidisseurs | À étudier |
| Jarrets, efforts de stabilisation des butons de membrure inférieure, longrines | À faire |
| Gauchissement (septième degré de liberté), sections variables | À faire |
| Plaques et coques couplées aux barres | Panneaux plans au premier ordre depuis la 0.20.0 ; coques courbes, second ordre et voilement : à faire |
| Séisme par forces latérales, structures peu dissipatives | Fait en 0.12.0 |
| Zones dissipatives, plasticité, grandes rotations, incendie, fatigue | À faire |
| Autres familles d'ouvrages, autres codes (AISC, CSA…), sous réserve de disposer des textes | À faire |

## Vers la 1.0.0

1. Essai de l'installateur sur votre PC, avec Excel.
2. Intégration d'un premier classeur par son propriétaire, et contrôle de concordance.
3. Relecture des vérifications par un ingénieur structure, sur des projets déjà calculés par ailleurs.
4. Choix des annexes nationales applicables.

## Ensuite, selon le besoin

Règles CM66 et NV65 si leur texte est fourni ; fatigue des poutres de roulement  ; gousset fendu dans un tube ; feu.
