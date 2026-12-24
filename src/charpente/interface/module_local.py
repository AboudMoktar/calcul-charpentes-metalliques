"""Module local (Python, C++ ou programme) : pour un calcul qui ne peut pas être repris d'un classeur, par exemple des macros VBA."""

import json
from pathlib import Path

from PySide6.QtWidgets import QFileDialog
from pydantic import ValidationError

from ..domaine.erreurs import DonneesInvalides
from ..moteurs.classeur import empreinte_fichier
from ..moteurs.paquet import CasReference, Paquet
from .composants import bouton, confirmer, erreur, information, libelle, ligne
from .dialogues import _Dialogue

MODELE = {
    "metadonnees": {"nom": "", "description": "", "categorie": "", "normes": [], "domaine_validite": "", "non_couvert": ["À compléter"]},
    "entrees": [{"spec": {"code": "exemple", "libelle": "À remplacer", "type": "nombre", "unite": "mm", "role": "parametre", "source": ""}}],
    "sorties": [{"spec": {"code": "resultat", "libelle": "À remplacer", "unite": "mm", "nature": "resultat"}}],
    "cas": [{"nom": "Cas 1", "entrees": {"exemple": None}, "sorties": {"resultat": None}, "origine": "Valeur relevée dans Excel"}],
}
CODE = '''"""Moteur local. Reçoit les entrées dans les unités déclarées, renvoie les sorties dans les unités déclarées."""


def calculer(entrees: dict) -> dict:
    raise NotImplementedError("Écrivez ici votre calcul.")
'''


MODULES = {"moteur.py": "python", "moteur.dll": "cpp", "moteur.so": "cpp", "moteur.exe": "externe"}


class AssistantModule(_Dialogue):
    def __init__(self, parent, noyau, ident):
        super().__init__(parent, f"Module local pour {ident}", 680, 380)
        self.n, self.ident = noyau, ident
        self.v.addWidget(libelle(
            "Pour les calculs qu'un classeur seul ne décrit pas. Réunissez dans un dossier, sur ce poste :\n\n"
            "• definition.json : entrées, sorties, unités, limites et cas relevés dans Excel\n"
            "• un seul module : moteur.py (Python), moteur.dll (C ou C++, voir docs/moteur_local.h) ou moteur.exe (programme échangeant du JSON)\n\n"
            "Ce module sera exécuté par le logiciel : n'utilisez que des fichiers que vous avez écrits ou relus. Le verrou réseau du logiciel ne "
            "s'applique pas à un programme ni à une DLL. Les mêmes contrôles de concordance et de validation s'appliquent."))
        self.v.addStretch(1)
        self.v.addLayout(ligne(bouton("Créer les modèles", self.modeles), bouton("Intégrer un dossier", self.integrer, "principal"), None,
                               bouton("Fermer", self.reject), etirer_fin=False))

    def modeles(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier où créer les modèles")
        if d:
            fs = {"definition.json": json.dumps(MODELE, ensure_ascii=False, indent=2), "moteur.py": CODE}
            if any((Path(d) / f).exists() for f in fs):
                erreur(self, DonneesInvalides("Ce dossier contient déjà ces fichiers : ils ne sont pas remplacés."))
                return
            for f, t in fs.items():
                (Path(d) / f).write_text(t, "utf-8")
            information(self, "Modèles créés.")

    def integrer(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier contenant definition.json et le module")
        if not d or not confirmer(self, "Le module sera exécuté par le logiciel. L'avez-vous écrit ou relu ?", "Oui, l'intégrer"):
            return
        try:
            self.lire(Path(d))
        except ValidationError as e:
            from .integration import clair

            erreur(self, DonneesInvalides(clair(e)))
        except (OSError, KeyError, ValueError, SyntaxError) as e:
            erreur(self, DonneesInvalides(f"Fichiers incomplets ou mal écrits ({type(e).__name__})."))
        except Exception as e:  # noqa: BLE001
            erreur(self, e)
        else:
            self.accept()

    def lire(self, d: Path) -> None:
        x = json.loads((d / "definition.json").read_text("utf-8"))
        trouves = [f for f in MODULES if (d / f).is_file()]
        if len(trouves) != 1:
            raise DonneesInvalides("Le dossier doit contenir un seul module : moteur.py, moteur.dll ou moteur.exe.")
        genre, f = MODULES[trouves[0]], d / trouves[0]
        k = {"code_python": f.read_text("utf-8")} if genre == "python" else {
            "module_fichier": "module" + f.suffix, "module_empreinte": empreinte_fichier(f)}
        p = Paquet(genre=genre, metadonnees={**x["metadonnees"], "identifiant": self.ident, "version": self.n.registre.prochaine_version(self.ident)},
                   entrees=x["entrees"], sorties=x["sorties"], integre_par=self.n.utilisateur(), **k)
        self.n.registre.integrer(p, [CasReference(**c) for c in x.get("cas", [])], None if genre == "python" else f)
