# Revue avant fusion de la version 0.9.0 (25/12/2026)

Revue faite par l'auteur du code. Ce n'est pas une revue indépendante par un ingénieur structure, toujours nécessaire. Les défauts de la 0.2.0 sont dans [leur propre rapport](REVUE_0.2.0.md).

## Défauts trouvés et corrigés depuis la 0.2.1

| Défaut | Effet | Correction |
|---|---|---|
| Module de tracé exclu de l'exécutable Windows | Écrans de dessin et de plaques inutilisables une fois installés, alors que tous les essais passaient | Module livré. Le contrôle d'installation produit maintenant plans, dessin, vérifications et plaques |
| Image citée par un DXF reçu | Un chemin réseau écrit dans le fichier pouvait faire contacter un serveur inconnu | Seule une image rangée à côté du dessin est lue |
| Enregistrer une copie DXF | Le dessin ouvert se rattachait à la copie | Il reste rattaché à son fichier |
| Profilé soudé à semelles inégales dans un encastrement | La semelle inférieure était prise égale à la supérieure | Refusé |
| Voilement d'une plaque tendue | Calcul de plusieurs minutes sans résultat | Détecté avant calcul |
| Trusquinage des cornières | Coté depuis l'axe au lieu du bord | Coté depuis le bord réel |
| Cotes des dessins | Arrondies au millimètre entier | Décimale conservée |
| Travaux longs | Impossibles à arrêter | Bouton « Interrompre » |

## Risques restants

1. **Aucun ingénieur structure n'a relu les vérifications.** C'est le risque principal.
2. Excel, un vrai classeur, un vrai DWG et un PC de bureau n'ont jamais été essayés.
3. Barre soudée et éclissage : comparés à des calculs à la main, à aucun exemple publié.
4. Neige et vent : coefficients recoupés, mais aucun bâtiment complet publié comparé.
5. Les valeurs réglementaires sont celles recommandées au niveau européen. L'annexe nationale reste à choisir par l'utilisateur.
6. Un module local Python, C++ ou un classeur à macros s'exécute avec les droits de l'utilisateur. Le verrou réseau interne ne couvre pas les programmes externes.
