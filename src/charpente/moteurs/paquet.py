"""Paquet moteur : ce que l'intégration locale écrit sur le poste de l'utilisateur.

moteurs/M0005/1/moteur.json   définition (formules reprises telles quelles, liaisons, unités) — CONFIDENTIEL
moteurs/M0005/1/cas.json      cas de référence et valeurs Excel — CONFIDENTIEL
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from ..domaine.erreurs import DonneesInvalides, FormuleNonPriseEnCharge, IntegriteCompromise
from . import formules as fx
from .classeur import Contenu, adresse, cle_depuis_adresse, empreinte_fichier, fermeture
from .contrat import Metadonnees, Moteur, SpecEntree, SpecSortie, _Modele, verifier_specifications

FORMAT = 1


class LiaisonEntree(_Modele):
    spec: SpecEntree
    cellule: str = ""


class LiaisonSortie(_Modele):
    spec: SpecSortie
    cellule: str = ""


class CasReference(_Modele):
    nom: str
    entrees: dict[str, Any]
    sorties: dict[str, Any]
    intermediaires: dict[str, Any] = Field(default_factory=dict, description="adresse -> valeur Excel")
    origine: str = ""
    date: datetime = Field(default_factory=lambda: datetime.now().astimezone())


class Paquet(_Modele):
    format: int = FORMAT
    genre: Literal["classeur", "python", "cpp", "externe", "tableur"] = "classeur"
    metadonnees: Metadonnees
    entrees: list[LiaisonEntree]
    sorties: list[LiaisonSortie]
    cellules: dict[str, Any] = Field(default_factory=dict)
    noms: dict[str, str] = Field(default_factory=dict)
    matrices: dict[str, tuple[int, int]] = Field(default_factory=dict)
    dimensions: dict[str, tuple[int, int]] = Field(default_factory=dict)
    langue: Literal["fr", "en"] = "fr"
    source_empreinte: str = ""
    code_python: str = ""
    module_fichier: str = Field("", pattern=r"^$|^module\.(dll|so|dylib|exe|bin|xlsx|xlsm)$")
    module_empreinte: str = ""
    hote: Literal["", "excel", "libreoffice"] = ""  # tableur qui exécute le classeur
    macros: bool = False
    contenu_empreinte: str = ""  # formules et constantes hors entrées, pour reconnaître une copie
    cree_le: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    integre_par: str = ""

    def empreinte(self) -> str:
        d = self.model_dump(mode="json", exclude={"cree_le", "integre_par"})
        if not self.module_fichier:  # les empreintes calculées par la version 0.1.0 restent valables
            d.pop("module_fichier"), d.pop("module_empreinte")
        if self.genre != "tableur":
            d.pop("hote"), d.pop("macros"), d.pop("contenu_empreinte")
        return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def construire(contenu: Contenu, metadonnees: Metadonnees, entrees: list[LiaisonEntree],
               sorties: list[LiaisonSortie], integre_par: str = "") -> Paquet:
    """Assemble un paquet autonome : uniquement les cellules nécessaires aux sorties choisies."""
    verifier_specifications([e.spec for e in entrees], [s.spec for s in sorties])
    pb = []
    ce, cs = {}, {}
    for liaisons, cible, quoi in ((entrees, ce, "entrée"), (sorties, cs, "sortie")):
        for li in liaisons:
            k = cle_depuis_adresse(li.cellule)
            if k in cible:
                pb.append(f"La cellule {li.cellule} est déclarée deux fois en {quoi}.")
            cible[k] = li.spec
    for k, s in ce.items():
        if contenu.est_formule(k):
            pb.append(f"« {s.libelle} » pointe vers une cellule calculée : choisissez la cellule de saisie.")
    utiles = fermeture(contenu, list(cs), set(ce))
    for k, s in cs.items():
        if not contenu.est_formule(k) and k not in fermeture(contenu, [k], set()) - {k}:
            if k in ce or k not in contenu.cellules:
                pb.append(f"« {s.libelle} » n'est pas une cellule calculée.")
    for k, s in ce.items():
        if k not in utiles:
            pb.append(f"« {s.libelle} » n'a aucune influence sur les sorties choisies : retirez-la ou vérifiez la cellule.")
    connues = fx.fonctions_prises_en_charge()
    for k in utiles:
        if k in ce or not contenu.est_formule(k):
            continue
        if k in contenu.tableaux_donnees:
            pb.append(f"{adresse(k)} : table de données Excel non prise en charge.")
            continue
        try:
            inconnues = fx.fonctions_utilisees(fx.analyser(contenu.cellules[k], k[0])) - connues
            pb += [f"{adresse(k)} : fonction {n} non prise en charge." for n in sorted(inconnues)]
        except FormuleNonPriseEnCharge as e:
            pb.append(f"{adresse(k)} : {e}")
    if pb:
        raise DonneesInvalides(sorted(set(pb))[:40])
    p = Paquet(
        metadonnees=metadonnees, entrees=entrees, sorties=sorties,
        cellules={adresse(k): contenu.cellules[k] for k in sorted(utiles) if k in contenu.cellules and k not in ce},
        noms=dict(contenu.noms), dimensions=dict(contenu.dimensions),
        matrices={adresse(a): d for a, d in contenu.matrices.items() if a in utiles},
        langue=contenu.langue(utiles), source_empreinte=contenu.empreinte, integre_par=integre_par)
    # Contrôle final : le paquet doit s'évaluer sans référence circulaire.
    m = MoteurClasseur(p)
    m._executer({e.spec.code: _depuis_cellule(contenu.cellules.get(cle_depuis_adresse(e.cellule)), e.spec)
                 for e in entrees})
    return p


def construire_tableur(contenu: Contenu, classeur: Path, hote: str, metadonnees: Metadonnees, entrees: list[LiaisonEntree], sorties: list[LiaisonSortie], macros=False, integre_par: str = "") -> Paquet:
    """Moteur dont le calcul est confié au tableur du poste : pour un classeur que le logiciel ne sait pas reprendre formule par formule."""
    from . import tableur

    verifier_specifications([e.spec for e in entrees], [s.spec for s in sorties])
    ce, cs = {cle_depuis_adresse(e.cellule): e.spec for e in entrees}, {cle_depuis_adresse(s.cellule): s.spec for s in sorties}
    pb = []
    if len(ce) < len(entrees) or len(cs) < len(sorties):
        pb.append("Une même cellule est déclarée deux fois.")
    for k, s in ce.items():
        if contenu.est_formule(k):
            pb.append(f"« {s.libelle} » pointe vers une cellule calculée : choisissez la cellule de saisie.")
        if k not in contenu.cellules:
            pb.append(f"« {s.libelle} » : la cellule {adresse(k)} est vide. Mettez-y une valeur dans Excel.")
    for k, s in cs.items():
        if not contenu.est_formule(k):
            pb.append(f"« {s.libelle} » n'est pas une cellule calculée.")
    if empreinte_fichier(classeur) != contenu.empreinte:
        pb.append("Le classeur a changé depuis sa lecture : relisez-le.")
    if pb:
        raise DonneesInvalides(pb[:40])
    p = Paquet(genre="tableur", metadonnees=metadonnees, entrees=entrees, sorties=sorties, hote=hote, macros=macros, source_empreinte=contenu.empreinte,
               module_fichier="module" + classeur.suffix.lower(), module_empreinte=contenu.empreinte, contenu_empreinte=tableur.empreinte_contenu(contenu, set(ce)), integre_par=integre_par)
    # Contrôle final : le tableur doit savoir calculer ce classeur avec ses valeurs actuelles.
    tableur.calculer(classeur, hote, {k: v for k, s in ce.items() if (v := _depuis_cellule(contenu.valeurs_excel.get(k, contenu.cellules.get(k)), s)) is not None}, list(cs), macros)
    return p


def _depuis_cellule(v, spec: SpecEntree):
    if v is None:
        return None
    if spec.type == "nombre":
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    if spec.type == "booleen":
        return v if isinstance(v, bool) else None
    return fx.texte(v)


class MoteurClasseur(Moteur):
    """Exécute localement les formules du classeur, sans Excel."""

    def __init__(self, paquet: Paquet):
        self.paquet = paquet
        self.metadonnees = paquet.metadonnees
        self.entrees = [e.spec for e in paquet.entrees]
        self.sorties = [s.spec for s in paquet.sorties]
        self._cellules = {cle_depuis_adresse(a): v for a, v in paquet.cellules.items()}
        self._matrices = {cle_depuis_adresse(a): tuple(d) for a, d in paquet.matrices.items()}
        self._entrees = {e.spec.code: cle_depuis_adresse(e.cellule) for e in paquet.entrees}
        self._sorties = {s.spec.code: cle_depuis_adresse(s.cellule) for s in paquet.sorties}
        self._emp = paquet.empreinte()

    def empreinte(self) -> str:
        return self._emp

    def evaluateur(self, valeurs: dict[str, Any]) -> fx.Evaluateur:
        cellules = dict(self._cellules)
        for code, v in valeurs.items():
            # Un texte saisi ne doit jamais pouvoir devenir une formule.
            cellules[self._entrees[code]] = "'" + v if isinstance(v, str) and v.startswith("=") else v
        return fx.Evaluateur(cellules, self.paquet.noms, self._matrices, dict(self.paquet.dimensions),
                             self.paquet.langue)

    def _executer(self, valeurs):
        ev = self.evaluateur(valeurs)
        try:
            return {code: ev.valeur(*k) for code, k in self._sorties.items()}
        except fx.ReferenceCirculaire:
            raise FormuleNonPriseEnCharge(
                "Le classeur contient une référence circulaire (calcul itératif) : reprise impossible.") from None


class MoteurPython(Moteur):
    """Moteur écrit à la main sur le poste, pour les cas qu'un classeur ne suffit pas à décrire (macros VBA).

    Le fichier définit :  def calculer(entrees: dict) -> dict
    """

    def __init__(self, paquet: Paquet):
        self.paquet = paquet
        self.metadonnees = paquet.metadonnees
        self.entrees = [e.spec for e in paquet.entrees]
        self.sorties = [s.spec for s in paquet.sorties]
        self._emp = paquet.empreinte()
        espace: dict[str, Any] = {"__name__": f"moteur_local_{self.identifiant}"}
        exec(compile(paquet.code_python, f"<{self.identifiant} local>", "exec"), espace)  # noqa: S102 — fichier de l'utilisateur
        if not callable(espace.get("calculer")):
            raise DonneesInvalides("Le fichier Python doit définir une fonction calculer(entrees).")
        self._fn = espace["calculer"]

    def empreinte(self) -> str:
        return self._emp

    def _executer(self, valeurs):
        r = self._fn(dict(valeurs))
        if not isinstance(r, dict):
            raise DonneesInvalides("Le moteur Python local doit renvoyer un dictionnaire de sorties.")
        return {k: float(v) if isinstance(v, int) and not isinstance(v, bool) else v for k, v in r.items()}


class _MoteurModule(Moteur):
    """Base des moteurs livrés sous forme de fichier compilé, conservé à côté de la définition."""

    def __init__(self, paquet: Paquet, dossier: Path | None):
        self.paquet, self.metadonnees = paquet, paquet.metadonnees
        self.entrees = [e.spec for e in paquet.entrees]
        self.sorties = [s.spec for s in paquet.sorties]
        self._emp = paquet.empreinte()
        self.fichier = (dossier or Path()) / paquet.module_fichier
        if dossier is None or not self.fichier.is_file():
            raise IntegriteCompromise(f"Moteur {self.identifiant} : fichier du module absent.")
        if empreinte_fichier(self.fichier) != paquet.module_empreinte:
            raise IntegriteCompromise(f"Moteur {self.identifiant} : le module a été modifié depuis son intégration.")

    def empreinte(self) -> str:
        return self._emp


class MoteurCpp(_MoteurModule):
    """Bibliothèque C ou C++ locale. Interface binaire décrite dans docs/moteur_local.h."""

    def __init__(self, paquet: Paquet, dossier: Path | None):
        super().__init__(paquet, dossier)
        import ctypes

        if any(s.type == "texte" for s in self.entrees) or any(s.nature == "verification" for s in self.sorties):
            raise DonneesInvalides("Une bibliothèque C++ n'échange que des nombres et des oui/non : pas de texte ni de vérification textuelle.")
        try:
            self._fn = ctypes.CDLL(str(self.fichier.resolve())).calculer
        except (OSError, AttributeError) as e:
            raise DonneesInvalides("Bibliothèque illisible sur ce poste, ou fonction « calculer » absente (64 bits, extern \"C\").") from e
        d = ctypes.POINTER(ctypes.c_double)
        self._fn.argtypes, self._fn.restype = [d, ctypes.c_int, d, ctypes.c_int, ctypes.c_char_p, ctypes.c_int], ctypes.c_int

    def _executer(self, valeurs):
        import ctypes

        absentes = [s.libelle for s in self.entrees if s.code not in valeurs]
        if absentes:
            raise DonneesInvalides("Une bibliothèque C++ a besoin de toutes ses entrées : " + ", ".join(absentes) + ".")
        e = (ctypes.c_double * len(self.entrees))(*(float(valeurs[s.code]) for s in self.entrees))
        s = (ctypes.c_double * len(self.sorties))(*([math.nan] * len(self.sorties)))
        message = ctypes.create_string_buffer(512)
        code = self._fn(e, len(e), s, len(s), message, len(message))
        if code != 0:
            texte = message.value.decode("utf-8", "replace").strip()
            raise DonneesInvalides(f"Le module a signalé une erreur (code {code})" + (f" : {texte}" if texte else "."))
        return {x.code: float(v) for x, v in zip(self.sorties, s, strict=True)}


GENRES_CODE = {"python": "programme Python", "cpp": "bibliothèque compilée", "externe": "programme exécutable"}
_ENVIRONNEMENT = ("SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "LANG", "LC_ALL", "PATHEXT", "COMSPEC", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE")


class MoteurExterne(_MoteurModule):
    """Programme local : reçoit {"entrees": {...}} en JSON sur son entrée standard, répond {"sorties": {...}}."""

    DELAI = 120

    def _executer(self, valeurs):
        options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        if empreinte_fichier(self.fichier) != self.paquet.module_empreinte:  # recontrôlé à chaque lancement, pas seulement au chargement
            raise IntegriteCompromise(f"Moteur {self.identifiant} : le module a été modifié depuis son intégration.")
        env = {k: v for k, v in os.environ.items() if k.upper() in _ENVIRONNEMENT}  # aucune variable du logiciel ni aucun secret de session
        try:
            with tempfile.TemporaryDirectory() as td:  # dossier de travail vide : il ne voit ni les projets ni les autres moteurs par un chemin relatif
                r = subprocess.run([str(self.fichier.resolve())], input=json.dumps({"entrees": valeurs}), capture_output=True, text=True,
                                   encoding="utf-8", timeout=self.DELAI, check=False, cwd=td, env=env, **options)
        except subprocess.TimeoutExpired:
            raise DonneesInvalides(f"Le programme n'a pas répondu en {self.DELAI} secondes.") from None
        except OSError as e:
            raise DonneesInvalides("Le programme ne peut pas être lancé sur ce poste.") from e
        try:
            sorties = json.loads(r.stdout)["sorties"]
        except (ValueError, KeyError, TypeError):
            sorties = None
        if r.returncode != 0 or not isinstance(sorties, dict):
            raise DonneesInvalides(f"Le programme s'est terminé sans résultat exploitable (code {r.returncode}).")
        return {k: float(v) if isinstance(v, int) and not isinstance(v, bool) else v for k, v in sorties.items()}


class MoteurTableur(_MoteurModule):
    """Classeur exécuté par Excel ou LibreOffice, sur une copie temporaire."""

    def _executer(self, valeurs):
        from . import tableur

        p = self.paquet
        r = tableur.calculer(self.fichier, p.hote, {cle_depuis_adresse(e.cellule): valeurs[e.spec.code] for e in p.entrees if valeurs.get(e.spec.code) is not None},
                             [cle_depuis_adresse(s.cellule) for s in p.sorties], p.macros)
        return {s.spec.code: v for s, v in zip(p.sorties, r, strict=True)}


def instancier(p: Paquet, dossier: Path | None = None) -> Moteur:
    if p.genre in ("cpp", "externe", "tableur"):
        return {"cpp": MoteurCpp, "externe": MoteurExterne, "tableur": MoteurTableur}[p.genre](p, dossier)
    return MoteurPython(p) if p.genre == "python" else MoteurClasseur(p)


# ------------------------------------------------------------------------------------------ fichiers


def ecrire_atomique(chemin: Path, contenu: str) -> None:
    """Écrit à côté puis remplace : une coupure de courant ne laisse jamais un fichier à moitié écrit."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_suffix(chemin.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(contenu)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, chemin)


def dossier(racine: Path, ident: str, version: str) -> Path:
    return racine / ident / version


def enregistrer(racine: Path, p: Paquet, cas: list[CasReference] | None = None, module: Path | None = None) -> Path:
    d = dossier(racine, p.metadonnees.identifiant, p.metadonnees.version)
    if (d / "moteur.json").exists():
        raise DonneesInvalides(f"La version {p.metadonnees.version} existe déjà : une version intégrée n'est jamais écrasée.")
    if module is not None:
        d.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(module, d / p.module_fichier)
        if os.name != "nt":
            os.chmod(d / p.module_fichier, 0o700)
        instancier(p, d)
    if cas is not None:
        enregistrer_cas(racine, p.metadonnees.identifiant, p.metadonnees.version, cas)
    ecrire_atomique(d / "moteur.json", p.model_dump_json(indent=1))
    return d


def charger(racine: Path, ident: str, version: str) -> Paquet:
    f = dossier(racine, ident, version) / "moteur.json"
    try:
        return Paquet.model_validate_json(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise IntegriteCompromise(f"Définition du moteur {ident} v{version} absente ou illisible.") from e


def enregistrer_cas(racine: Path, ident: str, version: str, cas: list[CasReference]) -> None:
    ecrire_atomique(dossier(racine, ident, version) / "cas.json",
                    json.dumps([c.model_dump(mode="json") for c in cas], ensure_ascii=False, indent=1))


def charger_cas(racine: Path, ident: str, version: str) -> list[CasReference]:
    f = dossier(racine, ident, version) / "cas.json"
    if not f.exists():
        return []
    return [CasReference.model_validate(c) for c in json.loads(f.read_text(encoding="utf-8"))]


def versions(racine: Path, ident: str) -> list[str]:
    d = racine / ident
    if not d.is_dir():
        return []
    return sorted((x.name for x in d.iterdir() if (x / "moteur.json").exists()), key=lambda v: (len(v), v))


