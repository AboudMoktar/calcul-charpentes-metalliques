"""Pièces saisies en plusieurs barres : longueur réelle entre points tenus, et efforts mis bout à bout.

Une longueur de flambement laissée vide valait la longueur de la barre saisie. Un poteau coupé en deux pour y poser une charge flambait alors sur une moitié. Ici, la pièce est suivie au-delà du nœud tant que rien ne l'y tient.

Un point tient la pièce dans une direction s'il porte : un appui qui bloque cette direction ; une autre barre qui la reprend dans son axe (60° au plus) ; ou une autre barre au moins aussi raide que la pièce en flexion
dans cette direction, comme un arbalétrier sous une panne. Une barre en traction seule, un câble, une console et une barre qui coulisse ne tiennent rien. Une barre qui prolonge la pièce, même coudée de moins de 30°, en est la suite et non un maintien :
un arc, une poutre cintrée ou un faîtage ne se tiennent pas eux-mêmes. Dans une analyse plane, rien n'est connu hors du plan : tout nœud où arrive une autre barre y est supposé tenu, et c'est dit.

Ces règles disent où la pièce est attachée, pas si l'attache est fixe : c'est l'objet de maintiens_reels.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

import numpy as np

from ..domaine.unites import convertir
from .analytique import axes_locaux
from .imperfections import TIENT, DefautEnArc
from .modele import Barre

COUDE = math.cos(math.radians(29.5))  # barres de la même pièce : moins de 30° entre elles


@dataclass
class Troncon:
    """Partie de la pièce entre deux points tenus dans une direction. Abscisses en m depuis l'origine de la barre vérifiée, le long d'elle."""

    debut: float
    fin: float
    points: tuple[str, str]
    libre: str = ""  # « debut » ou « fin » : ce bout ne tient à rien
    morceaux: list[tuple[str, float, float, float]] = field(default_factory=list)  # (barre, début, fin, sens par rapport à la barre vérifiée)
    signes: dict[str, tuple[float, float]] = field(default_factory=dict)  # sens des axes y et z de chaque barre par rapport à ceux de la barre vérifiée, suivis de coude en coude
    coude: float = 0.0  # plus grand angle entre deux barres qui se suivent, degrés

    @property
    def L(self) -> float:
        return self.fin - self.debut


@dataclass
class Piece:
    """Ce qui remplace la barre quand une longueur n'est pas saisie."""

    y: Troncon  # points tenus dans la direction z locale : flambement dû à My, flèche z
    z: Troncon  # points tenus dans la direction y locale : flambement dû à Mz, déversement, flèche y
    hors_plan: bool = False  # analyse plane : maintien hors du plan supposé à chaque nœud


class Pieces(DefautEnArc):
    def __init__(self, m, r, profils: dict[str, dict]):
        super().__init__(m, r)
        self.profils, self._loc, self._ref, self._plan = profils, {}, 0.0, m.type_analyse == "plan"
        self._par_id = {b.id: b for b in m.barres}

    def _local(self, b: Barre) -> np.ndarray:
        if (R := self._loc.get(b.id)) is None:
            R = self._loc[b.id] = axes_locaux(self.m.point(b.i).xyz, self.m.point(b.j).xyz, b.angle)
        return R

    def raideur(self, b: Barre, d: np.ndarray) -> float:
        """Inertie (cm⁴) qui s'oppose à un déplacement de la barre dans la direction d. 0 si le profilé ne la donne pas."""
        p, R = self.profils.get(b.profil) or {}, self._local(b)
        i = [convertir(float(p[k]["valeur"]), p[k]["unite"], "cm⁴") if isinstance(p.get(k), dict) and p[k].get("valeur") not in (None, "") else 0.0 for k in ("Iy", "Iz")]
        return i[0] * float(R[2] @ d) ** 2 + i[1] * float(R[1] @ d) ** 2

    def _tenu(self, n: str, d: np.ndarray, suite: set[str]) -> bool:
        if super()._tenu(n, d, suite):
            return True
        autres = [b for b, bout in self.bouts.get(n, []) if b.id not in suite and not b.traction_seule and not b.cable and not self._porte_a_faux(b, bout)]
        autres += [b for b in self.passent.get(n, []) if b.id not in suite]
        siennes = [self._axe(b) for b, _ in self.bouts.get(n, []) if b.id in suite] + [self._axe(b) for b in self.passent.get(n, []) if b.id in suite]
        autres = [b for b in autres if all(abs(float(self._axe(b) @ u)) < COUDE for u in siennes)]
        if self._plan and abs(d[1]) > 0.9:
            return bool(autres)
        return any(self.raideur(b, d) >= self._ref * (1 - 1e-9) for b in autres)

    def _suivante(self, b: Barre, n: str, u: np.ndarray, moment: str, suite: set[str]) -> tuple[Barre, str] | None:
        """Barre qui prolonge b au point n sans articulation, dans son axe ou coudée de moins de 30° ; la mieux alignée s'il y en a plusieurs."""
        ici = [(abs(float(self._axe(c) @ self._axe(b))), c, bout) for c, bout in self.bouts[n] if c.id not in suite and not c.traction_seule and not c.cable and not self._libre(c, bout, moment)]
        x = max(ici, key=lambda z: z[0], default=(0.0,))
        return x[1:] if x[0] > COUDE else None

    def _seul(self, n: str, d: np.ndarray, suite: set[str]) -> bool:
        """Bout de la pièce que rien ne retient dans cette direction : ni appui qui la bloque, ni barre autre qu'une console."""
        if (a := self.appuis.get(n)) is not None and any(abs(d[k]) >= TIENT for k, q in enumerate(("dx", "dy", "dz")) if q in a.bloques or q in a.ressorts):
            return False
        return n not in self.passent and all(b.id in suite or b.traction_seule or b.cable or self._porte_a_faux(b, bout) for b, bout in self.bouts[n])

    def _derouler(self, b: Barre, suite: set[str]) -> tuple[list[tuple[str, float, float, float]], dict[str, tuple[float, float]], float]:
        """Barres de la file posées bout à bout depuis l'origine de b : (barre, début, fin, sens), signes de leurs axes, plus grand coude."""
        L = self.m.longueur(b)
        mor, signes, coude, reste = [(b.id, 0.0, L, 1.0)], {b.id: (1.0, 1.0)}, 1.0, set(suite) - {b.id}
        for n, x, cote in ((b.i, 0.0, -1.0), (b.j, L, 1.0)):
            avant = b
            while (c := next((c for c, _ in self.bouts[n] if c.id in reste), None)) is not None:
                reste.discard(c.id)
                lg, R0, R = self.m.longueur(c), self._local(avant), self._local(c)
                sens = cote if c.i == n else -cote
                mor.append((c.id, *sorted((x, x + cote * lg)), sens))
                signes[c.id] = tuple(s * math.copysign(1.0, float(R[k] @ R0[k])) for s, k in zip(signes[avant.id], (1, 2), strict=True))
                coude = min(coude, abs(float(self._axe(c) @ self._axe(avant))))
                n, x, avant = c.j if c.i == n else c.i, x + cote * lg, c
        return sorted(mor, key=lambda z: z[1]), signes, math.degrees(math.acos(min(1.0, coude)))

    def extremites(self, t: Troncon) -> tuple[str, str]:
        """Bouts de la file entière de barres qui se prolongent sans articulation au-delà du tronçon, tenus ou non."""
        r, suite = [], {i for i, *_ in t.morceaux}
        for n, (i, *_) in zip(t.points, (t.morceaux[0], t.morceaux[-1]), strict=True):
            b = self._par_id[i]
            while (s := self._suivante(b, n, None, "My", suite) or self._suivante(b, n, None, "Mz", suite)) is not None:
                b = s[0]
                suite.add(b.id)
                n = b.j if s[1] == "i" else b.i
            r.append(n)
        return tuple(r)

    def chercher(self, b: Barre) -> Piece:
        if not self._pret:
            self._preparer()
        R, L = self._local(b), self.m.longueur(b)
        r = {}
        for moment, d in (("My", R[2]), ("Mz", R[1])):
            self._ref = self.raideur(b, d)
            tr, suite = self.troncons(b, moment, d)
            x0, x1, _, n0, n1 = max(tr, key=lambda t: t[1] - t[0]) if tr else (0.0, L, False, b.i, b.j)
            if x1 - x0 <= L * (1 + 1e-9):  # la barre a ses propres points tenus : sa longueur entière est gardée
                x0, x1, n0, n1, suite = 0.0, L, b.i, b.j, {b.id}
            suppose = lambda n, d=d: self._plan and abs(d[1]) > 0.9 and (n in self.appuis or len(self.bouts[n]) > 1)  # noqa: E731  # analyse plane : un appui et un nœud sont supposés tenus hors du plan
            libre = "debut" if not suppose(n0) and self._seul(n0, d, suite) else "fin" if not suppose(n1) and self._seul(n1, d, suite) else ""
            mor, signes, coude = self._derouler(b, suite)
            r[moment] = Troncon(x0, x1, (n0, n1), libre, [z for z in mor if z[2] > x0 + 1e-6 and z[1] < x1 - 1e-6], signes, coude)
        return Piece(r["My"], r["Mz"], self._plan)

    def homogene(self, b: Barre, t: Troncon) -> bool:
        """Même profilé, même nuance et mêmes axes d'une barre à la suivante, au sens et au coude près : les efforts peuvent être mis bout à bout."""
        file = [self._par_id[i] for i, *_ in t.morceaux]
        return all(c.profil == b.profil and c.materiau == b.materiau for c in file) and all(min(abs(float(self._local(c)[k] @ self._local(a)[k])) for k in (1, 2)) > min(0.999, math.cos(math.radians(t.coude)) - 1e-6) for a, c in itertools.pairwise(file))

    def assembler(self, b: Barre, t: Troncon, efforts) -> tuple:
        """(x en mm depuis le début du tronçon, N, Vy, Vz, Mt, My, Mz) dans les axes de b. efforts(barre) : efforts de vérification de ce morceau, mm et N."""
        tout = []
        for i, t0, t1, sx in t.morceaux:
            e, (sy, sz) = efforts(i), t.signes[i]
            x = (t0 - t.debut) * 1e3 + e.x if sx > 0 else (t1 - t.debut) * 1e3 - e.x
            v = np.stack([x, e.N, sx * sy * e.Vy, sx * sz * e.Vz, e.Mt, sz * e.My, sy * e.Mz])  # My tend la face z < 0, Mz la face y < 0 ; V = dM/dx
            tout.append(v if sx > 0 else v[:, ::-1])
        return tuple(np.concatenate(tout, 1))


def fleche(r, t: Troncon, source: str, axe: np.ndarray) -> float:
    """Plus grand déplacement du tronçon dans la direction axe (m) : par rapport à la corde de ses points tenus, ou du bout libre par rapport au bout tenu."""
    X, U = [], []
    for i, t0, t1, sens in t.morceaux:
        k = r._t[i]
        x, _, u = r.deformees(source, k, 11)
        s = (x + r.debut[k][:, None]).ravel()
        X.append(t0 + s if sens > 0 else t1 - s), U.append((u @ axe).ravel())
    X, U = np.concatenate(X), np.concatenate(U)
    o = np.argsort(X, kind="stable")
    X, U = X[o], U[o]
    if t.libre:
        return abs(float(U[-1] - U[0]))
    return float(np.abs(U - U[0] - (U[-1] - U[0]) * (X - X[0]) / (X[-1] - X[0])).max())
