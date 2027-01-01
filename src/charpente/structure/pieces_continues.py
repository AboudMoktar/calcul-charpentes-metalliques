"""Pièces saisies en plusieurs barres : longueur réelle entre points tenus, et efforts mis bout à bout.

Une longueur de flambement laissée vide valait la longueur de la barre saisie. Un poteau coupé en deux pour y poser une charge flambait alors sur une moitié. Ici, la pièce est suivie au-delà du nœud tant que rien ne l'y tient.

Un point tient la pièce dans une direction s'il porte : un appui qui bloque cette direction ; une autre barre qui la reprend dans son axe (60° au plus) ; ou une autre barre au moins aussi raide que la pièce en flexion
dans cette direction, comme un arbalétrier sous une panne. Une barre en traction seule et une console ne tiennent rien. Dans une analyse plane, rien n'est connu hors du plan : tout nœud où arrive une autre barre y est supposé tenu, et c'est dit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..domaine.unites import convertir
from .analytique import axes_locaux
from .imperfections import DefautEnArc
from .modele import Barre


@dataclass
class Troncon:
    """Partie de la pièce entre deux points tenus dans une direction. Abscisses en m depuis l'origine de la barre vérifiée, le long d'elle."""

    debut: float
    fin: float
    points: tuple[str, str]
    libre: str = ""  # « debut » ou « fin » : ce bout ne tient à rien
    morceaux: list[tuple[str, float, float, float]] = field(default_factory=list)  # (barre, début, fin, sens par rapport à la barre vérifiée)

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
        u = self._axe_ref
        autres = [b for b in autres if abs(float(self._axe(b) @ u)) < 0.9998]
        if self._plan and abs(d[1]) > 0.9:
            return bool(autres)
        return any(self.raideur(b, d) >= self._ref * (1 - 1e-9) for b in autres)

    def _seul(self, n: str) -> bool:
        return n not in self.appuis and len(self.bouts[n]) == 1 and n not in self.passent

    def chercher(self, b: Barre) -> Piece:
        if not self._pret:
            self._preparer()
        R, L = self._local(b), self.m.longueur(b)
        self._axe_ref = self._axe(b)
        r = {}
        for moment, d in (("My", R[2]), ("Mz", R[1])):
            self._ref = self.raideur(b, d)
            tr, suite = self.troncons(b, moment, d)
            x0, x1, _, n0, n1 = max(tr, key=lambda t: t[1] - t[0]) if tr else (0.0, L, False, b.i, b.j)
            if x1 - x0 <= L * (1 + 1e-9):  # la barre a ses propres points tenus : sa longueur entière est gardée
                x0, x1, n0, n1, suite = 0.0, L, b.i, b.j, {b.id}
            libre = "debut" if self._seul(n0) else "fin" if self._seul(n1) else ""
            mor = []
            for i in suite:
                c = b if i == b.id else self._par_id[i]
                t = sorted(float(np.subtract(self.m.point(p).xyz, self.m.point(b.i).xyz) @ self._axe(b)) for p in (c.i, c.j))
                if t[1] > x0 + 1e-6 and t[0] < x1 - 1e-6:
                    mor.append((i, *t, 1.0 if float(self._axe(c) @ self._axe(b)) > 0 else -1.0))
            r[moment] = Troncon(x0, x1, (n0, n1), libre, sorted(mor, key=lambda z: z[1]))
        return Piece(r["My"], r["Mz"], self._plan)

    def homogene(self, b: Barre, t: Troncon) -> bool:
        """Même profilé, même nuance et mêmes axes, au sens près : les efforts peuvent être mis bout à bout."""
        R = self._local(b)
        return all(c.profil == b.profil and c.materiau == b.materiau and min(abs(float(self._local(c)[k] @ R[k])) for k in (1, 2)) > 0.999 for c in (self._par_id[i] for i, *_ in t.morceaux))

    def assembler(self, b: Barre, t: Troncon, efforts) -> tuple:
        """(x en mm depuis le début du tronçon, N, Vy, Vz, Mt, My, Mz) dans les axes de b. efforts(barre) : efforts de vérification de ce morceau, mm et N."""
        R, tout = self._local(b), []
        for i, t0, t1, sx in t.morceaux:
            e, c = efforts(i), self._par_id[i]
            sy, sz = (math.copysign(1.0, float(self._local(c)[k] @ R[k])) for k in (1, 2))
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
