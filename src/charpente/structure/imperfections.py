"""Défaut en arc des barres comprimées dans l'analyse d'ensemble : EN 1993-1-1:2005, 5.3.2(6).

Ce que dit la clause, lue dans l'adoption nationale bilingue ДСТУ-Н Б EN 1993-1-1:2010, identique à l'EN 1993-1-1:2005 et à son rectificatif AC:2009 :
- les défauts en arc peuvent être négligés dans l'analyse qui donne les efforts employés par 6.3 ;
- mais dans une ossature sensible aux effets du second ordre, ils sont à introduire, en plus du défaut d'aplomb, pour chaque barre comprimée qui remplit DEUX conditions :
  une attache résistant au moment à un bout au moins, et λ̄ > 0,5·√(A·fy/NEd) (5.8) ;
- λ̄ est l'élancement réduit dans le plan de l'analyse, « la barre étant supposée articulée à ses extrémités ».

Conséquences, employées ici :
- λ̄ = √(A·fy/Ncr) : la seconde condition équivaut à NEd > 0,25·Ncr, avec Ncr = π²·E·I/L² ;
- L est la longueur entre les bouts de la barre, jamais une longueur de flambement saisie : « articulée à ses extrémités » fixe le coefficient à 1 ;
- c'est une condition d'EMPLOI de l'analyse, non une vérification de résistance.

Quand les deux conditions sont remplies, la barre est « Incomplet », sauf si l'analyse a introduit le défaut (option « Défaut en arc », au second ordre, `Introduction`) :
- e0/L vient du tableau 5.1, colonne « analyse élastique », selon la courbe de flambement de la barre dans ce plan, ou de l'annexe nationale du projet ;
- il est remplacé par une charge uniforme q = 8·NEd·e0/L² et deux forces opposées 4·NEd·e0/L à ses bouts (5.3.2(7), figure 5.4) : la parabole de flèche e0 sous NEd, en équilibre à elle seule ;
- chaque combinaison ELU concernée est recalculée, plan par plan, avec toutes les barres courbées d'un côté, puis de l'autre, puis chacune du côté où elle fléchit déjà. L'état sans défaut est gardé :
  l'enveloppe ne peut que s'élargir. Les autres répartitions de sens d'une barre à l'autre ne sont pas étudiées ;
- 6.3 reste appliqué avec ses courbes de flambement, qui comptent déjà un défaut dans la barre : côté sûr ;
- les cornières ne sont pas traitées, leurs axes principaux étant obliques : elles restent « Incomplet ».
"""

from __future__ import annotations

import math

import numpy as np

from ..domaine.erreurs import ErreurCharpente
from ..domaine.qualification import Controle
from ..domaine.unites import convertir
from ..normes.ec3_barres import courbes
from .analytique import _Nuage, axes_locaux
from .modele import Barre, ModeleStructure

CODE, NOM, ARTICLE = "defaut_en_arc", "Défaut en arc : condition d'emploi de l'analyse", "5.3.2(6), (5.8)"
SEUIL = 0.25  # NEd / Ncr : le carré de 0,5
ALIGNEE = 1 - 1e-6  # cosinus : barres dans le prolongement l'une de l'autre
MARGE = 0.22  # le défaut est introduit un peu avant le seuil : introduire les défauts change légèrement NEd
TIENT = 0.5  # une barre attachée tient le point dans une direction si elle fait 60° au plus avec elle


class DefautEnArc:
    """Prépare le modèle une fois ; une barre peu comprimée ne demande aucune recherche."""

    def __init__(self, m: ModeleStructure, r):
        self.m = m
        self.introduits = r.complements.get("defaut_arc") or {}  # combinaison → plan → barre → [longueur m, e0 m]
        self.bases = {q: d["base"] for q, d in getattr(r, "combinaisons", {}).items() if "base" in d}
        self.limite = m.annexe.v("alpha_cr")
        self.alphas = r.complements.get("alpha_cr") or {}
        self._pret = False
        self._axes: dict[str, np.ndarray] = {}

    # -- sensibilité au second ordre (5.2.1)

    @property
    def alpha_global(self) -> float | None:  # lu seulement quand il sert : les assemblages et les fondations n'en dépendent pas
        return (self.m.selection or {}).get("alpha_cr") if not self.alphas else None

    def sensible(self, combinaison: str) -> bool:
        """Faux seulement si αcr est connu et suffisant. Inconnu, il ne permet pas d'écarter la clause."""
        combinaison = self.bases.get(combinaison, combinaison)
        if combinaison in self.alphas:
            a = self.alphas[combinaison]
            return a is not None and a < self.limite  # None : aucun flambement sous cette combinaison
        return self.alpha_global is None or self.alpha_global < self.limite

    # -- barre, attaches et points tenus

    def _preparer(self) -> None:
        m = self.m
        self.nuage = _Nuage({p.id: p for p in m.points})
        self.appuis = {a.point: a for a in m.appuis}
        self.bouts: dict[str, list[tuple[Barre, str]]] = {}
        self.passent: dict[str, list[Barre]] = {}
        self.points: dict[str, list[tuple[float, str]]] = {}
        for b in m.barres:
            self.bouts.setdefault(b.i, []).append((b, "i"))
            self.bouts.setdefault(b.j, []).append((b, "j"))
            self.points[b.id] = self.nuage.sur(b)
            for _, n in self.points[b.id][1:-1]:
                self.passent.setdefault(n, []).append(b)
        self._pret = True

    def _axe(self, b: Barre) -> np.ndarray:
        if (u := self._axes.get(b.id)) is None:
            u = np.subtract(self.m.point(b.j).xyz, self.m.point(b.i).xyz)
            u = self._axes[b.id] = u / math.sqrt(float(u @ u))
        return u

    @staticmethod
    def _libre(b: Barre, bout: str, moment: str) -> bool:
        return moment in (b.relache_i if bout == "i" else b.relache_j)

    def _porte_a_faux(self, b: Barre, bout: str) -> bool:
        """Vrai si l'autre bout ne tient à rien : la barre attachée ne retient donc rien."""
        n = b.j if bout == "i" else b.i
        return n not in self.appuis and len(self.bouts[n]) == 1 and n not in self.passent

    def _tenu(self, n: str, d: np.ndarray, suite: set[str]) -> bool:
        """Le point est tenu dans la direction d par un appui, ou par une barre étrangère à la file. Un tirant, un câble, une console et une barre qui coulisse (N relâché) n'y suffisent pas."""
        if (a := self.appuis.get(n)) is not None and any(abs(d[k]) >= TIENT for k, q in enumerate(("dx", "dy", "dz")) if q in a.bloques or q in a.ressorts):
            return True
        autres = [b for b, bout in self.bouts.get(n, []) if b.id not in suite and not b.traction_seule and not b.cable and "N" not in (*b.relache_i, *b.relache_j) and not self._porte_a_faux(b, bout)]
        return any(abs(float(self._axe(b) @ d)) >= TIENT for b in [*autres, *(b for b in self.passent.get(n, []) if b.id not in suite)])

    def _suivante(self, b: Barre, n: str, u: np.ndarray, moment: str, suite: set[str]) -> tuple[Barre, str] | None:
        """Barre qui prolonge b au point n sans articulation : la même pièce, coupée par la saisie."""
        for c, bout in self.bouts[n]:
            if c.id not in suite and abs(float(self._axe(c) @ u)) > ALIGNEE and not self._libre(c, bout, moment) and not c.traction_seule:
                return c, bout
        return None

    def _attache_rigide(self, b: Barre, bout: str, moment: str, d: np.ndarray, suite: set[str]) -> bool:
        """Le bout résiste-t-il au moment ? Une raideur saisie compte comme une résistance. Libre, ou tenu seulement par des pièces elles-mêmes articulées : non."""
        if self._libre(b, bout, moment):
            return False
        n = b.i if bout == "i" else b.j
        (a0, a1, a2), (d0, d1, d2) = self._axe(b), d
        tourne = (a1 * d2 - a2 * d1, a2 * d0 - a0 * d2, a0 * d1 - a1 * d0)  # axe de la rotation que le moment contrarie : un appui qui ne bloque que la torsion n'y change rien
        if (a := self.appuis.get(n)) is not None and any(abs(tourne[k]) > 1e-3 for k, q in enumerate(("rx", "ry", "rz")) if q in a.bloques or q in a.ressorts):
            return True
        return n in self.passent or any(not {"My", "Mz"} <= set(c.relache_i if e == "i" else c.relache_j) for c, e in self.bouts[n] if c.id not in suite)

    def troncon(self, b: Barre, moment: str, d: np.ndarray) -> tuple[float, bool]:
        """(plus grande longueur entre points tenus dans la direction d, une attache y résiste-t-elle au moment ?). Seuls comptent les tronçons ayant une telle attache, s'il en existe."""
        mieux = (0.0, False)
        for x0, x1, rigide, *_ in self.troncons(b, moment, d)[0]:
            mieux = max(mieux, (x1 - x0, rigide), key=lambda z: (z[1], z[0]))
        return mieux

    def troncons(self, b: Barre, moment: str, d: np.ndarray) -> tuple[list[tuple[float, float, bool, str, str]], set[str]]:
        """Tronçons de la pièce qui touchent b : (début, fin, abscisses depuis l'origine de b ; une attache y résiste-t-elle au moment ? ; points de début et de fin). Puis les barres de la file."""
        if not self._pret:
            self._preparer()
        u, suite = self._axe(b), {b.id}
        file = [(x, n) for x, n in self.points[b.id]]
        bouts = [(b, "i"), (b, "j")]
        for cote in (0, 1):  # vers l'origine, puis vers l'extrémité
            while True:
                c, bout = bouts[cote]
                x, n = file[0] if cote == 0 else file[-1]
                if self._tenu(n, d, suite) or self._libre(c, bout, moment) or (s := self._suivante(c, n, u, moment, suite)) is None:
                    break
                suite.add(s[0].id)
                pts = self.points[s[0].id]
                ajout = [(t, p) for t, p in (pts if s[1] == "i" else [(pts[-1][0] - t, p) for t, p in reversed(pts)])][1:]
                file = [(x - t, p) for t, p in reversed(ajout)] + file if cote == 0 else file + [(x + t, p) for t, p in ajout]
                bouts[cote] = (s[0], "j" if s[1] == "i" else "i")
        arrets = [k for k in range(len(file)) if k in (0, len(file) - 1) or self._tenu(file[k][1], d, suite)]
        L0, L1 = 0.0, self.m.longueur(b)
        r = []
        for k0, k1 in zip(arrets, arrets[1:], strict=False):
            if file[k1][0] <= L0 + 1e-9 or file[k0][0] >= L1 - 1e-9:
                continue  # tronçon d'une autre barre de la file
            rigide = k0 > 0 or self._attache_rigide(*bouts[0], moment, d, suite)  # continue sur un point tenu : la pièce y résiste au moment
            rigide |= k1 < len(file) - 1 or self._attache_rigide(*bouts[1], moment, d, suite)
            r.append((file[k0][0], file[k1][0], bool(rigide), file[k0][1], file[k1][1]))
        return r, suite

    # -- contrôle

    def controler(self, b: Barre, s, a, efforts: list, saisies: dict[str, float | None] | None = None) -> Controle:
        """efforts : combinaisons ELU, N en N, compression négative. saisies : longueurs de flambement de l'utilisateur, montrées à côté de L, jamais employées."""
        c = lambda **k: Controle(CODE, NOM, ARTICLE, None, **k)  # noqa: E731
        N = {e.source: -float(np.min(e.N, initial=0.0)) for e in efforts}
        faible = min(x for x in (s.c.Iy, s.c.Iz, getattr(s.c, "Iv", None) or math.inf))
        if any(not math.isfinite(x) for x in N.values()) or not (faible > 0 and math.isfinite(faible) and a.E > 0 and self.m.longueur(b) > 0):
            return c(motif="Données invalides (effort, inertie ou longueur) : la condition ne peut pas être évaluée")
        comprimees = {q: x for q, x in N.items() if x > 1e-9 * s.c.A * a.fy}
        if not comprimees:
            return c(sans_objet="barre jamais comprimée à l'ELU")
        sensibles = {q: x for q, x in comprimees.items() if self.sensible(q)}
        if not sensibles:
            return c(sans_objet=f"ossature peu sensible au second ordre, αcr ≥ {self.limite:g} sous toutes les combinaisons qui compriment la barre (5.2.1)")
        source, pire = max(sensibles.items(), key=lambda z: z[1])
        R = axes_locaux(self.m.point(b.i).xyz, self.m.point(b.j).xyz, b.angle)
        plans = [("y", "My", s.c.Iy, R[2]), ("z", "Mz", s.c.Iz, R[1])]  # la flèche due à My est selon z local, celle due à Mz selon y local
        if self.m.type_analyse == "plan":  # la clause ne porte que sur le plan de l'analyse
            plans = [p for p in plans if abs(p[3][1]) < 1e-6]
        vus = []
        for axe, moment, inertie, d in plans:
            L, rigide = self.troncon(b, moment, d)
            if rigide:
                vus.append((pire / (math.pi**2 * a.E * inertie / (L * 1e3) ** 2), axe, L, inertie))
        if vus and s.forme == "L":  # axes principaux obliques : l'inertie la plus faible, sur la plus grande des deux longueurs
            L = max(x[2] for x in vus)
            vus = [(pire / (math.pi**2 * a.E * faible / (L * 1e3) ** 2), "v", L, faible)]
        if not vus:
            return c(sans_objet="première condition de 5.3.2(6) non remplie : aucune attache résistant au moment aux bouts de la barre")
        introduits, absents = [], []
        for t, axe, L, inertie in vus:
            Ncr = math.pi**2 * a.E * inertie / (L * 1e3) ** 2
            for q, x in sensibles.items():
                if x > SEUIL * (1 + 1e-9) * Ncr:
                    e = self.introduits.get(self.bases.get(q, q), {}).get(axe, {}).get(b.id)
                    (introduits if e and e[0] >= L * (1 - 1e-6) else absents).append((x / Ncr, axe, L, inertie, q, e))
        if absents:
            t, axe, L, inertie, source, _ = max(absents, key=lambda z: z[0])
            pire = sensibles[source]
        else:
            t, axe, L, inertie = max(vus)
        Ncr = math.pi**2 * a.E * inertie / (L * 1e3) ** 2
        lam = math.sqrt(s.c.A * a.fy / Ncr)
        v = {"NEd": (pire / 1e3, "kN"), f"L,{axe}": (L, "m"), f"I,{axe}": (inertie / 1e4, "cm⁴"), f"Ncr,{axe}": (Ncr / 1e3, "kN"), "NEd/Ncr": (t, "-"), f"λ̄{axe}": (lam, "-"), "0,5·√(A·fy/NEd)": (0.5 * math.sqrt(s.c.A * a.fy / pire), "-")}
        lcr = (saisies or {}).get(axe)
        dit = f" L : barre supposée articulée à ses extrémités, entre points tenus ; la longueur de flambement saisie ({lcr:g} m) n'est pas employée".replace(".", ",") if lcr and abs(lcr - L) > 1e-6 else ""
        formule = "λ̄ ≤ 0,5·√(A·fy/NEd), soit NEd ≤ 0,25·Ncr"
        if t <= SEUIL * (1 + 1e-9):
            return c(source=source, formule=formule, valeurs=v, remplie=True, motif="Le défaut en arc peut être négligé dans l'analyse ; 6.3 le couvre par les courbes de flambement." + (dit and dit + "."))
        if not absents:
            e = max((z for z in introduits), key=lambda z: z[0])[5]
            v["e0"] = (e[1] * 1e3, "mm")
            n = len({z[4] for z in introduits if z[4] not in self.bases})
            return c(source=source, formule=formule, valeurs=v, remplie=True, motif=f"Défaut en arc exigé et introduit dans l'analyse sous {n} combinaison(s) : e0 = L/{e[0] / e[1]:.0f} (tableau 5.1), par charges équivalentes, dans un sens, dans l'autre et dans "
                     "celui de la déformée. 6.3 reste appliqué, côté sûr." + (dit and dit + "."))
        base = self.bases.get(source, source)
        inconnu = base not in self.alphas and self.alpha_global is None
        doute = f" αcr n'est pas connu : s'il atteint {self.limite:g}, la clause ne s'applique pas." if inconnu else ""
        if s.forme == "L":
            suite = "Le logiciel ne l'introduit pas dans une cornière, dont les axes principaux sont obliques : maintenez mieux la barre, renforcez-la, ou justifiez-la à part."
        elif self.m.options.defaut_arc and self.m.options.second_ordre:
            suite = "L'analyse n'a pas pu l'introduire dans cette barre : maintenez-la mieux, renforcez-la, ou justifiez-la à part."
        else:
            suite = "Écran Structure, Options : cochez « Second ordre » et « Défaut en arc », puis relancez l'analyse. À défaut, maintenez mieux la barre, renforcez-la, ou justifiez-la à part."
        return c(source=source, formule=formule, valeurs=v, motif="Condition NON remplie : un défaut en arc e0 est à introduire dans l'analyse de l'ensemble, ce qui n'a pas été fait. Vérification incomplète. " + suite + doute + (dit and dit + "."))


class Introduction:
    """Défauts en arc à introduire dans l'analyse au second ordre, par charges équivalentes. Transmissible à un autre processus."""

    def __init__(self, m: ModeleStructure, sections: dict[str, dict], materiaux: dict[str, dict]):
        from .verification import acier_du_catalogue, section_du_catalogue

        self.m, self.barres = m, {b.id: b for b in m.barres}
        self.elu = {c.id for c in m.combinaisons if c.type == "ELU"}
        self.arcs = DefautEnArc(m, _SansResultat)
        self.flexion: dict[tuple[str, str], dict[str, tuple[float, float]]] = {}  # (profil, acier) → plan → (E·I en kN.m², e0/L)
        self.non_lus: list[str] = []
        for cle in dict.fromkeys((b.profil, b.materiau) for b in m.barres):
            try:
                s = section_du_catalogue(cle[0], sections[cle[0]])
                a = acier_du_catalogue(cle[1], materiaux[cle[1]], s.t_max)
            except (ErreurCharpente, KeyError):
                self.non_lus.append(cle[0])  # la vérification de ces barres est impossible de toute façon
                continue
            if s.forme != "L":
                EI = lambda i: a.E * i * convertir(1.0, "MPa", "kN/m²") * 1e-12  # noqa: E731, B023
                cy, cz = courbes(s, a)
                self.flexion[cle] = {"y": (EI(s.c.Iy), m.annexe.v(f"e0_{cy}")), "z": (EI(s.c.Iz), m.annexe.v(f"e0_{cz}"))}
        self._pieces: dict[tuple[str, str], tuple] = {}

    def _troncons(self, b: Barre, axe: str) -> tuple[np.ndarray, list, set[str]]:
        """Géométrie seule : la même pour toutes les combinaisons."""
        if (r := self._pieces.get((b.id, axe))) is None:
            R = axes_locaux(self.m.point(b.i).xyz, self.m.point(b.j).xyz, b.angle)
            d = R[2] if axe == "y" else R[1]
            d = d * np.sign(d[np.nonzero(np.abs(d) > 1e-6)[0][0]])  # même côté pour toutes : vers +X, sinon +Y, sinon +Z
            r = self._pieces[b.id, axe] = (d, *(([], set()) if self.m.type_analyse == "plan" and abs(d[1]) > 1e-6 else self.arcs.troncons(b, "My" if axe == "y" else "Mz", d)))
        return r

    def variantes(self, a, combinaison: str, etat) -> tuple[list[tuple[str, tuple[np.ndarray, np.ndarray]]], dict[str, dict[str, list[float]]]]:
        """([(nom, charges équivalentes)], {plan: {barre: [L, e0]}}) d'après les efforts normaux de l'état sans défaut."""
        if combinaison not in self.elu:
            return [], {}
        comprime = np.maximum(etat.extremites[:, 0], -etat.extremites[:, 6])  # kN, compression positive : force au premier nœud, opposée au second
        N = {b: float(comprime[t].max()) for b, t in a.troncons.items()}
        noms, introduits = [], {}
        for axe in "yz":
            pieces: dict[tuple, list] = {}
            for i, n in N.items():
                b = self.barres[i]
                if n <= 1e-6 or b.traction_seule or (f := self.flexion.get((b.profil, b.materiau))) is None:
                    continue
                EI, e0L = f[axe]
                d, liste, suite = self._troncons(b, axe)
                for _, _, rigide, p0, p1 in liste:
                    L = math.dist(self.m.point(p0).xyz, self.m.point(p1).xyz)
                    P = max(N[c] for c in suite)
                    if not rigide or P <= MARGE * math.pi**2 * EI / L**2 or self._glisse(suite, p0, p1, d):
                        continue
                    x = pieces.setdefault((frozenset((p0, p1)), tuple(np.round(d, 6))), [p0, p1, d, L, P, 0.0, suite])
                    x[5] = max(x[5], e0L * L)
                    garde = introduits.setdefault(axe, {})
                    if i not in garde or L > garde[i][0]:
                        garde[i] = [L, e0L * L]
            if not pieces:
                continue
            charges = [self._charges(a, *x) for x in pieces.values()]
            sens = [self._sens(a, etat, x[2], t, bouts) for x, (_, _, t, bouts) in zip(pieces.values(), charges, strict=True)]
            for nom, signes in (("arc +", [1.0] * len(sens)), ("arc −", [-1.0] * len(sens)), ("arc suivant la déformée", sens)):
                if nom == "arc suivant la déformée" and len(set(sens)) == 1:
                    continue  # déjà calculé
                noms.append((f"{nom}, plan {'fort' if axe == 'y' else 'faible'}", (sum(s * c[0] for s, c in zip(signes, charges, strict=True)), sum(s * c[1] for s, c in zip(signes, charges, strict=True)))))
        return noms, introduits

    def _glisse(self, suite: set[str], p0: str, p1: str, d: np.ndarray) -> bool:
        """Un bout qui coulisse en travers ne peut pas porter la réaction 4·N·e0/L."""
        return any({"Vy", "Vz"} & set(r) for c in suite for b in [self.barres[c]] for n, r in ((b.i, b.relache_i), (b.j, b.relache_j)) if n in (p0, p1))

    def _charges(self, a, p0: str, p1: str, d: np.ndarray, L: float, P: float, e0: float, suite: set[str]) -> tuple[np.ndarray, np.ndarray, list[int], tuple[int, int]]:
        """(forces aux nœuds, charges réparties locales, tronçons, nœuds de bout) pour une flèche e0 vers +d : q = 8·P·e0/L² selon +d, 4·P·e0/L selon -d à chaque bout."""
        o, u = np.array(self.m.point(p0).xyz), np.subtract(self.m.point(p1).xyz, self.m.point(p0).xyz) / L
        t = []
        for c in suite:
            i = np.array(self.m.point(self.barres[c].i).xyz)
            v = np.subtract(self.m.point(self.barres[c].j).xyz, i)
            v /= np.linalg.norm(v)
            t += [k for k in a.troncons[c] if 0 < float((i + v * (a.debut[k] + a.longueur[k] / 2) - o) @ u) < L]
        f, q = np.zeros((len(a.noeuds), 6)), np.zeros((len(a.longueur), 3, 2))
        q[t] = (np.einsum("tij,j->ti", a.rotation[t], d) * 8 * P * e0 / L**2)[:, :, None]
        for n in (a.noeud_du_point[p0], a.noeud_du_point[p1]):
            F = -4 * P * e0 / L * d
            f[n, :3] += F
            if a.excentre is not None:  # la force agit sur l'axe de la barre, au bout de son bras rigide
                k = next(k for k in t if n in a.connexion[k])
                f[n, 3:] += np.cross(a.excentre[k], F)
        return f, q, t, (a.noeud_du_point[p0], a.noeud_du_point[p1])

    @staticmethod
    def _sens(a, etat, d: np.ndarray, t: list[int], bouts: tuple[int, int]) -> float:
        """Côté où la pièce fléchit déjà, par rapport à la droite joignant ses bouts."""
        n = np.unique(a.connexion[t])
        o, w = a.noeuds[bouts[0]], etat.deplacements[:, :3] @ d
        u = a.noeuds[bouts[1]] - o
        x = (a.noeuds[n] - o) @ u / (u @ u)
        f = w[n] - (w[bouts[0]] * (1 - x) + w[bouts[1]] * x)
        return -1.0 if f[int(np.argmax(np.abs(f)))] < 0 else 1.0

    def dire(self, introduits: dict[str, dict]) -> str:
        n = len({i for p in introduits.values() for x in p.values() for i in x})
        if not n:
            return "Défaut en arc (EN 1993-1-1, 5.3.2(6)) : aucune barre traitée ne l'exige"
        return (f"Défaut en arc (EN 1993-1-1, 5.3.2(6) et (7), tableau 5.1, {self.m.annexe.intitule}) introduit dans {n} barre(s), sous {len(introduits)} combinaison(s) ELU, par charges équivalentes : "
                "toutes d'un côté, de l'autre, puis chacune du côté où elle fléchit déjà. Les autres répartitions de sens ne sont pas étudiées ; cornières non traitées")


class _SansResultat:
    complements: dict = {}
    combinaisons: dict = {}
