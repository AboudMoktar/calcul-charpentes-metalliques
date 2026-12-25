"""Caractéristiques d'une section à partir de ses seules dimensions (mm).

Repère de la section : y vers la gauche, z vers le haut, origine au centre de gravité après calcul. Congés compris.
Aire, inerties et modules viennent du contour lui-même (intégrales de Green). La torsion et le gauchissement suivent les formules usuelles, citées.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from functools import lru_cache

import numpy as np

from ..domaine.erreurs import DonneesInvalides

FORMES = {
    "I": ("Profilé en I ou H à ailes parallèles", ("h", "b", "tw", "tf", "r")),
    "IPN": ("Profilé en I à ailes inclinées à 14 %", ("h", "b", "tw", "tf", "r", "r2")),
    "U": ("Profilé en U à ailes parallèles", ("h", "b", "tw", "tf", "r")),
    "UPN": ("Profilé en U à ailes inclinées", ("h", "b", "tw", "tf", "r", "r2")),
    "L": ("Cornière", ("h", "b", "t", "r", "r2")),
    "RHS": ("Tube carré ou rectangulaire", ("h", "b", "t", "r", "ri")),
    "CHS": ("Tube rond", ("d", "t")),
    "PLAT": ("Plat ou barre pleine rectangulaire", ("h", "b")),
    "ROND": ("Rond plein", ("d",)),
    "PRS": ("Profilé reconstitué soudé en I, ailes éventuellement inégales", ("h", "b", "tf", "tw", "b2", "tf2")),
}
ARC = 24  # segments par quart de cercle


@dataclass
class Contour:
    """Contour extérieur (sens direct) et évidements (sens inverse), en mm."""

    exterieur: np.ndarray
    trous: list[np.ndarray] = field(default_factory=list)

    @property
    def boucles(self):
        return [self.exterieur, *self.trous]


def _arc(cy, cz, r, a0, a1, pas=ARC, exact=False):
    """Arc de a0 à a1 (degrés). Le rayon est corrigé pour que le polygone garde l'aire du secteur."""
    if r <= 0:
        return [(cy, cz)]
    n = max(2, int(round(abs(a1 - a0) / 90 * pas)))
    d = math.radians(abs(a1 - a0)) / n
    k = 1.0 if exact else math.sqrt(d / math.sin(d))
    t = [math.radians(a0 + (a1 - a0) * i / n) for i in range(n + 1)]
    p = [(cy + r * k * math.cos(x), cz + r * k * math.sin(x)) for x in t]
    p[0], p[-1] = (cy + r * math.cos(t[0]), cz + r * math.sin(t[0])), (cy + r * math.cos(t[-1]), cz + r * math.sin(t[-1]))
    return p


def _direct(p):
    p = np.array(p, float)
    a = np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1])
    return p if a > 0 else p[::-1]


def contour(forme: str, d: dict[str, float], pas: int = ARC, milieux: list | None = None) -> Contour:
    """`pas` : segments par quart de cercle. `milieux` : reçoit les points milieux d'arc, pour reconstruire de vrais arcs (contour_exact)."""
    verifier(forme, d)

    def arc(*z):
        q = _arc(*z, pas=pas, exact=milieux is not None)
        if milieux is not None and len(q) > 2:
            milieux.extend(q[1:-1:2])
        return q

    g = lambda k: float(d.get(k) or 0.0)  # noqa: E731
    h, b, tw, tf, r, r2, t = (g(k) for k in ("h", "b", "tw", "tf", "r", "r2", "t"))
    if forme == "I":
        q = [(b / 2, h / 2), (b / 2, h / 2 - tf), *arc(tw / 2 + r, h / 2 - tf - r, r, 90, 180)]
        q = [*q, *((y, -z) for y, z in reversed(q))]
        return Contour(_direct([*q, *((-y, -z) for y, z in q)]))
    if forme == "PRS":
        b2, tf2 = g("b2") or b, g("tf2") or tf
        q = [(b / 2, h), (b / 2, h - tf), (tw / 2, h - tf), (tw / 2, tf2), (b2 / 2, tf2), (b2 / 2, 0)]
        return Contour(_direct([*q, *((-y, z) for y, z in reversed(q))]))
    if forme in ("IPN", "UPN"):
        # tf est mesurée à b/4 du bord (I), à b/2 (U jusqu'à 300 mm) ou à (b - tw)/2 (U au-delà)
        if forme == "IPN":
            pente, y0, ref = 0.14, tw / 2, b / 4
            bord = b / 2
        else:
            pente, y0, ref = (0.08, tw, b / 2) if h <= 300 else (0.05, tw, tw + (b - tw) / 2)
            bord = b
        z_aile = lambda y: h / 2 - tf - pente * (ref - y)  # noqa: E731 — face intérieure de l'aile
        phi = math.atan(pente)
        # Congé r entre âme (y = y0) et aile inclinée ; arrondi r2 au bout de l'aile.
        cy = y0 + r
        cz = z_aile(cy) - r / math.cos(phi)
        q = [*arc(cy, cz, r, 180, 90 + math.degrees(phi))]
        cy2 = bord - r2
        cz2 = z_aile(cy2) + r2 / math.cos(phi)
        q += [*arc(cy2, cz2, r2, -90 + math.degrees(phi), 0)]
        q = [*q, (bord, h / 2)]
        if forme == "IPN":
            q = [*((y, -z) for y, z in reversed(q)), *q]
            return Contour(_direct([*q, *((-y, -z) for y, z in q)]))
        return Contour(_direct([(0, -h / 2), *((y, -z) for y, z in reversed(q)), *q, (0, h / 2)]))
    if forme == "U":
        q = [*arc(tw + r, h / 2 - tf - r, r, 180, 90), (b, h / 2 - tf), (b, h / 2)]
        return Contour(_direct([(0, -h / 2), *((y, -z) for y, z in reversed(q)), *q, (0, h / 2)]))
    if forme == "L":
        return Contour(_direct([(0, 0), (b, 0), *arc(b - r2, t - r2, r2, 0, 90), *arc(t + r, t + r, r, 270, 180), *arc(t - r2, h - r2, r2, 0, 90), (0, h)]))
    if forme == "RHS":
        def cadre(hh, bb, rr):
            return _direct([*arc(bb / 2 - rr, hh / 2 - rr, rr, 0, 90), *arc(-bb / 2 + rr, hh / 2 - rr, rr, 90, 180),
                            *arc(-bb / 2 + rr, -hh / 2 + rr, rr, 180, 270), *arc(bb / 2 - rr, -hh / 2 + rr, rr, 270, 360)])
        return Contour(cadre(h, b, r), [cadre(h - 2 * t, b - 2 * t, _ri(d))[::-1]])
    if forme == "PLAT":
        return Contour(_direct([(b / 2, h / 2), (-b / 2, h / 2), (-b / 2, -h / 2), (b / 2, -h / 2)]))
    dd = g("d")
    ext = _direct(arc(0, 0, dd / 2, 0, 360)[:-1])
    return Contour(ext, [_direct(arc(0, 0, dd / 2 - t, 0, 360)[:-1])[::-1]] if forme == "CHS" else [])


def contour_exact(forme: str, d: dict[str, float]) -> list[list[tuple]]:
    """Boucles faites de vrais segments ("L", a, b) et de vrais arcs ("A", a, milieu, b), origine au centre de gravité. Pour les solides et les plans."""
    mil: list = []
    c = contour(forme, d, 1, mil)
    cle = lambda p: (round(abs(p[0]), 6), round(abs(p[1]), 6))  # noqa: E731 — les symétries du contour ne changent que les signes
    m = {cle(p) for p in mil}
    g = centre(forme, d)
    r = []
    for q in c.boucles:
        q = [tuple(p) for p in q]
        q = [p for i, p in enumerate(q) if math.dist(p, q[i - 1]) > 1e-7]
        i0 = next(i for i, p in enumerate(q) if cle(p) not in m)
        q = q[i0:] + q[: i0 + 1]
        o, i, b = lambda p: (p[0] - g[0], p[1] - g[1]), 0, []  # noqa: E731
        while i < len(q) - 1:
            if cle(q[i + 1]) in m and i + 2 < len(q):
                b.append(("A", o(q[i]), o(q[i + 1]), o(q[i + 2])))
                i += 2
            else:
                b.append(("L", o(q[i]), o(q[i + 1])))
                i += 1
        r.append(b)
    return r


def centre(forme: str, d: dict[str, float]) -> tuple[float, float]:
    """Centre de gravité dans le repère de `contour`."""
    i = _integrales(contour(forme, d))
    return float(i[2] / i[0]), float(i[1] / i[0])


def _ri(d) -> float:
    """Rayon intérieur d'un tube : donné, sinon r - t."""
    return float(d["ri"]) if d.get("ri") is not None else max(float(d.get("r") or 0) - float(d["t"]), 0.0)


def _gauchissement_u(h, b, tw, tf, pente, ref) -> tuple[float, float]:
    """Centre de cisaillement (depuis l'axe de l'âme) et Iw d'un U, par intégration sur la ligne moyenne, épaisseur d'aile variable."""
    n, hm, bm = 400, h - tf, b - tw / 2
    y = (np.arange(n) + 0.5) * bm / n  # depuis l'axe de l'âme
    ta = tf + pente * (ref - (y + tw / 2))
    dA = ta * bm / n
    iy = 2 * (dA.sum() * hm**2 / 4) + tw * hm**3 / 12
    e = hm**2 / 2 * (dA * y).sum() / iy  # moment des flux de cisaillement
    # aire sectorielle depuis le centre de cisaillement : linéaire sur l'âme, puis sur chaque aile
    w_aile = hm / 2 * (y - e)
    zw = (np.arange(n) + 0.5) * hm / n - hm / 2
    iw = 2 * (w_aile**2 * dA).sum() + ((e * zw) ** 2).sum() * tw * hm / n
    return float(e), float(iw)


def verifier(forme: str, d: dict[str, float]) -> None:
    if forme not in FORMES:
        raise DonneesInvalides(f"Forme de section inconnue : {forme}.")
    facultatives = {"r", "ri", "r2", "b2", "tf2"}
    pb = [k for k in FORMES[forme][1] if k not in facultatives and not (d.get(k) or 0) > 0]
    if pb:
        raise DonneesInvalides("Dimension manquante ou nulle : " + ", ".join(pb) + ".")
    g = lambda k: float(d.get(k) or 0.0)  # noqa: E731
    ok = {"I": 2 * (g("tf") + g("r")) < g("h") and g("tw") + 2 * g("r") <= g("b"), "IPN": 2 * g("tf") < g("h") and g("tw") < g("b"),
          "U": 2 * (g("tf") + g("r")) < g("h") and g("tw") + g("r") < g("b"), "UPN": 2 * g("tf") < g("h") and g("tw") < g("b"),
          "L": g("t") + g("r") < min(g("h"), g("b")), "RHS": 2 * max(g("t"), g("r")) < min(g("h"), g("b")), "CHS": 2 * g("t") < g("d"),
          "PLAT": True, "ROND": True, "PRS": g("tf") + (g("tf2") or g("tf")) < g("h") and g("tw") <= min(g("b"), g("b2") or g("b"))}[forme]
    if not ok or any(v is not None and (not math.isfinite(v) or v < 0) for v in d.values()):
        raise DonneesInvalides("Dimensions incompatibles entre elles : cette section ne peut pas exister.")


def _integrales(c: Contour):
    A = Sy = Sz = Iyy = Izz = Iyz = 0.0
    for p in c.boucles:
        y, z = p[:, 0], p[:, 1]
        y1, z1 = np.roll(y, -1), np.roll(z, -1)
        k = y * z1 - y1 * z
        A += k.sum() / 2
        Sz += ((y + y1) * k).sum() / 6
        Sy += ((z + z1) * k).sum() / 6
        Iyy += ((z * z + z * z1 + z1 * z1) * k).sum() / 12
        Izz += ((y * y + y * y1 + y1 * y1) * k).sum() / 12
        Iyz += ((y * z1 + 2 * y * z + 2 * y1 * z1 + y1 * z) * k).sum() / 24
    return A, Sy, Sz, Iyy, Izz, Iyz


def _au_dessus(p: np.ndarray, axe: int, s: float) -> tuple[float, float]:
    """Aire et moment statique (autour de s) de la part de la boucle située au-delà de s : ∮ u dv et ∮ u²/2 dv, nuls le long de la coupe."""
    u, v = p[:, axe] - s, p[:, 1 - axe]
    u1, v1 = np.roll(u, -1), np.roll(v, -1)
    a, b = np.maximum(u, 0), np.maximum(u1, 0)
    ecart = np.abs(u1 - u)
    part = np.where((u >= 0) & (u1 >= 0), 1.0, np.abs(b - a) / np.where(ecart > 0, ecart, 1.0))  # part de l'arête au-delà de s
    dv = (v1 - v) * part * (1 if axe == 0 else -1)
    return float(((a + b) / 2 * dv).sum()), float(((a * a + a * b + b * b) / 6 * dv).sum())


def _plastique(c: Contour, axe: int, A: float) -> float:
    """Module plastique : axe qui partage l'aire en deux, trouvé par dichotomie."""
    lo, hi = c.exterieur[:, axe].min(), c.exterieur[:, axe].max()
    for _ in range(50):
        s = (lo + hi) / 2
        if sum(_au_dessus(p, axe, s)[0] for p in c.boucles) > A / 2:
            lo = s
        else:
            hi = s
    s = (lo + hi) / 2
    haut = sum(_au_dessus(p, axe, s)[1] for p in c.boucles)
    _, Sy, Sz, *_ = _integrales(c)
    total = (Sz if axe == 0 else Sy) - A * s
    return 2 * haut - total


@dataclass
class Caracteristiques:
    """Unités : mm et ses puissances, kg/m, m²/m."""

    A: float
    Iy: float
    Iz: float
    Iyz: float
    It: float
    Iw: float
    Wely: float
    Welz: float
    Wply: float
    Wplz: float
    iy: float
    iz: float
    Avz: float
    Avy: float
    u: float
    ys: float  # centre de gravité depuis la face arrière (U, L), 0 si symétrique
    zs: float
    e_cisaillement: float  # distance de la face extérieure de l'âme au centre de cisaillement (U), sinon 0
    Iu: float  # inerties principales
    Iv: float


def calculer(forme: str, d: dict[str, float]) -> Caracteristiques:
    """Caractéristiques d'une section. Gardées en mémoire : la conception en relit des centaines à chaque tour."""
    return replace(_calculer(forme, tuple(sorted((k, v) for k, v in d.items() if v is not None))))


@lru_cache(maxsize=4096)
def _calculer(forme: str, dims: tuple) -> Caracteristiques:
    d = dict(dims)
    c = contour(forme, d)
    g = lambda k: float(d.get(k) or 0.0)  # noqa: E731
    h, b, tw, tf, r, t, dd = (g(k) for k in ("h", "b", "tw", "tf", "r", "t", "d"))
    A, Sy, Sz, Iyy, Izz, Iyz = _integrales(c)
    yg, zg = Sz / A, Sy / A
    Iy, Iz, Iyz = Iyy - A * zg * zg, Izz - A * yg * yg, Iyz - A * yg * zg
    ext = c.exterieur
    vz, vy = max(ext[:, 1].max() - zg, zg - ext[:, 1].min()), max(ext[:, 0].max() - yg, yg - ext[:, 0].min())
    moy, ray = (Iy + Iz) / 2, math.hypot((Iy - Iz) / 2, Iyz)
    perimetre = sum(float(np.linalg.norm(np.roll(p, -1, axis=0) - p, axis=1).sum()) for p in c.boucles[:1])
    It = Iw = e = 0.0
    if forme in ("I", "IPN", "U", "UPN"):
        # Saint-Venant avec congés : El Darwish et Johnston, forme reprise par les catalogues ArcelorMittal
        D1 = ((r + tw / 2) ** 2 + (r + tf) ** 2 - r * r) / (2 * r + tf)
        if forme in ("I", "IPN"):
            al = (tw / tf) * (0.145 + 0.1 * r / tf)
            It = 2 / 3 * (b - 0.63 * tf) * tf**3 + (h - 2 * tf) * tw**3 / 3 + 2 * al * D1**4
        else:
            al = -0.0908 + 0.2621 * tw / tf + 0.1231 * r / tf - 0.0752 * tw * r / tf**2 - 0.0945 * (tw / tf) ** 2
            D3 = 2 * ((3 * r + tw + tf) - math.sqrt(2 * (2 * r + tw) * (2 * r + tf)))
            It = 2 / 3 * b * tf**3 + (h - 2 * tf) * tw**3 / 3 + 2 * al * D3**4 - 0.420 * tf**4
        if forme == "I":
            Iw = tf * b**3 / 24 * (h - tf) ** 2
        elif forme == "IPN":
            Iw = Iz * (h - tf) ** 2 / 4
        else:
            pente, ref = (0.0, 0.0) if forme == "U" else (0.08, b / 2) if h <= 300 else (0.05, tw + (b - tw) / 2)
            em, Iw = _gauchissement_u(h, b, tw, tf, pente, ref)
            e = em - tw / 2
    elif forme == "PRS":
        b2, tf2 = g("b2") or b, g("tf2") or tf
        It = (b * tf**3 * (1 - 0.63 * tf / b) + b2 * tf2**3 * (1 - 0.63 * tf2 / b2) + (h - tf - tf2) * tw**3) / 3
        i1, i2, hm = tf * b**3 / 12, tf2 * b2**3 / 12, h - (tf + tf2) / 2
        Iw = hm**2 * i1 * i2 / (i1 + i2)
    elif forme == "L":  # formule usuelle d'une cornière avec congé (El Darwish et Johnston)
        al = 0.07 + 0.076 * r / t
        D = 2 * (3 * r + 2 * t - math.sqrt(2 * (2 * r + t) ** 2))
        It = h * t**3 / 3 * (1 - 0.315 * t / h) + (b - t) * t**3 / 3 + al * D**4
    elif forme == "RHS":  # Bredt, avec la correction d'épaisseur de EN 10210-2, annexe A
        ri = _ri(d)
        rc = (r + ri) / 2
        p = 2 * ((b - t) + (h - t)) - 2 * rc * (4 - math.pi)
        Ah = (b - t) * (h - t) - rc**2 * (4 - math.pi)
        It = t**3 * p / 3 + 4 * Ah**2 * t / p
    elif forme in ("CHS", "ROND"):
        It = 2 * Iy
    elif forme == "PLAT":
        a, m = max(h, b), min(h, b)
        k = m / a
        It = a * m**3 * (1 / 3 - 0.21 * k * (1 - k**4 / 12))
    # Aires de cisaillement : EN 1993-1-1, 6.2.6(3)
    hw = h - 2 * tf
    if forme == "I" or forme == "IPN":
        Avz, Avy = max(A - 2 * b * tf + (tw + 2 * r) * tf, hw * tw), 2 * b * tf
    elif forme in ("U", "UPN"):
        Avz, Avy = A - 2 * b * tf + (tw + r) * tf, 2 * b * tf
    elif forme == "PRS":
        Avz = (h - tf - (g("tf2") or tf)) * tw
        Avy = A - Avz
    elif forme == "RHS":
        Avz, Avy = A * h / (b + h), A * b / (b + h)
    elif forme == "CHS":
        Avz = Avy = 2 * A / math.pi
    elif forme == "L":
        Avz, Avy = h * t, b * t
    else:
        Avz = Avy = A
    return Caracteristiques(
        A=A, Iy=Iy, Iz=Iz, Iyz=Iyz if forme == "L" else 0.0, It=It, Iw=Iw, Wely=Iy / vz, Welz=Iz / vy, Wply=_plastique(c, 1, A), Wplz=_plastique(c, 0, A),
        iy=math.sqrt(Iy / A), iz=math.sqrt(Iz / A), Avz=Avz, Avy=Avy, u=perimetre / 1000, ys=yg if forme in ("U", "UPN", "L") else 0.0,
        zs=zg if forme in ("L", "PRS") else 0.0, e_cisaillement=e, Iu=moy + ray, Iv=moy - ray)


def pour_catalogue(forme: str, d: dict[str, float], rho: float = 7850.0) -> dict[str, dict]:
    """Valeurs au format du catalogue. La masse linéique utilise la masse volumique de l'acier de EN 1991-1-1 (7850 kg/m³)."""
    c = calculer(forme, d)
    v = lambda x, u: {"valeur": x, "unite": u}  # noqa: E731
    r = {k: v(float(x), "mm") for k, x in d.items() if x and k in ("h", "b", "tw", "tf", "r", "ri", "r2", "t", "d", "b2", "tf2")}
    r |= {"A": v(c.A / 1e2, "cm²"), "masse": v(c.A * 1e-6 * rho, "kg/m"), "Iy": v(c.Iy / 1e4, "cm⁴"), "Iz": v(c.Iz / 1e4, "cm⁴"), "It": v(c.It / 1e4, "cm⁴"),
          "Wely": v(c.Wely / 1e3, "cm³"), "Welz": v(c.Welz / 1e3, "cm³"), "Wply": v(c.Wply / 1e3, "cm³"), "Wplz": v(c.Wplz / 1e3, "cm³"),
          "iy": v(c.iy / 10, "cm"), "iz": v(c.iz / 10, "cm"), "Avy": v(c.Avy / 1e2, "cm²"), "Avz": v(c.Avz / 1e2, "cm²"), "u": v(c.u, "m²/m")}
    if c.Iw:
        r["Iw"] = v(c.Iw / 1e6, "cm⁶")
    if forme == "L":
        r["iv"] = v(math.sqrt(c.Iv / c.A) / 10, "cm")
    return r
