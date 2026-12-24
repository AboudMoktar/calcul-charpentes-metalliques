# Guide utilisateur

## Installer

1. Copiez `CalculCharpentes-0.2.0-installation.exe` sur le PC (Windows 10 ou 11, 64 bits) et ouvrez-le.
2. Windows peut afficher « Windows a protégé votre ordinateur », car l'installateur n'a pas de signature payante. Cliquez sur
   **Informations complémentaires**, puis **Exécuter quand même**.
3. Suivez l'assistant. Aucun droit d'administrateur ni connexion Internet n'est nécessaire.

Au premier lancement, renseignez votre nom dans **Paramètres** : il signe les validations et l'historique.

## Ordre de travail

1. **Matériaux et profilés** : importez votre catalogue. « Modèle à compléter » donne un fichier aux bonnes colonnes.
2. **Moteurs de calcul** : créez vos moteurs, intégrez vos classeurs ([procédure](INTEGRATION_LOCALE.md)) et complétez la matrice de routage.
3. **Projets** : créez le projet. Précisez si la structure est isostatique ou hyperstatique.
4. **Hypothèses** : retenez les normes, précisez leur édition, saisissez charges et coefficients avec leur origine.
5. **Structure** : modélisez, chargez et analysez (voir ci-dessous), puis **Créer les éléments**.
6. **Plans** (facultatif) : importez un DXF, vérifiez l'unité, choisissez des barres, créez les éléments, validez le plan.
7. **Éléments structurels** : complétez, puis **validez les données**. Une modification annule cette validation.
8. **Résultats** : calculez, lisez la fiche, validez le résultat si vous en prenez la responsabilité.
9. **Rapports** : note de calcul PDF, Excel ou CSV.

## Modéliser une structure

Coordonnées en m, Z vers le haut, forces en kN, moments en kN.m.

1. **Générer** crée des portiques, une poutre continue ou une ferme. Sinon, ajoutez points et barres dans les onglets, ou cochez **Dessiner des barres** et cliquez dans une
   vue à plat (Face XZ, par exemple).
2. **Appuis** : choisissez des points, bouton **Appui**. **Liaisons** : double-cliquez une barre pour l'articuler ou l'encastrer.
3. Onglet **Cas** : créez G, Q, S… Cochez « poids propre » dans un seul cas.
4. Choisissez des barres (Ctrl pour plusieurs), puis **Charger**. Vers le bas : valeur négative. La neige se saisit « sur la longueur projetée », le vent en repère local.
5. Onglet **Combinaisons** : saisissez les coefficients de **votre** norme, avec leur origine. Le logiciel n'en propose aucun.
6. **Contrôler** signale les oublis, puis **Analyser** calcule. Choisissez la combinaison et le diagramme sous la vue.

Souris : molette pour zoomer, glisser pour tourner (vue 3D) ou déplacer, Maj + glisser pour déplacer en 3D. Ctrl+Z annule. Le modèle est enregistré tout seul ; chaque enregistrement est
une révision conservée.

Si la structure peut bouger librement, l'analyse est refusée et le message nomme les points concernés. Dès que le modèle ou le catalogue change, l'analyse devient périmée et ses
efforts ne sont plus affichés ni imprimés.

L'analyse donne des efforts et des déplacements. Elle **ne vérifie pas** la résistance, le flambement ni le déversement, et néglige les effets du second ordre.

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
