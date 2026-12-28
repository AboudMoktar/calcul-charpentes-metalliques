# Qualité du logiciel, grille ISO/IEC 25010:2023

**Aide à l'auto-évaluation. Ni certification, ni audit extérieur.** Les neuf caractéristiques sont celles de la norme ; les appréciations sont de l'auteur du logiciel.

| Caractéristique | Ce qui l'appuie | Ce qui manque | Appréciation |
|---|---|---|---|
| Adéquation fonctionnelle | [Bibliothèque de références](BIBLIOTHEQUE_REFERENCES.md), [état](ETAT.md) | Revue d'ingénieur, annexes nationales, quatre méthodes hors norme | Moyenne |
| Performance | [Mesures](PERFORMANCES.md) de 1 000 à 50 000 barres | PC sous Windows, second ordre à 50 000, assemblages en nombre | Bonne au premier ordre |
| Compatibilité | IFC, STEP, DXF relus par d'autres programmes | NC1 et DWG écrits, jamais relus par un tiers | Moyenne |
| Capacité d'interaction | Écrans pilotés par des essais, captures relues | Aucun essai avec des utilisateurs, aucun lecteur d'écran | Non démontrée |
| Fiabilité | Écriture d'un bloc, sauvegardes contrôlées, analyse interrompue sans trace, aucun processus oublié (D66) | Usage prolongé réel | Bonne en essai |
| Sécurité | Aucun réseau, programmes importés isolés et soumis à accord | Installateur non signé, dossier des moteurs non chiffré | Moyenne |
| Maintenabilité | Interface sans formule, essais par défaut corrigé, journal | Un seul auteur ; fonctions longues dans les assemblages | Bonne |
| Flexibilité | Installation, mise à jour et désinstallation essayées | Windows 10, Windows 11 Intel ou AMD | Partielle |
| Sûreté | Un contrôle manquant interdit « satisfait » ; résultats périmés effacés ; refus plutôt que résultat douteux | Preuve par un tiers que rien n'est oublié | Moyenne |
