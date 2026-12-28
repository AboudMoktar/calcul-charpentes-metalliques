# Dossier pour le bureau d'études

Version 0.17.2, **candidate**. Ce dossier sert à **évaluer** le logiciel, non à justifier un ouvrage.

> Aucun ingénieur structure n'a relu ce logiciel. Il a été écrit, essayé et audité par le même auteur, une intelligence artificielle. N'employez aucun résultat pour un ouvrage réel sans le refaire par un autre moyen.

| Pièce | Où |
|---|---|
| 1 Présentation | Ci-dessous |
| 2 Architecture | [ARCHITECTURE](ARCHITECTURE.md), [TECHNIQUE](TECHNIQUE.md) |
| 3 Domaines d'application | Ci-dessous |
| 4 Hypothèses | Ci-dessous |
| 5 Normes et éditions | [MATRICE_NORMATIVE](MATRICE_NORMATIVE.md) |
| 6 Limites | [ETAT](ETAT.md), partie « Limites » |
| 7 Bibliothèque de cas | [BIBLIOTHEQUE_REFERENCES](BIBLIOTHEQUE_REFERENCES.md) |
| 8 Résultats comparatifs | Idem, [VALIDATION_SOLVEUR](VALIDATION_SOLVEUR.md), [VALIDATION_ASSEMBLAGES](VALIDATION_ASSEMBLAGES.md) |
| 9 Démonstrations | Dossier `demonstrations/` : trois halls, de la 0.12.0 à la 0.17.2, rejoués à chaque envoi |
| 10 Défauts connus | [ETAT_DEFAUTS](ETAT_DEFAUTS.md), [REGISTRE_RISQUES](REGISTRE_RISQUES.md) |
| 11 Protocoles de validation | [PROTOCOLE_ESSAIS_INDEPENDANTS](PROTOCOLE_ESSAIS_INDEPENDANTS.md) |
| 12 Reproduire les essais | Idem, « Refaire les essais automatiques » |
| 13 Fiches d'anomalie | Idem, « Fiche d'anomalie » |
| 14 Grille d'évaluation | Idem, « Grille d'évaluation » |
| 15 Comparaison aux éléments finis, deux moments | [Protocole D23](protocole_d23/README.md) |
| 16 Bilan de la qualification | [RAPPORT_QUALIFICATION](RAPPORT_QUALIFICATION.md) |

Installation : [INSTALLATION](INSTALLATION.md). Usage : [GUIDE_UTILISATEUR](GUIDE_UTILISATEUR.md). Performances : [PERFORMANCES](PERFORMANCES.md). Qualité : [QUALITE](QUALITE.md).

## 1. Présentation

Logiciel Windows, local, sans Internet. Il modélise une ossature en barres, la calcule, vérifie barres, assemblages, pieds et fondations selon les Eurocodes, produit maquette, plans, nomenclatures, IFC, STEP, NC1 et note de calcul. Une conception automatique propose des halls complets.

Captures : [un hall](captures/exemple-1_moment_taux.png), [une ossature de 5 225 barres, une file isolée](captures/ossature_5225_barres_file_isolee.png).

## 3. Domaines d'application

| À évaluer dès maintenant | À ne pas employer |
|---|---|
| Halls à portiques ou à fermes, un niveau, mezzanine | Ponts, tours, mâts, ouvrages courbes |
| Ossatures à plusieurs niveaux : analyse et barres | Zones sismiques demandant une ductilité (q > 2) |
| Assemblages courants, My dominant | Forts moments dans les deux plans |
| Semelles isolées, sol homogène | Pieux, radiers, sols stratifiés, pentes |
| Prédimensionnement, comparaison de variantes | Fatigue, incendie |
| Contre-calcul d'un projet déjà justifié | Fabrication sans relecture des plans |

### États affichés

| État | Ce que vous pouvez en conclure |
|---|---|
| Contrôles satisfaits | Les contrôles programmés passent. **Ce n'est pas une justification** |
| **Partiel** | Un taux vient d'une méthode hors norme. **À justifier autrement** |
| Incomplet | Un contrôle nécessaire manque. Ne rien conclure |
| Non satisfait | Un contrôle dépasse 1 |

### Interdit pour un dimensionnement réel

- Assemblage ou pied sous deux moments, même avec un taux faible.
- Barre dont le défaut en arc est exigé et n'a pas été introduit (« Incomplet », 5.3.2(6)).
- Cornière comprimée à un boulon, ou dont le maintien des bouts n'est pas établi par vous.
- Âme de support tirée par un plat, platine prolongée au faîtage : méthodes hors norme, état « Partiel ».
- Fichiers NC1 et plans, sans relecture.

## 4. Hypothèses

- Barres droites, section constante, acier élastique ; sections planes, sans gauchissement.
- Petites rotations. Second ordre : P-Δ et P-δ.
- Liaisons rigides, articulées, ou raideur linéaire.
- Longueur de flambement égale à celle de la barre, sauf saisie. Le défaut en arc n'emploie jamais la valeur saisie.
- Maintien en rotation des bouts d'une cornière : inconnu, sauf déclaration justifiée.
- Charges climatiques : bâtiment fermé, jusqu'à 15 m de haut ; vb et sk saisis.
- Coefficients recommandés des Eurocodes, sauf saisie d'une annexe nationale.
- Bétons et sols : aucune valeur supposée.

Chaque note de calcul reprend celles qui ont servi.

## Par où commencer

1. Installer, lancer `--essai`.
2. Ouvrir un exemple, parcourir la vue, le volet de détail, le bilan du projet.
3. Refaire PORTIQUE et NIVEAUX dans votre logiciel.
4. Essayer les cas piégés.
5. Relire les quatre méthodes hors norme : [deux moments](VALIDATION_D23.md), [paroi sous un plat](VALIDATION_PAROIS.md), pied sous deux moments, platine prolongée au faîtage.
6. Rendre la grille et les fiches.
