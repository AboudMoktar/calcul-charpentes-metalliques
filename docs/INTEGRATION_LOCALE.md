# Intégrer un classeur Excel sur votre poste

Rien n'est envoyé. L'application lit le classeur sur votre ordinateur, en lecture seule, et bloque elle-même toute connexion réseau.
Le fichier d'origine n'est ni modifié ni copié.

**Ne transmettez jamais** un classeur, une formule, une fiche technique, une capture de formules ou un fichier du dossier `moteurs`,
y compris pour demander de l'aide. Si un point bloque, le nom de la fonction Excel signalée suffit (par exemple « fonction LET »).

## 1. Préparer le classeur

1. Ouvrez-le dans Excel, vérifiez que les résultats sont justes, enregistrez-le, fermez-le.
2. S'il est en `.xls` ou `.xlsb`, enregistrez une copie en `.xlsx`.
3. Préparez au moins **deux copies** avec d'autres données d'entrée, enregistrées par Excel. Changez seulement les cellules de saisie.
   Prévoyez des cas courants, des cas limites et un cas non satisfait. Trois cas différents sont le minimum exigé, davantage est préférable.

## 2. Intégrer

Écran **Moteurs de calcul** : cliquez sur **Nouveau moteur** pour créer un emplacement. Son identifiant (M0001, M0002…) est attribué
automatiquement et jamais réutilisé ; leur nombre n'est pas limité. Choisissez-le, puis **Intégrer un classeur**.

| Étape | Ce que vous faites |
|---|---|
| Classeur | Vous choisissez le fichier. L'application liste feuilles, formules, fonctions et points bloquants. |
| Entrées | Vous cochez les cellules à renseigner, avec unité, limites et **liaison** (voir plus bas). |
| Sorties | Vous cochez les résultats, taux de travail et vérifications. |
| Identité et limites | Nom, normes, domaine de validité et **vérifications non traitées**. |

Une cellule d'entrée non cochée garde sa valeur actuelle et devient une **constante** du moteur. Contrôlez ce point avec soin.
« Enregistrer le brouillon et fermer » permet de reprendre plus tard ; l'emplacement affiche alors « Préparé ».

### Liaisons

| Liaison | Valeur utilisée |
|---|---|
| vide | Saisie sur chaque élément (bouton « Données des moteurs ») |
| `element.longueur` | Longueur de l'élément |
| `profil.Iy`, `profil.A`… | Caractéristique du profilé dans le catalogue |
| `materiau.fy`, `materiau.E`… | Caractéristique du matériau |
| `hypothese.CODE` ou `charge.CODE` | Hypothèse du projet portant ce code |
| `moteur.M0003.sortie.CODE` | Résultat d'un autre moteur, calculé avant automatiquement |
| `analyse.My_abs`, `analyse.N_min`… | Effort enveloppe ELU ou flèche ELS de la barre, repris de l'analyse de structure |

Les valeurs `analyse.…` d'un même élément sont des enveloppes : elles peuvent venir de combinaisons différentes. Pour un moteur qui combine N et M, vérifiez que
cette simultanéité prudente convient.

Les unités sont converties : si le classeur attend des cm⁴, déclarez `cm4`. En charpente, `ml` est lu comme « mètre linéaire ».

### Taux et vérifications

- **Taux de travail** : indiquez le seuil admis (1 ou 100 selon votre classeur). Le logiciel n'en suppose aucun.
- **Vérification** : indiquez la réponse du classeur qui signifie « satisfait » (OK, VRAI…) et celle qui signifie « non satisfait ». Toute autre
  réponse rend le résultat non concluant.
- **Portée réglementaire** : l'article de norme est obligatoire.

## 3. Contrôler la concordance

1. **Ajouter des cas Excel** : choisissez vos copies. L'application refuse une copie dont une autre cellule que les entrées a changé.
2. **Contrôler la concordance** : elle recalcule chaque cas et compare **toutes** les cellules utiles, valeurs intermédiaires comprises, avec
   celles d'Excel. L'écart relatif admis est de 0,01 % ; les textes et statuts doivent être identiques.

En cas d'écart, le tableau montre la première cellule en cause. Tant qu'il en reste un, la validation est refusée.

## 4. Valider

**Valider** demande un nom et un fondement. La concordance prouve que le logiciel reproduit votre classeur ; elle ne prouve pas la conformité
réglementaire. Prévoyez la revue d'un ingénieur structure qualifié avant tout usage réel.

| Statut | Signification |
|---|---|
| En attente d'intégration | Emplacement vide, aucun résultat possible |
| Préparé | Intégration commencée |
| Intégré | Formules reprises, pas encore comparées. Mode essai seulement |
| En validation | Comparaison faite, validation attendue. Mode essai seulement |
| Validé | Utilisable en production |
| Suspendu | Écarté volontairement |
| Obsolète | Remplacé ou abandonné, conservé pour l'historique |
| En erreur | Définition absente ou modifiée sur le disque |

## 5. Dire quand utiliser le moteur

Onglet **Matrice de routage** : associez le moteur aux éléments concernés (nature, fonction, famille, sollicitation, configuration, norme).
Sans règle, le moteur n'est jamais appelé.

## 6. Mettre à jour un classeur

**Mettre à jour** crée une nouvelle version. Les réglages sont repris, l'ancienne version et ses résultats sont conservés, et la nouvelle doit être
contrôlée et validée de nouveau.

## Cas particuliers

| Situation | Solution |
|---|---|
| Fonction non prise en charge | Choisissez l'exécution par le tableur (méthode A), ou remplacez la fonction dans une copie du classeur |
| Macros VBA | Jamais lues. La méthode A avec Excel peut les laisser agir, si vous l'acceptez. Sinon, menu **Plus > Module local** : le calcul s'écrit sur votre poste en Python, en C++ ([interface](moteur_local.h)) ou sous forme de programme |
| `AUJOURDHUI`, `MAINTENANT`, `ALEA` | Refusées : le résultat changerait d'un jour à l'autre |
| Calcul itératif, lien vers un autre classeur, table de données | Refusés, à remplacer par un calcul direct dans une copie |
| Mot de passe d'ouverture | Retirez-le sur une copie locale |

## Où sont vos formules

Dans `%LOCALAPPDATA%\CalculCharpentes\moteurs`, et nulle part ailleurs. Elles sont exclues des sauvegardes courantes, des exports de projet, des
rapports et du journal. Leur sauvegarde se fait à part : écran **Sauvegardes > Sauvegarder les moteurs**. Ce dossier **n'est pas chiffré** : protégez
la session Windows et, si possible, le disque (BitLocker).

## Deux méthodes

| | A : faire calculer Excel ou LibreOffice | B : reprendre les formules |
|---|---|---|
| Principe | Le logiciel écrit vos entrées dans une copie du classeur, la fait recalculer par le tableur installé sur le poste, et relit les résultats | Le logiciel lit les formules et les calcule lui-même |
| Avantages | Toutes les fonctions | Rapide, sans Excel, traçable cellule par cellule |
| Limites | Tableur obligatoire, plus lent, dépend de sa version | 124 fonctions reconnues, pas de macros |
| Macros | Désactivées par défaut. Avec Excel, vous pouvez les autoriser : elles agissent alors avec vos droits, réseau compris | Jamais |
| État | Essayée avec LibreOffice. **Avec Excel, elle n'a pas pu l'être** : commencez par un classeur simple | Essayée sur plus de 180 formules, comparées à LibreOffice |

Le choix se fait dans l'assistant, à l'étape « Classeur ». Le classeur d'origine n'est jamais modifié. Avec la méthode A, une copie du classeur est gardée dans le dossier `moteurs`, sur votre poste.

Aucune des deux n'est une conversion automatique garantie : c'est le contrôle de concordance, sur vos propres cas, qui dit si un classeur est correctement repris. La validation suit les mêmes règles
dans les deux cas.
