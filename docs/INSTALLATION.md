# Installer, mettre à jour, désinstaller

## Ce qu'il faut

| | |
|---|---|
| Système | Windows 64 bits. Voir [ce qui a été essayé](#compatibilité-constatée) |
| Mémoire | 8 Go. Mesuré : 0,8 Go à 10 000 barres au premier ordre, 1,4 Go au second ; 5,2 Go à 25 000 au second ordre ou à 50 000 au premier |
| Disque | Installateur d’environ 140 Mo. Taille installée non relevée ; prévoyez 1 Go |
| Internet | Inutile, à l'installation comme à l'usage |
| Droits | Installation pour l'utilisateur, sans droits d'administrateur |

## Installer

1. Contrôlez l'empreinte : `certutil -hashfile CalculCharpentes-<version>-installation.exe SHA256`, à comparer avec le [journal](JOURNAL.md).
2. Lancez l'installateur. **Il n'est pas signé** : Windows affiche « éditeur inconnu ». Si l'empreinte est la bonne, choisissez « Informations complémentaires », puis « Exécuter quand même ».
3. Contrôlez : `CalculCharpentes.exe --essai rapport.txt` dans le dossier d'installation. Toutes les lignes doivent dire « OK ».

En silence : `CalculCharpentes-<version>-installation.exe /S`.

## Mettre à jour, réinstaller

Fermez le logiciel, lancez le nouvel installateur. Projets, moteurs, réglages et sauvegardes sont gardés, dans `%LOCALAPPDATA%\CalculCharpentes`. Si la base change de version, une sauvegarde est faite avant.

## Désinstaller

« Applications installées ». **Vos données restent.** Pour les effacer aussi, supprimez vous-même le dossier ci-dessus.

## Compatibilité constatée

| Système | Essai | Comment |
|---|---|---|
| Windows Server 2025, Intel ou AMD | Suite entière, installation, mise à jour, désinstallation, hors ligne | Machine virtuelle de GitHub |
| Windows 11 ARM64 | Installation, auto-contrôle, mise à jour, désinstallation, hors ligne | Machine virtuelle de GitHub, programme x64 émulé |
| Linux | Suite entière | Développement seulement, non distribué |
| **Windows 11 Intel ou AMD** | **Jamais essayé** | |
| **Windows 10** | **Jamais essayé** | |

**Aucun essai n'a été fait sur une machine physique.**
