# Guide utilisateur

## Installer

1. Copiez `CalculCharpentes-0.1.0-installation.exe` sur le PC (Windows 10 ou 11, 64 bits) et ouvrez-le.
2. Windows peut afficher « Windows a protégé votre ordinateur », car l'installateur n'a pas de signature payante. Cliquez sur
   **Informations complémentaires**, puis **Exécuter quand même**.
3. Suivez l'assistant. Aucun droit d'administrateur ni connexion Internet n'est nécessaire.

Au premier lancement, renseignez votre nom dans **Paramètres** : il signe les validations et l'historique.

## Ordre de travail

1. **Matériaux et profilés** : importez votre catalogue. « Modèle à compléter » donne un fichier aux bonnes colonnes.
2. **Moteurs de calcul** : intégrez vos classeurs ([procédure](INTEGRATION_LOCALE.md)) et complétez la matrice de routage.
3. **Projets** : créez le projet. Précisez si la structure est isostatique ou hyperstatique.
4. **Hypothèses** : retenez les normes, précisez leur édition, saisissez charges et coefficients avec leur origine.
5. **Plans** (facultatif) : importez un DXF, vérifiez l'unité, choisissez des barres, créez les éléments, validez le plan.
6. **Éléments structurels** : complétez, puis **validez les données**. Une modification annule cette validation.
7. **Résultats** : calculez, lisez la fiche, validez le résultat si vous en prenez la responsabilité.
8. **Rapports** : note de calcul PDF, Excel ou CSV.

## Lire un résultat

| Niveau | Signification |
|---|---|
| Calcul impossible | Donnée manquante, moteur indisponible ou unité incompatible. Aucun chiffre |
| Résultat non concluant | Hors du domaine de validité, ou contrôle non évalué. À ne pas utiliser |
| Calcul numérique effectué | Des valeurs, mais aucune vérification |
| Vérification structurelle effectuée | Les contrôles du moteur ont été faits. Lisez lesquels, et ce qui n'est pas traité |
| Vérification réglementaire effectuée | Tous les contrôles portent une référence normative |
| Résultat validé | Une personne l'a validé en son nom |

« Vérification effectuée » ne veut pas dire « satisfaite » : regardez l'état de chaque contrôle. Un résultat **périmé** ne correspond plus aux données ou au
moteur actuels ; il reste dans l'historique mais doit être recalculé.

Le **mode essai** autorise les moteurs non validés. Ses résultats sont marqués partout et ne peuvent pas être validés.

## Optimisation

Choisissez un élément et des profilés : chaque variante est recalculée par les moteurs, puis classée par masse. C'est une aide au choix. Le profilé
retenu doit être validé et recalculé dans **Éléments structurels**.

## Sauvegarder

- Une sauvegarde automatique est faite chaque jour, au premier démarrage. Les 15 dernières sont gardées.
- Elles sont sur le même disque : copiez-en régulièrement une sur une clé ou un autre disque (**Enregistrer une copie**).
- Sauvegardez vos moteurs à part (**Sauvegarder les moteurs**).
- **Restaurer** remplace toutes les données, après avoir sauvegardé l'état actuel.

## Mettre à jour ou désinstaller

Pour mettre à jour, fermez le logiciel et lancez le nouvel installateur : projets, moteurs et sauvegardes sont conservés. La désinstallation
ne supprime pas non plus vos données, qui restent dans `%LOCALAPPDATA%\CalculCharpentes`.

## En cas de problème

| Message | Que faire |
|---|---|
| Données non validées | Éléments structurels > Valider les données |
| Aucun moteur affecté | Moteurs de calcul > Matrice de routage |
| Seul un moteur validé peut être utilisé | Contrôlez puis validez le moteur, ou passez en mode essai |
| La définition a été modifiée | Le fichier du moteur a changé sur le disque : réintégrez le classeur |
| La base de données est endommagée | Restaurez une sauvegarde |

Pour contrôler l'installation, ouvrez une invite de commandes dans le dossier d'installation et lancez
`CalculCharpentes.exe --essai rapport.txt`. Le test utilise des données fictives, dans un dossier temporaire.
