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
- **(6.10a) avec G favorable** est générée depuis la 0.26.0. Une note disait ici que ses effets étaient compris entre ceux de (6.10b) : c'est faux quand ψ0 vaut 1, avec un stockage ou un pont roulant.
- **(6.11a) et (6.11b)** ne sont pas deux variantes. (6.11a) écrit la règle sous sa forme générale, (6.11b) la même entre accolades. Le vrai choix national est ψ1 ou ψ2 pour la variable dominante (tableau A1.3).
- **Jeu C** : seulement pour l'approche 1 de l'EN 1997-1. Le coefficient des ponts roulants n'y est pas réduit.

## Quelles charges ensemble

| Action | Règle habituelle | Pourquoi |
|---|---|---|
| Permanentes | Toujours, toutes avec le même coefficient | Une même origine (tableau A1.2(B), note 3). **Une permanente déclarée « d'origine distincte »** prend à son tour le coefficient contraire : tout à 1,35 sauf elle à 1,0, et l'inverse. Une origine à la fois : deux combinaisons de plus par origine, non 2ⁿ |
| Exploitation des planchers | Tous les cas ensemble, ou aucun ; une seule action, dominante d'un bloc | EN 1991-1-1, 3.3.1(2)P |
| Exploitation placée au plus défavorable | Groupe « travées alternées » ou « indépendants » | EN 1991-1-1, 6.2.1(1)P : action libre |
| Entretien des toitures | Jamais avec la neige ou le vent | EN 1991-1-1, 3.3.2(1) |
| Neige, vent, température | Un seul cas de chaque nature | Dispositions exclusives |
| Pont roulant | Une position, un groupe et un sens à la fois ; les ponts d'une même voie ensemble dans un même cas | EN 1991-3, 2.2.2 et tableaux 2.2 et 2.3 |
| Contenu d'une cuve ou d'un tuyau | Vide, plein, ou en épreuve : jamais deux à la fois | Exclusifs |
| Poussée sur une cuve | Seulement avec son contenu | Cas lié |
| Cas liés | Seulement avec le cas dont ils dépendent | Freinage, poussée d'un liquide |
| Cas liés en chaîne (0.26.0) | Chacun demande tous ceux dont il dépend | Une boucle est refusée |
| Ponts de deux nefs (0.26.0) | Un groupe par nef, ensemble ou non | La file de poteaux commune reçoit les deux |
| Incompatibles | Jamais ensemble | Votre déclaration |

**Avec un pont roulant**, les dispositions se comptent par milliers. Elles sont toutes générées et analysées au premier ordre, puis seules sont gardées celles qui peuvent commander une barre, un assemblage ou un appui (case « Ne garder que celles qui peuvent gouverner »). Essai : mêmes taux qu'avec toutes.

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

Dans l'exemple de Bruxelles, une septième réaction dépend de la réduction αn des étages (6.3.1.2(11)), que les combinaisons n'appliquent pas : elles trouvent 139 kN de plus, côté sûr. La formule programmée pour les poteaux redonne sa valeur, 0,85. [Réductions](CHARGES_INDUSTRIELLES.md#réductions-αa-et-αn).

## Situations sismiques et combinaisons de l'utilisateur (0.26.0)

Pendant un séisme, chaque position d'un pont est croisée avec celles des autres ponts et avec chaque neige : huit combinaisons par situation. Rien n'est écarté. Au-delà de 1 500 combinaisons, il faut demander le tri : toutes sont alors étudiées, et les plus sévères gardées ; au-delà de 40 000, refus.

Une combinaison ajoutée, ou générée puis modifiée par vous, n'est plus refaite ni effacée par une régénération. Si une nouvelle combinaison générée prend son numéro, la vôtre en reçoit un autre (« ELU5 » devient « ELU5m »), et le journal le dit.

## Non fait

Réductions αA et αn dans les combinaisons elles-mêmes (elles se font barre par barre, à la vérification) ; plusieurs permanentes distinctes au coefficient contraire en même temps ; coefficient KFI des classes de fiabilité (à mettre dans γ) ; ψ2 propre à chaque pont ; situation après accident, un élément retiré ; fatigue ; incendie.
