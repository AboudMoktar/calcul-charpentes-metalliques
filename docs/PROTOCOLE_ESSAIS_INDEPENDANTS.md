# Protocole d'essais indépendants

Pour un ingénieur structure qui veut éprouver le logiciel **sans lire son code**. Durée indicative : deux à trois jours, dont une demi-journée d'installation et de prise en main.

## Règles

1. L'évaluateur fait ses modèles lui-même, avec **son** logiciel, **ses** charges et **ses** hypothèses. Ne reprenez pas ceux du logiciel.
2. Fixez vos écarts admis avant de comparer. Proposition : réactions 0,5 %, déplacements et efforts 1 %, fréquences 2 %, taux de résistance 5 %.
3. Un écart s'explique. S'il ne s'explique pas, remplissez une fiche d'anomalie.
4. Un contrôle « Incomplet » ou « Non vérifié » n'est pas une anomalie : c'est une limite annoncée. Une **limite non annoncée** en est une, et la plus grave.

## Étapes

| N° | Essai | Comment | Attendu |
|---|---|---|---|
| 1 | Installation | Installer hors ligne. `CalculCharpentes.exe --essai rapport.txt` dans le dossier d'installation | Toutes les lignes « OK » |
| 2 | Équilibre et déformées | Refaire deux des sept structures de la [bibliothèque](BIBLIOTHEQUE_REFERENCES.md) : PORTIQUE et NIVEAUX | Vos écarts admis |
| 3 | Second ordre | PORTIQUE2, avec et sans défaut d'aplomb | Idem |
| 4 | Barres | Dix barres d'EXEMPLE-1 : classe, χ, χLT, interaction | Taux à 5 % |
| 5 | Assemblages | Un encastrement, un pied, un gousset, un plat d'âme | Taux à 10 %, même mode de ruine |
| 6 | **Points faibles désignés** | [D23](VALIDATION_D23.md), par le [protocole aux éléments finis](protocole_d23/README.md) ; [âme sous un plat](VALIDATION_PAROIS.md) ; pied sous deux moments ; plat sur tube (tableau 7.13) ; formule (6.24) | Votre avis sur la méthode |
| 7 | Cas piégés | Voir plus bas | Refus ou « Incomplet », jamais « satisfait » |
| 8 | Charges | Neige et vent d'un bâtiment que vous avez déjà justifié | Vos valeurs |
| 9 | Plans et échanges | Ouvrir IFC et STEP dans votre logiciel de CAO, relever dix cotes | 0,1 mm |
| 10 | Usage | Un projet réel ancien, de la saisie à la note | [Grille](#grille-dévaluation) |

## Cas piégés à essayer

- Retirer le contreventement d'une façade, ou articuler les deux bouts d'un poteau isolé.
- Supprimer un assemblage : le bilan doit le nommer.
- Pied à trois tiges ; cornière comprimée sur un seul boulon, puis sur deux sans déclarer le maintien des bouts ; barre très élancée au second ordre, avec une petite longueur de flambement saisie.
- Platine sous un petit Mz : l'état doit être « Partiel », même à un taux de 0,1.
- Changer un profilé après l'analyse : aucun ancien résultat ne doit rester affiché.
- Nuances mélangées : poutre S355 sur poteau S235.
- Unité fausse : 1 000 kN/m au lieu de 1 kN/m.

## Fiche d'anomalie

| Champ | À remplir |
|---|---|
| N°, date, évaluateur | |
| Version et SHA-256 de l'installateur | |
| Poste : Windows, processeur, mémoire | |
| Projet, barre ou assemblage, combinaison | |
| Ce qui est affiché | |
| Ce qui est attendu, et d'où cela vient | |
| Écart, en % | |
| Le logiciel annonçait-il cette limite ? | Oui / Non |
| Gravité | Critique (résultat dangereux ou faussement satisfait) / Majeure / Modérée / Mineure |
| Étapes pour reproduire | |
| Pièces jointes | Projet `.ccproj`, capture, note de l'évaluateur |

## Grille d'évaluation

Note de 0 (inacceptable) à 4 (au niveau d'un logiciel de référence). « Non évalué » est une réponse valable.

| Domaine | Note | Essais faits | Commentaire |
|---|---|---|---|
| Solveur, premier ordre | | | |
| Solveur, second ordre, charge critique, modes | | | |
| Charges et combinaisons | | | |
| Barres | | | |
| Assemblages courants | | | |
| Assemblages sous deux moments, tubes | | | |
| Pieds et ancrages | | | |
| Fondations | | | |
| Limites annoncées clairement | | | |
| Note de calcul : lisible, traçable | | | |
| Plans, IFC, STEP, NC1 | | | |
| Interface, prise en main | | | |
| Grands modèles | | | |
| Stabilité, sauvegardes | | | |

**Conclusion de l'évaluateur** : utilisable pour… ; à ne pas employer pour… ; corrections exigées avant usage…
**Nom, qualité, date, signature.**

## Refaire les essais automatiques

```
python -m pytest -q -rs                                                       toute la suite
python outils/validation/campagne_analytique.py                               solutions connues
python outils/validation/modeles_independants.py logiciel a.json              Python du logiciel
python outils/validation/modeles_independants.py opensees b.json              Python avec openseespy 3.8
python outils/validation/modeles_independants.py comparer a.json b.json
python outils/validation/d23_equilibre.py
python outils/validation/performances.py 1000 5000 10000 --sortie r.json
```

## Essai d'un fichier NC1, avant toute fabrication

1. Choisir une pièce sans valeur : un plat percé, puis un IPE de 1 m à trois trous.
2. Ouvrir le fichier dans le visualiseur de la machine. Contrôler longueur, diamètre et position de chaque trou, et la face.
3. Usiner à blanc, puis dans une chute. Relever les cotes au pied à coulisse.
4. Noter machine, commande numérique, version. **Seules les machines ainsi essayées peuvent être dites compatibles. À ce jour : aucune.**
