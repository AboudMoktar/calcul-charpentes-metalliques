"""Choix automatique des profilés : analyse, vérification, renforcement ou allègement, recalcul, jusqu'à ce que tout soit satisfait.

La recherche travaille sur les barres et les combinaisons les plus sévères. Une solution n'est rendue qu'après un contrôle complet : tous les cas de vent,
toutes les combinaisons analysées, puis chaque barre vérifiée sous les combinaisons les plus sévères pour elle. Ce que ce contrôle trouve de pire est réinjecté dans la recherche.
"""

from __future__ import annotations

import math
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import numpy as np

from ..domaine.erreurs import DonneesInvalides, ErreurCharpente
from ..structure import nonlineaire as nl
from ..structure.analytique import construire
from ..structure.combinaisons import APLOMB, defaut_aplomb, generer
from ..structure.modele import CasCharge, ChargePoint, Combinaison, ModeleStructure
from ..structure.optimisation import _masse
from ..structure.resultats import analyser
from ..structure.solveur import Instabilite, resoudre
from ..structure.verification import section_du_catalogue, verifier_modele
from . import batiment, charges
from .programme import ROLES, Programme

SATISFAIT = "Contrôles satisfaits"
TOURS = 40
LIMITE_COMBINAISONS = 40000
LOT = 400
LARGEUR_MINI = {"Contreventements": 60, "Âmes de ferme": 40, "Membrures supérieures": 60, "Membrures inférieures": 60}  # mm, pour pouvoir les assembler
HAUTEUR_MINI = {r: 110 for r in ("Potelets", "Butons", "Sablières", "Jambages et linteaux", "Pannes", "Lisses", "Solives")}  # au moins deux boulons M12 dans l'âme
PRINCIPAUX = ("Poteaux", "Poteaux intérieurs", "Arbalétriers", "Membrures supérieures", "Membrures inférieures")
AVERTISSEMENT = ("Proposition calculée, non une validation. Les contrôles satisfaits sont ceux que le logiciel programme, avec les hypothèses et les valeurs saisies. "
                 "Un ingénieur structure qualifié doit revoir l'ouvrage, l'annexe nationale, les assemblages et les fondations.")


@dataclass
class Critere:
    code: str
    nom: str
    taux: float | None
    detail: str
    roles: tuple[str, ...] = ()

    @property
    def satisfait(self) -> bool:
        return self.taux is not None and self.taux <= 1.0 + 1e-9


@dataclass
class Etape:
    numero: int
    profils: dict[str, str]
    masse: float
    taux: dict[str, float | None]
    note: str = ""


@dataclass
class Conception:
    programme: Programme  # avec les profilés retenus
    modele: ModeleStructure  # combinaisons déterminantes seulement
    abouti: bool
    masses: dict[str, float]  # kg par rôle
    taux: dict[str, tuple[float | None, str, str]]  # rôle → (taux, barre, contrôle dominant)
    criteres: list[Critere]
    etapes: list[Etape]
    notes: list[str]
    combinaisons_etudiees: int
    duree: float
    anomalies: list[str] = field(default_factory=list)
    resultat: object = None  # ResultatAnalyse des combinaisons gardées
    verification: dict = field(default_factory=dict)
    attaches: object = None  # conception.attaches.Attaches

    @property
    def masse(self) -> float:
        return sum(self.masses.values())


def familles(p: Programme, role: str) -> tuple[str, ...]:
    f = p.familles.get(role) or ROLES[role][2]
    if role == "Contreventements" and role not in p.familles:
        f = f[:1] if p.contreventement == "croix" else f[1:]
    return tuple(f)


def _hauteur_visee(p: Programme, role: str) -> float:
    """Hauteur de section d'où part la recherche, en mm : ordres de grandeur sans effet sur le résultat."""
    e, L = p.entraxe * 1e3, max(p.nefs) * 1e3
    mz = max((m.niveau for m in p.mezzanines), default=0)
    return {"Poteaux": max(p.hauteur * 1e3 / 25, L / 80), "Poteaux intérieurs": p.hauteur * 1e3 / 30, "Arbalétriers": L / 50, "Membrures supérieures": L / 180, "Membrures inférieures": L / 220,
            "Âmes de ferme": L / 400, "Pannes": e / 32, "Sablières": e / 40, "Lisses": e / 36, "Potelets": p.faite * 1e3 / 32, "Jambages et linteaux": e / 36, "Contreventements": e / 85,
            "Butons": e / 50, "Poutres de plancher": L / 30 if mz else 0, "Solives": e / 26, "Poteaux de mezzanine": mz * 1e3 / 22, "Poutres de roulement": e / 18, "Corbeaux": 200}[role]


class Dimensionneur:
    """profils, materiaux : caractéristiques du catalogue par clé. familles_catalogue : clé → famille. avance(fait, total, texte) peut interrompre."""

    def __init__(self, p: Programme, profils: dict, materiaux: dict, familles_catalogue: dict[str, str], avance=None, minimums: dict[str, dict[str, float]] | None = None):
        self.p, self.P, self.M, self.avance = p, profils, materiaux, avance
        for a in {p.acier, p.acier_secondaire or p.acier}:
            if a not in materiaux:
                raise DonneesInvalides(f"Acier absent du catalogue : {a}.")
        self.fam = familles_catalogue
        self.ouvrage = batiment.generer(p)
        self.roles = self.ouvrage.roles
        self.kg, self.sec, self.candidats = {}, {}, {}
        for r in self.roles:
            f = familles(p, r)
            ok = []
            for c, fam in familles_catalogue.items():
                if fam in f or c == p.profils.get(r):
                    try:
                        self.sec[c] = self.sec.get(c) or section_du_catalogue(c, profils[c])
                        self.kg[c] = _masse(profils[c])
                        if c == p.profils.get(r) or (self.sec[c].d.get("h") or 999) >= HAUTEUR_MINI.get(r, 0) and min(self.sec[c].d.get("b") or 1e9, self.sec[c].d.get("d") or 1e9) >= LARGEUR_MINI.get(r, 0):
                            ok.append(c)
                    except (ErreurCharpente, KeyError):
                        continue
            for car, x in ((minimums or {}).get(r) or {}).items():
                ok = [c for c in ok if (getattr(self.sec[c].c, car) or 0) > x * (1 + 1e-9)]
            if not ok:
                raise DonneesInvalides(f"{r} : aucun profilé exploitable dans les familles {', '.join(f)}.")
            self.candidats[r] = sorted(ok, key=lambda c: (self.kg[c], c))
        self.m, self.notes = charges.charger(self.ouvrage)
        self.barres = {b.id: b for b in self.m.barres}
        self.long = {b.id: self.m.longueur(b) for b in self.m.barres}
        self.cumul = {r: sum(self.long[i] for i in ids) for r, ids in self.roles.items()}
        self.souplesses: dict[tuple, dict[str, float]] = {}
        self.tetes = self._tetes()
        self.seuil = p.annexe.v("alpha_cr") if p.ordre == "premier" else 4.0
        self.etapes: list[Etape] = []

    def _dire(self, texte: str, fait: int = 0):
        if self.avance:
            self.avance(min(fait, TOURS), TOURS, texte)

    # -- outils

    def _tetes(self) -> list[tuple[str, str, float]]:
        """(point de pied, point de tête, hauteur) de chaque poteau principal."""
        r = []
        for b in self.m.barres:
            if b.groupe in ("Poteaux", "Poteaux intérieurs"):
                r.append((b.i, b.j, self.long[b.id]))
        return r

    def poser(self, m: ModeleStructure, choix: dict[str, str]) -> ModeleStructure:
        for b in m.barres:
            b.profil = choix[b.groupe]
        return m

    def masse(self, choix) -> float:
        return sum(self.cumul[r] * self.kg[choix[r]] for r in self.roles)

    def depart(self) -> dict[str, str]:
        r = {}
        for role, cs in self.candidats.items():
            if self.p.profils.get(role) in cs:
                r[role] = self.p.profils[role]
                continue
            if self.p.profils.get(role) in self.kg:  # écarté par un minimum : le premier plus lourd de la même famille
                x = self.p.profils[role]
                plus = [c for c in cs if self.fam.get(c) == self.fam.get(x) and self.kg[c] > self.kg[x]] or [c for c in cs if self.kg[c] > self.kg[x]]
                if plus:
                    r[role] = plus[0]
                    continue
            h = _hauteur_visee(self.p, role)
            r[role] = next((c for c in cs if (self.sec[c].d.get("h") or self.sec[c].d.get("d") or 0) >= h), cs[-1])
        return r

    def _aplomb(self, m: ModeleStructure) -> str:
        """Cas X_AX et X_AY : φ fois l'effort vertical de chaque poteau sous chaque cas gravitaire, en tête de poteau (5.3.2(7))."""
        m.cas = [c for c in m.cas if c.categorie != APLOMB]
        ids = {c.id for c in m.cas}
        m.combinaisons = [c for c in m.combinaisons if set(c.facteurs) <= ids]
        m.charges_points = [c for c in m.charges_points if c.cas in ids]
        p0 = self.p.annexe.v("phi0")
        phi = {"X": defaut_aplomb(self.p.hauteur, len(self.p.files), p0), "Y": defaut_aplomb(self.p.hauteur, self.p.portiques, p0)}
        if not m.combinaisons:
            m.combinaisons = generer(m, limite=LIMITE_COMBINAISONS)
        a = construire(m, self.P, self.M, 1)
        R = resoudre(a).reactions
        for k, c in enumerate(list(m.cas)):
            if c.nature not in ("Permanente", "Exploitation", "Neige"):
                continue
            for axe in "XY":
                m.cas.append(CasCharge(id=f"{c.id}_A{axe}", nom=f"Défaut d'aplomb selon {axe}, sous {c.id}", nature="Autre", origine=phi[axe][1], categorie=APLOMB))
                for pied, tete, _ in self.tetes:
                    v = max(0.0, float(R[k, a.noeud_du_point[pied], 2]))
                    if v:
                        m.charges_points.append(ChargePoint(cas=f"{c.id}_A{axe}", point=tete, **{f"f{axe.lower()}": round(phi[axe][0] * v, 6)}))
        return " ; ".join(f"selon {x} : φ = 1/{1 / phi[x][0]:.0f}" for x in "XY")

    def _souplesse(self, choix) -> dict[str, float]:
        """Déplacement de tête le plus grand sous une force horizontale unité par poteau, selon X et Y (m/kN) : mesure de la raideur latérale."""
        cle = tuple(choix.values())
        if cle in self.souplesses:
            return self.souplesses[cle]
        m = self.poser(self.m, choix)
        a = construire(m, self.P, self.M, 1)
        f = np.zeros((2, len(a.noeuds), 3))
        t = [a.noeud_du_point[x[1]] for x in self.tetes]
        f[0, t, 0] = f[1, t, 1] = 1.0
        u = nl.deplacements_unitaires(a, f, {b.id for b in m.barres if b.traction_seule})
        r = self.souplesses[cle] = {"X": float(np.abs(u[0, t, 0]).max()), "Y": float(np.abs(u[1, t, 1]).max())}
        return r

    def _alpha(self, m: ModeleStructure, V: np.ndarray) -> dict[str, float]:
        """αcr = (H/V)·(h/δ), formule (5.2) de l'EN 1993-1-1, 5.2.1(4)B. V : effort vertical de chaque poteau, enveloppe des ELU."""
        a = construire(m, self.P, self.M, 1)
        f = np.zeros((2, len(a.noeuds), 3))
        t = [a.noeud_du_point[x[1]] for x in self.tetes]
        f[0, t, 0] = f[1, t, 1] = V
        u = nl.deplacements_unitaires(a, f, {b.id for b in m.barres if b.traction_seule})
        h = np.array([x[2] for x in self.tetes])
        r = {}
        for k, axe in enumerate("XY"):
            d = np.abs(u[k, t, k])
            r[axe] = float((h / np.maximum(d, 1e-12)).min()) if V.max(initial=0) > 0 else math.inf
        return r

    # -- combinaisons les plus sévères

    def _indices(self, m: ModeleStructure, r, sources: list[str]) -> tuple[np.ndarray, np.ndarray]:
        """(combinaisons, barres, indicateurs) : traction, compression, moments et effort tranchant extrêmes, sommes pondérées ; et barre de chaque colonne."""
        cas = {c: k for k, c in enumerate(r.cas)}
        k = np.array([cas["=" + s] for s in sources]) if sources and "=" + sources[0] in cas else None
        if k is not None:
            e, q = r.extremites[k], r.q[k]
        else:
            F = np.array([r.facteurs(s) for s in sources])
            e, q = np.tensordot(F, r.extremites, 1), np.tensordot(F, r.q, 1)
        L = r.longueur
        N1, N2 = -e[..., 0], e[..., 6]
        My = np.stack([e[..., 4], -e[..., 10], (e[..., 4] - e[..., 10]) / 2 + (q[..., 2, 0] + q[..., 2, 1]) / 16 * L**2], -1)
        Mz = np.stack([-e[..., 5], e[..., 11], (-e[..., 5] + e[..., 11]) / 2 + (q[..., 1, 0] + q[..., 1, 1]) / 16 * L**2], -1)
        prof = [self.sec[b.profil] for b in (self.barres[x] for x in r.barres)]
        fy = 235.0
        Wy = np.array([(s.c.Wply or s.c.Wely) for s in prof]) * fy / 1e6
        Wz = np.array([(s.c.Wplz or s.c.Welz) for s in prof]) * fy / 1e6
        A = np.array([s.c.A for s in prof]) * fy / 1e3
        lo = np.array([self.long[b] for b in r.barres]) * 1e3
        iz = np.array([math.sqrt(s.c.Iz / s.c.A) for s in prof])
        chi = np.minimum(1.0, 1 / (1 + (lo / iz / 94) ** 2))
        t, c = np.maximum(0, np.maximum(N1, N2)), np.maximum(0, np.maximum(-N1, -N2))
        y, z = np.abs(My).max(-1) / Wy, np.abs(Mz).max(-1) / Wz
        v = np.maximum(np.abs(e[..., 2]), np.abs(e[..., 8]))
        ind = np.stack([t / A, c / (chi * A), np.maximum(0, My).max(-1) / Wy, np.maximum(0, -My).max(-1) / Wy, z, v * L / Wy / 100, t / A + y + z, c / (chi * A) + y + z, c / (chi * A) + 1.5 * y + 0.6 * z], -1)
        return ind, np.array(r.barres)

    def _severes(self, pires: tuple[np.ndarray, np.ndarray, np.ndarray], par_role: int = 0) -> tuple[set[str], dict[str, set[str]]]:
        """Combinaisons extrêmes d'après les indicateurs (tronçon, indicateur) les plus forts de tous les lots.

        Sans par_role : pour chaque barre, avec ses combinaisons. Sinon : pour les barres les plus sollicitées de chaque rôle, avec ces barres."""
        x, qui, noms = pires
        choisies: set[str] = set()
        par: dict[str, set[str]] = defaultdict(set)
        if not par_role:
            for t, j in np.argwhere(x > 1e-6):
                choisies.add(str(qui[t, j]))
                par[str(noms[t])].add(str(qui[t, j]))
            return choisies, par
        for role, ids in self.roles.items():
            col = np.nonzero(np.isin(noms, ids))[0]
            for j in range(x.shape[1]):
                for t in col[np.argsort(-x[col, j])[: par_role if j >= 6 else 1]]:
                    if x[t, j] > 1e-6:
                        choisies.add(str(qui[t, j]))
                        par[role].add(str(noms[t]))
        return choisies, par

    def _tout_analyser(self, m: ModeleStructure, combis: list[Combinaison], par_role: int = 0):
        """Analyse de toutes les combinaisons par lots. Rend les combinaisons sévères, le déplacement de tête, les efforts verticaux ELU, et les barres sensibles."""
        garde: dict[str, Combinaison] = {}
        self.par_barre: dict[str, set[str]] = defaultdict(set)  # combinaisons les plus sévères pour chaque barre
        barres: dict[str, set[str]] = defaultdict(set)
        depl = {"X": (0.0, "", ""), "Y": (0.0, "", "")}
        V = np.zeros(len(self.tetes))
        base = m.combinaisons
        ordre = (m.options.second_ordre, m.options.charge_critique)
        m.options.second_ordre = m.options.charge_critique = False
        par_id = {c.id: c for c in combis}
        pires: dict[str, tuple] = {}
        try:
            for i in range(0, len(combis), LOT):
                m.combinaisons = combis[i:i + LOT]
                r = analyser(m, self.P, self.M)
                for type_ in ("ELU", "ELS"):
                    s = r.sources(type_)
                    if not s:
                        continue
                    ind, noms = self._indices(m, r, s)
                    k = ind.argmax(0)
                    v, q = np.take_along_axis(ind, k[None], 0)[0], np.array(s, dtype=object)[k]
                    if type_ in pires:
                        v0, q0, _ = pires[type_]
                        v, q = np.maximum(v, v0), np.where(v > v0, q, q0)
                    pires[type_] = (v, q, noms)
                    noeud = {n: k for k, n in enumerate(r.points) if n}
                    cas = {c: k for k, c in enumerate(r.cas)}
                    lot = (r.deplacements[[cas["=" + x] for x in s]], r.reactions[[cas["=" + x] for x in s]]) if "=" + s[0] in cas else tuple(
                        np.tensordot(np.array([r.facteurs(x) for x in s]), t, 1) for t in (r.deplacements, r.reactions))
                    if type_ == "ELS":
                        for a, (axe, (u0, *_)) in enumerate(list(depl.items())):
                            d = np.abs(lot[0][:, [noeud[t[1]] for t in self.tetes], a]) / np.array([t[2] for t in self.tetes])
                            k = np.unravel_index(int(d.argmax()), d.shape)
                            if d[k] > u0:
                                depl[axe] = (float(d[k]), s[k[0]], self.tetes[k[1]][1])
                                garde[s[k[0]]] = par_id[s[k[0]]]
                    else:
                        V = np.maximum(V, lot[1][:, [noeud[t[0]] for t in self.tetes], 2].max(0))
                self._dire(f"{min(i + LOT, len(combis))} combinaisons sur {len(combis)} analysées", len(self.etapes))
            for type_, x in pires.items():
                c, b = self._severes(x, par_role)
                garde |= {i: par_id[i] for i in c}
                if type_ == "ELU":
                    if par_role:
                        barres |= b
                    else:
                        self.par_barre = b
        finally:
            m.combinaisons = base
            m.options.second_ordre, m.options.charge_critique = ordre
        return garde, depl, V, barres

    # -- évaluation

    def _criteres(self, choix, depl, V, m) -> list[Critere]:
        lim = 1 / self.p.deplacement_tete
        al = self._alpha(m, V)
        lat = {"X": ("Poteaux", "Arbalétriers", "Poteaux intérieurs", "Membrures supérieures"), "Y": ("Contreventements",)}
        r = []
        for axe in "XY":
            u, src, pt = depl[axe]
            r.append(Critere(f"tete_{axe}", f"Déplacement en tête de poteau selon {axe}", u / lim, f"H/{1 / u:.0f} pour une limite de H/{self.p.deplacement_tete:g} ({pt}, {src})" if u > 1e-9 else "négligeable", lat[axe]))
            r.append(Critere(f"alpha_{axe}", f"Stabilité latérale d'ensemble selon {axe}", self.seuil / al[axe] if math.isfinite(al[axe]) else 0.0,
                             (f"αcr = {al[axe]:.1f}" if math.isfinite(al[axe]) else "aucune compression") + f" ; au moins {self.seuil:g} demandé (EN 1993-1-1, 5.2.1)", lat[axe]))
        return r

    def _verifier(self, m, r, ids=None, vite: bool = False) -> dict:
        """vite : chaque barre sous ses combinaisons les plus sévères et celles de son rôle, au lieu de toutes celles gardées."""
        if not vite:
            return verifier_modele(m, r, self.P, self.M, barres=ids)
        cs = {}
        for role in self.roles:
            taux = {i: self.par_barre.get(i, set()) for i in self.roles[role]}
            freq = Counter(c for s in taux.values() for c in s)
            commun = {c for c, _ in freq.most_common(6)}
            cs.update({i: s | commun for i, s in taux.items()})
        return verifier_modele(m, r, self.P, self.M, barres=ids, combinaisons=cs)

    def _convient(self, role, cand, choix, r, ids, souple: dict[str, float]) -> bool:
        """Essai sur efforts figés. La flèche est corrigée du rapport des inerties."""
        ids = set(ids)
        s0, s1 = self.sec[choix[role]].c, self.sec[cand].c
        if souple.get("z", 0) * s0.Iy / s1.Iy > 1 or souple.get("y", 0) * s0.Iz / s1.Iz > 1:
            return False
        m = self.m.model_copy(update={"barres": [b.model_copy(update={"profil": cand}) if b.id in ids else b for b in self.m.barres],
                                      "verifications": [v.model_copy(update={"fleche_z": None, "fleche_y": None}) if v.barre in ids else v for v in self.m.verifications]})
        v = verifier_modele(m, r, self.P, self.M, barres=list(ids))
        return all(z.etat == SATISFAIT and (z.taux or 0) <= self.p.taux_max for z in v.values())

    def _domine(self, a, b) -> bool:
        x, y = self.sec[a], self.sec[b]
        return x.forme == y.forme and all((getattr(x.c, k) or 0) <= (getattr(y.c, k) or 0) * (1 + 1e-9) for k in ("A", "Iy", "Iz", "It", "Wply", "Wplz", "Wely", "Welz")) and \
            all(x.d.get(k, 0) <= y.d.get(k, 0) for k in ("tw", "tf", "t"))

    def _choisir(self, role, choix, r, v, plancher) -> str:
        """Plus léger profilé admis pour les barres les plus chargées du rôle."""
        crit, souple = {}, {}
        for i in (x for x in v if self.barres[x].groupe == role):
            for c in v[i].controles:
                if c.taux is None:
                    continue
                if c.code.startswith("fleche"):
                    souple[c.code[-1]] = max(souple.get(c.code[-1], 0), c.taux)
                elif c.code not in crit or c.taux > crit[c.code][0]:
                    crit[c.code] = (c.taux, i)
        ids = list(dict.fromkeys(i for _, i in sorted(crit.values(), reverse=True)))[:4] or [next(x for x in v if self.barres[x].groupe == role)]
        rates: list[str] = []
        for c in self.candidats[role][plancher:]:
            if any(self._domine(c, x) for x in rates):
                continue
            if self._convient(role, c, choix, r, ids, souple):
                return c
            rates.append(c)
        return self.candidats[role][-1]

    def _raidir(self, choix, cibles: dict[str, float]) -> dict[str, str]:
        """Plus petit supplément d'acier qui ramène la souplesse latérale sous sa cible, sur les rôles qui y participent."""
        neuf = dict(choix)
        s0 = self._souplesse(choix)
        for axe, cible in cibles.items():
            if s0[axe] <= cible:
                continue
            rs = [r for r in (("Poteaux", "Arbalétriers", "Poteaux intérieurs") if axe == "X" else ("Contreventements",)) if r in self.roles]
            if axe == "X" and self.p.ossature == "treillis":
                rs = [r for r in ("Poteaux", "Poteaux intérieurs") if r in self.roles]
            meilleur = None
            rang = {r: self.candidats[r].index(neuf[r]) for r in rs}
            iy = lambda c, r: self.sec[c].c.Iy if r != "Contreventements" else self.sec[c].c.A  # noqa: E731
            utiles = {}
            for r in rs:  # seulement les profilés qui raidissent plus que tous les plus légers
                x, liste = iy(neuf[r], r), [neuf[r]]
                for c in self.candidats[r][rang[r] + 1:]:
                    if iy(c, r) > x * 1.02:
                        x = iy(c, r)
                        liste.append(c)
                utiles[r] = liste
            a, *autres = rs
            for r in autres or [None]:  # escalier : quand l'un monte, l'autre ne peut que descendre
                k = len(utiles[r]) - 1 if r else 0
                for ca in utiles[a]:
                    if meilleur and self.masse({**neuf, a: ca, **({r: utiles[r][0]} if r else {})}) >= meilleur[0]:
                        break
                    while k >= 0:
                        essai = {**neuf, a: ca, **({r: utiles[r][k]} if r else {})}
                        if self._souplesse(essai)[axe] > cible:
                            break
                        w = self.masse(essai)
                        if meilleur is None or w < meilleur[0]:
                            meilleur = (w, essai)
                        k -= 1
                    if k < 0:
                        break
            if meilleur is None:
                meilleur = (0, {**neuf, **{r: utiles[r][-1] for r in rs}})
            neuf = meilleur[1]
        return neuf

    def _roles_instables(self, e: Instabilite) -> set[str]:
        a = construire(self.m, self.P, self.M, nl.DIVISIONS)
        noms = {a.points[i] for i in e.noeuds}
        dans = {b.split(" à ")[0] for b in noms}
        bouts = {b.id for b in self.m.barres if {b.i, b.j} & noms}
        roles = {self.barres[i].groupe for i in dans if i in self.barres} or {self.barres[i].groupe for i in bouts}
        return roles or set(self.roles)

    def _charger_modele(self, complet: bool) -> None:
        self.m, self.notes = charges.charger(self.ouvrage, complet)
        self.barres = {b.id: b for b in self.m.barres}

    def dimensionner(self, reprise: bool = False) -> Conception:
        """reprise : les profilés de départ conviennent déjà, à un renfort près ; le contrôle complet commence tout de suite."""
        t0 = time.monotonic()
        choix = self.depart()
        plancher = dict.fromkeys(self.roles, 0)
        imposes = {r for r in self.roles if r in self.p.profils and self.p.profils[r] == choix[r] and r in self.fixes}
        combis: list[Combinaison] = []
        complet, bon, notes, vus, relaches, valide = False, None, [], set(), set(), None
        sensibles: dict[str, set[str]] = defaultdict(set)
        if reprise:
            complet, relaches = True, set(self.roles)
            self._charger_modele(True)
        n = 0
        while n < TOURS:
            n += 1
            self._dire(f"Tour {n} : {self.masse(choix) / 1000:.1f} t d'acier".replace(".", ","), n)
            self.poser(self.m, choix)
            phi = self._aplomb(self.m)
            combis = generer(self.m, limite=LIMITE_COMBINAISONS)
            for i in self.barres.values():
                i.profil = choix[i.groupe]
            try:
                garde, depl, V, b = self._tout_analyser(self.m, combis, 0 if complet else 2)
            except ErreurCharpente as e:
                raise DonneesInvalides(f"L'analyse a échoué pendant le dimensionnement : {e}") from None
            for k, x in b.items():
                sensibles[k] |= x
            self.m.combinaisons = [c for c in combis if c.id in garde]
            self.m.options.second_ordre = self.p.ordre == "second" and complet  # la recherche se fait au premier ordre, le contrôle complet au second
            flambe: set[str] = set()
            try:
                r = analyser(self.m, self.P, self.M)
            except Instabilite as e:  # barres qui flambent : leurs rôles sont renforcés
                if not self.m.options.second_ordre:
                    raise DonneesInvalides(f"La structure proposée est instable : {e}") from None
                flambe = self._roles_instables(e)
                self.m.options.second_ordre = False
                r = analyser(self.m, self.P, self.M)
            v = self._verifier(self.m, r, None if complet else sorted(set().union(*sensibles.values())), vite=complet)
            if complet and all(z.etat == SATISFAIT and (z.taux or 0) <= self.p.taux_max for z in v.values()):
                v = self._verifier(self.m, r)  # contrôle final : toutes les barres, toutes les combinaisons gardées
            crit = self._criteres(choix, depl, V, self.m)
            taux, ko = {}, set(flambe)
            for role in self.roles:
                xs = [z for i, z in v.items() if self.barres[i].groupe == role]
                taux[role] = max((z.taux for z in xs if z.taux is not None), default=None)
                if any(z.etat != SATISFAIT or (z.taux or 0) > self.p.taux_max for z in xs):
                    ko.add(role)
            besoin = {a: max(c.taux or 0 for c in crit if c.code.endswith(a)) for a in "XY"}
            s = self._souplesse(choix)
            cibles = {a: s[a] / (k * 1.01) for a, k in besoin.items() if k > 0}
            besoin = {a: k for a, k in besoin.items() if k > 1}
            self.etapes.append(Etape(n, dict(choix), self.masse(choix), taux, ("contrôle complet, " if complet else "") + ("flambement au second ordre, " if flambe else "") + (("insuffisant : " + ", ".join(sorted(ko)) if ko else "") + (
                " ; raideur latérale " + "".join(besoin) if besoin else "")).strip(" ;") or "satisfaisant"))
            if complet:
                for i, z in v.items():
                    if z.taux is not None and taux[self.barres[i].groupe] == z.taux:
                        sensibles[self.barres[i].groupe].add(i)
                if not ko and not besoin:
                    bon = (dict(choix), v, crit, r, phi, len(combis))
                    break
            ok = not ko and not besoin
            if ok:
                if valide is None or self.masse(choix) < self.masse(valide):
                    valide = dict(choix)
                for role in set(self.roles) - relaches:  # une fois, chaque rôle peut redescendre : ses premiers choix reposaient sur une structure différente
                    plancher[role] = 0
                    relaches.add(role)
            neuf = dict(choix)
            for role in self.roles:
                if role in imposes:
                    continue
                i = self.candidats[role].index(choix[role])
                if role in ko and (n > 1 or complet):
                    plancher[role] = max(plancher[role], min(i + 1, len(self.candidats[role]) - 1))
                neuf[role] = self._choisir(role, choix, r, v, plancher[role])
            raide = self._raidir(neuf, cibles)
            neuf = {r_: c if r_ in imposes else raide[r_] for r_, c in neuf.items()}
            cle = tuple(neuf.values())
            if ok:
                if cle in vus or self.masse(neuf) >= self.masse(choix) - 1:
                    complet, neuf = True, valide
                    self._charger_modele(True)
            elif neuf == choix or cle in vus:
                monte = [r for r in (ko or {c for a in besoin for c in (("Poteaux", "Arbalétriers") if a == "X" else ("Contreventements",)) if c in self.roles}) - imposes
                         if self.candidats[r].index(choix[r]) + 1 < len(self.candidats[r])]
                if not monte:
                    notes.append("Aucun profilé des familles proposées ne suffit pour : " + ", ".join(sorted(ko) or ["la raideur latérale"]) + ". Changez de famille, d'acier, de trame ou de pied.")
                    break
                neuf = {**choix, **{r: self.candidats[r][self.candidats[r].index(choix[r]) + 1] for r in monte}}
                for r_ in monte:
                    plancher[r_] = self.candidats[r_].index(neuf[r_])
            vus.add(tuple(neuf.values()))
            choix = neuf
        else:
            notes.append(f"Recherche arrêtée après {TOURS} tours.")
        if bon is None:
            if not complet:  # l'échec est constaté lui aussi sur le contrôle complet des barres
                v = self._verifier(self.m, r)
            bon = (dict(choix), v, crit, r, phi, len(combis))
            abouti = False
        else:
            abouti = True
        choix, v, crit, r, phi, nb = bon
        self.poser(self.m, choix)
        self.resultat, self.verification = r, v
        taux = {}
        for role, ids in self.roles.items():
            pire = max((v[i] for i in ids if i in v), key=lambda z: (z.etat != SATISFAIT, z.taux or 0))
            taux[role] = (pire.taux, pire.barre, pire.dominant.libelle if pire.dominant else pire.etat)
        anomalies = [f"{i} ({self.barres[i].groupe.lower()}, {z.profil}) : {z.etat.lower()}" + (f", {z.motif}" if z.motif else "") for i, z in v.items() if z.etat != SATISFAIT][:30]
        p = self.p.model_copy(update={"profils": choix})
        self.m.programme = p.model_dump(mode="json")
        self.m.options.masses = {}
        notes = [p.annexe.avertissement(), *notes, *self.ouvrage.notes, *self.notes, f"Défaut d'aplomb par forces équivalentes en tête de poteau, {phi} (EN 1993-1-1, 5.3.2).",
                 f"{nb} combinaisons analysées ; les {len(self.m.combinaisons)} plus sévères pour au moins une barre ont servi à la vérification complète et restent dans le modèle.",
                 "Analyse " + ("au premier ordre, admise parce que αcr atteint " + f"{self.seuil:g}" if self.p.ordre == "premier" else "au second ordre des combinaisons gardées") + "."]
        return Conception(p, self.m, abouti, {k: self.cumul[k] * self.kg[choix[k]] for k in self.roles}, taux, crit, self.etapes, notes, nb, time.monotonic() - t0, anomalies)

    fixes: set[str] = frozenset()  # rôles dont le profilé du programme est imposé


def dimensionner(p: Programme, profils, materiaux, familles_catalogue, avance=None, imposes: set[str] = frozenset(), minimums=None, reprise: bool = False) -> Conception:
    """imposes : rôles dont le profilé donné par le programme ne doit pas changer. minimums : caractéristique à dépasser, par rôle."""
    d = Dimensionneur(p, profils, materiaux, familles_catalogue, avance, minimums)
    d.fixes = set(imposes)
    c = d.dimensionner(reprise)
    c.resultat, c.verification = d.resultat, d.verification
    return c
