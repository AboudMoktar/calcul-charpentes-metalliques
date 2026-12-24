# Feuille de route

Chaque version laisse un logiciel installable et testé. Une fonction n'est cochée « faite » que si elle est testée.

| Phase | Contenu | Version | État |
|---|---|---|---|
| 0 Audit | [AUDIT_V3.md](AUDIT_V3.md) | 0.2.0 | Fait |
| 1 Architecture | [ARCHITECTURE.md](ARCHITECTURE.md), licences | 0.2.0 | Fait |
| 2 Socle Windows | Projets, base, sauvegardes, installateur | 0.1.0 | Fait |
| 9 Bibliothèque de moteurs | Nombre illimité, intégration locale | 0.2.0 | Fait. Reste : exécution par Excel ou LibreOffice (méthode A) |
| 5 Modèle structurel | Points, barres, liaisons, appuis, contrôles | 0.2.0 | Fait. Reste : excentricités |
| 6 Analyse | Linéaire statique 2D et 3D | 0.2.0 | Fait. Reste : second ordre, modal, plaques |
| 12 (cahier) Charges | Cas, charges ponctuelles et réparties, poids propre, combinaisons saisies | 0.2.0 | Fait. Reste : charges surfaciques, génération de combinaisons, vent et neige |
| 3 CAO 2D | Dessin, accrochages, calques, cotations, export DXF | 0.3.0 | À faire |
| 4 Modélisation 3D | Solides paramétriques, Open CASCADE et VTK | 0.4.0 | À faire. Vue filaire disponible |
| 7 BIM | Import et export IFC | 0.5.0 | Partiel |
| 8 Normes | Sections, traction, compression, flexion, cisaillement, flambement, déversement | 0.6.0 | À faire. Exige les textes de norme applicables et une relecture d'ingénieur |
| 10 Optimisation, assemblages | Contraintes multiples, assemblages paramétriques | 0.7.0 | Partiel (comparaison de profilés) |
| 11 Documentation | Plans, nomenclatures, notes de calcul | 0.8.0 | Partiel (note de calcul, métré) |
| 12 Livraison | Essais sur poste réel, signature | 1.0.0 | À faire |

**Ordre retenu.** Le modèle structurel et l'analyse passent avant la CAO 2D : la CAO, la 3D, les normes et les assemblages en dépendent, et ce noyau peut être vérifié
par des solutions connues. La phase 9 passe en premier car la limite de 17 moteurs touchait la base de données.
