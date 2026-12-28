# D23 : platine d'encastrement sous deux moments

**Statut : PARTIEL, méthode hors EN 1993-1-8.** Ce dossier rassemble tout ce qui l'appuie et tout ce qui lui manque. Il s'adresse à l'ingénieur qui relira la méthode.

## 1. Le problème

Une poutre en I fixée par platine sur la semelle d'un poteau reçoit My (plan de l'âme) et Mz (plan des semelles). L'EN 1993-1-8 ne donne aucune règle pour les deux moments ensemble.

## 2. La méthode, `verifier_encastrement` dans `normes/ec3_assemblages.py`

1. **My seul** : répartition de 6.2.7.2, inchangée.
2. **Mz seul** : la file verticale de boulons du côté tendu, FRd/2 par boulon au plus. La moitié de l'effort vient des rangées du haut, l'autre des rangées du bas : il n'en sort aucun My. Compression égale sur les deux semelles.
3. **Ensemble** : My/My,Rd + Mz/Mz,Rd ≤ 1, plus NEd/Nj,Rd si NEd dépasse 5 % de Npl,Rd.

| Point demandé | Réponse |
|---|---|
| Équilibre | Deux répartitions admissibles, prises dans les proportions a et b avec a + b ≤ 1, donnent une répartition qui équilibre a·My + b·Mz sans dépasser aucune résistance. Par le théorème statique, la somme linéaire est une borne inférieure |
| Bras de levier | min(w ; w/2 + b/4) : de la file tendue au centre de la demi-semelle comprimée |
| Rangées de boulons | Résistance de chaque rangée par les composants de 6.2.4 à 6.2.6. Sans platine ni semelle de poteau assez mince (6.4.2(2)), la plus faible des rangées vaut pour toutes |
| Semelle et âme de la poutre | Mz,Rd plafonné par Wel,z·fy ; compression de 6.2.6.7 |
| Semelle du poteau | Torsion : 0,3·bc·tfc²·fyc/√3. Terme de flexion de l'âme non compté, sa source étant illisible |
| Effort normal | (6.24), puis ajouté à la somme |
| Rigidité | **Non traitée pour Mz.** L'analyse tient cette liaison pour rigide ou articulée selon la saisie, voir 5 |

## 3. Contre-épreuve 1 : l'équilibre optimal

`outils/validation/d23_equilibre.py` cherche, par programmation linéaire, la meilleure répartition possible : un effort par boulon, vingt-quatre bandes de pression par semelle, N = 0, Mz/My imposé, aucune résistance dépassée.
Tirage : 200 platines (IPE 240 à 450, HEA 200 et 260, sur cinq supports, M16 à M24, 10 à 25 mm, S235 et S355), quatre rapports Mz/My. **800 cas.**

| Logiciel / optimum | |
|---|---|
| Maximum | **0,911** |
| Moyenne | 0,290 |
| Minimum | 0,041 |

Le logiciel ne dépasse jamais l'équilibre. Il est souvent très prudent, surtout quand la torsion de la semelle du poteau gouverne. Limite : les résistances des composants sont celles du logiciel ; cette épreuve contrôle l'assemblage des efforts, non les composants.

## 4. Contre-épreuve 2 : des essais de laboratoire publiés

*Advanced Steel Construction*, vol. 16, n° 1 (2020), article 9 : platines 310UB46.2 sur poteau 310UC96.8, acier de nuance 350, chargées sous deux moments. [Article](https://www.ascjournal.com/down/vol16no1/Vol16no1_9.pdf).
Poteau : h 308, b 305, tf 15,4 mm (catalogue AS/NZS 3679.1), fy mesurée 382 MPa. Calcul sans coefficient partiel.

| Essai | My à la rupture | Mz à la rupture | Mz,Rd du logiciel, au plus | Rapport |
|---|---|---|---|---|
| EP10_BS | 259 kN.m | 50 kN.m | 4,79 kN.m | 10 |
| EP10_BL | 209 kN.m | 93 kN.m | 4,79 kN.m | 19 |
| EP20BP_BS | 278 kN.m | 54 kN.m | 4,79 kN.m | 11 |
| EP20BP_BL | 259 kN.m | 115 kN.m | 4,79 kN.m | 24 |

Les quatre essais dépassent de très loin la résistance admise. L'article dit aussi que la déformation vient surtout de la **torsion de la semelle du poteau**, ce que la règle prend en compte.

**Ce que ces essais ne prouvent pas.** Un seul poteau, un seul type de poutre. Moments atteints à de grandes rotations (0,08 à 0,14 rad). Boulons et positions illisibles dans le texte extrait : la branche « platine et boulons » de la formule n'a donc pas été comparée. Relevé fait par l'auteur du logiciel, sur le texte de l'article et non sur ses figures.

## 5. Ce qui reste ouvert

1. **Rigidité autour de l'axe faible.** Dans ces essais, 316 et 348 kN.m/rad, contre 11 700 à 14 900 autour de l'axe fort. Une analyse qui suppose la liaison rigide pour Mz surestime Mz dans l'assemblage et sous-estime la flèche latérale. À saisir par l'utilisateur (« raideur Mz »).
2. Poteau non raidi, sans platine de contrebutée ; nœuds à quatre barres et torsion d'ensemble du poteau : non traités.
3. Aucun exemple chiffré de dimensionnement publié n'a été trouvé.
4. Aucun ingénieur n'a relu cette méthode.

**Usage conseillé** : moments Mz faibles et secondaires. Pour un vrai encastrement dans les deux plans, employer un logiciel d'éléments finis d'assemblages.
