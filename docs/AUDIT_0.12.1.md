# Rapport d'audit révisé, versions 0.12.0 et 0.12.1 (26 décembre 2026)

Audit interne : l'auteur du logiciel est aussi l'auteur de ce rapport. Ni certification, ni revue indépendante par un ingénieur. Il remplace, pour ce qui le contredit, le PDF « RAPPORT_AUDIT_FINAL ».

Mots employés. **Calculé** : valeur obtenue le 26/12/2026 en rejouant le projet. **Déclaré par essai** : un essai automatique passe ; cela prouve la cohérence du code, pas la justesse d'un ouvrage. **Indisponible** : je n'ai pas la donnée.

## 1. Les trois projets de démonstration

Tous fictifs, produits par `outils/creer_exemples.py`. Version d'origine : code du commit `cb4e78a`. Version recalculée : commit `c2c40ad`.

| | EXEMPLE-1 | EXEMPLE-2 | EXEMPLE-3 |
|---|---|---|---|
| Désignation | Petit hall 8 × 10 m, pieds encastrés | Hall 12 × 15 m, pieds articulés, séisme | Hall à fermes 18 × 24 m |
| Hauteur en rive / au faîte | 4,0 / 4,4 m | 5,0 / 5,6 m | 6,0 / 6,9 m |
| Portiques | 3 | 4 | 5, dont 3 à fermes |
| Points / barres / bracons | 43 / 56 / 8 | 88 / 109 / 12 | 146 / 206 / 8 |
| Appuis | 6 encastrés, 2 articulés | 14 articulés | 16 articulés |

Rôle : démonstration. Aucun n'est rejoué tel quel par les essais automatiques. L'exemple 3 a servi à mesurer la durée et a fait découvrir D18.

Empreintes SHA-256, version d'origine puis recalculée :

- EXEMPLE-1 : `a88c489c160579e054d08e220852cadd0bade99ecebe66bfd2e6d7877d02fe94` puis `17811dc84cf74a3b7093b0a452577f9cb6760ba4b9b2028ed79cea3f80c55ef9`
- EXEMPLE-2 : `e8a94d9d3385130e0a468c0e93e926664ce47d4530ebb7758ffc52c59465c693` puis `db6e4bd45386444bf4e418bf7f63f788feccafe67758b60f440b7324862bd4ac`
- EXEMPLE-3 : `77f6148f57702f34a49fa21bf0cf522d1a3921c5b54ead299fbede3ba33d254e` puis `05c57f0ce168e264b3ce5c9c2fefce3c8bfef66d3960ac9d5f5bf61953b995c8`

## 2. Deux calculs distincts des démonstrations

**Calcul du hall à fermes de 14 minutes** (26/12/2026, terminé à 02:19, code du commit `817a830`)

- Fichiers de travail : `fer.pkl`, `7a8f26ed95d4b60317c29f3c258e5f3742565ff287d7535a042fd4a0195fc345` ; journal `fer2.txt`, `f34d0df436d2155915f807d7967b969b773232138694b7713ffdb699cb5cedf5`. Non versés au dépôt.
- 23 tours, 26 018 kg, 456 combinaisons étudiées, 315 gardées, contrôle final lancé à 860 s.
- Comparé à l'EXEMPLE-3 d'origine : mêmes 146 points, 206 barres, charges de barre et profilés. L'exemple 3 ajoute les fondations et 3 combinaisons (ELS37, ELS81, ELS131), soit 318. C'est la même solution, dans un fichier différent.

**Modèle qui a révélé D18**

- `tests/ossature_croix_detendues.json.gz`, `9fde681d88ca936fa24d767c1e7ab329e5f83d69b5de3ec007233b73dd1cf939`, versé au commit `817a830`.
- État intermédiaire de la recherche : même géométrie, 206 barres, 32 croix, 22 400 kg, membrures supérieures SHS 70 × 3,6, une combinaison (ELU1b). Le modèle dont il est tiré en comptait 332.

| Rejoué ce jour | Code avant D18 (`5c58d0c`) | Code après D18 |
|---|---|---|
| αcr au premier ordre | 2,967 | 2,967 |
| Second ordre | Échec : « charge critique dépassée » | Abouti, 20 croix détendues sur 32 |
| Déplacements X / Y / Z | Aucun résultat | 5,16 / 8,09 / 28,77 mm |

## 3. Défaut des 54 attaches de pannes

**L'alerte était fausse (D19).** Le contrôle prenait un tube pour un profilé en I dont les semelles auraient une épaisseur nulle. Il comparait la panne (200 mm) à la hauteur du tube (140 mm). La panne s'arrête devant la face du tube : distance mesurée sur les solides exacts, 10,0 mm pour les 54 attaches.

- Conséquence : 54 alertes sans objet. Aucun effet sur les efforts ni sur les taux.
- Correction : l'alerte ne vise plus que les supports à semelles.

**En la vérifiant, un vrai défaut est apparu (D20).** Le plat d'attache pouvait dépasser la partie plane de son support, sans aucun contrôle.

| Où | Plat | Place | Attaches |
|---|---|---|---|
| EXEMPLE-1, lisses sur poteaux HEA 160 | 105 mm | 104 mm | 8 |
| EXEMPLE-2, lisses sur potelets HEA 120 | 75 mm | 74 mm | 36 |
| EXEMPLE-3 | 74 à 110 mm | 121 à 208 mm | 0 |

- Correction : contrôle « Plat sur la partie plane du support » ajouté, plats proposés limités à cette place, membrures d'au moins 90 mm.

**Et une omission plus grave (D21).** Des pièces s'interpénètrent aux nœuds : croix dans le même plan, croix et pannes, goussets et sablières. Le logiciel savait les compter dans la maquette, mais la conception ne le disait pas.

- Correction partielle : elles sont comptées à l'adoption, inscrites dans la note de calcul, et la solution reste « Incomplet ». **La disposition des pièces n'est pas corrigée.** Aucun plan ni fichier de fabrication de ces halls n'est utilisable tel quel.

**Essais de non-régression** : `tests/test_attaches_support.py`, 7 essais. Avant correction, 6 échouaient ; le septième vérifie que l'alerte reste quand une panne heurte vraiment un I.

## 4. Résultats des trois projets (calculés, code corrigé)

**Charges** (résultantes, kN)

| | EXEMPLE-1 | EXEMPLE-2 | EXEMPLE-3 |
|---|---|---|---|
| Permanentes G | 74,16 | 183,92 | 401,50 |
| Neige uniforme | 32,0 | 72,0 | 172,8 |
| Vent horizontal X / Y, maximum | 37,0 / 28,3 | 73,4 / 56,3 | 147,7 / 105,6 |
| Soulèvement par le vent, maximum | 56,0 | 134,4 | 334,1 |
| Séisme X / Y | Sans | 62,4 / 66,7 | Sans |
| Cas de charge | 33 | 35 | 33 |

G et la neige sont retrouvés à la main (acier × 9,81, enveloppe à 0,15 kN/m², neige 0,40 kN/m² en toiture). Neige sk 0,5 kN/m², vent 26 m/s, sol : valeurs inventées.

**Combinaisons et analyse**

| | EXEMPLE-1 | EXEMPLE-2 | EXEMPLE-3 |
|---|---|---|---|
| Étudiées | 456 | 456 | 456 |
| Gardées (ELU + ELS) | 189 + 89 | 221 + 106 | 219 + 100 |
| Masse d'acier | 4 079 kg | 11 743 kg | 26 335 kg |
| αcr X / Y | 31,0 / 1 045 | 26,2 / 403 | 29,9 / 189 |
| Tête de poteau, X (limite H/150) | H/174 | H/180 | H/204 |
| Réaction verticale, maximum / minimum | 30,9 / -8,9 kN | 49,6 / -20,5 kN | 91,2 / -41,3 kN |
| Défaut d'équilibre relatif | 2,0 × 10⁻¹² | 5,1 × 10⁻¹² | 3,1 × 10⁻¹² |

Les combinaisons sismiques de l'EXEMPLE-2 s'ajoutent aux 456 étudiées par la conception.

**Contrôle par un second logiciel (PyNite 3.3.0).** Huit calculs : combinaisons ELU70 et ELU101 des trois projets, l'EXEMPLE-3 avant et après correction. Écart inférieur à 10⁻⁹ mm et 10⁻⁹ kN. Cette comparaison suppose le premier ordre, toutes les croix actives et des assemblages rigides. Elle ne vérifie ni les charges, ni l'Eurocode 3.

**Taux les plus élevés par famille de barres (%)**

| | EXEMPLE-1 | EXEMPLE-2 | EXEMPLE-3 |
|---|---|---|---|
| Poteaux | HEA 160 : 56 | HEA 280 : 32 | HEA 300 : 54 |
| Arbalétriers | IPE 180 : 75 | IPE 360 : 40 | IPE 240 : 57 |
| Membrures sup. / inf. | Sans | Sans | SHS 90 × 8 : 40 / SHS 150 × 10 : 38 |
| Âmes de ferme | Sans | Sans | SHS 70 × 3 : 81 |
| Sablières | HEA 120 : 45 | HEA 120 : 49 | HEA 140 : 67 |
| Pannes | IPE 160 : 69 | IPE 160 : 65 | IPE 220 : 47 |
| Lisses | IPE 200 : 80 | IPE 180 : 96 | IPE 240 : 79 |
| Potelets | IPE 180 : 95 | HEA 120 : 95 | HEA 180 : 86 |
| Contreventements | L 60 × 4 : 38 | L 60 × 4 : 39 | L 60 × 4 : 65 |
| Butons | Sans | Sans | HEA 120 : 8 |

**Bilan des vérifications**

| | EXEMPLE-1 | EXEMPLE-2 | EXEMPLE-3 |
|---|---|---|---|
| Barres satisfaites | 56 / 56 | 109 / 109 | 206 / 206 |
| Assemblages satisfaits | 96 | 192 | 354 |
| Assemblages non satisfaits | 0 | 0 | 0 |
| Assemblages incomplets | 7 | 14 | 40 |
| Types de semelle satisfaits | 2 / 2 | 2 / 2 | 2 / 2 |
| Couples de pièces qui s'interpénètrent | 206 | 298 | 316 |

Contrôles manquants des assemblages incomplets :

- EXEMPLE-1 : 4 pieds et 3 continuités de faîtage, moment hors du plan non vérifié.
- EXEMPLE-2 : 14 pieds, ancrage dans le béton non vérifié faute de cotes d'ancrage.
- EXEMPLE-3 : 16 pieds pour la même raison ; 12 membrures soudées aux poteaux, paroi du poteau non vérifiée ; 12 nœuds de ferme à moins de 30°, hors du domaine programmé. En plus, 3 soudures de membrure au faîtage ne sont pas définies.

Semelles (x × y × épaisseur) : EXEMPLE-1, 6 de 1,8 × 1,8 × 0,3 m et 2 de 0,8 × 1,2 × 0,3 m ; EXEMPLE-2, 8 de 1,7 × 1,7 × 0,3 m et 6 de 0,8 × 1,2 × 0,3 m ; EXEMPLE-3, 10 de 2,2 × 2,2 × 0,45 m et 6 de 1,2 × 1,7 × 0,3 m. Leur statut est « implémenté, non validé ».

## 5. Avant et après correction

EXEMPLE-1 et EXEMPLE-2 : charges, efforts, déplacements, taux des barres, masses et fondations **identiques**. Seuls changent les plats, de 105 à 104 mm (8 lisses de l'EXEMPLE-1) et de 75 à 74 mm (36 lisses de l'EXEMPLE-2).

| EXEMPLE-3 | Avant | Après |
|---|---|---|
| Fausses alertes de pannes | 54 | 0 |
| Masse | 26 018 kg | 26 335 kg (+1,2 %) |
| Membrures supérieures | SHS 140 × 6,3 : 31 % | SHS 90 × 8 : 40 % |
| Membrures inférieures | SHS 180 × 8 : 28 % | SHS 150 × 10 : 38 % |
| Pannes | IPE 200 : 65 % | IPE 220 : 47 % |
| Contreventements | L 60 × 5 : 62 % | L 60 × 4 : 65 % |
| Âmes de ferme | 79 % | 81 % |
| Combinaisons gardées | 318 | 319 |
| αcr X / Y | 30,4 / 233 | 29,9 / 189 |
| Tête de poteau, X | H/208 | H/204 |
| Assemblages satisfaits / incomplets | 354 / 40 | 354 / 40 |
| Interpénétrations | 312 | 316 |

Les profilés changent parce que la place du plat entre maintenant dans la recherche. La solution est plus lourde de 317 kg et compte 4 interpénétrations de plus : ce n'est pas une amélioration de l'ouvrage, mais un contrôle de plus. Durée après correction : 1 456 s contre 943 s, **non comparable**, car d'autres calculs tournaient en même temps.

## 6. Audit révisé

**Ce qui change par rapport au rapport de la 0.12.0**

| Sujet | Rapport 0.12.0 | Révision |
|---|---|---|
| Conception automatique | Partiel | Partiel, **et non fabricable telle quelle** |
| Plans et NC1 issus de la conception | Partiel | Ne pas utiliser avant étude des nœuds |
| Attaches par plat d'âme | Contrôlées | Un contrôle manquait (D20), ajouté |
| Interférences | Non mentionnées | 206, 298 et 316 dans les démonstrations |
| Défauts connus | D1 à D18 | D1 à D21 ; D21 reste ouvert |
| Combinaisons gardées citées pour D18 | 332 pour la solution | 315 pour la solution ; 332 pour le modèle intermédiaire |

**Déclaré par les essais automatiques**

| Où | Résultat pour la 0.12.1, commit `c2c40ad` |
|---|---|
| Linux | 642 réussis, 4 non exécutés, 0 échec |
| Windows Server 2025, essai n° 30 | 620 réussis, 26 non exécutés, 0 échec ; comparaison PyNite : 67 réussis |
| Logiciel installé, Windows Server 2025 et Windows 11 ARM | 20 contrôles réussis sur chacun ; installation et désinstallation réussies |
| Mise à jour depuis la 0.1.0 | Réussie sur Windows Server 2025, données conservées |

Installateur `CalculCharpentes-0.12.1-installation.exe`, 136 Mo, SHA-256 `6a5f994049ad8b72c09a161bb5cbc22e156485cba93439173ef70ecf43b190e3` (GitHub, Actions, essai n° 30, 90 jours).

**Niveaux de préparation**

| Niveau | État |
|---|---|
| Développement terminé | Non atteint |
| Essais automatiques réussis | Atteint |
| Validation indépendante | Non atteint |
| Usage pilote | Partiel : en double calcul seulement |
| Commercialisation | Non atteint |

**Données non vérifiées ou indisponibles**

- Relecture par un ingénieur structure : aucune.
- Textes officiels des Eurocodes : indisponibles. Annexe nationale : non confirmée.
- Windows 10, Windows 11 sur Intel ou AMD, Excel réel, machine NC1 : jamais essayés.
- Taux d'assemblages et de fondations des trois projets : non comparés à un autre logiciel.
- Effet des interpénétrations sur la résistance : non évalué.
- Durée du hall à fermes après correction, seul sur la machine : non mesurée.

**Priorité suivante** : corriger la disposition des pièces aux nœuds (D21), avant toute nouvelle fonction.

## Sources

Commits : `5c58d0c` (avant D18), `817a830` (D18), `cb4e78a` (0.12.0), `8419fb8` (rapport PDF), `c2c40ad` (D19 à D21, 0.12.1).

| Fichier au commit `c2c40ad` | SHA-256 |
|---|---|
| `src/charpente/detail/pieces.py` | `604217f6451b79643dc85a74cc5a98f4eb3a96aba28510438a6e8593ad3a1351` |
| `src/charpente/normes/ec3_assemblages.py` | `aac2bc83feb6c040aaa9e2f2628d98898a321b64ee068c22152f51138db1eb71` |
| `src/charpente/conception/attaches.py` | `1a8b0e55826c30fda3bfc5452a9898b1b80921f49429c121729bddf29a2f7204` |
| `src/charpente/conception/dimensionnement.py` | `331367b20421449e54cc527b6436f304765848e9a61ca032094c383d2a73a47d` |
| `src/charpente/conception/atelier.py` | `e7dc17c096f3cdb039a16f8e18819d47ffa0d92bb706631d5eacc11f329b4012` |
| `src/charpente/rapports/pdf.py` | `6204c3c7e4b4f4a667d027cf9ba918413748f1958785c5aba00727d9b52885e5` |
| `tests/test_attaches_support.py` | `c32fc2edbe7c41d07690fb31d7a8d78623294deff025fd8016f32a0683f50916` |
| `docs/RAPPORT_AUDIT_FINAL_LOGICIEL_CHARPENTES_METALLIQUES.pdf` | `2b31378a84f0d5ac9834cbb0cb41a54f7f50f3c885361ab4dc1efae499ad81d1` |

Pour refaire les relevés : `outils/relever_projet.py` et `outils/comparer_projet_pynite.py`.
