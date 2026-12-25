"""Point d'entrée de l'application Windows."""

import sys


def main() -> int:
    from multiprocessing import freeze_support

    freeze_support()  # processus de calcul de l'application installée : ils s'arrêtent ici, sans ouvrir de fenêtre
    if "--essai" in sys.argv:  # contrôle automatique d'une installation, sans intervention
        from charpente.essai import executer

        return executer(sys.argv)
    from charpente.securite.reseau import verrouiller

    verrouiller()
    from PySide6.QtCore import QLibraryInfo, QLocale, QLockFile, QTranslator
    from PySide6.QtWidgets import QApplication, QMessageBox

    from charpente import NOM_APPLICATION
    from charpente.domaine.erreurs import ErreurCharpente
    from charpente.donnees.journalisation import erreur_inattendue
    from charpente.interface.style import feuille
    from charpente.paths import emplacements_par_defaut, ressource

    app = QApplication(sys.argv)
    app.setApplicationName(NOM_APPLICATION)
    app.setStyle("Fusion")
    QLocale.setDefault(QLocale(QLocale.Language.French))
    tr = QTranslator(app)
    if tr.load("qtbase_fr", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(tr)
    app.setStyleSheet(feuille(ressource("")))

    emp = emplacements_par_defaut().creer()
    verrou = QLockFile(str(emp.racine / "application.lock"))
    verrou.setStaleLockTime(0)
    if not verrou.tryLock(200):
        QMessageBox.information(None, NOM_APPLICATION, "Le logiciel est déjà ouvert.")
        return 0
    from charpente.interface.composants import erreur
    from charpente.interface.fenetre import Fenetre
    from charpente.noyau import Noyau

    sys.excepthook = lambda t, e, tb: erreur(QApplication.activeWindow(), e, "Erreur inattendue")
    try:
        noyau = Noyau(emp)
    except Exception as e:  # noqa: BLE001
        erreur_inattendue("Démarrage", e)
        texte = str(e) if isinstance(e, ErreurCharpente) else "Le logiciel n'a pas pu ouvrir ses données."
        QMessageBox.critical(None, NOM_APPLICATION, f"{texte}\n\nDossier des données : {emp.racine}")
        return 1
    f = Fenetre(noyau)
    f.showMaximized() if f._plein else f.show()
    f.montrer_incidents()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
