# Combinaisons d'actions

Ce que le logiciel génère, d'après quel texte, et ce qu'il ne fait pas. Les coefficients sont les valeurs **recommandées**, réglables avec votre annexe nationale (écran Hypothèses). Aucune annexe n'est fournie.

## Édition

EN 1990:2002 et son amendement A1. La nouvelle génération (EN 1990:2023) a d'autres expressions et d'autres coefficients : **elle n'est pas programmée**, et rien n'en est repris.

## Expressions

| Vérification | Expression | Permanentes | Variable dominante | Variables d'accompagnement |
|---|---|---|---|---|
| ELU STR | (6.10) | 1,35 ou 1,0 | 1,5 | 1,5 ψ0 |
| ELU STR, variante | (6.10a) | 1,35 | aucune | toutes à 1,5 ψ0 |
| | (6.10b) | ξ·1,35 = 1,15, ou 1,0 | 1,5 | 1,5 ψ0 |
| ELU STR, autre variante | (6.10a) réduite | 1,35 | aucune | aucune |
| | (6.10b) | comme ci-dessus | | |
| ELU GEO, jeu C | (6.10) | 1,0 | 1,3 | 1,3 ψ0 |
| EQU | (6.7), jeu A | 1,10 et 0,90, part par part | 1,5 | 1,5 ψ0 |
| Accident | (6.11b) | 1,0 | ψ1, ou ψ2 | ψ2 |
| Séisme | (6.12b) | 1,0 | | ψ2 |
| ELS caractéristique | (6.14b) | 1,0 | 1,0 | ψ0 |
| ELS fréquente | (6.15b) | 1,0 | ψ1 | ψ2 |
| ELS quasi permanente | (6.16b) | 1,0 | | ψ2 |

- **(6.10), ou (6.10a) et (6.10b)** : le choix appartient à l'annexe nationale (tableau A1.2(B), note 1). Les deux dernières vont toujours ensemble ; la plus sévère gouverne. Le logiciel ne les mélange jamais avec (6.10).
- **(6.10a) avec G favorable** n'est pas générée : tout effet qu'elle donne est compris entre ceux de (6.10b).
- **(6.11a) et (6.11b)** ne sont pas deux variantes. (6.11a) écrit la règle sous sa forme générale, (6.11b) la même entre accolades. Le vrai choix national est ψ1 ou ψ2 pour la variable dominante (tableau A1.3).
- **Jeu C** : seulement pour l'approche 1 de l'EN 1997-1. Le coefficient des ponts roulants n'y est pas réduit.

## Quelles charges ensemble

| Action | Règle habituelle | Pourquoi |
|---|---|---|
| Permanentes | Toujours, toutes avec le même coefficient | Une même origine. **Limite** : deux permanentes d'origines distinctes, l'une favorable et l'autre non, sont à combiner par vous |
| Exploitation des planchers | Tous les cas ensemble, ou aucun ; une seule action, dominante d'un bloc | EN 1991-1-1, 3.3.1(2)P |
| Exploitation placée au plus défavorable | Groupe « travées alternées » ou « indépendants » | EN 1991-1-1, 6.2.1(1)P : action libre |
| Entretien des toitures | Jamais avec la neige ou le vent | EN 1991-1-1, 3.3.2(1) |
| Neige, vent, température | Un seul cas de chaque nature | Dispositions exclusives |
| Pont roulant | Une position à la fois | EN 1991-3 |
| Cas liés | Seulement avec le cas dont ils dépendent | Freinage, poussée d'un liquide |
| Incompatibles | Jamais ensemble | Votre déclaration |

**« Tous ensemble » n'est pas toujours le plus défavorable.** Une travée chargée seule fléchit davantage que toutes ensemble, et peut soulever un appui. Le bouton « Par travées » (écran Chargements) partage la charge et crée le groupe.

**Travées alternées** : aucune, toutes, une sur deux dans les deux ordres, puis autour de chaque appui deux voisines et une sur deux, et la disposition contraire. Au plus 2n + 2 dispositions pour n travées. Comparé aux 2ⁿ dispositions possibles sur des poutres continues de 2 à 5 travées inégales : mêmes moments et mêmes réactions extrêmes. Pour un portique à étages, c'est l'usage, non une démonstration.

## Comprendre une combinaison

Écran Structure, onglet Combinaisons, bouton **Composition** : chaque charge, son rôle, le calcul de son coefficient, et pourquoi les autres charges n'y sont pas. Un coefficient changé à la main est signalé.

## Contrôles

| Cas | Comparé à | Écart |
|---|---|---|
| Bâtiment de six étages, (6.10a) réduite et (6.10b), neige, vent, deux usages | Kristensen et Hansen, « Eurocode example: actions on a six storey building », Bruxelles, 2008, tableau 6.2 : six réactions de calcul | 1,5 kN, l'arrondi du document |
| Travées alternées, 2 à 5 travées inégales | Toutes les dispositions ; moments par l'équation des trois moments, sans le solveur du logiciel | 1e-6 |
| Approche 1 de l'EN 1997-1, les deux combinaisons | Dlubal, exemple 001910 : 0,551 et 0,969 | 0,002 |
| Anciens projets, 25 modèles de démonstration | Combinaisons de la 0.22.0 | Identiques |

Dans l'exemple de Bruxelles, une septième réaction dépend de la réduction αn des étages (6.3.1.2(11)), **que le logiciel n'applique pas** : il trouve 139 kN de plus, côté sûr.

## Non fait

Réductions αA et αn de l'exploitation ; permanentes d'origines distinctes ; coefficient KFI des classes de fiabilité (à mettre dans γ) ; groupes de charges de l'EN 1991-3 ; situation après accident, un élément retiré ; fatigue ; incendie.
