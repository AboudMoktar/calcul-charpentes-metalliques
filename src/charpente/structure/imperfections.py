"""Défaut en arc des barres comprimées dans l'analyse d'ensemble : EN 1993-1-1:2005, 5.3.2(6).

Ce que dit la clause, lue dans l'adoption nationale bilingue ДСТУ-Н Б EN 1993-1-1:2010, identique à l'EN 1993-1-1:2005 et à son rectificatif AC:2009 :
- les défauts en arc peuvent être négligés dans l'analyse qui donne les efforts employés par 6.3 ;
- mais dans une ossature sensible aux effets du second ordre, ils sont à introduire, en plus du défaut d'aplomb, pour chaque barre comprimée qui remplit DEUX conditions :
  une attache résistant au moment à un bout au moins, et λ̄ > 0,5·√(A·fy/NEd) (5.8) ;
- λ̄ est l'élancement réduit dans le plan de l'analyse, « la barre étant supposée articulée à ses extrémités ».

Conséquences, employées ici :
- λ̄ = √(A·fy/Ncr) : la seconde condition équivaut à NEd > 0,25·Ncr, avec Ncr = π²·E·I/L² ;
- L est la longueur entre les bouts de la barre, jamais une longueur de flambement saisie : « articulée à ses extrémités » fixe le coefficient à 1 ;
- c'est une condition d'EMPLOI de l'analyse, non une vérification de résistance. Le logiciel n'introduit pas le défaut : quand les deux conditions sont remplies, la barre est « Incomplet ».
"""

from __future__ import annotations

import math

import numpy as np

from ..domaine.qualification import Controle
from .analytique import _Nuage, axes_locaux
from .modele import Barre, ModeleStructure

CODE, NOM, ARTICLE = "defaut_en_arc", "Défaut en arc : condition d'emploi de l'analyse", "5.3.2(6), (5.8)"
SEUIL = 0.25  # NEd / Ncr : le carré de 0,5
ALIGNEE = 1 - 1e-6  # cosinus : barres dans le prolongement l'une de l'autre
TIENT = 0.5  # une barre attachée tient le point dans une direction si elle fait 60° au plus avec elle


class DefautEnArc:
    """Prépare le modèle une fois ; une barre peu comprimée ne demande aucune recherche."""

    def __init__(self, m: ModeleStructure, r):
        self.m = m
        self.limite = m.annexe.v("alpha_cr")
        self.alphas = r.complements.get("alpha_cr") or {}
        self.alpha_global = (m.selection or {}).get("alpha_cr") if not self.alphas else None
        self._pret = False
        self._axes: dict[str, np.ndarray] = {}

    # -- sensibilité au second ordre (5.2.1)

    def sensible(self, combinaison: str) -> bool:
        """Faux seulement si αcr est connu et suffisant. Inconnu, il ne permet pas d'écarter la clause."""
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
        """Le point est tenu dans la direction d par un appui, ou par une barre étrangère à la file. Un tirant et une console n'y suffisent pas."""
        if (a := self.appuis.get(n)) is not None and any(abs(d[k]) >= TIENT for k, q in enumerate(("dx", "dy", "dz")) if q in a.bloques or q in a.ressorts):
            return True
        autres = [b for b, bout in self.bouts.get(n, []) if b.id not in suite and not b.traction_seule and not self._porte_a_faux(b, bout)]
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
        mieux = (0.0, False)
        for k0, k1 in zip(arrets, arrets[1:], strict=False):
            if file[k1][0] <= L0 + 1e-9 or file[k0][0] >= L1 - 1e-9:
                continue  # tronçon d'une autre barre de la file
            rigide = k0 > 0 or self._attache_rigide(*bouts[0], moment, d, suite)  # continue sur un point tenu : la pièce y résiste au moment
            rigide |= k1 < len(file) - 1 or self._attache_rigide(*bouts[1], moment, d, suite)
            mieux = max(mieux, (file[k1][0] - file[k0][0], bool(rigide)), key=lambda z: (z[1], z[0]))
        return mieux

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
        t, axe, L, inertie = max(vus)
        Ncr = math.pi**2 * a.E * inertie / (L * 1e3) ** 2
        lam = math.sqrt(s.c.A * a.fy / Ncr)
        v = {"NEd": (pire / 1e3, "kN"), f"L,{axe}": (L, "m"), f"I,{axe}": (inertie / 1e4, "cm⁴"), f"Ncr,{axe}": (Ncr / 1e3, "kN"), "NEd/Ncr": (t, "-"), f"λ̄{axe}": (lam, "-"), "0,5·√(A·fy/NEd)": (0.5 * math.sqrt(s.c.A * a.fy / pire), "-")}
        lcr = (saisies or {}).get(axe)
        dit = f" L : barre supposée articulée à ses extrémités, entre points tenus ; la longueur de flambement saisie ({lcr:g} m) n'est pas employée".replace(".", ",") if lcr and abs(lcr - L) > 1e-6 else ""
        formule = "λ̄ ≤ 0,5·√(A·fy/NEd), soit NEd ≤ 0,25·Ncr"
        if t <= SEUIL * (1 + 1e-9):
            return c(source=source, formule=formule, valeurs=v, remplie=True, motif="Le défaut en arc peut être négligé dans l'analyse ; 6.3 le couvre par les courbes de flambement." + (dit and dit + "."))
        inconnu = source not in self.alphas and self.alpha_global is None
        doute = f" αcr n'est pas connu : s'il atteint {self.limite:g}, la clause ne s'applique pas." if inconnu else ""
        return c(source=source, formule=formule, valeurs=v, motif="Condition NON remplie : un défaut en arc e0 est à introduire dans l'analyse de l'ensemble, ce que le logiciel ne fait pas. Vérification incomplète : maintenez mieux la barre, renforcez-la, "
                 "ou justifiez-la à part." + doute + (dit and dit + "."))
