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

from ..domaine.qualification import PARTIEL
from ..domaine.erreurs import DonneesInvalides, ErreurCharpente
from ..normes.ec3_assemblages import place_du_plat
from ..structure import nonlineaire as nl
from ..structure import selection as sel
from ..structure.analytique import construire
from ..structure.combinaisons import generer
from ..structure.modele import Combinaison, ModeleStructure
from ..structure.optimisation import _masse
from ..structure.resultats import analyser
from ..structure.solveur import Instabilite
from ..structure.stabilisation import Ligne, Stabilisation, _bras
from ..structure.verification import CONVIENT, SATISFAIT, section_du_catalogue, verifier_modele
from . import batiment, charges
from .programme import ROLES, Programme

TOURS = 40
PENTE_MAX = math.degrees(math.atan(0.5))  # 1 pour 2 : au-delà, la formule (5.2) d'αcr n'est pas applicable
LIMITE_COMBINAISONS = sel.LIMITE
LARGEUR_MINI = {"Contreventements": 60, "Âmes de ferme": 40, "Lisses": 80, "Membrures supérieures": 90, "Membrures inférieures": 90}  # mm, pour pouvoir les assembler ; lisses : deux M12 dans la semelle ; membrures : 62 mm de face plane pour le plat à deux M12 d'une panne
HAUTEUR_MINI = {r: 110 for r in ("Potelets", "Butons", "Sablières", "Jambages et linteaux", "Pannes", "Lisses", "Solives", "Poteaux", "Poteaux intérieurs", "Arbalétriers")}  # au moins deux boulons M12 dans l'âme
POTEAU_EN_CROIX = 138  # mm : sous des lisses posées sur la semelle, l'aile libre d'une cornière de 60 boulonnée dans le plan des axes garde 5 mm de jeu avec elles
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
    valeur: float | None = None  # αcr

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
    stabilisation: dict | None = None  # efforts posés dans le cas STAB
    finir: object = field(default=None, repr=False)  # contrôle final différé, tant que la conception est en cours

    @property
    def etat(self) -> str:
        """« Contrôles satisfaits » seulement si aucun assemblage n'est absent, incomplet, ou calculé par une méthode hors norme."""
        if not self.abouti:
            return "Non satisfait"
        a = self.attaches
        if not a or a.non_definis:
            return "Incomplet"
        e = {x.etat for x in a.verification.values()} | {x.etat for x in self.verification.values()} - {"Exclue"}
        return SATISFAIT if e <= {SATISFAIT} else PARTIEL if e <= {SATISFAIT, PARTIEL} else "Incomplet"

    @property
    def barres_incompletes(self) -> list[str]:
        """Barres dont un contrôle manque ou repose sur une méthode non validée : une poutre de roulement, par exemple, dont ni les galets ni la fatigue ne sont calculés."""
        return [x.barre for x in self.verification.values() if x.etat in ("Incomplet", PARTIEL)]

    @property
    def masse(self) -> float:
        return sum(self.masses.values())


def caracteristique(s, car: str) -> float:
    """Grandeur de section exigée par un assemblage. « t » : épaisseur de la paroi qui reçoit la soudure, âme d'un I ou paroi d'un tube. « plat » : hauteur plane où souder un plat d'âme."""
    if car == "plat":
        return float(place_du_plat(s, "ame") or 0.0)
    return float((s.d.get("tw") or s.d.get("t") or 0.0) if car == "t" else getattr(s.c, car) or 0.0)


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
                        if c == p.profils.get(r) or (self.sec[c].d.get("h") or 999) >= max(HAUTEUR_MINI.get(r, 0), POTEAU_EN_CROIX if r == "Poteaux" and p.contreventement == "croix" else 0) and min(self.sec[c].d.get("b") or 1e9, self.sec[c].d.get("d") or 1e9) >= LARGEUR_MINI.get(r, 0):
                            ok.append(c)
                    except (ErreurCharpente, KeyError):
                        continue
            for car, x in ((minimums or {}).get(r) or {}).items():
                ok = [c for c in ok if caracteristique(self.sec[c], car) > x * (1 + 1e-9)]
            if not ok:
                raise DonneesInvalides(f"{r} : aucun profilé exploitable dans les familles {', '.join(f)}.")
            self.candidats[r] = sorted(ok, key=lambda c: (self.kg[c], c))
        self.m, self.notes = charges.charger(self.ouvrage)
        self.barres = {b.id: b for b in self.m.barres}
        self.long = {b.id: self.m.longueur(b) for b in self.m.barres}
        self.cumul = {r: sum(self.long[i] for i in ids) for r, ids in self.roles.items()}
        self.souplesses: dict[tuple, dict[str, float]] = {}
        self.tetes = self._tetes()
        self.stab = self._stabilisation()
        self.seuil = p.annexe.v("alpha_cr") if p.ordre == "premier" else 4.0
        self.etapes: list[Etape] = []
        self.par_barre: dict[str, set[str]] = {}
        self._aciers: dict = {}
        self.texte_bracons = ""
        self.des_barres: set[str] = set()  # combinaisons gardées pour les barres ; vide pendant la recherche
        self.bouts: dict = {}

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

    def _stabilisation(self) -> Stabilisation:
        """Arbalétriers et membrures supérieures : une ligne par portique et par largeur tenue à ses deux bouts par un contreventement vertical."""
        p, m = self.p, self.m
        ou = {(round(q.x, 3), round(q.y, 3), round(q.z, 3)): q.id for q in m.points}
        tenus = sorted({0.0, p.largeur, *(p.files if p.contreventement_interieur else ())})
        P0 = {q.id: q for q in m.points}
        lignes = []
        for role, flechie in (("Arbalétriers", True), ("Membrures supérieures", False)):
            par: dict[float, list] = defaultdict(list)
            for i in self.roles.get(role, ()):
                par[round(P0[self.barres[i].i].y, 3)].append(self.barres[i])
            for y, bs in sorted(par.items()):
                for g, d in zip(tenus, tenus[1:], strict=False):
                    ids = [b.id for b in bs if g - 1e-3 <= (P0[b.i].x + P0[b.j].x) / 2 <= d + 1e-3]
                    pts = [ou.get((round(x, 3), y, round(p.cote_toit(x), 3))) for x in batiment.lignes_de_pannes(p) if g - 1e-3 <= x <= d + 1e-3]
                    if None in pts:
                        raise DonneesInvalides(f"Stabilisation des {role.lower()} : une panne n'est attachée à aucun point du portique.")
                    if ids and len(pts) > 2:
                        lignes.append(Ligne(ids, pts, flechie))
        return Stabilisation(lignes, len(batiment._travees(p)) * (len(tenus) - 1))

    def poser(self, m: ModeleStructure, choix: dict[str, str]) -> ModeleStructure:
        for b in m.barres:
            b.profil = choix[b.groupe]
        batiment.poser_lisses(m, self.sec)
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
        return sel.poser_aplomb(m, self.P, self.M, [(a, b) for a, b, _ in self.tetes], self.p.hauteur, len(self.p.files), self.p.portiques)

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
        try:
            u = nl.deplacements_unitaires(a, f, {b.id for b in m.barres if b.traction_seule})
        except Instabilite:  # essai trop souple ou trop disparate pour que l'équilibre soit vérifié : il n'est pas retenu, et la tolérance ne change pas
            r = self.souplesses[cle] = {"X": math.inf, "Y": math.inf}
            return r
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

    def _hors_domaine(self, r) -> str:
        """Pourquoi la formule (5.2) ne s'applique pas à ce portique ; vide si elle s'applique (EN 1993-1-1, 5.2.1(4)B, notes 1B et 2B).

        Pente de toiture d'au plus 1 pour 2, et compression des arbalétriers non significative : λ̄ < 0,3·√(A·fy/NEd), soit NEd < 0,09·Ncr sur la longueur développée d'une nef."""
        if self.p.angle > PENTE_MAX + 1e-9:
            return f"pente de {self.p.angle:.1f}°, au-delà de 26,6°".replace(".", ",", 1)
        ids = set(self.roles.get("Arbalétriers", ()))
        elu = r.sources("ELU")
        if not ids or not elu:
            return ""
        t = np.array([k for k, b in enumerate(r.barres) if b in ids])
        N = float(np.maximum(0.0, sel._extremites(r, elu)[0][:, t, 0]).max())  # kN, compression
        s = self.sec[self.barres[next(iter(ids))].profil]
        L = max(self.p.nefs) / math.cos(math.radians(self.p.angle)) * 1e3
        lim = 0.09 * math.pi**2 * 210000 * s.c.Iy / L**2 / 1e3
        return f"compression des arbalétriers de {N:.0f} kN, au-delà de {lim:.0f} kN" if N >= lim else ""

    def _alpha_propre(self, m: ModeleStructure, r) -> tuple[float, str]:
        """αcr par valeurs propres, sous les combinaisons gardées qui compriment le plus la structure. Tous les modes comptent, déplacement d'ensemble ou flambement d'une barre."""
        a = construire(m, self.P, self.M, nl.DIVISIONS)
        elu = r.sources("ELU")
        e = sel._extremites(r, elu)[0]
        L = r.longueur
        N = np.maximum(0.0, e[..., 0])
        poids = np.array([(self.long[b] ** 2) / max(self.sec[self.barres[b].profil].c.Iz, 1.0) for b in r.barres])
        choix = {*np.argsort(-(N @ L))[:6].tolist(), *np.argsort(-(N * poids).max(1))[:6].tolist(), *np.argsort(-N.max(1))[:4].tolist()}
        critique = nl.ChargeCritique(a, {b.id for b in m.barres if b.traction_seule})
        S = {b: np.array(ts) for b, ts in a.troncons.items()}
        meilleur = (math.inf, "")
        for i in choix:
            Nt = np.zeros(len(a.longueur))
            ei = e[i]
            for b, ts in S.items():  # efforts normaux de l'analyse, reportés sur les tronçons plus fins par leur abscisse
                src = np.array(r._t[b])
                mi = a.debut[ts] + a.longueur[ts] / 2
                k = np.clip(np.searchsorted(r.debut[src], mi, side="right") - 1, 0, len(src) - 1)
                Nt[ts] = ((ei[src, 6] - ei[src, 0]) / 2)[k]
            lam = float(critique(Nt)[0][0])
            if lam < meilleur[0]:
                meilleur = (lam, elu[i])
        return meilleur

    # -- combinaisons les plus sévères

    def _severes(self, pires: tuple[np.ndarray, np.ndarray, np.ndarray], par_role: int) -> tuple[set[str], dict[str, set[str]]]:
        """Combinaisons extrêmes d'après les indicateurs (tronçon, indicateur) les plus forts de tous les lots, pour les barres les plus sollicitées de chaque rôle."""
        x, qui, noms = pires
        choisies: set[str] = set()
        par: dict[str, set[str]] = defaultdict(set)
        for role, ids in self.roles.items():
            col = np.nonzero(np.isin(noms, ids))[0]
            for j in range(x.shape[1]):
                for t in col[np.argsort(-x[col, j])[: par_role if j >= 6 else 1]]:
                    if x[t, j] > 1e-6:
                        choisies.add(str(qui[t, j]))
                        par[role].add(str(noms[t]))
        return choisies, par

    def _tout_analyser(self, m: ModeleStructure, combis: list[Combinaison], par_role: int = 0):
        """Analyse de toutes les combinaisons par lots. Rend les combinaisons sévères, le déplacement de tête, les efforts verticaux ELU, et les barres sensibles.

        Sans par_role (contrôle complet), celles qui peuvent gouverner un assemblage sont recherchées à part, d'après les efforts de chaque bout de barre."""
        depl = {"X": (0.0, "", ""), "Y": (0.0, "", "")}
        V, par_id = np.zeros(len(self.tetes)), {c.id: c for c in combis}

        def suivi(r, type_, s):
            nonlocal V
            noeud = {n: k for k, n in enumerate(r.points) if n}
            cas = {c: k for k, c in enumerate(r.cas)}
            lot = (r.deplacements[[cas["=" + x] for x in s]], r.reactions[[cas["=" + x] for x in s]]) if "=" + s[0] in cas else tuple(
                np.tensordot(np.array([r.facteurs(x) for x in s]), t, 1) for t in (r.deplacements, r.reactions))
            if type_ == "ELU":
                V = np.maximum(V, lot[1][:, [noeud[t[0]] for t in self.tetes], 2].max(0))
                return
            for a, (axe, (u0, *_)) in enumerate(list(depl.items())):
                d = np.abs(lot[0][:, [noeud[t[1]] for t in self.tetes], a]) / np.array([t[2] for t in self.tetes])
                k = np.unravel_index(int(d.argmax()), d.shape)
                if d[k] > u0:
                    depl[axe] = (float(d[k]), s[k[0]], self.tetes[k[1]][1])

        e = sel.etudier(m, self.P, self.M, combis, {b.id: self.sec[b.profil] for b in m.barres}, not par_role,
                        lambda n, t: self._dire(f"{n} combinaisons sur {t} analysées", len(self.etapes)), suivi)
        garde, barres = {q[1] for q in depl.values() if q[1]}, defaultdict(set)
        if par_role:
            for type_, x in e.pires.items():
                c, b = self._severes(x, par_role)
                garde |= c
                if type_ == "ELU":
                    barres |= b
        else:
            self.par_barre = e.des_barres("ELU")
            garde = garde.union(*self.par_barre.values(), *e.des_barres("ELS").values())
            self.des_barres = set(garde)
            self.bouts = e.bouts
            garde |= e.des_assemblages()
        return {i: par_id[i] for i in garde}, depl, V, barres

    # -- évaluation

    def _criteres(self, choix, depl, V, m, propre: tuple[float, str, str] | None = None) -> list[Critere]:
        """propre : (αcr par valeurs propres, combinaison, raison pour laquelle la formule (5.2) est écartée)."""
        lim = 1 / self.p.deplacement_tete
        al = self._alpha(m, V)
        lat = {"X": ("Poteaux", "Arbalétriers", "Poteaux intérieurs", "Membrures supérieures"), "Y": ("Contreventements",)}
        r = []
        for axe in "XY":
            u, src, pt = depl[axe]
            r.append(Critere(f"tete_{axe}", f"Déplacement en tête de poteau selon {axe}", u / lim, f"H/{1 / u:.0f} pour une limite de H/{self.p.deplacement_tete:g} ({pt}, {src})" if u > 1e-9 else "négligeable", lat[axe]))
            r.append(Critere(f"alpha_{axe}", f"Stabilité latérale d'ensemble selon {axe}", self.seuil / al[axe] if math.isfinite(al[axe]) else 0.0,
                             (f"αcr = {al[axe]:.1f}" if math.isfinite(al[axe]) else "aucune compression") + f" ; au moins {self.seuil:g} demandé (EN 1993-1-1, 5.2.1)", lat[axe], float(al[axe]) if math.isfinite(al[axe]) else 1e6))
        if propre:
            a, src, raison = propre
            r = [c for c in r if not c.code.startswith("alpha")]
            if a >= self.p.annexe.v("alpha_cr"):
                r.append(Critere("alpha_propre", "Stabilité d'ensemble, valeurs propres", self.p.annexe.v("alpha_cr") / a if math.isfinite(a) else 0.0, f"αcr = {a:.1f} ({src}) : le premier ordre suffit. Formule (5.2) écartée : {raison}", (), float(a) if math.isfinite(a) else 1e6))
            else:
                r.append(Critere("alpha_propre", "Stabilité d'ensemble, valeurs propres", 1 / a, f"αcr = {a:.1f} ({src}) : analyse au second ordre obligatoire, et employée. Formule (5.2) écartée : {raison}", (), float(a) if math.isfinite(a) else 1e6))
        return r

    def _bracons(self, m, r) -> str:
        """Bracons du modèle : la plus légère cornière qui convienne aux efforts de cette analyse."""
        from ..structure import bracons
        from ..structure.verification import acier_du_catalogue

        def section_de(b):
            s = self.sec.get(b.profil) or sel._section(b.profil, self.P, section_du_catalogue)
            cle = b.materiau, s.t_max
            if cle not in self._aciers:
                self._aciers[cle] = acier_du_catalogue(b.materiau, self.M[b.materiau], cle[1])
            return s, self._aciers[cle]

        return bracons.dimensionner(m, r, section_de, self.P) if m.bracons else ""

    def _verifier(self, m, r, ids=None, vite: bool = False) -> dict:
        """vite : chaque barre sous ses combinaisons les plus sévères et celles de son rôle, au lieu de toutes celles gardées pour les barres."""
        if not vite:
            return verifier_modele(m, r, self.P, self.M, barres=ids, combinaisons=self.des_barres or None, imperfections=bool(r.complements.get("second_ordre")))
        cs = {}
        for role in self.roles:
            taux = {i: self.par_barre.get(i, set()) for i in self.roles[role]}
            freq = Counter(c for s in taux.values() for c in s)
            commun = {c for c, _ in freq.most_common(6)}
            cs.update({i: s | commun for i, s in taux.items()})
        return verifier_modele(m, r, self.P, self.M, barres=ids, combinaisons=cs, imperfections=bool(r.complements.get("second_ordre")))

    def _convient(self, role, cand, choix, r, ids, souple: dict[str, float]) -> bool:
        """Essai sur efforts figés. La flèche est corrigée du rapport des inerties."""
        ids = set(ids)
        s0, s1 = self.sec[choix[role]].c, self.sec[cand].c
        if souple.get("z", 0) * s0.Iy / s1.Iy > 1 or souple.get("y", 0) * s0.Iz / s1.Iz > 1:
            return False
        m = self.m.model_copy(update={"barres": [b.model_copy(update={"profil": cand}) if b.id in ids else b for b in self.m.barres],
                                      "verifications": [v.model_copy(update={"fleche_z": None, "fleche_y": None}) if v.barre in ids else v for v in self.m.verifications]})
        if m.bracons and any(b.barre in ids for b in m.bracons):  # la cornière suit l'arbalétrier : elle n'a pas à le faire refuser
            m.bracons = [b.model_copy() for b in m.bracons]
            self._bracons(m, r)
        # Les combinaisons les plus sévères de ces barres d'abord : un profilé trop faible y échoue aussitôt. Un profilé admis l'est sous toutes.
        severes = {i: self.par_barre.get(i, set()) for i in ids} if self.des_barres else {}
        for cs in ([severes] if severes and all(severes.values()) else []) + [None]:
            v = verifier_modele(m, r, self.P, self.M, barres=list(ids), combinaisons=cs, imperfections=bool(r.complements.get("second_ordre")))
            if not all(z.etat_calculable in CONVIENT and (z.taux or 0) <= self.p.taux_max for z in v.values()):
                return False
        return True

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
        """Rôles à renforcer après un flambement au second ordre.

        Les nœuds qui bougent le plus désignent souvent les barres poussées, pas celles qui flambent. Le rôle retenu est celui dont la compression travaille le plus dans le mode critique
        de la même combinaison ; à défaut de mode, les barres nommées par l'erreur."""
        i = str(e).split(" :")[0].removeprefix("Combinaison ").strip()
        c = next((c for c in self.m.combinaisons if c.id == i), None)
        if c is not None:
            o = self.m.options
            m = self.m.model_copy(update={"combinaisons": [c], "options": o.model_copy(update={"second_ordre": False, "charge_critique": True})})
            try:
                r = analyser(m, self.P, self.M)
                forme = r.formes[f"Flambement {i}"][:, :3]
            except (ErreurCharpente, KeyError):
                forme = None
            if forme is not None:
                ext = r.extremites[r.cas.index(f"={i}")] if f"={i}" in r.cas else np.tensordot(r.facteurs(i), r.extremites, 1)
                N = np.maximum(0.0, (ext[:, 0] - ext[:, 6]) / 2)  # compression
                d = forme[r.connexion[:, 1]] - forme[r.connexion[:, 0]]
                d = d - np.einsum("ti,ti->t", d, r.rotation[:, 0])[:, None] * r.rotation[:, 0]
                travail: dict[str, float] = defaultdict(float)
                for b, w in zip(r.barres, N * (d**2).sum(1) / r.longueur, strict=True):
                    travail[self.barres[b].groupe] += float(w)
                libres = {k: v for k, v in travail.items() if v > 0 and self.candidats[k].index(self.profil_du_role(k)) + 1 < len(self.candidats[k])}
                if libres:
                    return {max(libres, key=libres.get)}
        a = construire(self.m, self.P, self.M, nl.DIVISIONS)
        noms = {a.points[i] for i in e.noeuds}
        dans = {b.split(" à ")[0] for b in noms}
        bouts = {b.id for b in self.m.barres if {b.i, b.j} & noms}
        roles = {self.barres[i].groupe for i in dans if i in self.barres} or {self.barres[i].groupe for i in bouts}
        return roles or set(self.roles)

    def profil_du_role(self, role: str) -> str:
        """Profilé actuel d'un rôle."""
        return self.barres[self.roles[role][0]].profil

    def _charger_modele(self, complet: bool) -> None:
        self.m, self.notes = charges.charger(self.ouvrage, complet)
        self.barres = {b.id: b for b in self.m.barres}
        for (i, bout), k in self.raideurs.items():
            setattr(self.barres[i], f"raideur_{bout}", {"My": k})

    def _bilan(self, v: dict) -> tuple[dict, list[str]]:
        """Taux le plus élevé de chaque rôle, et barres non satisfaites."""
        taux = {}
        for role, ids in self.roles.items():
            pire = max((v[i] for i in ids if i in v), key=lambda z: (z.etat_calculable not in CONVIENT, z.taux or 0))
            taux[role] = (pire.taux, pire.barre, pire.dominant.libelle if pire.dominant else pire.etat)
        return taux, [f"{i} ({self.barres[i].groupe.lower()}, {z.profil}) : {z.etat.lower()}" + (f", {z.motif}" if z.motif else "") for i, z in v.items() if z.etat != SATISFAIT][:30]

    def finir(self, c: Conception) -> bool:
        """Contrôle final différé : toutes les barres, sous toutes les combinaisons gardées. Faux si une barre ne convient pas."""
        if self.final:
            return True
        self._dire("Contrôle final de toutes les barres", len(self.etapes))
        self.final, self.verification = True, self._verifier(self.m, self.resultat)
        c.verification, (c.taux, c.anomalies) = self.verification, self._bilan(self.verification)
        return all(z.etat_calculable in CONVIENT and (z.taux or 0) <= self.p.taux_max for z in self.verification.values())

    def dimensionner(self, reprise: bool = False, final: bool = True) -> Conception:
        """reprise : les profilés de départ conviennent déjà, à un renfort près ; le contrôle complet commence tout de suite.

        final : faux si le contrôle de toutes les barres sous toutes les combinaisons est laissé à `finir`, quand les assemblages peuvent encore changer les profilés."""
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
        n, calcule = 0, None  # calcule : derniers profilés dont l'équilibre a été vérifié
        while n < TOURS:
            n += 1
            self._dire(f"Tour {n} : {self.masse(choix) / 1000:.1f} t d'acier".replace(".", ","), n)
            self.poser(self.m, choix)
            try:
                phi = self._aplomb(self.m)
            except Instabilite as e:
                if calcule is None:
                    raise
                notes.append("Recherche arrêtée : avec " + ", ".join(f"{r_} {c}" for r_, c in choix.items() if calcule[r_] != c) + f", l'équilibre ne se vérifie pas avec la précision exigée. Les résultats sont ceux du tour précédent. {e}")
                choix = calcule
                self.poser(self.m, choix)
                break
            calcule = dict(choix)
            if self.stab.poses is None and self.stab.lignes:
                self.stab.estimer({i: self.sec[choix[b_.groupe]].c.A / 3 for i, b_ in self.barres.items()}, self.M[self.p.acier]["fy"]["valeur"])
            self.stab.poser(self.m)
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
            propre = None
            if complet and not flambe and (raison := self._hors_domaine(r)):
                propre = (*self._alpha_propre(self.m, r), raison)
                if propre[0] < self.p.annexe.v("alpha_cr") and not self.m.options.second_ordre:
                    self.m.options.second_ordre = True
                    try:
                        r = analyser(self.m, self.P, self.M)
                    except Instabilite as e:
                        flambe = self._roles_instables(e)
                        self.m.options.second_ordre = False
            stabilise = self.stab.relever(self.m, r, {i: _bras(self.sec[choix[b_.groupe]]) for i, b_ in self.barres.items()})
            if complet and not stabilise and not flambe:  # mêmes profilés, avec les efforts de stabilisation mis à jour : rien n'est vérifié sur des efforts périmés
                self.etapes.append(Etape(n, dict(choix), self.masse(choix), {}, "contrôle complet, efforts de stabilisation réévalués"))
                continue
            self.texte_bracons = self._bracons(self.m, r)
            v = self._verifier(self.m, r, None if complet else sorted(set().union(*sensibles.values())), vite=complet)
            if complet and all(z.etat_calculable in CONVIENT and (z.taux or 0) <= self.p.taux_max for z in v.values()):
                self.final = final
                if final:
                    v = self._verifier(self.m, r)  # contrôle final : toutes les barres, toutes les combinaisons gardées
            crit = self._criteres(choix, depl, V, self.m, propre)
            taux, ko = {}, set(flambe)
            for role in self.roles:
                xs = [z for i, z in v.items() if self.barres[i].groupe == role]
                taux[role] = max((z.taux for z in xs if z.taux is not None), default=None)
                if any(z.etat_calculable not in CONVIENT or (z.taux or 0) > self.p.taux_max for z in xs):
                    ko.add(role)
            besoin = {a: max(c.taux or 0 for c in crit if c.code.endswith(a)) for a in "XY"}
            s = self._souplesse(choix)
            cibles = {a: s[a] / (k * 1.01) for a, k in besoin.items() if k > 0}
            besoin = {a: k for a, k in besoin.items() if k > 1}
            self.etapes.append(Etape(n, dict(choix), self.masse(choix), taux, ("contrôle complet, " if complet else "") + ("flambement au second ordre, " if flambe else "") + (("insuffisant : " + ", ".join(sorted(ko)) if ko else "") + (
                " ; raideur latérale " + "".join(besoin) if besoin else "") + ("" if stabilise else " ; efforts de stabilisation réévalués")).strip(" ;") or "satisfaisant"))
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
                    k = i + 1
                    if role in flambe:  # un cran d'un pour cent ne sort pas d'un flambement : l'inertie faible doit croître d'un quart
                        faible = lambda c: min(self.sec[c].c.Iy, self.sec[c].c.Iz)  # noqa: E731
                        k = next((q for q in range(k, len(self.candidats[role])) if faible(self.candidats[role][q]) >= 1.25 * faible(choix[role])), k)
                    plancher[role] = max(plancher[role], min(k, len(self.candidats[role]) - 1))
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
            self.final = True
            if not complet:  # l'échec est constaté lui aussi sur le contrôle complet des barres
                v = self._verifier(self.m, r)
            bon = (dict(choix), v, crit, r, phi, len(combis))
            abouti = False
        else:
            abouti = True
        choix, v, crit, r, phi, nb = bon
        self.poser(self.m, choix)
        self.resultat, self.verification = r, v
        taux, anomalies = self._bilan(v)
        p = self.p.model_copy(update={"profils": choix})
        self.m.programme = p.model_dump(mode="json")
        self.m.options.masses = {}
        sel.tracer(self.m, "determinantes", nb, {"tetes": [list(t[:2]) for t in self.tetes], "hauteur": self.p.hauteur, "files": len(self.p.files), "portiques": self.p.portiques, "stabilisation": self.stab.en_dict()}, P=self.P, M=self.M)
        self.m.selection["alpha_cr"] = next((c.valeur for c in crit if c.code == "alpha_propre"), min((c.valeur for c in crit if c.code.startswith("alpha") and c.valeur is not None), default=None))
        notes = [p.annexe.avertissement(), *notes, *self.ouvrage.notes, *self.notes, f"Défaut d'aplomb par forces équivalentes en tête de poteau, {phi} (EN 1993-1-1, 5.3.2).", *([self.stab.texte] if self.stab.texte else []), *([self.texte_bracons + " (EN 1993-1-1, 6.3.5.2(5)B). Leur raideur n'entre pas dans l'analyse d'ensemble."] if self.texte_bracons else []),
                 f"{nb} combinaisons analysées. Le modèle garde celles qui peuvent gouverner une barre ({len(self.des_barres) or len(self.m.combinaisons)}) ou un assemblage, soit {len(self.m.combinaisons)} en tout. "
                 "Toute modification du modèle les fait rechercher de nouveau avant l'analyse.",
                 "Analyse " + ("au second ordre des combinaisons gardées" if self.m.options.second_ordre else "au premier ordre, admise parce que αcr atteint " + f"{self.p.annexe.v('alpha_cr'):g}") + "."]
        return Conception(p, self.m, abouti, {k: self.cumul[k] * self.kg[choix[k]] for k in self.roles}, taux, crit, self.etapes, notes, nb, time.monotonic() - t0, anomalies)

    def reprendre_stabilisation(self, d: dict | None) -> None:
        """Efforts de stabilisation du calcul précédent : meilleur départ que l'estimation."""
        if d and len(d["poses"]) == len(self.stab.lignes):
            self.stab.poses, self.stab.fleche = list(d["poses"]), d["fleche"]

    raideurs: dict[tuple[str, str], float] = {}  # (barre, bout) → rigidité calculée de son assemblage, kN.m/rad

    final: bool = True  # le contrôle de toutes les barres sous toutes les combinaisons a été fait

    fixes: set[str] = frozenset()  # rôles dont le profilé du programme est imposé


def dimensionner(p: Programme, profils, materiaux, familles_catalogue, avance=None, imposes: set[str] = frozenset(), minimums=None, reprise: bool = False, stabilisation: dict | None = None,
                 raideurs: dict[tuple[str, str], float] | None = None, final: bool = True) -> Conception:
    """imposes : rôles dont le profilé donné par le programme ne doit pas changer. minimums : caractéristique à dépasser, par rôle."""
    d = Dimensionneur(p, profils, materiaux, familles_catalogue, avance, minimums)
    d.fixes = set(imposes)
    d.reprendre_stabilisation(stabilisation)
    d.raideurs = raideurs or {}
    c = d.dimensionner(reprise, final)
    c.finir = lambda: d.finir(c)
    c.stabilisation = {"poses": d.stab.poses, "fleche": d.stab.fleche} if d.stab.poses else None
    c.resultat, c.verification = d.resultat, d.verification
    return c
