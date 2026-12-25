"""Combinaisons déterminantes : recherche par lots, pour les barres d'un côté, pour chaque bout de barre assemblé de l'autre.

Un modèle peut compter des milliers de combinaisons. Toutes sont analysées ; seules celles qui peuvent gouverner un contrôle sont gardées pour les vérifications.
- Barres : la combinaison qui rend maximal chacun de neuf indicateurs, par tronçon.
- Assemblages : frontière des efforts du bout (N, V, M, par signes). Une combinaison n'est écartée que si une autre, de mêmes signes, est au moins aussi forte sur
  les trois efforts, à TOLERANCE près. La recherche ne dépend pas de ce qui gouverne les barres.

La sélection porte l'empreinte du modèle qui l'a produite. Si la géométrie, un profilé, un appui, une liaison, une charge ou l'annexe nationale change, elle est refaite
avant l'analyse suivante (`regenerer`) : aucune vérification ne s'appuie sur des combinaisons choisies pour un autre modèle.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from dataclasses import asdict, dataclass, field

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from .analytique import construire
from .combinaisons import APLOMB, Reglages, defaut_aplomb, generer
from .modele import CasCharge, ChargePoint, Combinaison, ModeleStructure
from .resultats import ResultatAnalyse, analyser
from .solveur import resoudre

LOT = 400
LIMITE = 40000
TOLERANCE = 0.01  # part de l'effort : écart que peut coûter une combinaison écartée


def frontiere(E: np.ndarray, appui: bool = False, tolerance: float = TOLERANCE) -> np.ndarray:
    """Lignes (N, V, M) de E qu'aucune autre ne couvre. appui : pied de poteau, où la compression aide ou nuit ; les deux sens de N sont alors étudiés."""
    ech = np.maximum(np.abs(E).max(0), 1e-9)
    X = E / ech
    if appui:
        lots = [(np.arange(len(X)), np.column_stack([s * X[:, 0] + 1, np.abs(X[:, 1:])])) for s in (1, -1)]
    else:
        g = (X[:, 0] > 0) * 2 + (X[:, 2] > 0)
        lots = [(np.flatnonzero(g == s), np.abs(X[g == s])) for s in np.unique(g)]
    garde = []
    for ids, A in lots:
        reste = np.argsort(-A.sum(1), kind="stable")
        while len(reste):
            k, reste = reste[0], reste[1:]
            garde.append(ids[k])
            reste = reste[(A[reste] > A[k] + tolerance).any(1)]
    return np.unique(garde)


@dataclass
class Etude:
    """Accumule, lot après lot, ce qui peut gouverner. sections : barre → section EC3 ; fy : barre → limite d'élasticité (MPa)."""

    m: ModeleStructure
    sections: dict
    fy: dict[str, float]
    longueurs: dict[str, float]
    assemblages: bool = True
    pires: dict[str, tuple] = field(default_factory=dict)  # ELU, ELS → (valeur, combinaison, barre) par tronçon et indicateur
    appuis_fondes: tuple[str, ...] = ()
    appuis: dict[tuple[str, str], tuple[list[str], np.ndarray]] = field(default_factory=dict)  # (appui, ELU ou ELS) → combinaisons et réactions, pour les fondations
    bouts: dict[tuple[str, str], tuple[list[str], np.ndarray]] = field(default_factory=dict)  # (barre, bout) → combinaisons et efforts (N, V, M, Vy, Mz, Mt)

    def ajouter(self, r: ResultatAnalyse, type_: str, sources: list[str]) -> None:
        ind, noms = indicateurs(r, sources, self.sections, self.longueurs, self.fy)
        k = ind.argmax(0)
        v, q = np.take_along_axis(ind, k[None], 0)[0], np.array(sources, dtype=object)[k]
        if type_ in self.pires:
            v0, q0, _ = self.pires[type_]
            v, q = np.maximum(v, v0), np.where(v > v0, q, q0)
        self.pires[type_] = (v, q, noms)
        if self.appuis_fondes:
            self._appuis(r, type_, sources)
        if self.assemblages and type_ == "ELU":
            self._bouts(r, sources)

    def _appuis(self, r: ResultatAnalyse, type_: str, sources: list[str]) -> None:
        """Réactions qu'aucune autre ne couvre, dans les deux sens verticaux et pour chaque direction horizontale."""
        noeud, cas = {n: k for k, n in enumerate(r.points) if n}, {c: k for k, c in enumerate(r.cas)}
        for p in self.appuis_fondes:
            R = r.reactions[:, noeud[p]]
            R = R[[cas["=" + s] for s in sources]] if "=" + sources[0] in cas else np.array([r.facteurs(s) for s in sources]) @ R
            noms = list(sources)
            if (p, type_) in self.appuis:
                n0, R0 = self.appuis[p, type_]
                noms, R = [*n0, *noms], np.vstack([R0, R])
            ids: set[int] = set()
            for sx in (1, -1):  # direction du renversement : effort horizontal et moment de même sens s'ajoutent à la base
                for h, m, k in ((0, 4, 1), (1, 3, -1)):
                    ids |= set(frontiere(np.column_stack([R[:, 2], np.maximum(0, sx * R[:, h]), np.maximum(0, sx * k * R[:, m])]), True, 0.02).tolist())
            ids |= set(frontiere(np.column_stack([R[:, 2], np.hypot(R[:, 0], R[:, 1]), np.hypot(R[:, 3], R[:, 4])]), True, 0.02).tolist())
            tri = sorted(ids)
            self.appuis[p, type_] = ([noms[i] for i in tri], R[tri])

    def des_appuis(self) -> set[str]:
        return {c for noms, _ in self.appuis.values() for c in noms}

    def _bouts(self, r: ResultatAnalyse, sources: list[str]) -> None:
        e = _extremites(r, sources)[0]
        appuis = {a.point for a in self.m.appuis}
        for b in self.m.barres:
            t = r._t[b.id]
            for bout, x, s in (("i", e[:, t[0], :6], (-1, 1, -1, -1, 1, -1)), ("j", e[:, t[-1], 6:], (1, 1, 1, 1, 1, 1))):
                N, Vy, Vz, Mt, My, Mz = (x[:, q] * s[q] for q in range(6))
                E = np.column_stack([np.maximum(N, 0.0) if b.traction_seule else N, Vz, My, Vy, Mz, Mt])
                noms = list(sources)
                if (b.id, bout) in self.bouts:
                    n0, E0 = self.bouts[b.id, bout]
                    noms, E = [*n0, *noms], np.vstack([E0, E])
                ids = set(frontiere(E[:, :3], (b.i if bout == "i" else b.j) in appuis).tolist())
                ids |= {int(np.abs(E[:, q]).argmax()) for q in (3, 4, 5)}  # efforts hors plan : ils ne servent qu'à signaler un contrôle absent
                ids = sorted(ids)
                self.bouts[b.id, bout] = ([noms[i] for i in ids], E[ids])

    def des_barres(self, type_: str) -> dict[str, set[str]]:
        """Barre → combinaisons les plus sévères."""
        par: dict[str, set[str]] = defaultdict(set)
        if type_ in self.pires:
            x, qui, noms = self.pires[type_]
            for t, j in np.argwhere(x > 1e-6):
                par[str(noms[t])].add(str(qui[t, j]))
        return par

    def des_assemblages(self, bouts=None) -> set[str]:
        return {c for k, (noms, _) in self.bouts.items() if bouts is None or k in bouts for c in noms}


def _extremites(r: ResultatAnalyse, sources: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """(combinaisons, tronçons, 12) efforts d'extrémité et (combinaisons, tronçons, 3, 2) charges réparties."""
    cas = {c: k for k, c in enumerate(r.cas)}
    if sources and "=" + sources[0] in cas:
        k = np.array([cas["=" + s] for s in sources])
        return r.extremites[k], r.q[k]
    F = np.array([r.facteurs(s) for s in sources])
    return np.tensordot(F, r.extremites, 1), np.tensordot(F, r.q, 1)


def indicateurs(r: ResultatAnalyse, sources: list[str], sections: dict, longueurs: dict[str, float], fy: dict[str, float]) -> tuple[np.ndarray, np.ndarray]:
    """(combinaisons, tronçons, indicateurs) : traction, compression, moments et effort tranchant extrêmes, sommes pondérées ; et barre de chaque tronçon.

    Ces formules classent les combinaisons, elles ne vérifient rien : les taux viennent toujours de normes.ec3_barres."""
    e, q = _extremites(r, sources)
    L = r.longueur
    N1, N2 = -e[..., 0], e[..., 6]
    My = np.stack([e[..., 4], -e[..., 10], (e[..., 4] - e[..., 10]) / 2 + (q[..., 2, 0] + q[..., 2, 1]) / 16 * L**2], -1)
    Mz = np.stack([-e[..., 5], e[..., 11], (-e[..., 5] + e[..., 11]) / 2 + (q[..., 1, 0] + q[..., 1, 1]) / 16 * L**2], -1)
    prof, f = [sections[b] for b in r.barres], np.array([fy[b] for b in r.barres])
    Wy = np.array([(s.c.Wply or s.c.Wely) for s in prof]) * f / 1e6
    Wz = np.array([(s.c.Wplz or s.c.Welz) for s in prof]) * f / 1e6
    A = np.array([s.c.A for s in prof]) * f / 1e3
    lo = np.array([longueurs[b] for b in r.barres]) * 1e3
    iz = np.array([math.sqrt(s.c.Iz / s.c.A) for s in prof])
    chi = np.minimum(1.0, 1 / (1 + (lo / iz / (94 * np.sqrt(235 / f))) ** 2))
    t, c = np.maximum(0, np.maximum(N1, N2)), np.maximum(0, np.maximum(-N1, -N2))
    y, z = np.abs(My).max(-1) / Wy, np.abs(Mz).max(-1) / Wz
    v = np.maximum(np.abs(e[..., 2]), np.abs(e[..., 8]))
    ind = np.stack([t / A, c / (chi * A), np.maximum(0, My).max(-1) / Wy, np.maximum(0, -My).max(-1) / Wy, z, v * L / Wy / 100, t / A + y + z, c / (chi * A) + y + z, c / (chi * A) + 1.5 * y + 0.6 * z], -1)
    return ind, np.array(r.barres)


# ------------------------------------------------------------------ défaut d'aplomb


def poser_aplomb(m: ModeleStructure, P: dict, M: dict, tetes: list[tuple[str, str]], hauteur: float, files: int, portiques: int) -> str:
    """Cas X_AX et X_AY : φ fois l'effort vertical de chaque poteau sous chaque cas gravitaire, en tête de poteau (EN 1993-1-1, 5.3.2(7)). tetes : (pied, tête)."""
    m.cas = [c for c in m.cas if c.categorie != APLOMB]
    ids = {c.id for c in m.cas}
    m.combinaisons = [c for c in m.combinaisons if set(c.facteurs) <= ids]
    m.charges_points = [c for c in m.charges_points if c.cas in ids]
    p0 = m.annexe.v("phi0")
    phi = {"X": defaut_aplomb(hauteur, files, p0), "Y": defaut_aplomb(hauteur, portiques, p0)}
    if not m.combinaisons:
        m.combinaisons = generer(m, limite=LIMITE)
    a = construire(m, P, M, 1)
    R = resoudre(a).reactions
    for k, c in enumerate(list(m.cas)):
        if c.nature not in ("Permanente", "Exploitation", "Neige"):
            continue
        for axe in "XY":
            m.cas.append(CasCharge(id=f"{c.id}_A{axe}", nom=f"Défaut d'aplomb selon {axe}, sous {c.id}", nature="Autre", origine=phi[axe][1], categorie=APLOMB))
            for pied, tete in tetes:
                v = max(0.0, float(R[k, a.noeud_du_point[pied], 2]))
                if v:
                    m.charges_points.append(ChargePoint(cas=f"{c.id}_A{axe}", point=tete, **{f"f{axe.lower()}": round(phi[axe][0] * v, 6)}))
    return " ; ".join(f"selon {x} : φ = 1/{1 / phi[x][0]:.0f}" for x in "XY")


# ------------------------------------------------------------------ traçabilité et régénération


def empreinte(m: ModeleStructure, fondations: bool = True) -> str:
    """Tout ce dont dépendent les combinaisons et leur choix : géométrie, profilés, liaisons, appuis, cas, charges, options et annexe. Pas les combinaisons elles-mêmes."""
    d = m.model_dump(mode="json", include={"type_analyse", "gravite", "points", "barres", "appuis", "cas", "charges_points", "charges_barres", "deplacements_imposes", "annexe"})
    if m.fondations and fondations:
        d["appuis_fondes"] = m.appuis_fondes
    d["options"] = m.options.model_dump(mode="json", include={"second_ordre", "excentricites", "cisaillement"})
    return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()


def tracer(m: ModeleStructure, genre: str, etudiees: int, aplomb: dict | None = None, reglages: Reglages | None = None) -> None:
    """Inscrit dans le modèle d'où viennent ses combinaisons. genre : « complete » (toutes générées) ou « determinantes » (les plus sévères seulement)."""
    m.selection = {"genre": genre, "empreinte": empreinte(m), "structure": empreinte(m, False), "etudiees": etudiees, "generees": [c.id for c in m.combinaisons], "aplomb": aplomb,
                   "reglages": asdict(reglages) if reglages else None, "annexe": m.annexe.model_dump(mode="json")}


def perimee(m: ModeleStructure) -> bool:
    return bool(m.selection) and m.selection["empreinte"] != empreinte(m)


def regenerer(m: ModeleStructure, P: dict, M: dict, sections: dict | None = None, avance=None) -> str:
    """Refait les combinaisons et leur choix pour le modèle actuel. Les combinaisons ajoutées à la main sont gardées. Rend un compte rendu."""
    s = m.selection
    if not s:
        raise DonneesInvalides("Ce modèle n'a pas de combinaisons générées par le logiciel.")
    ids = {c.id for c in m.cas}
    manuelles = [c for c in m.combinaisons if c.id not in set(s["generees"]) and set(c.facteurs) <= ids]
    m.combinaisons = []
    if s.get("aplomb"):
        a = s["aplomb"]
        pts = {p.id for p in m.points}
        tetes = [tuple(t) for t in a["tetes"] if set(t) <= pts]
        poser_aplomb(m, P, M, tetes, a["hauteur"], a["files"], a["portiques"])
    choix = None  # coefficients saisis à la génération, tant que l'annexe nationale n'a pas changé depuis ; sinon, ceux de l'annexe
    if s.get("reglages") and s.get("annexe") == m.annexe.model_dump(mode="json"):
        choix = Reglages(**{**s["reglages"], "psi": {k: tuple(v) for k, v in s["reglages"]["psi"].items()}})
    from .stabilisation import Stabilisation, _bras
    from .verification import section_du_catalogue

    stab = Stabilisation.lire((s.get("aplomb") or {}).get("stabilisation"), m)
    if stab.lignes:
        stab.poser(m)  # sans effort relevé : retire l'ancien cas
        s["aplomb"]["stabilisation"] = stab.en_dict()
    for _ in range(8):  # les efforts de stabilisation dépendent de l'analyse, et l'analyse d'eux
        toutes = generer(m, choix, limite=LIMITE)
        if s["genre"] == "determinantes":
            e = etudier(m, P, M, toutes, sections, avance=avance)
            garde = set().union(*e.des_barres("ELU").values(), *e.des_barres("ELS").values(), e.des_assemblages(), e.des_appuis())
            m.combinaisons = [c for c in toutes if c.id in garde]
        else:
            m.combinaisons = toutes
        if not stab.lignes or stab.relever(m, analyser(m, P, M), {b.id: _bras((sections or {}).get(b.id) or _section(b.profil, P, section_du_catalogue)) for b in m.barres}):
            break
        stab.poser(m)
    else:
        raise DonneesInvalides("Les efforts de stabilisation (EN 1993-1-1, 5.3.3) ne convergent pas : la poutre au vent est trop souple.")
    tracer(m, s["genre"], len(toutes), s.get("aplomb"), choix)
    if s.get("alpha_cr") and s.get("structure", s["empreinte"]) == m.selection["structure"]:  # seuls les appuis à justifier ont changé : la stabilité d'ensemble reste celle déjà calculée
        m.selection["alpha_cr"] = s["alpha_cr"]
    pris = {c.id for c in m.combinaisons}
    m.combinaisons += [c for c in manuelles if c.id not in pris]
    return f"{len(toutes)} combinaisons régénérées, {len(m.combinaisons)} gardées"


def etudier(m: ModeleStructure, P: dict, M: dict, combis: list[Combinaison], sections: dict | None = None, assemblages: bool = True, avance=None, suivi=None) -> Etude:
    """Analyse toutes les combinaisons par lots, au premier ordre, et retient ce qui peut gouverner. suivi(r, type, sources) : relevés propres à l'appelant."""
    from .verification import section_du_catalogue

    ec = sections or {b.id: s for b in m.barres for s in [_section(b.profil, P, section_du_catalogue)]}
    e = Etude(m, ec, {b.id: _fy(M[b.materiau]) for b in m.barres}, {b.id: m.longueur(b) for b in m.barres}, assemblages, appuis_fondes=tuple(m.appuis_fondes))
    base, ordre = m.combinaisons, (m.options.second_ordre, m.options.charge_critique, m.options.modes)
    m.options.second_ordre, m.options.charge_critique, m.options.modes = False, False, 0
    try:
        for i in range(0, len(combis), LOT):
            m.combinaisons = combis[i:i + LOT]
            r = analyser(m, P, M)
            for type_ in ("ELU", "ELS"):
                s = r.sources(type_)
                if s:
                    e.ajouter(r, type_, s)
                    if suivi:
                        suivi(r, type_, s)
            if avance:
                avance(min(i + LOT, len(combis)), len(combis))
    finally:
        m.combinaisons = base
        m.options.second_ordre, m.options.charge_critique, m.options.modes = ordre
    return e


_sections: dict[str, object] = {}


def _section(cle: str, P: dict, lire):
    k = cle + json.dumps(P[cle], sort_keys=True)
    if k not in _sections:
        if len(_sections) > 2000:
            _sections.clear()
        _sections[k] = lire(cle, P[cle])
    return _sections[k]


def _fy(car: dict) -> float:
    from .verification import _v

    return _v(car, "fy", "MPa") or 235.0
