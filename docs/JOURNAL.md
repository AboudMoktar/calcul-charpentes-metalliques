# Journal du développement

Pour l'examen indépendant du dépôt. Une étape par changement significatif, la plus récente en tête. Le code de chaque version se retrouve par le SHA de son commit : `git checkout <SHA>`.

**Vocabulaire.** « Essayé » : des essais automatiques écrits par l'auteur du code passent. « Comparé » : confronté à un exemple publié ou à un autre logiciel, nommé. « Validé » n'est employé pour aucune fonction : aucun ingénieur structure n'a relu ce logiciel.

## Versions

| Version | Commit | Essai Windows | Linux | Windows | Comparaison PyNite | Installateur, SHA-256 |
|---|---|---|---|---|---|---|
| 0.25.1, **candidate, non fusionnée, non publiée** (branche `v6/qualification-0.25.1`). La 0.17.1 reste la version de référence | `a52a79832a7a0206edc604d45d2c730a424f9400` | n° 53197053398 : Windows Server 2025 et Windows 11 (ARM) réussis | 1295 réussis, 4 non exécutés (commit `3f7129b`, seul le guide change ensuite) | 1267 réussis, 32 non exécutés | 73 réussis | `f59c84d182cf8235c9c6224f3feb0f0a93dddf9c0c1c3bb57da7a3457561e9c1` (142 Mo) |
| 0.25.0, **candidate, non fusionnée, non publiée** (branche `v6/solveur-industriel`). La 0.17.1 reste la version de référence | `45053b150dce3ce175b9ffab0e3bdfdab9a2b6e2` | n° 53157122403 : Windows Server 2025 et Windows 11 (ARM) réussis | 1243 réussis, 4 non exécutés | 1215 réussis, 32 non exécutés | 73 réussis | `d7ec2f94e4b4aa97d515293ad05825fe84e21ae082fb97e88b8b065833f75dd0` (142 Mo) |
| 0.24.0, **candidate, non fusionnée, non publiée** (branche `v6/batiments-etages`). La 0.17.1 reste la version de référence | `a9770fda4aa5451294e863017b35d29cb75081f3` | n° 53051040153 : Windows Server 2025 et Windows 11 (ARM) réussis | 1123 réussis, 4 non exécutés | 1095 réussis, 32 non exécutés | 73 réussis | `96df0bc93066f9ff5f1dc5862ef8f3b11fb6e124601547fee504543e71919e3c` (142 Mo) |
| 0.23.0, **candidate, non fusionnée, non publiée** (branche `v6/fiabilite-chargements`). La 0.17.1 reste la version de référence | `9b38ffdbac9cfbab0399b5b5ac8b822da2bb8852` | n° 52998149430 : Windows Server 2025 et Windows 11 (ARM) réussis | 1085 réussis, 1 échec, 4 non exécutés au passage complet du commit `7cacea3` ; l'essai en échec, complété, réussit seul (voir l'étape 15) ; pas de second passage complet | 1058 réussis, 32 non exécutés | 73 réussis | `9a3a20987132b051a2d31047038935df55f721311617183a3be3ea785000432a` (142 Mo) |
| 0.22.0, **candidate, non fusionnée, non publiée** (branche `v6/combinaisons-equilibre`). La 0.17.1 reste la version de référence | `be7388679dfcce8f018fbac7268e8405ef086974` | n° 52864338545 : Windows Server 2025 et Windows 11 (ARM) réussis | 1042 réussis, 4 non exécutés | 1014 réussis, 32 non exécutés | 73 réussis | `0a7b8b3cd8242f68bc03b91a62a23ba700c5a5c9aafc1efaae4fe09f466752ad` |
| 0.21.0, **candidate, non fusionnée, non publiée** (branche `v6/plateforme-automatisation`). La 0.17.1 reste la version de référence | `15b3a622700d4daf54f0af066b3dbd023aca0458` | n° 52856990425 : Windows Server 2025 et Windows 11 (ARM) réussis | 1033 réussis, 4 non exécutés | 1005 réussis, 32 non exécutés | 73 réussis | `d864e8cc5095b187547508097aeb3123041c57076f9cfccd08d744d45664417d` |
| 0.20.0, **candidate, non fusionnée, non publiée** (branche `v5/moteur-plaques-barres`). La 0.17.1 reste la version de référence | `163381c76fdb9300ddede7401a3fefe00558c1ea` | n° 52844712676 : Windows Server 2025 et Windows 11 (ARM) réussis | 1000 réussis, 4 non exécutés | 972 réussis, 32 non exécutés | 73 réussis | `ab9176f85e9441b3c4329b5805fb15a88e7d4acc0d5b41b567e4c27a9d2f07a3` |
| 0.19.0, **candidate, non fusionnée, non publiée** (branche `v5/moteur-seisme-phases-parties`). La 0.17.1 reste la version de référence | `7320ba5f56de83a7549c8990ddd099279600bd2b` | n° 52825998179 : Windows Server 2025 et Windows 11 (ARM) réussis | 972 réussis, 4 non exécutés | 944 réussis, 32 non exécutés | 73 réussis | `acf28d9d74cbb7b3d5c333505fb16d0204a7682d01cd8c27b4e41f781f3716b3` |
| 0.18.0, **candidate, non fusionnée, non publiée** (branche `v5/moteur-grands-deplacements`). La 0.17.1 reste la version de référence | `914a3407111df439f55ac9dd2c69560c3bbc753d` | n° 52796622702 : Windows Server 2025 et Windows 11 (ARM) réussis | 938 réussis, 4 non exécutés | 910 réussis, 32 non exécutés | 73 réussis | `651f88bf1598803ddb00a3c19dc6136d08c2aa087340051c69a2b0b3f6a5dd26` |
| 0.17.2, **candidate, non fusionnée, non publiée** (branche `v5/corrections-0.17.2`). La 0.17.1 reste la version de référence | `a3a0f227771bac21efed75597c6fd6651d77eb24` | n° 52345060844 : Windows Server 2025 et Windows 11 (ARM) réussis | 900 réussis, 4 non exécutés | 872 réussis, 32 non exécutés | 73 réussis | `9541a4fdb15d111cc3b3b9bc8d5081249d629803a05fd63668f49a1976882a61` |
| 0.17.1, **candidate, non fusionnée, non publiée** (branche `v5/corrections-normatives-d64-d56-d23`) | `06d4e58f70f82ed7330eed407e915ec57c28188a` | n° 52261156664 : Windows Server 2025 et Windows 11 (ARM) réussis | 881 réussis, 4 non exécutés | 853 réussis, 32 non exécutés | 73 réussis | `b1f3be8b25255551d33c9e959d2a0dfeaccaca5d5272fde2bd6edc1bc30c04b6` |
| 0.15.2, **correctif de `main` pour D67, non fusionné, non publié** (branche `hotfix/0.15.2-d67-installateur`, son propre journal) | `edbb28426f2d93299fcd63a96ae726eabfe6c109` | n° 52250429424 : Windows Server 2025 et Windows 11 (ARM) réussis | 768 réussis, 4 non exécutés | 740 réussis, 32 non exécutés | 73 réussis | `52e2bf6f7b37f2e41caaa175f9da2c8d0667c7fd437e980fe442084cf0f03d05` |
| 0.17.0, **candidate, non fusionnée, non publiée** (branche `v5/qualification-professionnelle`) | `759f0b5f84811f7524ed3ada7db0a8f5ff4a1d83` | n° 52226940753 : Windows Server 2025 et Windows 11 (ARM) réussis | 834 réussis, 4 non exécutés | 806 réussis, 32 non exécutés | 73 réussis | `bfeefccfb799176b3e38dfd90e13b72332205475f548baa89e556c33f45103e4` |
| 0.16.0, **candidate, non fusionnée, non publiée** (branche `v5/composants-audit`) | `0a17657d0378c3eb267560efaa79419e8e932bcf` | n° 52165494415 : Windows Server 2025 et Windows 11 (ARM) réussis | 804 réussis, 4 non exécutés | 776 réussis, 32 non exécutés | 73 réussis | `cfdd894a6c4c8320bffa5e359b8d53dccf998684d9edeba3a45a1d2d056a24eb` |
| 0.15.1, fusionnée dans `main` le 27/12/2026 avec l'accord de l'utilisateur (`d2b3146463f218d1eb3ae8823867a317dd934b1e`) | `38481c8a7e85aca66f53a4f479d0c33e4c7ddf03` | n° 52125336708, puis n° 52133021199 sur `main` : Windows Server 2025 et Windows 11 (ARM) réussis | 762 réussis, 4 non exécutés | 734 réussis, 32 non exécutés | 73 réussis | `36f16799dcf19f1f0476a640709763ed97b89f967f01b4f6ed6aa75a28d204e1` ; `main` : `26d58e4fdfc3511d2e3574aca2e89d7d7aa6c28ac96417cf9e579b3ca4b83fb2` |
| 0.15.0, **non fusionnée dans `main`** | `d0fc7784af270fd3deaf1d10faeb0ea15bd07b41` | n° 52026037860 : Windows Server 2025 réussi, **Windows 11 non démarré, puis échoué** (27/12 : plus de dix minutes d'auto-contrôle, D47) | 759 réussis, 4 non exécutés | 731 réussis, 32 non exécutés | 73 réussis | `d5a4a0ed69f3308176ff6196373e72873f0062fa7b2b375f1aaf7a0272a76bda` |
| 0.14.0 | `f399044af662351259a8ccd6ec527a1d1456878b` | n° 41 | 693 réussis, 4 non exécutés | 665 réussis, 32 non exécutés | 73 réussis | `e587f1d94745c00260878477f2a5bc82eeba22a97a9541f663b47ca62d61edd7` |
| 0.13.0 | `b15c8d9a29582e618d2e94acb88f8f181f8adbfc` | n° 37 | 656 réussis, 4 non exécutés | 634 réussis, 26 non exécutés | 67 réussis | `006d217e811bee26d96a8b41c2ef442415adb98c078d6a8edd876de9ce8bc51f` |
| 0.12.1 | `d43cdd242d6cb01944b0a350062f727613ef91ea` | n° 31 | 642 réussis, 4 non exécutés (sur `c2c40ad`) | 620 réussis, 26 non exécutés | 67 réussis | `6bea9ec833d1af82f86f6949360883289c0f9eadb3669e4a1bf608bf4e88f81b` |
| 0.12.0 | `cb4e78ad3e11077cbb7b18f92ad6b0b496a0300c` | n° 29 | 635 réussis, 4 non exécutés (sur `e3da6d5`) | 613 réussis, 26 non exécutés | 67 réussis | `12be2e67649cbdc37a78ca9ac6e5a27ecc1f2867d56d4f850c6252dac49da434` |
| 0.11.0 | `96393d95518889d7817aa890ebcd6d5ba9ddc0b7` | n° 26 | 571 réussis, 1 non exécuté | 547 réussis, 25 non exécutés | 67 réussis | `8ebe10f81d461e11218f43dbc2a6ffa8baefc9cf8b77ba8f3c55374714ef9120` |
| 0.10.0 | `bf8adf472f8144912f881bf34fba83faeb1123ef` | n° 22 | 502 réussis, 1 non exécuté | 479 réussis, 24 non exécutés | 67 réussis | `08a48648d546e00fd36908ab0043f510a19f405b35f07aff3e5425369063b1b1` |
| 0.9.0 | `d391b8a275c21869b15e358865e9eb87b3cd26df` | n° 17 | voir [revue](REVUE_0.9.0.md) | 476 réussis, 21 non exécutés | 64 réussis | `0e10f987641de31d84173331b19e735cf04769c15d0aca34038eb0849aa49f8b` |

Les étiquettes Git ne sont pas publiées : la session de développement n'a pas le droit d'en pousser. Versions 0.1.0, 0.2.0 et 0.2.1 : dans l'historique (`bb8be88`, `3a4e334`, `f157839`). La 0.2.0 ne doit pas servir. Avant l'étape 1, le détail est dans les revues par version et dans le [registre des corrections](REGISTRE_CORRECTIONS.md).

**Reproductible, dans quelle mesure ?** Le code, les essais et les résultats de calcul le sont. L'installateur ne l'est pas octet pour octet : deux constructions du même code donnent deux empreintes (essais n° 30 et n° 31). Celle qui compte est celle du tableau.

**Essais non exécutés, raisons.** Sous Linux : ils demandent Windows (conteneur d'application, 3) ou PowerShell (1). Sous Windows : 23 comparaisons PyNite sautées au premier passage puis rejouées à part, et 3 essais Unix.

## Étapes

### Étape 19 : stabilité, torsion, points tenus, données, version 0.26.0 candidate (02/01/2027)

- **Demande** : mission « transformation, fiabilisation et qualification professionnelle ». Branche `v6/stabilite-profils-ouverts`, partie de la 0.25.1. `main` et la 0.17.1 ne changent pas. Priorités 1 et 2 seulement ; les suivantes sont planifiées, non commencées.
- **Diagnostic** : cinq relectures séparées de la 0.25.1, toutes « refusé en l'état ». Registre, matrices, plan et décisions attendues : [qualification de la 0.26.0](QUALIFICATION_0.26.0.md).
- **Ajouté** : torsion avec gauchissement des profilés ouverts ; cornières par leurs axes principaux ; seuils d'instabilité en grands déplacements ; **fixité des points tenus calculée, et longueur de flambement qui en découle** ; vent et épreuves des ponts roulants, torsion des rails ; révision et empreinte dans les fichiers NC1, IFC et STEP.
- **Les relectures séparées de la 0.26.0 avant livraison** l'ont refusée aussi, cinq fois de suite. Les corrections de la cinquième n'ont pas été relues par un tiers. Les défauts les plus graves : points crus tenus alors que rien ne les tient ; claquage d'une poutre cintrée rendu sans alerte ; cornière fléchie sous-estimée, régression du travail en cours ; analyse gardée « à jour » après un changement d'équipement. Ce que les essais de ces corrections prouvent, et ne prouvent pas, est écrit [en tête du registre](QUALIFICATION_0.26.0.md#registre-des-défauts). Les troisième et quatrième ont surtout refusé la fixité des points tenus : longueurs trop courtes dans des cas particuliers, puis fermes et immeubles contreventés refusés à tort. Verdicts : [registre](QUALIFICATION_0.26.0.md#relectures-de-la-0260).
- **Essais antérieurs modifiés** : `test_defauts_0_10_0.py`, seuil de 1,5 à 1,3, raison écrite sur place ; `test_revue_020.py`, une analyse importée n'est plus « à jour » ; `test_ponts.py`, vent hors service abaissé (le pont d'essai basculait avec les coefficients de l'équilibre) et limite de 1 500 combinaisons ; `test_grands_deplacements.py`, un avertissement de grand déplacement est maintenant attendu ; `test_dependances.py`, les contrôles ont leur propre clé ; `test_demonstrations.py`, poteaux tordus de la 0.13.0 contrôlés en contraintes élastiques, 153,5 MPa recalculés à la main ; `test_interface.py`, état provisoire essayé avec deux combinaisons posées à la main, sinon le projet d'une version passée refait les siennes. ; `test_reductions.py`, 0,1 % admis du côté sûr au lieu de l'égalité, le αcr d'ensemble étant celui des charges entières ; `test_version_0_17_2.py`, champ nouveau retiré. Aucun essai supprimé.
- **Effet sur les projets existants** : base au schéma 8, aucune donnée convertie. Tout est à refaire au premier passage. Les neiges, vents et séismes générés avant la 0.26.0 sont signalés. Des barres peuvent passer de « satisfait » à « non satisfait » ou « incomplet ».
- **Non corrigé** : voir les lignes « Ouvert » et « Bloqué » du registre.

### Étape 18 : corrections et qualification technique, version 0.25.1 candidate (01/01/2027)

- **Demande** : mission « 0.25.1 », consolider la 0.25.0 avant la phase 7. Branche `v6/qualification-0.25.1`, partie de la 0.25.0. `main` et la 0.17.1 ne changent pas. Phase 7 non commencée.
- **Défauts de la 0.25.0 trouvés et corrigés, côté non sûr** :
  1. pont roulant au second ordre : à effort égal au premier ordre, l'état gardé pouvait être le moins chargé. 7 à 25 % de l'effort d'un poteau manquaient, 52 % sur une ossature presque instable. Les états sont maintenant jugés aussi par l'analyse au second ordre ;
  2. αn : les étages étaient comptés dans tout le modèle. Un poteau sous deux étages était réduit comme s'il en portait cinq ;
  3. αA : travées continues additionnées, maille désignée de deux façons comptée deux fois, continuité des solives prise pour de l'aire ;
  4. déversement d'un profilé reconstitué à semelles inégales : Mcr surestimé de 57 % quand la petite semelle est comprimée. Terme de Wagner ajouté ;
  5. galet au droit d'un appui : 0,3 % d'effort tranchant non déclarés ; deux ponts en contact : 1 à 2 %.
- **Autres défauts corrigés** : analyse refusée sur de longues halles, rails coupés trop court ; planchers du générateur sans usage, donc réductions toujours refusées ; deux poutres continues qui se croisent en un point du modèle refusées par les surfaces ; message de déversement qui nommait un poteau au lieu de la solive.
- **Les six cas d'OpenSees** : arrêts numériques **et** instabilité réelle, séparés. [Détail](VALIDATION_SOLVEUR.md#bâtiments-à-étages). Les blocages de la 0.25.0 restent un diagnostic, jamais une correction.
- **Rectifications de documents** : les parts de charge « 55, 50, 29, 53 et 93 % » de la 0.25.0 étaient à quatre tronçons, non aux seize de l'option ; la matrice disait le flambement par torsion des cornières couvert : il ne l'est pas ; la réserve sur le tableau 2.2 de l'EN 1991-3 est levée, celle sur le texte de φ3 est gardée.
- **Références indépendantes ajoutées** : exemple publié d'Aix-la-Chapelle ; halle balayée par OpenSees, 870 et 1 976 calculs ; coques OpenSees pour Mcr et Ncr ; rigidité tangente d'OpenSees dans les six cas ; solutions exactes pour les appuis, les maintiens et le défaut en arc.
- **Essayé et écarté** : un élément de coque trop raide de 30 % sur un cas connu ; les valeurs propres de la tangente des coques, incomplète.
- **Performances** : 3 078 barres au second ordre, 12 min 06 s contre 11 min 53 s, mêmes résultats. [Mesures](PERFORMANCES.md).
- **Essais antérieurs modifiés** : deux appels de `test_ponts.py` suivent la nouvelle signature interne, mêmes exigences. Aucun essai supprimé ni affaibli.
- **Effet sur les projets existants** : base au schéma 8, aucune donnée convertie. Un pont généré en 0.25.0 et analysé au second ordre reçoit un avertissement : générer de nouveau ses charges. Les taux changent pour les barres réduites par αA ou αn, et pour les profilés à semelles inégales fléchis.
- **Non corrigé, à décider par un ingénieur** : torsion des cornières ; torsion d'un profil en U chargé hors de son centre de cisaillement ; règles choisies pour mesurer A et compter des étages inégaux ; vent en service Fw* ; charge de bifurcation pas toujours signalée par les grands déplacements.

### Étape 17 : solveur, second ordre des grandes structures, charges industrielles, variantes, version 0.25.0 candidate (01/01/2027)

- **Demande** : mission « 0.25.0 et suivantes », phases 1 à 6. Branche `v6/solveur-industriel`, partie de la 0.24.0. `main` et la 0.17.1 ne changent pas.
- **Rectification** : le rapport de la 0.24.0 disait « couplage flexion-torsion non calculé ». Signalé par le propriétaire : l'option « grands déplacements » le calcule depuis la 0.18.0. La phrase n'était vraie que du second ordre P-Δ. [Qui calcule quoi](VALIDATION_SOLVEUR.md#flexion-torsion-et-stabilité-qui-calcule-quoi).
- **Cause des trois cas sans équilibre** : des poutres se renversent dans le modèle corotationnel d'OpenSees. Le second ordre du logiciel n'a pas de défaut à cet endroit. Poutres tenues, les six cas ont leur équilibre. [Détail et limites](VALIDATION_SOLVEUR.md#bâtiments-à-étages).
- **Ajouté** : avertissement de barre renversée, et message de charge limite qui nomme le déversement ; états du second ordre gardés sur le disque sans arrondi ; ponts roulants, machines, cuves, tuyauteries, bibliothèque ; permanentes d'origines distinctes ; réductions αA et αn ; variantes ; deux écrans. [Détail](CHARGES_INDUSTRIELLES.md), [sécurité du dépôt](SECURITE_DEPOT.md).
- **Trouvé par les essais ou en relisant** :
  1. la barre renversée n'était jamais signalée en grands déplacements : l'appel était dans la mauvaise branche ;
  2. les efforts transversaux d'un pont allaient pour la plus petite part à la poutre la plus chargée, **du côté non sûr**. Les essais d'équilibre ne le voyaient pas. Trouvé en relisant la norme, corrigé, essai ajouté ;
  3. à 16 positions par travée, le moment d'une poutre continue était sous-estimé de 0,6 % : une seconde recherche resserre les places ;
  4. les états retenus passaient à 348 pour trois travées, un par abscisse ; suivis par travée, 49 ;
  5. avec un pont, du vent et de la neige, la génération des combinaisons était refusée à l'écran (plus de mille) : elles sont triées d'office ;
  6. une variante de géométrie ramenait les profilés du premier jour : elle part maintenant de ceux du modèle.
- **Échec au premier passage Windows**, n° 53135527517 (commit `a174fd2`) : 1209 réussis, 2 échecs, 32 non exécutés. Windows n'efface pas un fichier encore ouvert : les fichiers de travail d'une analyse temporaire seraient restés sur le disque. Ils sont maintenant repris à l'analyse suivante, à la fermeture, et les orphelins purgés à l'ouverture. Le deuxième passage, n° 53144920192 (commit `0f01c03`), a réussi ses 1215 essais et l'installation, puis a été arrêté par la durée permise de 90 minutes : portée à 180.
- **Essais antérieurs modifiés** : `test_analyse_trop_grande_refusee_avant_de_commencer` (la limite a changé de nature : place sur le disque, mémoire d'une seule combinaison) ; `test_d64_option_eteinte_ne_perime_aucun_ancien_projet` (champs nouveaux retirés du projet reconstitué, même valeur figée) ; deux listes de tableaux de la descente de charges, qui en a un de plus ; nombre d'écrans. Leurs autres exigences restent les mêmes. Aucun essai supprimé.
- **Base inchangée, schéma 8.** Une analyse gardée sur le disque n'est ni sauvegardée, ni exportée : elle se refait.
- **Non fait** : phases 7 à 9 de la mission. Plans vers modèle 3D, assemblages et fondations dans l'enchaînement, qualification par un tiers.

### Étape 16 : générateur de bâtiments à étages, version 0.24.0 candidate (31/12/2026)

- **Demande** : même mission, phase 5 et début de la phase 6. Branche `v6/batiments-etages`, partie de la 0.23.0. La phase 4, charges industrielles, passe après : elle a besoin de planchers et de niveaux pour poser cuves et machines, et la mission demande le générateur juste après l'audit.
- **Ajouté** : assistant « Bâtiment à étages », trois systèmes de stabilité, planchers sans raideur supposée, trémies, zones, damier, vent, défauts d'aplomb par étage ; de là, l'enchaînement va jusqu'à la note et aux plans.
- **Trouvé par les essais** :
  1. des diagonales simples dans les planchers flambaient sous le vent : croix de tirants par défaut ;
  2. le défaut d'aplomb d'un étage oubliait la charge descendue par les diagonales ;
  3. les poutres au vent traversaient une trémie : elles prennent une travée libre, et le bilan le dit quand il n'y en a pas.
- **Trouvé par les mesures à grande taille**, après un premier passage complet réussi (commit `c777138`, essai Windows n° 52998152786) :
  1. sur 2 874 barres, la recherche des tirants détendus était refusée après 80 tours alors qu'elle convergeait. Une barre à la fois : la cause. Elle change maintenant par groupes ; 9 tours suffisent. États comparés à ceux de l'ancienne recherche sur 32 combinaisons : identiques, sauf une croix presque sans effort, au milieu d'un plancher, où l'une ou l'autre diagonale peut se tendre (écart local de 0,5 % du déplacement le plus grand, sans effet sur les maximums). L'ancienne version avait déjà cette double solution ;
  2. la « vue en plan » superposait tous les planchers et arrêtait un poste de 8 Go à 5 000 barres : un plan par plancher, planchers identiques regroupés ;
  3. la vérification des barres copiait les résultats dans chaque processus : elle se fait sur place quand la mémoire manque ;
  4. une analyse trop grande est refusée avant de commencer, avec la raison.
- **Échec au passage Windows n° 53039203002** (commit `9739b73`) : le modèle espion a montré que les plans lisaient l'origine du bâtiment sans que leur empreinte en dépende. Un plan périmé aurait pu rester annoncé à jour. Corrigé dans `structure.dependances`.
- **Mesures** : [quatre tailles, de la création à la note](PERFORMANCES.md).
- **Comparaison nouvelle** : deux bâtiments entiers contre OpenSees. [Détail](VALIDATION_SOLVEUR.md#bâtiments-à-étages).

### Étape 15 : audit de la 0.22.0, doubles comptages, groupes de charges, (6.10a/b), version 0.23.0 candidate (31/12/2026)

- **Demande** : mission « 0.23.0 et suivantes », phases 1 à 3. Branche `v6/fiabilite-chargements`, partie de la 0.22.0.
- **Trouvé par l'audit** :
  1. une charge de surface ressaisie sur une barre comptait deux fois, sans aucun signal ; de même pour deux surfaces superposées, et pour le poids propre demandé par deux cas permanents ;
  2. aucune charge directe ne disait d'où elle venait ;
  3. « en damier » demandait 2ⁿ combinaisons et ne savait pas placer une charge sur une partie d'une surface ;
  4. l'approche 1 de l'EN 1997-1 était refusée, faute de jeu C ;
  5. le séisme et les ancrages étaient affichés « non réalisés » dans la liste des normes, alors qu'ils sont programmés.
- **Trouvé par les essais** : la première écriture des travées alternées oubliait les réactions minimales (soulèvement) ; la comparaison à toutes les dispositions l'a montré, elles ont été ajoutées.
- **Comparaisons nouvelles** : exemple de Bruxelles 2008 (six réactions), Dlubal 001910 pour l'approche 1, équation des trois moments. [Détail](COMBINAISONS.md).
- **Anciens projets** : combinaisons identiques sur les 25 modèles de démonstration. **Base au schéma 8.**
- **Échec au premier passage complet**, Linux et Windows : l'essai d'empreinte des anciens projets ne connaissait pas les champs nouveaux. Contrôle fait avec la 0.22.0 elle-même : 26 empreintes sur 26 identiques, le logiciel était juste. L'essai nomme maintenant ces champs et fige la valeur calculée par la 0.22.0.

### Étape 14 : situations accidentelles, damiers, équilibre EQU, version 0.22.0 candidate (31/12/2026)

- **Demande** : priorité 4 de la mission. Branche `v6/combinaisons-equilibre`, partie de la 0.21.0.
- **Constat** : un cas « Accidentelle » saisi par l'utilisateur n'entrait dans aucune combinaison ; un avertissement le disait, rien ne le combinait. Plusieurs cas d'exploitation étaient toujours pris ensemble, sans le dire.
- **Ajouté** : combinaisons (6.11b), option « en damier », contrôle de l'équilibre d'ensemble dans la descente de charges. Coefficients du tableau A1.2(A) réglables avec l'annexe nationale.
- **Projets existants** : leurs combinaisons ne changent qu'à la prochaine génération.

### Étape 13 : surfaces de charge, descente de charges, enchaînement automatique, version 0.21.0 candidate (30 et 31/12/2026)

- **Demande** : mission « plateforme professionnelle automatisée ». Branche neuve `v6/plateforme-automatisation`, partie de la 0.20.0. `main` et la 0.17.1 ne changent pas.
- **Constat de départ** : les vérifications n'étaient gardées qu'en mémoire ; plans et notes périmés n'étaient pas signalés ; aucune charge au m² hors des halls ; aucune descente de charges.
- **Ajouté** : écrans Chargements et Automatisation ; surfaces de charge refaites à chaque analyse ; douze étapes avec empreintes, propositions de profilés à accepter, visas nominatifs, passages inscrits.
- **Trouvé par les essais** : la vérification des barres lisait la charge critique αcr sans que son empreinte en dépende ; un essai à modèle espion garde désormais toutes les dépendances.
- **Base au schéma 7** : une version antérieure ne peut plus ouvrir une base mise à niveau ; sauvegarde faite avant.
- **Ce que l'enchaînement ne fait pas** : créer des assemblages, des fondations ou des charges. Le reste de la mission est dans la [feuille de route](FEUILLE_DE_ROUTE.md).

### Étape 12 : panneaux reliés aux barres, version 0.20.0 candidate (30 et 31/12/2026)

- **Demande** : le dernier point de la liste donnée par rapport à Hercule. Branche `v5/moteur-plaques-barres`, partie de la 0.19.0. `main` et la 0.17.1 ne changent pas.
- **Ajouté** : panneaux plans (tôles, voiles, planchers) maillés et calculés avec les barres, onglet Panneaux, résultats en couleurs, rapports. [Contrôles et limites](VALIDATION_SOLVEUR.md#panneaux-reliés-aux-barres).
- **Choix prudents** : second ordre, αcr, grands déplacements et phases sont refusés avec des panneaux, car la perte de raideur d'une tôle comprimée n'est pas calculée. Le tri des combinaisons ne lit que les barres : avec des panneaux, toutes les combinaisons sont gardées.
- **Sans panneau, rien ne change** : même solveur, mêmes empreintes des anciens projets.

### Étape 11 : séisme modal, phases de montage, parties de structure, version 0.19.0 candidate (30/12/2026)

- **Demande** : les trois calculs qui manquaient par rapport à Hercule. Branche `v5/moteur-seisme-phases-parties`, partie de la 0.18.0. `main` et la 0.17.1 ne changent pas.
- **Ajouté** : analyse sismique modale spectrale, calcul par phases de montage, extraction d'une partie dans un projet. [Contrôles et limites](VALIDATION_SOLVEUR.md#analyse-modale-phases-et-parties).
- **Défaut trouvé par la comparaison et corrigé** : les modes portant moins de 1 % de la masse rejoignaient le cas résiduel. Dans l'ossature en L, l'effort à la base manquait de 0,2 % et un effort était surestimé de 10 %. Le seuil est maintenant de 0,1 %.
- **Refus levé pendant l'étape** : les phases refusaient d'abord les barres en traction seule. Tous les halls faits par le logiciel en ont : la fonction leur était donc fermée. Elles sont maintenant suivies à chaque étape du montage.
- **Défaut ancien corrigé** : un formulaire pouvait dépasser la hauteur de l'écran. Pour un hall, celui des options faisait 1 700 points de haut, et son bouton Enregistrer était hors de vue. Il défile maintenant (`test_formulaire_plus_haut_que_l_ecran`).
- **Oubli ancien corrigé** : des forces sismiques qui n'entrent dans aucune combinaison sont maintenant signalées. Avant, rien ne disait que le séisme n'était pas vérifié. Les forces latérales sont aussi concernées.
- **Essais antérieurs modifiés** : `test_seisme_a_l_ecran` (le formulaire a deux champs de plus, les rangs lus par l'essai suivent, d'autres exigences s'ajoutent) et `test_d64_option_eteinte_ne_perime_aucun_ancien_projet` (il retire aussi du projet reconstitué les deux champs apparus en 0.19.0, comme à l'étape 10). Leurs exigences restent les mêmes.
- **Sans phase ni séisme, rien ne change** : même solveur, mêmes empreintes des anciens projets.
- **Reste, par rapport à Hercule** : plaques liées aux barres. Autres limites : [état des fonctionnalités](ETAT.md#limites-dans-les-fonctions-disponibles).

### Étape 10 : câbles et grands déplacements, version 0.18.0 candidate (30/12/2026)

- **Demande** : un moteur de calcul semblable à Hercule (SOCOTEC). Premier lot, sur la branche `v5/moteur-grands-deplacements`, partie de la 0.17.2. `main` et la 0.17.1 ne changent pas. Aucun code d'Hercule n'est repris : la méthode vient d'articles publiés, cités dans le module.
- **Ajouté** : analyse en grands déplacements et câbles, sur option. [Contrôles et limites](VALIDATION_SOLVEUR.md#câbles-et-grands-déplacements).
- **Défaut trouvé et corrigé pendant l'étape** : avec un premier pas de 50 %, le calcul sautait par-dessus un claquage et rendait l'équilibre d'après la ruine. Un contrôle de continuité du mouvement le refuse (`test_claquage`).
- **Défaut introduit puis corrigé pendant l'étape** : les réglages des câbles, même vides, changeaient l'empreinte du tri des combinaisons. Tout ancien projet était trié de nouveau. Vu par les démonstrations rejouées sous Windows (essai n° 52777647758, 8 échecs) ; sous Linux, le nouveau tri rendait les mêmes noms et seul le temps augmentait. Essai ajouté sur quatre projets passés.
- **Essai antérieur modifié** : `test_d64_option_eteinte_ne_perime_aucun_ancien_projet` retire aussi du projet reconstitué les réglages apparus en 0.18.0. Son exigence est la même.
- **Sans l'option, rien ne change** : même solveur, mêmes empreintes des anciens projets.
- **Reste, par rapport à Hercule** : analyse sismique modale complète, calcul par phases, calcul par parties de structure, plaques liées aux barres.

### Étape 9 : quatre corrections, version 0.17.2 candidate (28/12/2026)

- **D22, D32, D44** : les taux tirés d'une méthode hors norme (âme d'un I sous un plat, attaches proches, platine prolongée) donnent « Partiel » et non « Contrôles satisfaits ». Aucun nombre ne change dans les trois exemples : 98, 148 et 104 attaches changent d'état.
- **D69** : réglage de la poutre de roulement visible dans le formulaire.
- **Écran « Plans »** : il disait à tort que lire un DWG demande un convertisseur.
- **D64** : défaut en arc introduit dans l'analyse au second ordre, sur option. Comparé à des formules fermées et à OpenSees avec des poteaux réellement courbés. [Méthode, contrôles et limites](VALIDATION_SOLVEUR.md#défaut-en-arc-introduit-dans-lanalyse).
- **Essais modifiés** : `test_conception.py` et `test_version_0_15_0.py` exigeaient l'ancien état ; ils exigent maintenant « Partiel » pour ces seules méthodes, tous les autres contrôles restant satisfaits. `test_demonstrations.py` : relevés 0.17.2 ajoutés, anciens conservés.
- **Paquet Ubuntu de la 0.17.1**, sur la branche `v5/paquet-ubuntu` : même code, essai n° 52353546521 réussi sur Ubuntu 22.04 et 24.04.

### Étape 8 : D64, D56, D23, version 0.17.1 candidate (28/12/2026)

- **Départ** : `759f0b5f84811f7524ed3ada7db0a8f5ff4a1d83`. **Commits** : `0df53794adbe47a0970b056c1d809440f7212f9a` (journal de la 0.17.0, repris de `538b88a`), `85016ab19cdb9e1e54f40beb1f2c8b7bb44af624`, `d26568f15ea04436c30cc1a365f4d11970a842c0`, `06d4e58f70f82ed7330eed407e915ec57c28188a` (**commit essayé**). `main` n'est pas modifiée.
- **D64** : la 0.17.0 employait la longueur de flambement saisie, contre le texte et du côté non sûr. **D56** : elle donnait un taux sur le seul nombre de boulons. **D23** : nouvel état « Partiel » dans toutes les sorties. [Fiches](ETAT_DEFAUTS.md).
- **Défauts trouvés en chemin, côté non sûr, présents dans `main`** : D69 (réglage de poutre de roulement effacé) et D70 (cisaillement des boulons sous Mz).
- **Démonstrations** : trois ajoutées, 0.17.1. De la 0.16.0 à la 0.17.1, **aucun nombre ne change** ; 33 assemblages passent de « Contrôles satisfaits » à « Partiel ».
- **Essais ajoutés** : 26 fonctions dans `test_corrections_0_17_1.py`, une dans `test_interface.py`, une dans `test_demonstrations.py`. **Aucun supprimé.**
- **Essais antérieurs modifiés, à examiner** : dans `test_qualification_0_17_0.py`, trois demandent maintenant le maintien déclaré des bouts et l'état écrit du défaut en arc. `test_petit_hall_rejoue` compare la 0.17.1, et un nouvel essai garde la 0.15.0 et la 0.16.0 en n'admettant que le changement d'état. `test_tous_les_bouts_ont_un_assemblage` admet « Partiel » pour deux moments seulement, et interdit « Contrôles satisfaits » dans ce cas.
- **Échec avant le bon** : suite Linux sur `d26568f`, 880 réussis, 1 échec, ce dernier essai, qui ne connaissait pas l'état « Partiel ». Essais Windows 52253539112 et 52255372830 annulés, remplacés par un commit plus récent.
- **Non fait** : le défaut en arc n'est toujours pas modélisé ; le [protocole D23](protocole_d23/README.md) n'est pas exécuté ; D22, D32 et D44 gardent une simple réserve.
- **Solveur** : inchangé.

### Étape 7 : grandes structures, références doubles, dossier du bureau d'études, version 0.17.0 candidate (28/12/2026)

- **Commits**, branche `v5/qualification-professionnelle`, créée depuis `ea4595b15d14b0edc8309fb3283f4c69c3d92066`. **Commit essayé** : voir le tableau. `main` n'est pas modifiée.
- **Ajouté** : sept structures modélisées deux fois (logiciel et OpenSees 3.8) ; campagne de performances de 1 000 à 50 000 barres ; cornières comprimées par une aile (BB.1.2(1)B) ; condition du défaut en arc (5.3.2(6)) ; analyse interruptible ; vue 3D, volet de détail, couleurs, recherche ; tableaux et rapports sans coupure ; onze documents, dont le [dossier du bureau d'études](DOSSIER_BUREAU_ETUDES.md).
- **Défauts trouvés** : D62 à D68 du [registre](REGISTRE_CORRECTIONS.md). **D62 avait été introduit en 0.16.0. D67 est dans `main` depuis la 0.15.0 : une fois le logiciel installé, un pied sous deux moments ne se vérifie pas.** D64 : limite qui n'était pas annoncée pour la barre concernée. D23 reste **partiel**.
- **Régressions introduites puis corrigées pendant l'étape** : efforts sous la combinaison affichée disparus de l'écran (vu par la suite, essai inchangé) ; arrêt du dessin quand la barre choisie est masquée (vu en faisant les captures, essai ajouté).
- **Essais modifiés ou supprimés** : aucune ligne d’un essai antérieur n’est retirée. 30 ajoutés : 20 dans `test_qualification_0_17_0.py`, 8 dans `test_interface.py`, 2 dans `test_livraison.py`.
- **Démonstrations** : les trois projets 0.16.0 rejoués donnent les mêmes résultats ; aucune nouvelle démonstration.
- **Solveur** : mêmes équations, version 1.4. Changent : la recherche des nœuds, la référence de l'équilibre quand un appui est déplacé (D63), l'usage de la mémoire.
- **Essais Windows en échec avant le bon** : n° 52207292932 (outil de mesure employant un module absent de Windows), 52213205248 (essai de la vue réglé sur le rendu de Linux : seuil de pixels remplacé par une part du dessin), 52219186675 (suite réussie, exécutable défaillant : D68, qui a fait trouver D67). Annulés, remplacés par un commit plus récent : 52196869734, 52201235283, 52203941570.
- **Reste ouvert** : voir le [registre des risques et travaux restants](REGISTRE_RISQUES.md).

### Étape 6 : audit contradictoire de la 0.15.1, version 0.16.0 candidate (27/12/2026)

- **Commits**, branche `v5/composants-audit`, créée depuis `d42060d08dc44bf95ae4623ee5bc7c6e2c37d70b` : `e3a5d9099e7be8b85aa1987a4b8ac8c8873519dd`, `ca279ff920a8a523395c5049584a1fe8e8a7522f`, `0ccbee98b484e3b0d033707db00bca179bb5aecd`, `8d13a353a27e8413cc4a67b3d389022f995329fc`, `0a17657d0378c3eb267560efaa79419e8e932bcf` (**commit essayé**). `main` n'est pas modifiée.
- **Défauts trouvés** : D48 à D61 du [registre](REGISTRE_CORRECTIONS.md) ; D23, D28, D44 et D47 repris. **Du côté non sûr** : D23, D44, D48 et D49. D45 : contre-épreuve sans tri, aucun taux d'assemblage sous-estimé.
- **Ajouté** : 42 essais (`tests/test_audit_0_15_1.py`), campagne analytique, comparaison de trois bâtiments entiers à OpenSees au second ordre, relecture des exports pièce par pièce, démonstrations 0.16.0.
- **Essai antérieur modifié, à examiner** : `test_d23_platine_epaisse_sans_redistribution` attend un bras de levier de 65 mm au lieu de 70, donc une résistance plus faible. Aucun essai supprimé.
- **Démonstrations**, 0.15.0 → 0.16.0 : mêmes masses de profilés, mêmes états. EXEMPLE-1 : 2 combinaisons gardées de plus. EXEMPLE-3 : 1 de plus, taux d'un encastrement 0,835 → 0,840. EXEMPLE-2 : la recherche s'arrête sur une raideur d'encastrement de 15 440 kN.m/rad au lieu de 14 920. Recalculée sur l'assemblage final, elle vaut 14 922, soit 3,5 % d'écart pour un critère d'arrêt de 5 % ; les taux bougent de 0,005 au plus. La masse de la boulonnerie baisse (D60), par exemple 57,4 → 50,0 kg pour EXEMPLE-3.
- **Essais Windows annulés** par l'auteur, remplacés par un commit plus récent : n° 52154981136, 52160060492, 52161386216, 52164959636.
- **Reste ouvert** : D23 partiel, sans exemple chiffré ; domaine du tableau 7.13 (D28) non confirmé sur le texte officiel ; D22 comparé à un seul modèle numérique, de l'auteur ; cornières comprimées (BB.1.2) ; trois soudures de faîtage d'EXEMPLE-3 non définies ; NC1 jamais relus par un tiers ; aucun ingénieur n'a relu ces calculs.
- **Architecture** : inchangée, aucune dépendance nouvelle. **Solveur** : mêmes équations ; seuls les diagnostics d'échec changent.

### Étape 5 : durée de la conception, version 0.15.1 (27/12/2026)

- **Commits**, branche `v5/composants-noeuds` : `23e44098efdfe28459ef6bef24495d0db2c69072` (code et essais), `38481c8a7e85aca66f53a4f479d0c33e4c7ddf03` (documents ; commit essayé). La 0.15.0 n'est pas modifiée.
- **Défaut** : D47. L'essai de la 0.15.0 sur Windows 11, relancé le 27/12, a échoué : auto-contrôle interrompu à 600 s.
- **Modifié** : géométrie des nœuds et efforts des bouts de barre lus une seule fois par analyse ; assemblages vérifiés sur plusieurs processeurs, comme les barres l'étaient déjà. Aucune formule, tolérance, combinaison ou limite de temps modifiée. **Solveur inchangé.**
- **Durée de la conception du bâtiment d'essai**, sur les postes de GitHub, 0.14.0 → 0.15.0 → 0.15.1 : Windows Server 2025, 103 à 150 → 195 à 230 → 114 à 158 s ; Windows 11 ARM, 268 à 274 → non mesurée → 307 à 309 s. Auto-contrôle entier sur Windows 11 : environ 400 s pour 600 admises.
- **Résultats** : modèle et vérifications identiques au bit près sur le bâtiment d'essai ; les trois démonstrations, recalculées en entier, ne diffèrent que par la date et le numéro de version. Celles de la 0.15.0 restent donc la référence ; aucune n'a été ajoutée.
- **Essais** : trois ajoutés (`test_parallele.py`). Un modifié : `test_aucun_controle_sous_estime_par_le_tri_des_combinaisons` se fait maintenant sur place, car un processus séparé ne verrait pas le tri désactivé par l'essai.
- **Essai Windows en échec** : n° 52121612924, sur `23e4409` ; `ETAT.md` portait encore l'ancien numéro de version.
- **Limites** : celles de l'étape 4 restent toutes ouvertes, sauf l'essai sur Windows 11 ARM.

### Étape 4 : clôture technique, version 0.15.0 (26/12/2026)

- **Commits**, branche `v5/composants-noeuds` : `0134dcbe917561aad8ecfa1b376ee6ed6fbf80b5` (parois, pieds, bracons, coupe en V, montage, NC1), puis `d0fc7784af270fd3deaf1d10faeb0ea15bd07b41` (platines prolongées au faîtage, tri des combinaisons, plans des plats ; code qui a produit et rejoue les démonstrations 0.15.0). Entre les deux, `36652b8619419fa1c443f5888a08fcf8ace4639c`, version de travail : un essai mal écrit y échoue (`test_demonstrations.py`), et ses démonstrations, produites avant la correction de D44, ont été remplacées ; elles restent dans l'historique Git. La 0.14.0, `f399044`, n'est pas modifiée.
- **Ajouté** : contrôle du montage de chaque boulon et du jeu entre pièces ; pied sous deux moments et torsion ; pattes, boulons et trous des bracons ; coupe en V ; NC1 des cornières, des U, des tubes et des coupes biaises ; 27 calculs OpenSees de référence. **Modifié** : résistance de la paroi sous un plat ou un gousset (D22, D31, D32) ; lisse haute de long pan ; articulation des jambages à leur vrai pied ; combinaisons gardées pour les assemblages (D40) ; efforts de stabilisation conservés (D43) ; cotes des plans (D41) ; attaches au droit d'un joint de faîtage (D44) ; toutes les combinaisons gardées sont vérifiées pour chaque assemblage dont la résistance dépend de ses voisins (D45).

| Projet | Interférences 0.14.0 → 0.15.0 | Boulons contrôlés, défauts de montage | Acier (kg) | Assemblages 0.14.0 → 0.15.0 | Fichiers NC1, refus | Plans |
|---|---|---|---|---|---|---|
| EXEMPLE-1 | 0 → 0 | 340, 0 | 4 188 → 4 922 | 129 satisfaits et 6 incomplets → 143 satisfaits | 34, 0 | 58 |
| EXEMPLE-2 | 0 → 0 | 568, 0 | 11 610 → 12 174 | 224 satisfaits et 14 incomplets → 250 satisfaits | 38, 0 | 72 |
| EXEMPLE-3 | 3 → 0 | 740, 0 | 25 355 → 26 760 | 426 satisfaits et 16 incomplets → 458 satisfaits, **projet « Incomplet »** : trois soudures de membrure au faîtage non définies | 64, 0 | 121 |

- **Les pieds ne sont plus « incomplets » pour deux raisons** : les moments sont vérifiés, et les trois projets décrivent maintenant un massif, fictif. Sans massif décrit, un pied reste « Incomplet ».
- **Poids, par famille.** Lisse haute : + 447, + 564 et + 1 474 kg de lisses. EXEMPLE-1 : arbalétriers IPE 180 → IPE 240, + 287 kg. EXEMPLE-3 : poteaux HEA 280 → HEB 240, + 411 kg ; arbalétriers de pignon IPE 330 → IPE 300, − 250 kg ; sablières HEA 140 → HEA 120, − 229 kg. La cause précise de chaque changement de profilé n'a pas été isolée par un essai séparé.
- **Résultats de référence changés, et pourquoi** : taux de paroi des plats et goussets (règle calée sur OpenSees) ; pieds (moments et bords ajoutés) ; bracons des projets passés, « Incomplet » faute de patte décrite ; une panne d'EXEMPLE-1 0.14.0, 0,858 → 0,838 (position du bracon). Charges, réactions, déplacements et fondations des projets passés : inchangés, vérifié par `test_demonstrations.py`.
- **Comparé** à PyNite 3.3.0, trois combinaisons par projet : écart le plus grand 2,6·10⁻⁸ mm et 1,3·10⁻⁸ kN ; premier ordre, croix toutes actives, assemblages rigides. À OpenSees 3.8.0, paroi sous un plat : voir [validation des parois](VALIDATION_PAROIS.md). **Contre-épreuve**, même logiciel : chaque assemblage des trois projets vérifié sous toutes les combinaisons ELU (312, 320 et 312) ; aucun taux supérieur à celui des combinaisons gardées. Une première contre-épreuve, faite avant D45, employait le même tri que la vérification et ne prouvait rien sur lui.
- **Essai non exécuté** : installation sur Windows 11 (ARM). GitHub n'a pas démarré le poste : « recent account payments have failed or your spending limit needs to be increased ». Relancé une fois, même refus. Le dernier essai sur Windows 11 est celui de la 0.14.0. Le contrôle complet n'étant pas réussi, la 0.15.0 reste sur sa branche et `main` reste en 0.14.0.
- **Essais modifiés** : `test_audit_0_13_0.py` (D22, D25, D28 : nouvelles valeurs, l'ancien calcul redonne encore 1,081 et 1,190), `test_disposition.py` (règle de paroi), `test_bracons.py` (position du bracon), `test_dstv.py` (refus levés), `test_demonstrations.py` (versions passées comparées hors assemblages et bracons, au lieu de hors assemblages seulement). **Ajouté** : `test_version_0_15_0.py`. Aucun essai supprimé.
- **Essai en échec, gardé tel quel, qui a révélé un défaut** : `test_profil_impose_et_programme_impossible` (D42).
- **Défauts trouvés** : D31 à D46 du [registre](REGISTRE_CORRECTIONS.md). D31, D32, D34 et D45 étaient du côté non sûr, D44 un contrôle incomplet présenté comme satisfait. Erreurs de l'étape elle-même, corrigées avant publication : un premier modèle CalculiX, écarté (trop peu de points dans l'épaisseur) ; un modèle OpenSees de platine d'about qui ne converge pas, aucun résultat retenu ; le dépassement de deux attaches d'EXEMPLE-3 attribué d'abord à D40, dû en fait à D43.
- **Limites, points non validés** : D23 reste partiel, sans référence extérieure ; soudure bout à bout des membrures au faîtage non définie ; NC1 jamais essayés sur une machine, ni relus par un autre logiciel ; aucun classeur réel, aucun Excel ; ni Windows 10, ni Windows 11 sur processeur Intel ou AMD. **Aucun ingénieur n'a relu ces calculs.**
- **Architecture** : deux modules ajoutés (`detail/montage.py`, `normes/pied_biaxial.py`), aucune dépendance nouvelle ; OpenSees sert hors du logiciel. **Méthodes de calcul** : solveur inchangé, tolérances inchangées.

### Étape 3 : contrôle technique indépendant de la 0.13.0, version 0.14.0 (26/12/2026)

- **Commits**, branche `v5/composants-noeuds` : `b765d08c730522389ff840fe39175187fd0da5fc` (lisses posées, mailles sur les pannes, pieds de treillis écartés), `667652d3ad863b9b44485b6c508331eca5012f79` (réponses au contrôle ; code qui a produit les démonstrations 0.14.0), `f399044af662351259a8ccd6ec527a1d1456878b` (démonstrations, documents, version 0.14.0). Le commit contrôlé, `b15c8d9`, n'est pas modifié.
- **Ajouté** : pose d'une lisse sur la semelle d'un poteau, vérifiée et dessinée ; tube soudé sur la semelle d'un poteau (tableau 7.21) ; boulons et tiges dans le contrôle d'interférences. **Modifié** : une maille de poutre au vent par intervalle de pannes ; lisses de long pan hors du plan du contreventement ; pieds des diagonales de ferme écartés ; paroi du support d'un plat ou d'un gousset ; Mz,Rd d'une platine ; renfort demandé par un assemblage ; points du générateur écrits au micromètre.

| Projet | Couples, boulons exclus : 0.12.1, 0.13.0, 0.14.0 | Boulons compris, seuil 1 mm³ | Acier 0.12.1, 0.13.0, 0.14.0 (kg) | Assemblages incomplets, 0.13.0 → 0.14.0 |
|---|---|---|---|---|
| EXEMPLE-1 | 206, 24, 0 | 346, 46, 0 | 4 079, 3 916, 4 188 | 6 sur 103 → 6 sur 135 |
| EXEMPLE-2 | 298, 29, 0 | 516, 47, 0 | 11 743, 11 035, 11 610 | 14 sur 206 → 14 sur 238 |
| EXEMPLE-3 | 316, 85, 3 | 522, 85, 3 | 26 335, 23 497, 25 355 | 40 sur 394 → 16 sur 442 |

- **Poids, cause par cause**, en refaisant la conception sans le changement : mailles sur les pannes + 272, + 575 et + 1 501 kg ; lisses posées 0 kg sur EXEMPLE-3 (et 16 couples de plus sans elles) ; règle de renfort fautive (D27) + 3 573 kg sur EXEMPLE-3, retirée.
- **Diagonales écartées des nœuds, mêmes profils, sans retour des rigidités** : Mz de l'arbalétrier 0,06 → 2,09 kN.m (EXEMPLE-1), 0,66 → 5,40 (2), 0,99 → 9,49 (3) ; taux de l'arbalétrier 0,772 → 0,898, 0,521 → 0,585, 0,432 → 0,469 ; poteaux 0,607 → 0,535, 0,364 → 0,368, 0,567 → 0,567.
- **Essais exécutés** : voir le tableau des versions. **Comparé** à PyNite 3.3.0, trois combinaisons par projet, bras de levier des lisses compris : écart le plus grand 6,4·10⁻⁹ mm et 3,6·10⁻⁹ kN ; premier ordre, croix toutes actives, assemblages rigides. L'outil ignorait d'abord ces bras de levier dans les deux modèles : corrigé.
- **Essais modifiés** : `test_bracons.py`, essai de la 0.12.1 rétabli à côté du nouveau ; `test_structure.py`, trois valeurs de régularisation et bras de levier ; `test_disposition.py`, nombre de diagonales et contrainte du support donnée ; `test_demonstrations.py`, l'essai qui admettait des croisements déclarés est remplacé par un essai qui n'en admet aucun. **Ajoutés** : `test_semelle.py`, `test_audit_0_13_0.py`. Aucun essai supprimé.
- **Défauts trouvés** : D27 à D30 du [registre](REGISTRE_CORRECTIONS.md), compléments à D23 et D25. **D28 est du côté non sûr.** Mz,Rd d'une platine : la formule de la 0.13.0 n'était pas justifiée pour une platine sans boulons près d'une des semelles ; sur les platines du logiciel, sa valeur restait sous la borne statique.
- **Plans et nomenclatures** : 55 plans (EXEMPLE-1) et 123 (EXEMPLE-3) produits sans anomalie ; chacun des 310 boulons d'EXEMPLE-1 traverse deux pièces percées en face. **Régression** : dans chaque projet, les quatre poteaux d'angle (deux repères, donc deux fichiers) ne sortent plus en NC1, refusés parce que leur semelle n'est percée que d'un côté.
- **Limites, points non validés** : montant de faîtage à couper en V (un couple par ferme) ; pieds de poteau incomplets, faute de cotes de massif ou pour Mz ; effets non comptés listés dans l'[état](ETAT.md). Aucun jeu de montage contrôlé. **Aucun ingénieur n'a relu ces calculs.**
- **Architecture** : aucune dépendance nouvelle ; un type d'assemblage de plus. **Méthodes de calcul** : les conceptions activent maintenant les excentricités des barres ; solveur inchangé.

### Étape 2 : disposition des pièces aux nœuds, version 0.13.0 (26/12/2026)

- **Commits**, branche `v5/composants-noeuds` : `527373c2ec76ed4f7b99463a4f64c89eded2704f` (disposition et contrôles ; six essais échouaient encore), `74200101dbeed3c64eb7be5b72e74bb83bda3a5b` (code qui a produit les démonstrations 0.13.0), `4f99dbbc9ff27190a6f367a91da57fcadf7ae506` (démonstrations, documents), `e844af7019aebe07516da255ffc4432dc0ebc4a1` (D26), `b15c8d9a29582e618d2e94acb88f8f181f8adbfc` (rejeu ; version 0.13.0, fusionnée dans `main`).
- **Ajouté** : placement des goussets et des plats autour des pièces voisines ; contrôles de la paroi sous un gousset, du cordon excentré, du pied de gousset, et des platines sous Vy, Mt et Mz ; essai d'un cran plus léger en fin de conception. **Modifié** : cornières de croix couchées et dos à dos ; bracons du bord de semelle au dessous de panne ; membrures coupées en bissectrice.
- **Fichiers** : `src/charpente/detail/disposition.py` (nouveau), `detail/pieces.py`, `normes/ec3_assemblages.py`, `structure/assemblages.py`, `structure/bracons.py`, `conception/batiment.py`, `conception/attaches.py`, `conception/atelier.py` ; `outils/conserver_demonstrations.py` (nouveau), `outils/comparer_projet_pynite.py` ; `tests/test_disposition.py` (nouveau), `test_bracons.py`, `test_conception.py`, `test_structure.py`, `test_demonstrations.py` ; `demonstrations/0.13.0/`.

| Projet | Couples qui s'interpénètrent, 0.12.1 → 0.13.0 | Acier, kg | Déplacement en tête, taux | Barres | Assemblages 0.13.0 |
|---|---|---|---|---|---|
| EXEMPLE-1 | 206 → 24 | 4 079 → 3 916 | 0,863 → 0,867 | 56 satisfaites | 97 satisfaits, 6 incomplets |
| EXEMPLE-2 | 298 → 29 | 11 743 → 11 035 | 0,832 → 0,972 | 109 satisfaites | 192 satisfaits, 14 incomplets |
| EXEMPLE-3 | 316 → 85 | 26 335 → 23 497 | 0,734 → 0,826 | 206 satisfaites | 354 satisfaits, 40 incomplets |

- **Essais exécutés** : sur `b15c8d9a29582e618d2e94acb88f8f181f8adbfc`, suite Linux 656 réussis, 4 non exécutés, 0 échec ; Windows (essai n° 37) 634 réussis, 26 non exécutés, 0 échec, puis installateur posé, contrôlé et désinstallé sur Windows Server 2025 et Windows 11. **Comparé** à PyNite 3.3.0, trois combinaisons par projet : écart le plus grand 6,3·10⁻¹⁰ mm et 3,9·10⁻¹⁰ kN ; premier ordre, croix toutes actives, assemblages rigides ; points ramenés sur leur barre, 0,03 mm au plus, pour les deux solveurs. Rejeu des projets 0.12.1 : charges, efforts, réactions, déplacements et fondations identiques ; les écarts portent sur les assemblages, et sur le taux d'une famille de barres à bracons (0,399 → 0,363 et 0,468 → 0,473).
- **Essais non exécutés** : sous Linux, 3 demandent le conteneur d'application de Windows et 1 PowerShell. Aucune comparaison extérieure pour les contrôles d'assemblage ajoutés : seulement des calculs à la main de l'auteur. Aucun essai avec Excel.
- **Essais modifiés, à examiner** : `test_un_profil_plus_leger_ne_conviendrait_pas` refait désormais la conception complète, assemblages compris ; `test_batiments_generes_contre_pynite` ramène d'abord les points sur leur barre, car PyNite ne relie un point à une barre qu'à 10⁻¹² près ; `test_bracons.py` suit la nouvelle géométrie ; le rejeu porte sur la 0.13.0, et sur la 0.12.1 hors assemblages ; il compare tous les nombres, et signale à part les ex æquo : entre deux barres symétriques au même taux, Windows et Linux ne désignent pas la même (essai Windows 51944349793 : 2 échecs pour cette seule raison, 631 réussis, 26 non exécutés).
- **Défauts trouvés** : D22 à D26 du [registre](REGISTRE_CORRECTIONS.md). D22, D23 et D25 touchent toutes les versions antérieures qui ont ces fonctions. **D25 est du côté non sûr** : 4 attaches de panne du hall à fermes 0.12.1 dépassent, taux 1,19.
- **Limites, points non validés** : D21 n'est corrigé qu'en partie. Restent les diagonales qui traversent pannes et lisses (24, 29 et 40 couples) et, dans les fermes, 45 couples de barres (treillis entre elles 24, sablières 12, poteaux 6, membrures 3). Aucun plan de fabrication utilisable tel quel. Assemblages incomplets : ancrages sans cotes de massif, moment Mz d'un pied, paroi du poteau sous une membrure soudée, angle de treillis inférieur à 30°. Non comptés : décalage des cornières (15 à 25 mm environ), flexion locale de la semelle de panne sous un bracon, boulons dans le contrôle d'interférences. Aucun ingénieur n'a relu ces calculs.
- **Architecture** : un module de plus, `detail/disposition.py`, sans dépendance nouvelle. **Méthodes de calcul** : les diagonales aboutissent à 0,15 à 0,40 m du nœud dans le modèle de calcul, ce qui ajoute une flexion locale aux poteaux et arbalétriers ; bras de levier des bracons recalculé ; somme linéaire des deux moments d'une platine ; solveur inchangé.

### Étape 1 : historique et démonstrations (26/12/2026)

- **Commit** : `53f3738a9c788f91136a8728bc9a02ad97c94d45`, branche `v5/composants-noeuds`.
- **Ajouté** : ce journal ; sept modèles de démonstration conservés avec leurs relevés ; outil qui les rejoue et compare. **Modifié** : `relever_projet.py` lit aussi ces modèles.
- **Fichiers** : `docs/JOURNAL.md`, `demonstrations/`, `outils/rejouer_demonstrations.py`, `outils/relever_projet.py`, `outils/comparer_projet_pynite.py` (mise en forme), `tests/test_demonstrations.py`.
- **Essais exécutés** : `tests/test_demonstrations.py`, 3 réussis. Rejeu complet avec le code 0.12.1 : les trois projets 0.12.1 redonnent les mêmes résultats. Les trois projets 0.12.0 diffèrent sur les plats d'attache seulement :
  EXEMPLE-1, 8 assemblages deviennent « Non satisfait » ; EXEMPLE-2, 36 ; EXEMPLE-3, aucun, seul un taux change. C'est l'effet attendu du contrôle ajouté pour D20.
- **Essais non exécutés** : suite complète Linux et Windows, car aucun code du logiciel ne change. Elle sera passée à l'étape suivante.
- **Rectification, étape 2** : l'essai Windows s'est lancé tout seul à la publication et a échoué (n° 51934632628 : 1 échec, 622 réussis, 26 non exécutés). `test_demonstrations.py` n'y supprimait pas son dossier temporaire. Le compte rendu de l'étape 1 ne le disait pas. Corrigé à l'étape 2 (D26).
- **Défauts, limites** : Étiquettes Git refusées par le dépôt distant (erreur 403), remplacées par les SHA. `HALL-14-MINUTES` n'a pas de relevé : il est antérieur aux fondations. Point non validé : un rejeu identique ne prouve pas la justesse.
- **Architecture, méthodes de calcul** : inchangées.

## Modèle d'une étape

Commit ; ajouté ou modifié ; fichiers ; essais exécutés et résultats ; essais non exécutés et raisons ; défauts, limites, points non validés ; architecture et méthodes de calcul.
