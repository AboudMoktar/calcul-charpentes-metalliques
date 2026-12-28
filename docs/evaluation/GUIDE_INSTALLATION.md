# Guide d'installation

## Ce qu'il faut

| | |
|---|---|
| Windows | 64 bits. **Essayé** : Windows Server 2025 (Intel ou AMD) et Windows 11 ARM par émulation, machines virtuelles. **Jamais essayé** : Windows 10, Windows 11 Intel ou AMD, toute machine physique |
| Mémoire | 8 Go. Mesuré : 0,7 Go pour 10 000 barres au premier ordre, 1,4 Go au second |
| Disque | 500 Mo installés, plus vos projets |
| Carte graphique | Aucune exigée : sans pilote suffisant, la vue solide passe en rendu logiciel |
| Écran | 1 024 × 640 au moins |
| Internet | Inutile, à l'installation comme à l'usage |
| Droits | Ceux de l'utilisateur. Aucun droit d'administrateur |
| Autres logiciels | Aucun. ODA File Converter, facultatif, sert seulement à **écrire** du DWG |

## 1. Contrôler le fichier

Ouvrez une invite de commandes dans le dossier de l'installateur :

`certutil -hashfile CalculCharpentes-0.17.1-installation.exe SHA256`

Le résultat doit être, à la lettre près :

`b1f3be8b25255551d33c9e959d2a0dfeaccaca5d5272fde2bd6edc1bc30c04b6`

**S'il diffère, n'installez pas** et prévenez-nous.

> GitHub affiche aussi une empreinte pour l'archive ZIP qui contient ce fichier. C'est une autre valeur : elle ne vaut que pour l'archive.

## 2. Installer

1. Ouvrez l'installateur. **Il n'est pas signé** : Windows affiche « éditeur inconnu ». Si l'empreinte est la bonne, choisissez « Informations complémentaires », puis « Exécuter quand même ».
2. Suivez l'assistant. Programme : `%LOCALAPPDATA%\Programs\CalculCharpentes`. Données : `%LOCALAPPDATA%\CalculCharpentes`.

En silence : `CalculCharpentes-0.17.1-installation.exe /S`.

## 3. Contrôler l'installation

Dans le dossier du programme : `CalculCharpentes.exe --essai rapport.txt`

Comptez trois à six minutes. Chaque ligne du rapport doit commencer par « OK ». Le contrôle emploie des données fictives, dans un dossier temporaire.

## 4. Essayer sans réseau

Débranchez le réseau, ou bloquez le programme dans le pare-feu, puis recommencez l'étape 3. Le résultat doit être le même.

## 5. Désinstaller

« Applications installées », puis « Calcul Charpentes Métalliques ». **Vos projets restent.** Pour les effacer aussi, supprimez vous-même `%LOCALAPPDATA%\CalculCharpentes`.

## En cas de problème

| Symptôme | Que faire |
|---|---|
| L'antivirus bloque le fichier | Contrôlez l'empreinte, notez le nom de l'alerte, remplissez une fiche d'anomalie |
| Une ligne « ECHEC » au contrôle | Joignez `rapport.txt` à la fiche |
| Vue solide indisponible | Mettez à jour le pilote graphique ; la vue filaire reste utilisable |
| « Le logiciel est déjà ouvert » | Fermez l'autre fenêtre, ou le processus dans le gestionnaire des tâches |

Remplissez la fiche de poste (pièce 12) pour chaque ordinateur.
