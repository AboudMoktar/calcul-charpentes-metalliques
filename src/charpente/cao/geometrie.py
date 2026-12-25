"""Géométrie des courbes 2D faites de segments et d'arcs : intersections, découpe, prolongement, décalage, raccord.

Une courbe est une chaîne d'éléments. Le paramètre s = k + t désigne le point t (0 à 1) de l'élément k.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

EPS = 1e-9
TAU = 2 * math.pi


@dataclass(frozen=True)
class Seg:
    a: tuple[float, float]
    b: tuple[float, float]

    @property
    def longueur(self):
        return math.dist(self.a, self.b)

    def point(self, t):
        return self.a[0] + (self.b[0] - self.a[0]) * t, self.a[1] + (self.b[1] - self.a[1]) * t

    def param(self, p):
        dx, dy = self.b[0] - self.a[0], self.b[1] - self.a[1]
        n = dx * dx + dy * dy
        return ((p[0] - self.a[0]) * dx + (p[1] - self.a[1]) * dy) / n if n else 0.0

    def morceau(self, t0, t1):
        return Seg(self.point(t0), self.point(t1))

    def inverse(self):
        return Seg(self.b, self.a)

    def proche(self, p):
        t = min(max(self.param(p), 0.0), 1.0)
        return t, self.point(t)

    def direction(self, t=0.0):
        n = self.longueur or 1.0
        return (self.b[0] - self.a[0]) / n, (self.b[1] - self.a[1]) / n

    def decaler(self, d):
        """À gauche du sens de parcours si d > 0."""
        u = self.direction()
        n = (-u[1] * d, u[0] * d)
        return Seg((self.a[0] + n[0], self.a[1] + n[1]), (self.b[0] + n[0], self.b[1] + n[1]))


@dataclass(frozen=True)
class Arc:
    c: tuple[float, float]
    r: float
    a0: float  # rad
    da: float  # angle parcouru, signé ; ±2π : cercle entier

    @property
    def longueur(self):
        return abs(self.da) * self.r

    @property
    def a(self):
        return self.point(0.0)

    @property
    def b(self):
        return self.point(1.0)

    def point(self, t):
        x = self.a0 + self.da * t
        return self.c[0] + self.r * math.cos(x), self.c[1] + self.r * math.sin(x)

    def param(self, p):
        """Paramètre de la direction c → p ; hors de l'arc : valeur supérieure à 1."""
        x = math.atan2(p[1] - self.c[1], p[0] - self.c[0]) - self.a0
        s = math.copysign(1, self.da)
        x = (x * s) % TAU
        if TAU - x < 1e-9:
            x = 0.0
        return x / abs(self.da)

    def morceau(self, t0, t1):
        return Arc(self.c, self.r, self.a0 + self.da * t0, self.da * (t1 - t0))

    def inverse(self):
        return Arc(self.c, self.r, self.a0 + self.da, -self.da)

    def proche(self, p):
        t = self.param(p)
        if t > 1:
            t = 0.0 if math.dist(p, self.a) < math.dist(p, self.b) else 1.0
        return t, self.point(t)

    def direction(self, t=0.0):
        x, s = self.a0 + self.da * t, math.copysign(1, self.da)
        return -math.sin(x) * s, math.cos(x) * s

    def decaler(self, d):
        r = self.r - d * math.copysign(1, self.da)
        return Arc(self.c, r, self.a0, self.da) if r > EPS else None


Element = Seg | Arc


def _croix(ax, ay, bx, by):
    return ax * by - ay * bx


def intersections(e: Element, f: Element, infini=False) -> list[tuple[float, float]]:
    """Points communs. `infini` : droites et cercles entiers portant les éléments."""
    if isinstance(e, Seg) and isinstance(f, Seg):
        d1, d2 = (e.b[0] - e.a[0], e.b[1] - e.a[1]), (f.b[0] - f.a[0], f.b[1] - f.a[1])
        k = _croix(*d1, *d2)
        if abs(k) < 1e-12 * (1 + math.hypot(*d1) * math.hypot(*d2)):
            return []
        w = (f.a[0] - e.a[0], f.a[1] - e.a[1])
        t = _croix(*w, *d2) / k
        r = [e.point(t)]
    elif isinstance(e, Seg):
        u = e.direction()
        w = (e.a[0] - f.c[0], e.a[1] - f.c[1])
        b, c = u[0] * w[0] + u[1] * w[1], w[0] ** 2 + w[1] ** 2 - f.r**2
        d = b * b - c
        if d < -1e-9 * f.r**2 or e.longueur < EPS:
            return []
        q = math.sqrt(max(d, 0.0))
        r = [(e.a[0] + u[0] * x, e.a[1] + u[1] * x) for x in ({-b} if q < 1e-9 * f.r else {-b - q, -b + q})]
    elif isinstance(f, Seg):
        return intersections(f, e, infini)
    else:
        d = math.dist(e.c, f.c)
        if d < EPS or d > e.r + f.r + EPS or d < abs(e.r - f.r) - EPS:
            return []
        a = (e.r**2 - f.r**2 + d * d) / (2 * d)
        h = math.sqrt(max(e.r**2 - a * a, 0.0))
        ux, uy = (f.c[0] - e.c[0]) / d, (f.c[1] - e.c[1]) / d
        m = (e.c[0] + ux * a, e.c[1] + uy * a)
        r = [m] if h < 1e-9 * e.r else [(m[0] - uy * h, m[1] + ux * h), (m[0] + uy * h, m[1] - ux * h)]
    if infini:
        return r
    return [p for p in r if _sur(e, p) and _sur(f, p)]


def _sur(e, p) -> bool:
    return math.dist(e.proche(p)[1], p) < 1e-6 * (1 + e.longueur)


@dataclass
class Courbe:
    elements: list[Element]
    fermee: bool = False

    @property
    def n(self):
        return len(self.elements)

    def point(self, s):
        k = min(max(int(math.floor(s)), 0), self.n - 1)
        return self.elements[k].point(s - k)

    def proche(self, p) -> tuple[float, tuple[float, float], float]:
        r = []
        for k, e in enumerate(self.elements):
            t, q = e.proche(p)
            r.append((math.dist(p, q), k + t, q))
        d, s, q = min(r, key=lambda x: x[0])
        return s, q, d

    def croisements(self, autres: list[Element]) -> list[float]:
        """Paramètres, triés et distincts, des points communs avec d'autres éléments."""
        r = []
        for k, e in enumerate(self.elements):
            for f in autres:
                for p in intersections(e, f):
                    r.append(k + e.proche(p)[0])
        r.sort()
        s = []
        for x in r:
            if self.fermee and x > self.n - 1e-9:
                x = 0.0
            if not any(math.dist(self.point(x), self.point(y)) < 1e-7 for y in s):
                s.append(x)
        return sorted(s)

    def morceau(self, s0, s1) -> Courbe:
        """De s0 à s1 dans le sens de parcours ; pour une courbe fermée, s1 peut être inférieur à s0."""
        if self.fermee and s1 <= s0 + EPS:
            a, b = self._ouvert(s0, self.n), self._ouvert(0, s1)
            return Courbe(_souder([*a, *b]))
        return Courbe(self._ouvert(s0, s1))

    def _ouvert(self, s0, s1):
        r = []
        for k, e in enumerate(self.elements):
            t0, t1 = max(s0 - k, 0.0), min(s1 - k, 1.0)
            if t1 - t0 > 1e-12:
                m = e.morceau(t0, t1)
                if m.longueur > 1e-9:
                    r.append(m)
        return r

    def decalee(self, d) -> Courbe | None:
        """Courbe parallèle. À gauche du sens de parcours si d > 0."""
        es = [e.decaler(d) for e in self.elements]
        paires = [(e, o) for e, o in zip(es, self.elements, strict=True) if e is not None]
        if not paires:
            return None
        es, orig = [p[0] for p in paires], [p[1] for p in paires]
        n = len(es)
        if n == 1:
            return Courbe(es, self.fermee)
        debuts, fins = [e.a for e in es], [e.b for e in es]
        for i in range(n if self.fermee else n - 1):
            j = (i + 1) % n
            if math.dist(fins[i], debuts[j]) < 1e-9:
                continue
            c = intersections(es[i], es[j], infini=True)
            if c:
                fins[i] = debuts[j] = min(c, key=lambda p, q=orig[i].b: math.dist(p, q))
        r = []
        for e, a, b in zip(es, debuts, fins, strict=True):
            x = _recoller(e, a, b)
            if x is not None:
                r.append(x)
        return Courbe(r, self.fermee) if r else None


def _recoller(e, a, b):
    """Même élément entre deux points de son support ; None s'il s'est retourné."""
    if isinstance(e, Seg):
        s = Seg(a, b)
        u, v = e.direction(), s.direction()
        return s if s.longueur > 1e-9 and u[0] * v[0] + u[1] * v[1] > 0 else None
    a0 = math.atan2(a[1] - e.c[1], a[0] - e.c[0])
    s = math.copysign(1, e.da)
    da = ((math.atan2(b[1] - e.c[1], b[0] - e.c[0]) - a0) * s) % TAU
    return Arc(e.c, e.r, a0, da * s) if 1e-9 < da < TAU - 1e-6 else None


def _souder(es):
    """Réunit deux morceaux bout à bout du même segment ou du même cercle."""
    r = []
    for e in es:
        if r and isinstance(e, Arc) and isinstance(r[-1], Arc) and math.dist(e.c, r[-1].c) < 1e-9 and abs(e.r - r[-1].r) < 1e-9 and math.dist(r[-1].b, e.a) < 1e-6:
            r[-1] = Arc(e.c, e.r, r[-1].a0, r[-1].da + e.da)
        elif r and isinstance(e, Seg) and isinstance(r[-1], Seg) and math.dist(r[-1].b, e.a) < 1e-9 and abs(_croix(*r[-1].direction(), *e.direction())) < 1e-12:
            r[-1] = Seg(r[-1].a, e.b)
        else:
            r.append(e)
    return r


def arc_par_trois_points(a, m, b) -> Arc | None:
    d = 2 * (a[0] * (m[1] - b[1]) + m[0] * (b[1] - a[1]) + b[0] * (a[1] - m[1]))
    if abs(d) < 1e-12:
        return None
    k = [p[0] ** 2 + p[1] ** 2 for p in (a, m, b)]
    c = ((k[0] * (m[1] - b[1]) + k[1] * (b[1] - a[1]) + k[2] * (a[1] - m[1])) / d, (k[0] * (b[0] - m[0]) + k[1] * (a[0] - b[0]) + k[2] * (m[0] - a[0])) / d)
    s = 1 if d > 0 else -1
    a0 = math.atan2(a[1] - c[1], a[0] - c[0])
    da = ((math.atan2(b[1] - c[1], b[0] - c[0]) - a0) * s) % TAU
    return Arc(c, math.dist(a, c), a0, da * s)


def raccord(e: Seg, f: Seg, r: float, pe, pf) -> tuple[Seg, Seg, Arc | None] | None:
    """Raccorde deux droites par un arc de rayon r. pe, pf : points cliqués, du côté à garder. r = 0 : angle vif."""
    x = intersections(e, f, infini=True)
    if not x:
        return None
    x = x[0]

    def garder(s, p):
        """Bout gardé et direction depuis l'intersection."""
        t, tx = s.param(p), s.param(x)
        bout = s.b if t > tx else s.a
        d = math.dist(x, bout)
        return (bout, ((bout[0] - x[0]) / d, (bout[1] - x[1]) / d), d) if d > EPS else None

    ge, gf = garder(e, pe), garder(f, pf)
    if ge is None or gf is None:
        return None
    if r <= EPS:
        return Seg(ge[0], x), Seg(x, gf[0]), None
    cos = max(-1.0, min(1.0, ge[1][0] * gf[1][0] + ge[1][1] * gf[1][1]))
    demi = math.acos(cos) / 2
    if demi < 1e-6 or abs(demi - math.pi / 2) < 1e-9:
        return None
    d = r / math.tan(demi)
    if d > ge[2] + EPS or d > gf[2] + EPS:
        return None
    p, q = ((x[0] + g[1][0] * d, x[1] + g[1][1] * d) for g in (ge, gf))
    bx, by = ge[1][0] + gf[1][0], ge[1][1] + gf[1][1]
    n = math.hypot(bx, by)
    c = (x[0] + bx / n * r / math.sin(demi), x[1] + by / n * r / math.sin(demi))
    a0 = math.atan2(p[1] - c[1], p[0] - c[0])
    da = (math.atan2(q[1] - c[1], q[0] - c[0]) - a0 + math.pi) % TAU - math.pi
    return Seg(ge[0], p), Seg(q, gf[0]), Arc(c, r, a0, da)


def tangentes(p, c, r) -> list[tuple[float, float]]:
    """Points du cercle où passent les tangentes issues de p."""
    d = math.dist(p, c)
    if d <= r + EPS:
        return []
    a, b = math.atan2(p[1] - c[1], p[0] - c[0]), math.acos(r / d)
    return [(c[0] + r * math.cos(a + s * b), c[1] + r * math.sin(a + s * b)) for s in (1, -1)]
