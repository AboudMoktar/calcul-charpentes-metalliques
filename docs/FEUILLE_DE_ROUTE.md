# Feuille de route

| Phase du cahier des charges | État | Version |
|---|---|---|
| 0 Audit | [Fait](AUDIT_V3.md) | 0.2.0 |
| 1 Architecture, licences | [Fait](ARCHITECTURE.md) | 0.2.0 |
| 2 Socle Windows | Fait | 0.1.0 |
| 3 CAO 2D | Fait | 0.9.0 |
| 4 Modélisation 3D | Fait | 0.9.0 |
| 5 Modèle structurel | Fait | 0.2.0, excentricités en 0.9.0 |
| 6 Analyse et éléments finis | Fait. Plaques calculées à part, non couplées aux barres | 0.9.0 |
| 7 BIM et échanges | Fait. DWG direct et textes reconnus en 0.10.0 | 0.10.0 |
| 8 Normes et dimensionnement | Eurocodes 0, 1 et 3 dans le domaine décrit, annexe nationale réglable. CM66 et NV65 non réalisés | 0.10.0 |
| 9 Bibliothèque de moteurs | Fait | 0.2.0, exécution par tableur en 0.9.0 |
| 10 Optimisation et assemblages | Fait dans le domaine décrit | 0.10.0 |
| Extension : conception automatique | Fait dans le domaine décrit | 0.10.0 |
| 11 Documentation | Fait | 0.10.0 |
| 12 Livraison | Installateur essayé sur Windows Server 2025 et Windows 11. Reste : Windows 10, signature | 0.10.0 |

Le détail et les limites sont dans [l'état des fonctionnalités](ETAT.md).

## Vers la 1.0.0

1. Essai de l'installateur sur votre PC, avec Excel.
2. Intégration d'un premier classeur par son propriétaire, et contrôle de concordance.
3. Relecture des vérifications par un ingénieur structure, sur des projets déjà calculés par ailleurs.
4. Choix des annexes nationales applicables.

## Ensuite, selon le besoin

Règles CM66 et NV65 si leur texte est fourni ; fatigue des poutres de roulement ; ancrages dans le béton ; jarrets ; gousset fendu dans un tube ; séisme ; feu ; plaques couplées aux barres.
