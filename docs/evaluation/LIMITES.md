# Limites techniques et normatives

À lire avant tout essai. Version 0.17.1 candidate.

> **Interdit** : dimensionner un ouvrage réel, ou fabriquer, sur la foi de ce logiciel. « Usage autorisé » veut dire ici : **dans le cadre de l'évaluation**.

## Vue d'ensemble

| Point | État | Risque |
|---|---|---|
| D23 platine sous deux moments | **Partiel**, hors norme | Critique |
| D38 pied sous deux moments | **Partiel**, hors norme | Critique |
| D64 défaut en arc | Condition contrôlée ; **défaut non modélisé** | Majeur |
| D56 cornière par une aile | Calculée dans un domaine étroit, **sur votre déclaration** | Majeur |
| D22, D32 âme du support | Hors norme, **peut afficher « Contrôles satisfaits »** | Majeur |
| D44 platine prolongée | Hors norme, **peut afficher « Contrôles satisfaits »** | Majeur |
| D69, D70 | Corrigés en 0.17.1 | Résiduel |
| NC1 | Jamais essayé sur une machine | Majeur, atelier |
| DWG, écriture | Jamais essayée | Modéré |
| Annexes nationales | Aucune fournie | Majeur |
| Validation indépendante | **Aucune** | Critique |
| Postes physiques | **Aucun essai** | Modéré |

## D23 : assemblage soumis à deux moments

| | |
|---|---|
| État réel | Méthode de l'auteur : My/My,Rd + Mz/Mz,Rd ≤ 1, plus l'effort normal au-delà de 5 %. L'EN 1993-1-8 n'a pas de règle. État affiché : « Partiel », jamais « Contrôles satisfaits » |
| Risques | Neuf hypothèses non démontrées, dont deux peuvent être du côté non sûr : boulon chargé d'un seul côté de l'âme, compression excentrée. Flèche latérale sous-estimée, la rigidité autour de l'axe faible n'étant pas modélisée |
| Limites | Quatre essais publiés seulement, un seul poteau. Pas d'encastrement sur l'âme |
| Essais nécessaires | Dix assemblages et 70 cas de charge aux éléments finis : annexe « Protocole D23 » |
| Autorisé | Comparer la méthode à la vôtre |
| **Interdit** | Conclure sur un assemblage soumis à Mz, même à un taux de 0,1 |

## D38 : pied de poteau soumis à deux moments

| | |
|---|---|
| État réel | Équilibre plastique calculé par programmation linéaire. Hors norme pour Mz et pour la torsion. État « Partiel » |
| Risques | Aucune référence publiée : la méthode et son contrôle ont le même auteur |
| Limites | Profilés en I ou H, tiges en nombre pair et à l'extérieur des semelles |
| Essais nécessaires | Éléments finis avec contact : six pieds au moins, N faible et N fort |
| Autorisé | Pieds sous N et My : comparaison. Sous Mz : étude de la méthode |
| **Interdit** | Justifier un pied encastré dans les deux plans |

## D64 : défaut initial en arc

| | |
|---|---|
| État réel | Le logiciel contrôle la **condition** de l'EN 1993-1-1, 5.3.2(6). Il **n'introduit pas** le défaut. Une barre concernée reste « Incomplet » |
| Risques | Moments sous-estimés dans une ossature sensible au second ordre, si l'état « Incomplet » est ignoré |
| Limites | « Longueur entre points tenus » est l'interprétation de l'auteur. Texte lu dans une adoption nationale, sur un site tiers |
| Essais nécessaires | Votre lecture de la clause ; trois portiques avec défaut en arc dans votre logiciel |
| Autorisé | Analyse au second ordre avec défaut d'aplomb, barres sans cette exigence |
| **Interdit** | Conclure sur une barre « Incomplet » pour ce motif |

## D56 : cornière comprimée attachée par une aile

| | |
|---|---|
| État réel | EN 1993-1-1, BB.1.2(1)B, si la barre va d'une membrure à l'autre avec deux boulons au moins à chaque bout. Le maintien en rotation des bouts est **déclaré par l'utilisateur**, avec sa justification. Inconnu par défaut : « Incomplet », sans taux |
| Risques | Une fausse déclaration rend le taux trop favorable. Le logiciel ne la contrôle pas |
| Limites | Un seul boulon, cornière fléchie, classe 4 en partie efficace : non calculés. La norme ne chiffre pas « approprié » |
| Essais nécessaires | Votre avis sur les conditions ; cas C09 et C10 des fiches |
| Autorisé | Comparaison dans ce domaine |
| **Interdit** | Déclarer un maintien sans l'avoir vérifié |

## D22 et D32 : âme du support tirée par un plat ou un gousset

| | |
|---|---|
| État réel | L'EN 1993-1-8 n'a pas de règle. Lignes de rupture, calées sur 27 calculs OpenSees. **L'état peut être « Contrôles satisfaits »** : seule la colonne « article » et une réserve disent que la méthode est hors norme |
| Risques | Un lecteur pressé prend un taux hors norme pour une vérification normative |
| Limites | Un seul acier (S235), plat centré, ni voilement, ni cisaillement simultané. Modèle écrit par l'auteur. Aucun essai de laboratoire |
| Essais nécessaires | Six parois refaites par vos soins, dont deux à âme très comprimée |
| Autorisé | Comparaison |
| **Interdit** | Retenir ce contrôle comme seule justification |

## D44 : platine prolongée au droit d'un joint

| | |
|---|---|
| État réel | Une panne ou un potelet au faîtage s'attache à une platine du joint, prolongée. Cordons calculés en élastique. **L'état peut être « Contrôles satisfaits »** |
| Risques | Disposition sans référence publiée ; écart possible de 2 mm entre âme et platine |
| Limites | Barre dans le plan des platines seulement ; sinon « Incomplet » |
| Essais nécessaires | Un modèle d'éléments finis ; l'avis d'un atelier sur la faisabilité |
| Autorisé | Étude de la disposition |
| **Interdit** | Fabrication |

## D69 : « semelle supérieure seule » d'une poutre de roulement

| | |
|---|---|
| État réel | **Corrigé en 0.17.1.** Avant, valider le formulaire des paramètres effaçait ce réglage : Mz n'était plus compté deux fois |
| Risques | Un projet enregistré avec une version antérieure a pu perdre le réglage |
| Limites | Le réglage **ne se voit pas** dans le formulaire : vous ne pouvez pas le contrôler à l'écran |
| Essais nécessaires | Un hall avec pont roulant : Mz doit être doublé avant et après l'ouverture du formulaire |
| Autorisé | Projets créés en 0.17.1 |
| **Interdit** | Reprendre une poutre de roulement d'un ancien projet sans la vérifier de nouveau |

## D70 : traction et cisaillement des boulons sous Mz

| | |
|---|---|
| État réel | **Corrigé en 0.17.1.** Sous Mz, tous les boulons sont comptés tendus (EN 1993-1-8, 6.2.2(2)). Avant, certains gardaient toute leur résistance au cisaillement |
| Risques | Ceux de D23 : la correction ne valide pas la méthode |
| Limites | Contrôlé à la main par l'auteur, sur un seul cas |
| Essais nécessaires | Deux platines sous My, Mz et fort tranchant |
| Autorisé | Comparaison |
| **Interdit** | Comme D23 |

## NC1 : fichiers de fabrication

| | |
|---|---|
| État réel | Fichiers DSTV écrits et relus **par le seul logiciel** |
| Risques | Pièce percée à l'envers ou sur la mauvaise face |
| Limites | Ni grugeages, ni marquage, ni cordons. Repère des vues tiré de logiciels libres, sans les figures de la norme |
| Essais nécessaires | Lecture dans votre logiciel d'atelier, puis une pièce sans valeur sur machine |
| Autorisé | Lecture et contrôle visuel |
| **Interdit** | Toute fabrication |

## DWG

| | |
|---|---|
| État réel | **Lecture** directe, essayée sur un fichier d'essai. **Écriture** : demande ODA File Converter, **jamais essayée** |
| Risques | Objets manquants à la lecture, plan incomplet à l'écriture |
| Limites | Solides 3D, tableaux, repères multiples et objets métier non repris, mais signalés |
| Essais nécessaires | Dix de vos plans en lecture ; écriture avec ODA, relue dans votre CAO |
| Autorisé | Lecture d'un fond de plan, cotes contrôlées. Export : préférez DXF ou PDF |
| **Interdit** | Diffuser un DWG non relu |

## Annexes nationales

| | |
|---|---|
| État réel | **Aucune n'est fournie.** Valeurs recommandées, modifiables par projet. Avertissement permanent tant que l'annexe n'est pas confirmée |
| Risques | Résultat faux pour le pays du projet, sans qu'aucun calcul ne soit faux |
| Limites | vb et sk sont à saisir. Règles nationales autres que des coefficients : non prises en compte |
| Essais nécessaires | Vos coefficients nationaux dans deux projets ; liste des écarts non couverts |
| Autorisé | Comparaison à coefficients identiques |
| **Interdit** | Conclure pour un pays donné |

## Validation indépendante

| | |
|---|---|
| État réel | **Aucune.** Ni ingénieur, ni bureau d'études, ni organisme. C'est l'objet de ce dossier |
| Risques | Une erreur de compréhension commune au code, aux essais et à l'audit n'a pas été vue |
| Limites | Les comparaisons à PyNite, OpenSees et aux exemples publiés ont été faites par l'auteur |
| Essais nécessaires | Tout le protocole |
| Autorisé | Évaluation |
| **Interdit** | Le dire certifié, validé ou homologué |

## Compatibilité

| | |
|---|---|
| État réel | Essayé sur machines virtuelles : Windows Server 2025 et Windows 11 ARM |
| Risques | Affichage, pilote graphique, antivirus, polices : inconnus sur un vrai poste |
| Limites | **Windows 10 et Windows 11 Intel ou AMD jamais essayés.** Installateur non signé |
| Essais nécessaires | La fiche de poste (12), sur trois ordinateurs au moins |
| Autorisé | Installation sur un poste d'essai |
| **Interdit** | Annoncer une compatibilité non constatée |

## Autres absences

Fatigue, incendie, rupture fragile, gauchissement, sections variables, plasticité, contact, grandes rotations, analyse temporelle, encastrement sur l'âme d'un poteau, boulons précontraints, voilement d'un gousset comprimé, pieux, radiers, sols stratifiés. Liste complète : annexe « État des fonctions ».
