"""Service projets : informations, hypothèses, éléments, versions, corbeille, export complet."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import zipfile
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import StatementError
from sqlalchemy.orm import sessionmaker

from .. import __version__
from ..domaine.erreurs import DonneesInvalides, IntegriteCompromise
from ..domaine.unites import compatibles, unite_valide
from ..paths import Emplacements
from ..structure.modele import ModeleStructure
from .base import (AnalyseEnregistree, Element, Execution, Hypothese, Journal, Materiau, ModeleEnregistre, Norme, Parametre, Plan, Profil, Projet, ProjetNorme,
                   Rapport, ValidationResultat, VersionProjet, maintenant, nouvel_id)

FORMAT_EXPORT = 1
IMPORTEE = " (importée)"
MAX_JSON, MAX_IMPORT, MAX_FICHIERS = 400_000_000, 4_000_000_000, 50_000  # octets une fois décompressés : bien au-delà du plus gros projet essayé, bien en deçà de ce qui bloquerait un poste
CHAMPS = ("reference", "designation", "client", "localisation", "responsable", "description", "statique")
STATIQUES = ("Non précisé", "Isostatique", "Hyperstatique")
CATEGORIES = ("Charges permanentes", "Charges d'exploitation", "Vent", "Neige", "Autres charges climatiques",
              "Combinaisons de charges", "Coefficients de sécurité", "Conditions d'appui", "Conditions de liaison",
              "Limites de flèche", "Caractéristiques mécaniques", "Paramètres de moteur", "Autre")

# Références d'identification seulement : aucun coefficient n'est fourni ni appliqué par le logiciel.
NORMES_INITIALES = [
    ("EN 1990", "Eurocode 0 — Bases de calcul des structures", "À préciser", "Eurocodes"),
    ("EN 1991-1-1", "Eurocode 1 — Poids volumiques, poids propres, charges d'exploitation", "À préciser", "Eurocodes"),
    ("EN 1991-1-3", "Eurocode 1 — Charges de neige", "À préciser", "Eurocodes"),
    ("EN 1991-1-4", "Eurocode 1 — Actions du vent", "À préciser", "Eurocodes"),
    ("EN 1993-1-1", "Eurocode 3 — Structures en acier, règles générales", "À préciser", "Eurocodes"),
    ("EN 1993-1-8", "Eurocode 3 — Calcul des assemblages", "À préciser", "Eurocodes"),
    ("CM66", "Règles de calcul des constructions en acier CM66", "À préciser", "CM66 / NV65"),
    ("NV65", "Règles neige et vent NV65", "À préciser", "CM66 / NV65"),
]


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


class ServiceProjets:
    def __init__(self, sessions: sessionmaker, emp: Emplacements, auteur=lambda: ""):
        self._s, self.emp, self._auteur = sessions, emp, auteur
        with sessions.begin() as s:
            for code, intitule, edition, famille in NORMES_INITIALES:
                if s.get(Norme, code) is None and s.get(Parametre, "normes_initialisees") is None:
                    s.add(Norme(code=code, intitule=intitule, edition=edition, famille=famille))
            if s.get(Parametre, "normes_initialisees") is None:
                s.add(Parametre(cle="normes_initialisees", valeur={"v": True}))

    # -- journal

    def _trace(self, s, action, projet_id=None, categorie="Projet", **detail):
        s.add(Journal(auteur=self._auteur(), projet_id=projet_id, categorie=categorie, action=action, detail=detail))

    def historique(self, projet_id: str | None = None, limite: int = 500) -> list[Journal]:
        with self._s() as s:
            q = select(Journal).order_by(Journal.id.desc()).limit(limite)
            if projet_id:
                q = q.where(Journal.projet_id == projet_id)
            return list(s.scalars(q))

    # -- projets

    def lister(self, recherche: str = "", archives: bool = False, corbeille: bool = False) -> list[Projet]:
        with self._s() as s:
            q = select(Projet).order_by(Projet.modifie_le.desc())
            q = q.where(Projet.supprime_le.is_not(None) if corbeille else Projet.supprime_le.is_(None))
            if not corbeille and not archives:
                q = q.where(Projet.archive.is_(False))
            if recherche:
                m = f"%{recherche}%"
                q = q.where(or_(Projet.reference.like(m), Projet.designation.like(m), Projet.client.like(m),
                                Projet.localisation.like(m)))
            return list(s.scalars(q))

    def obtenir(self, pid: str) -> Projet:
        with self._s() as s:
            p = s.get(Projet, pid)
            if p is None:
                raise DonneesInvalides("Projet introuvable.")
            _ = p.normes, p.hypotheses, p.elements, p.plans
            return p

    def _controler(self, s, donnees, pid=None):
        pb = []
        if not donnees.get("reference", "").strip():
            pb.append("La référence du projet est obligatoire.")
        if not donnees.get("designation", "").strip():
            pb.append("La désignation du projet est obligatoire.")
        if donnees.get("statique", "Non précisé") not in STATIQUES:
            pb.append("Type de structure inconnu.")
        autre = s.scalar(select(Projet).where(func.lower(Projet.reference) == donnees.get("reference", "").strip().lower()))
        if autre and autre.id != pid:
            pb.append(f"La référence « {autre.reference} » existe déjà"
                      + (" (projet dans la corbeille)." if autre.supprime_le else "."))
        if pb:
            raise DonneesInvalides(pb)

    def creer(self, **donnees) -> Projet:
        donnees = {k: str(v).strip() for k, v in donnees.items() if k in CHAMPS}
        with self._s.begin() as s:
            self._controler(s, donnees)
            p = Projet(id=nouvel_id(), **donnees)
            s.add(p)
            self._trace(s, "Projet créé", p.id)
        return self.obtenir(p.id)

    def modifier(self, pid: str, **donnees) -> None:
        with self._s.begin() as s:
            p = s.get(Projet, pid)
            avant = {k: getattr(p, k) for k in CHAMPS}
            neuf = {**avant, **{k: str(v).strip() for k, v in donnees.items() if k in CHAMPS}}
            self._controler(s, neuf, pid)
            diff = {k: [avant[k], neuf[k]] for k in CHAMPS if avant[k] != neuf[k]}
            if diff:
                for k, (_, v) in diff.items():
                    setattr(p, k, v)
                self._trace(s, "Informations modifiées", pid, changements=diff)

    def archiver(self, pid: str, oui: bool = True) -> None:
        with self._s.begin() as s:
            s.get(Projet, pid).archive = oui
            self._trace(s, "Projet archivé" if oui else "Projet désarchivé", pid)

    def mettre_corbeille(self, pid: str) -> None:
        with self._s.begin() as s:
            s.get(Projet, pid).supprime_le = maintenant()
            self._trace(s, "Projet mis à la corbeille", pid)

    def sortir_corbeille(self, pid: str) -> None:
        with self._s.begin() as s:
            s.get(Projet, pid).supprime_le = None
            self._trace(s, "Projet sorti de la corbeille", pid)

    def supprimer_definitivement(self, pid: str, reference_confirmee: str) -> None:
        """Seulement depuis la corbeille, et en retapant la référence exacte."""
        with self._s.begin() as s:
            p = s.get(Projet, pid)
            if p.supprime_le is None:
                raise DonneesInvalides("Mettez d'abord le projet à la corbeille.")
            if reference_confirmee.strip() != p.reference:
                raise DonneesInvalides("La référence saisie ne correspond pas : suppression annulée.")
            ref = p.reference
            s.delete(p)
            s.flush()
            ids = select(Execution.id).where(Execution.projet_id == pid)
            s.execute(delete(ValidationResultat).where(ValidationResultat.execution_id.in_(ids)))
            s.execute(delete(Execution).where(Execution.projet_id == pid))
            s.execute(delete(AnalyseEnregistree).where(AnalyseEnregistree.projet_id == pid))
            self._trace(s, f"Projet {ref} supprimé définitivement")
        shutil.rmtree(self.dossier(pid), ignore_errors=True)
        shutil.rmtree(self.emp.resultats / pid, ignore_errors=True)

    def dossier(self, pid: str) -> Path:
        return self.emp.projets / pid

    # -- normes

    def normes(self) -> list[Norme]:
        with self._s() as s:
            return list(s.scalars(select(Norme).order_by(Norme.famille, Norme.code)))

    def enregistrer_norme(self, code, intitule, edition, famille) -> None:
        if not all(x.strip() for x in (code, intitule, edition, famille)):
            raise DonneesInvalides("Code, intitulé, édition et famille de la norme sont obligatoires.")
        with self._s.begin() as s:
            s.merge(Norme(code=code.strip(), intitule=intitule.strip(), edition=edition.strip(), famille=famille.strip()))
            self._trace(s, f"Norme {code} enregistrée (édition {edition})", categorie="Hypothèses")

    def definir_normes(self, pid: str, codes: list[str]) -> list[str]:
        """Renvoie un avertissement si des familles de règles différentes sont retenues ensemble."""
        with self._s.begin() as s:
            p = s.get(Projet, pid)
            avant = sorted(n.norme_code for n in p.normes)
            if avant != sorted(codes):
                p.normes = [ProjetNorme(norme_code=c) for c in codes]
                self._trace(s, "Normes du projet modifiées", pid, "Hypothèses", avant=avant, apres=sorted(codes))
        return self.alertes_normes(pid)

    def alertes_normes(self, pid: str) -> list[str]:
        p = self.obtenir(pid)
        familles = {n.norme.famille for n in p.normes}
        a = []
        if len(familles) > 1:
            a.append("Le projet mélange plusieurs familles de règles (" + ", ".join(sorted(familles)) +
                     "). Leurs paramètres ne doivent pas être combinés dans un même calcul.")
        sans = [n.norme_code for n in p.normes if n.norme.edition == "À préciser"]
        if sans:
            a.append("Édition à préciser pour : " + ", ".join(sorted(sans)) + ".")
        return a

    # -- hypothèses

    def enregistrer_hypothese(self, pid: str, *, categorie, code, libelle, valeur, unite="-", norme_code=None,
                              origine="") -> None:
        pb = []
        code = code.strip()
        if not code.replace("_", "a").isalnum() or code[:1].isdigit():
            pb.append("Le code d'hypothèse ne contient que des lettres, chiffres et « _ », et commence par une lettre.")
        if not libelle.strip():
            pb.append("Le libellé est obligatoire.")
        if valeur is None or valeur == "":
            pb.append("La valeur est obligatoire.")
        if not origine.strip():
            pb.append("L'origine est obligatoire : article de norme, note de calcul, exigence du client…")
        if not unite_valide(unite):
            pb.append(f"Unité non reconnue : « {unite} ».")
        if categorie not in CATEGORIES:
            pb.append("Catégorie inconnue.")
        with self._s.begin() as s:
            p = s.get(Projet, pid)
            if norme_code and norme_code not in {n.norme_code for n in p.normes}:
                pb.append(f"La norme {norme_code} n'est pas retenue dans ce projet.")
            if pb:
                raise DonneesInvalides(pb)
            h = s.scalar(select(Hypothese).where(Hypothese.projet_id == pid, Hypothese.code == code))
            avant = None if h is None else {"valeur": h.valeur["v"], "unite": h.unite, "origine": h.origine}
            if h is None:
                h = Hypothese(projet_id=pid, code=code)
                s.add(h)
            h.categorie, h.libelle, h.valeur = categorie, libelle.strip(), {"v": valeur}
            h.unite, h.norme_code, h.origine = unite or "-", norme_code or None, origine.strip()
            p.modifie_le = maintenant()
            self._trace(s, f"Hypothèse {code} " + ("modifiée" if avant else "ajoutée"), pid, "Hypothèses", avant=avant,
                        apres={"valeur": valeur, "unite": unite, "origine": origine})

    def supprimer_hypothese(self, pid: str, code: str) -> None:
        with self._s.begin() as s:
            h = s.scalar(select(Hypothese).where(Hypothese.projet_id == pid, Hypothese.code == code))
            if h:
                self._trace(s, f"Hypothèse {code} supprimée", pid, "Hypothèses",
                            avant={"valeur": h.valeur["v"], "unite": h.unite, "origine": h.origine})
                s.delete(h)

    # -- éléments

    MODIFIABLES = ("repere", "nature", "fonction", "configuration", "sollicitations", "quantite", "longueur",
                   "longueur_unite", "geometrie", "appuis", "profil_id", "materiau_id", "parametres", "plan_id", "source")

    def enregistrer_element(self, pid: str, eid: str | None = None, **d) -> str:
        """Toute modification annule la validation de l'élément : elle doit être refaite."""
        d = {k: v for k, v in d.items() if k in self.MODIFIABLES}
        with self._s.begin() as s:
            e = s.get(Element, eid) if eid else None
            repere = str(d.get("repere", e.repere if e else "")).strip()
            pb = []
            if not repere:
                pb.append("Le repère de l'élément est obligatoire.")
            autre = s.scalar(select(Element).where(Element.projet_id == pid, Element.repere == repere))
            if autre and autre.id != eid:
                pb.append(f"Le repère « {repere} » existe déjà dans ce projet.")
            lg = d.get("longueur", e.longueur if e else None)
            if lg is not None and lg <= 0:
                pb.append("La longueur doit être strictement positive.")
            if d.get("quantite", 1) < 1:
                pb.append("La quantité doit être d'au moins 1.")
            if not compatibles(d.get("longueur_unite", "m"), "m"):
                pb.append("L'unité de longueur n'est pas une longueur.")
            if pb:
                raise DonneesInvalides(pb)
            d["repere"] = repere
            if e is None:
                e = Element(id=nouvel_id(), projet_id=pid, **d)
                s.add(e)
                self._trace(s, f"Élément {repere} ajouté", pid, "Éléments")
                return e.id
            diff = {k: [getattr(e, k), v] for k, v in d.items() if getattr(e, k) != v}
            if diff:
                for k, (_, v) in diff.items():
                    setattr(e, k, v)
                if e.valide:
                    e.valide, e.valide_par, e.valide_le = False, "", None
                    diff["validation"] = ["validé", "à revalider"]
                self._trace(s, f"Élément {repere} modifié", pid, "Éléments", changements=diff)
            return e.id

    def problemes_element(self, e: Element, plans: dict[str, str]) -> list[str]:
        pb = []
        if not e.nature:
            pb.append("nature de l'élément")
        if e.longueur is None:
            pb.append("longueur")
        if e.profil_id is None:
            pb.append("profilé")
        if e.materiau_id is None:
            pb.append("matériau")
        r = ["Donnée manquante : " + ", ".join(pb) + "."] if pb else []
        if e.plan_id and plans.get(e.plan_id) != "Validé":
            r.append("Le plan d'origine n'est pas validé.")
        return r

    def valider_element(self, eid: str, par: str) -> None:
        if not par.strip():
            raise DonneesInvalides("Indiquez votre nom dans les Paramètres avant de valider des données.")
        with self._s.begin() as s:
            e = s.get(Element, eid)
            plans = {p.id: p.statut for p in s.scalars(select(Plan).where(Plan.projet_id == e.projet_id))}
            pb = self.problemes_element(e, plans)
            if pb:
                raise DonneesInvalides([f"Élément {e.repere} :", *pb])
            e.valide, e.valide_par, e.valide_le = True, par.strip(), maintenant()
            self._trace(s, f"Élément {e.repere} validé", e.projet_id, "Éléments")

    def supprimer_element(self, eid: str) -> None:
        with self._s.begin() as s:
            e = s.get(Element, eid)
            self._trace(s, f"Élément {e.repere} supprimé (résultats historiques conservés)", e.projet_id, "Éléments")
            s.delete(e)

    # -- instantané, versions, duplication

    def _instantane(self, s, p: Projet) -> dict:
        col = lambda o, sauf=(): {c.key: _iso(getattr(o, c.key)) for c in o.__table__.columns if c.key not in sauf}  # noqa: E731
        return {
            "projet": col(p),
            "structure": self._structure(s, p.id),
            "catalogue_structure": self._catalogue_structure(s, p.id),
            "normes": [col(n.norme) for n in p.normes],
            "hypotheses": [col(h, ("id", "projet_id")) for h in p.hypotheses],
            "plans": [col(x) for x in p.plans],
            "elements": [{**col(e, ("projet_id",)),
                          "profil": col(e.profil, ("id",)) if e.profil else None,
                          "materiau": col(e.materiau, ("id",)) if e.materiau else None} for e in p.elements],
        }

    @staticmethod
    def _structure(s, pid: str) -> dict | None:
        x = s.scalar(select(ModeleEnregistre).where(ModeleEnregistre.projet_id == pid).order_by(ModeleEnregistre.revision.desc()).limit(1))
        return {"contenu": x.contenu, "empreinte": x.empreinte} if x else None

    @classmethod
    def _catalogue_structure(cls, s, pid: str) -> dict:
        """Profilés et matériaux cités par le modèle, bracons et platines compris, même si aucun élément ne les utilise encore."""
        x = cls._structure(s, pid)
        c = x["contenu"] if x else {}
        pieces = [*c.get("barres", []), *c.get("bracons", []), *({"profil": "", "materiau": a.get("acier")} for a in c.get("assemblages", []) if a.get("acier"))]  # acier propre à une platine compris
        r = {}
        for nom, classe, champ in (("profils", Profil, "profil"), ("materiaux", Materiau, "materiau")):
            r[nom] = [{c.key: _iso(getattr(o, c.key)) for c in o.__table__.columns if c.key != "id"}
                      for o in s.scalars(select(classe).where(classe.cle.in_({b[champ] for b in pieces})))]
        return r

    def _relier_catalogue(self, s, d: dict) -> dict | None:
        """Modèle dont les clés de catalogue désignent bien, sur ce poste, les valeurs d'origine."""
        x = d.get("structure")
        if x is None or not d.get("catalogue_structure"):
            return x
        contenu = json.loads(json.dumps(x["contenu"]))
        for nom, classe, champ in (("profils", Profil, "profil"), ("materiaux", Materiau, "materiau")):
            cles = {o["cle"]: s.get(classe, self._retrouver(s, classe, o)).cle for o in d["catalogue_structure"][nom]}
            for b in [*contenu["barres"], *contenu.get("bracons", [])]:
                b[champ] = cles.get(b[champ], b[champ])
            if champ == "materiau":
                for a in contenu.get("assemblages", []):
                    if a.get("acier"):
                        a["acier"] = cles.get(a["acier"], a["acier"])
        if contenu == x["contenu"]:
            return x
        return {"contenu": contenu, "empreinte": ModeleStructure.model_validate(contenu).empreinte()}

    def _poser_structure(self, s, pid: str, d: dict | None) -> None:
        """Repose un modèle comme nouvelle révision ; les révisions existantes restent."""
        actuel = self._structure(s, pid)
        if d is None or (actuel and actuel["empreinte"] == d["empreinte"]):
            return
        n = s.scalar(select(func.max(ModeleEnregistre.revision)).where(ModeleEnregistre.projet_id == pid)) or 0
        s.add(ModeleEnregistre(projet_id=pid, revision=n + 1, contenu=d["contenu"], empreinte=d["empreinte"], auteur=self._auteur()))

    def creer_version(self, pid: str, libelle: str) -> int:
        with self._s.begin() as s:
            p = s.get(Projet, pid)
            n = (s.scalar(select(func.max(VersionProjet.numero)).where(VersionProjet.projet_id == pid)) or 0) + 1
            s.add(VersionProjet(projet_id=pid, numero=n, libelle=libelle.strip(), auteur=self._auteur(),
                                instantane=self._instantane(s, p)))
            self._trace(s, f"Version {n} enregistrée", pid, libelle=libelle)
            return n

    def versions(self, pid: str) -> list[VersionProjet]:
        with self._s() as s:
            return list(s.scalars(select(VersionProjet).where(VersionProjet.projet_id == pid)
                                  .order_by(VersionProjet.numero.desc())))

    def restaurer_version(self, pid: str, numero: int) -> None:
        """Revient à une version. L'état actuel est d'abord figé dans une nouvelle version : rien n'est perdu."""
        self.creer_version(pid, f"Avant retour à la version {numero}")
        with self._s.begin() as s:
            v = s.scalar(select(VersionProjet).where(VersionProjet.projet_id == pid, VersionProjet.numero == numero))
            p, d = s.get(Projet, pid), v.instantane
            for k in CHAMPS:
                setattr(p, k, d["projet"][k])
            self._remplir(s, p, d, plans=False)
            if "structure" in d:
                vide = ModeleStructure()
                actuel = self._structure(s, pid)
                self._poser_structure(s, pid, self._relier_catalogue(s, d) or (
                    {"contenu": vide.model_dump(mode="json"), "empreinte": vide.empreinte()} if actuel else None))
            self._trace(s, f"Retour à la version {numero}", pid)

    def _remplir(self, s, p: Projet, d: dict, plans: bool, garder_ids: bool = True) -> None:
        for n in d["normes"]:
            if s.get(Norme, n["code"]) is None:
                s.add(Norme(**n))
        p.normes, p.hypotheses, p.elements = [], [], []
        s.flush()
        p.normes = [ProjetNorme(norme_code=n["code"]) for n in d["normes"]]
        p.hypotheses = [Hypothese(**h) for h in d["hypotheses"]]
        idplans = {}
        if plans:
            p.plans = []
            for x in d["plans"]:
                neuf = x["id"] if garder_ids else nouvel_id()
                idplans[x["id"]] = neuf
                p.plans.append(Plan(**{**x, "id": neuf, "projet_id": p.id, "importe_le": datetime.fromisoformat(x["importe_le"]),
                                       "valide_le": datetime.fromisoformat(x["valide_le"]) if x["valide_le"] else None}))
            s.flush()
        else:
            idplans = {x.id: x.id for x in p.plans}
        for e in d["elements"]:
            e = dict(e)
            prof, mat = e.pop("profil"), e.pop("materiau")
            e["profil_id"] = self._retrouver(s, Profil, prof)
            e["materiau_id"] = self._retrouver(s, Materiau, mat)
            e["plan_id"] = idplans.get(e["plan_id"])
            e["valide_le"] = datetime.fromisoformat(e["valide_le"]) if e["valide_le"] else None
            if not garder_ids:
                e["id"] = nouvel_id()
            p.elements.append(Element(**e))

    @staticmethod
    def _retrouver(s, classe, d):
        if d is None:
            return None
        x = s.scalar(select(classe).where(classe.cle == d["cle"]))
        if x is None:
            x = classe(**d)
            s.add(x)
            s.flush()
        elif x.caracteristiques != d["caracteristiques"]:
            # Même désignation, valeurs différentes : on garde les deux, sans choisir à la place de l'utilisateur.
            emp = hashlib.sha256(json.dumps(d["caracteristiques"], sort_keys=True).encode()).hexdigest()[:6]
            cle = f"{d['cle']}#{emp}"
            y = s.scalar(select(classe).where(classe.cle == cle))
            if y is None:
                y = classe(**{**d, "cle": cle, "designation": f"{d['designation']} (importé {emp})"})
                s.add(y)
                s.flush()
            x = y
        return x.id

    def dupliquer(self, pid: str, reference: str) -> Projet:
        """Copie données et plans, jamais les résultats : la copie doit être recalculée."""
        with self._s.begin() as s:
            src = s.get(Projet, pid)
            d = self._instantane(s, src)
            champs = {k: getattr(src, k) for k in CHAMPS} | {"reference": reference.strip()}
            self._controler(s, champs)
            p = Projet(id=nouvel_id(), **champs)
            s.add(p)
            s.flush()
            self._remplir(s, p, d, plans=True, garder_ids=False)
            self._poser_structure(s, p.id, d.get("structure"))
            self._trace(s, f"Projet créé par duplication de {src.reference}", p.id)
            nid = p.id
        if (self.dossier(pid) / "plans").exists():
            shutil.copytree(self.dossier(pid) / "plans", self.dossier(nid) / "plans", dirs_exist_ok=True,
                            copy_function=shutil.copyfile)
        return self.obtenir(nid)

    # -- export / import complet

    def exporter(self, pid: str, cible: Path) -> Path:
        """Projet complet et ses fichiers. Aucune formule de moteur n'y figure."""
        with self._s() as s:
            p = s.get(Projet, pid)
            col = lambda o: {c.key: _iso(getattr(o, c.key)) for c in o.__table__.columns}  # noqa: E731
            ids = select(Execution.id).where(Execution.projet_id == pid)
            d = {"format": FORMAT_EXPORT, "logiciel": __version__, **self._instantane(s, p),
                 "versions": [col(v) for v in s.scalars(select(VersionProjet).where(VersionProjet.projet_id == pid))],
                 "executions": [col(x) for x in s.scalars(select(Execution).where(Execution.projet_id == pid))],
                 "validations": [col(x) for x in s.scalars(
                     select(ValidationResultat).where(ValidationResultat.execution_id.in_(ids)))],
                 "modeles": [col(x) for x in s.scalars(select(ModeleEnregistre).where(ModeleEnregistre.projet_id == pid))],
                 "analyses": [col(x) for x in s.scalars(select(AnalyseEnregistree).where(AnalyseEnregistree.projet_id == pid))],
                 "rapports": [col(x) for x in s.scalars(select(Rapport).where(Rapport.projet_id == pid))]}
        cible = Path(cible)
        partiel = cible.with_name(cible.name + ".partiel")
        with zipfile.ZipFile(partiel, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("projet.json", json.dumps(d, ensure_ascii=False, indent=1))
            base = self.dossier(pid)
            for f in sorted(base.rglob("*")) if base.exists() else []:
                if f.is_file():
                    z.write(f, "fichiers/" + f.relative_to(base).as_posix())
        os.replace(partiel, cible)  # un export interrompu ne laisse pas un fichier incomplet
        with self._s.begin() as s:
            self._trace(s, "Projet exporté", pid)
        return cible

    def importer(self, source: Path) -> Projet:
        try:
            return self._importer(source)
        except (KeyError, TypeError, AttributeError, ValueError, StatementError) as e:
            raise IntegriteCompromise("Cet export de projet est incomplet ou altéré : rien n'a été importé.") from e
        except OSError as e:
            raise DonneesInvalides(f"Les fichiers du projet n'ont pas pu être écrits ({e.strerror or type(e).__name__}) : rien n'a été importé. Vérifiez la place libre et les droits du dossier de données.") from e

    @staticmethod
    def _controler_chemins(d: dict) -> None:
        """Les noms de dossiers et de fichiers d'un export viennent de l'extérieur : aucun ne doit sortir du dossier du projet."""
        ids = [d["projet"]["id"], *(x["id"] for k in ("plans", "elements", "executions", "rapports") for x in d[k]), *(x["id"] for x in d.get("analyses", []))]
        fichiers = [x["fichier"] for k in ("plans", "rapports") for x in d[k]]
        if not all(re.fullmatch(r"[0-9a-f]{32}", str(i)) for i in ids) or any(
                re.search(r"(^|[\\/])\.\.([\\/]|$)|^[\\/]|:", str(f)) for f in fichiers):
            raise IntegriteCompromise("Export de projet refusé : identifiant ou chemin de fichier anormal.")

    @staticmethod
    def _controler_contenu(d: dict, pid: str) -> None:
        """Un export ne porte que sur son propre projet, et chaque modèle qu'il contient doit pouvoir être relu : sinon il modifierait un autre projet, ou celui-ci ne s'ouvrirait plus."""
        executions = {x["id"] for x in d["executions"]}
        if any(x["projet_id"] != pid for k in ("versions", "executions", "modeles", "analyses", "rapports") for x in d.get(k, [])) or any(x["execution_id"] not in executions for x in d["validations"]):
            raise IntegriteCompromise("Export de projet refusé : une partie de son contenu désigne un autre projet.")
        for x in d.get("modeles", []):
            ModeleStructure.model_validate(x["contenu"])
        for x in (d, *(v["instantane"] for v in d["versions"])):  # les versions aussi : y revenir ne doit pas donner un projet qui ne s'ouvre plus
            if x.get("structure"):
                ModeleStructure.model_validate(x["structure"]["contenu"])
        for v in d["versions"]:
            if not all(k in v["instantane"] for k in ("projet", "normes", "hypotheses", "elements")) or not all(k in v["instantane"]["projet"] for k in CHAMPS):
                raise IntegriteCompromise(f"Export de projet refusé : la version {v.get('numero')} est incomplète.")

    def _importer(self, source: Path) -> Projet:
        def dates(d, *cles):
            return {k: datetime.fromisoformat(v) if k in cles and v else v for k, v in d.items()}

        def refuser(x):
            raise ValueError(f"nombre non fini : {x}")

        try:
            with zipfile.ZipFile(source) as z:
                tailles = {i.filename: i.file_size for i in z.infolist()}
                if tailles.get("projet.json", 0) > MAX_JSON or sum(tailles.values()) > MAX_IMPORT or len(tailles) > MAX_FICHIERS:
                    raise IntegriteCompromise(f"Export de projet refusé : {sum(tailles.values()) / 1e6:.0f} Mo une fois décompressé, au-delà de ce que le logiciel produit.")
                d = json.loads(z.read("projet.json"), parse_constant=refuser)
                if d["format"] != FORMAT_EXPORT:
                    raise IntegriteCompromise("Cet export de projet vient d'une version plus récente du logiciel, ou n'en est pas un.")
                fichiers = {n: z.read(n) for n in z.namelist() if n.startswith("fichiers/") and not n.endswith("/")}
        except (zipfile.BadZipFile, KeyError, ValueError, OSError) as e:
            raise IntegriteCompromise("Ce fichier n'est pas un export de projet valide : rien n'a été importé.") from e
        with self._s.begin() as s:
            self._controler_chemins(d)
            pid = d["projet"]["id"]
            self._controler_contenu(d, pid)
            if s.get(Projet, pid) is not None:
                raise DonneesInvalides("Ce projet est déjà présent sur ce poste.")
            champs = {k: d["projet"][k] for k in CHAMPS}
            self._controler(s, champs)
            p = Projet(id=pid, cree_le=datetime.fromisoformat(d["projet"]["cree_le"]), **champs)
            s.add(p)
            s.flush()
            self._remplir(s, p, d, plans=True)
            for v in d["versions"]:
                v.pop("id")
                s.add(VersionProjet(**dates(v, "date")))
            for x in d["executions"]:
                s.add(Execution(**dates(x, "date")))
            s.flush()
            for x in d["validations"]:
                x.pop("id")
                s.add(ValidationResultat(**dates(x, "date")))
            for x in d.get("modeles", []):
                x.pop("id")
                s.add(ModeleEnregistre(**dates(x, "date")))
            s.flush()
            self._poser_structure(s, pid, self._relier_catalogue(s, d))
            for x in d.get("analyses", []):  # gardées pour l'historique, mais jamais « à jour » : rien ne prouve qu'un fichier reçu porte les résultats que le calcul a rendus
                s.add(AnalyseEnregistree(**{**dates(x, "date"), "solveur": x["solveur"].removesuffix(IMPORTEE) + IMPORTEE}))
            for x in d["rapports"]:
                s.add(Rapport(**dates(x, "date")))
            self._trace(s, "Projet importé", pid)
            self._poser_fichiers(pid, fichiers)  # avant la validation de la base : si l'écriture échoue, le projet n'y entre pas non plus
        return self.obtenir(pid)

    def _poser_fichiers(self, pid: str, fichiers: dict[str, bytes]) -> None:
        """Écrit les fichiers d'un projet importé dans un dossier provisoire, puis le met en place d'un coup."""
        base = self.dossier(pid).resolve()
        neuf, ancien = base.with_name(base.name + ".import"), base.with_name(base.name + ".ancien")
        for x in (neuf, ancien):
            shutil.rmtree(x, ignore_errors=True)
        try:
            for n, data in fichiers.items():
                f = (neuf / n.removeprefix("fichiers/")).resolve()
                if f.is_relative_to(neuf):
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_bytes(data)
            if neuf.exists():
                if base.exists():
                    os.replace(base, ancien)
                try:
                    os.replace(neuf, base)
                except OSError:
                    if ancien.exists():
                        os.replace(ancien, base)
                    raise
        finally:
            shutil.rmtree(neuf, ignore_errors=True)
        shutil.rmtree(ancien, ignore_errors=True)
