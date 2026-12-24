"""Moteur Python local : pour un calcul qui dépend de macros VBA et ne peut pas être repris d'un classeur."""

import json
from pathlib import Path

from PySide6.QtWidgets import QFileDialog
from pydantic import ValidationError

from ..domaine.erreurs import DonneesInvalides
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


class AssistantPython(_Dialogue):
    def __init__(self, parent, noyau, ident):
        super().__init__(parent, f"Moteur Python local pour {ident}", 640, 330)
        self.n, self.ident = noyau, ident
        self.v.addWidget(libelle(
            "À réserver aux calculs qui dépendent de macros VBA. Deux fichiers sont nécessaires, écrits sur ce poste :\n\n"
            "• definition.json : entrées, sorties, unités, limites et cas relevés dans Excel\n• moteur.py : la fonction calculer(entrees)\n\n"
            "Le code sera exécuté par le logiciel : n'utilisez que des fichiers que vous avez écrits ou relus. Les mêmes contrôles "
            "de concordance et de validation s'appliquent."))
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
        d = QFileDialog.getExistingDirectory(self, "Dossier contenant definition.json et moteur.py")
        if not d or not confirmer(self, "Le fichier moteur.py sera exécuté par le logiciel. L'avez-vous écrit ou relu ?", "Oui, l'intégrer"):
            return
        try:
            x = json.loads((Path(d) / "definition.json").read_text("utf-8"))
            p = Paquet(genre="python", metadonnees={**x["metadonnees"], "identifiant": self.ident, "version": self.n.registre.prochaine_version(self.ident)},
                       entrees=x["entrees"], sorties=x["sorties"], code_python=(Path(d) / "moteur.py").read_text("utf-8"), integre_par=self.n.utilisateur())
            self.n.registre.integrer(p, [CasReference(**c) for c in x.get("cas", [])])
        except ValidationError as e:
            from .integration import clair

            erreur(self, DonneesInvalides(clair(e)))
        except (OSError, KeyError, ValueError, SyntaxError) as e:
            erreur(self, DonneesInvalides(f"Fichiers incomplets ou mal écrits ({type(e).__name__})."))
        except Exception as e:  # noqa: BLE001
            erreur(self, e)
        else:
            self.accept()
