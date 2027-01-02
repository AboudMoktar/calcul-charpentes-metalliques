"""Actions sur le bâtiment généré : permanentes, entretien, plancher, neige, vent, pont roulant. Tout passe par les pannes, les lisses et les solives.

Vent et neige : normes.ec1_climat, valeurs recommandées. Pignons, plusieurs nefs, un ou deux versants, face ouverte dominante et frottement sont traités.
"""

from __future__ import annotations

import math

from .. import __version__
from ..domaine.erreurs import DonneesInvalides
from ..normes import ec1_climat as ec1
from ..structure.combinaisons import PONT, TOITS
from ..structure.modele import CasCharge, ChargeBarre, GroupeCharges, ModeleStructure
from .batiment import Ouvrage, Panneau
from .programme import Programme

DIRECTIONS = ("+X", "-X", "+Y", "-Y")


def _fr(x: float, k: int = 2) -> str:
    return f"{x:.{k}f}".replace(".", ",")


class _Charges:
    def __init__(self, o: Ouvrage):
        self.o, self.p, self.m = o, o.programme, o.modele.model_copy(deep=True)
        self.b = {b.id: b for b in self.m.barres}
        self.P = {q.id: q.xyz for q in self.m.points}
        self.charges: list[ChargeBarre] = []
        self.notes: list[str] = []
        X = sorted({t.x for t in o.toit})
        mil = [X[0], *((a + b) / 2 for a, b in zip(X, X[1:], strict=False)), X[-1]]
        self.bande = {x: (mil[k], mil[k + 1]) for k, x in enumerate(X)}
        self.versants = self.p.versants()

    def cas(self, id_, nom, nature, origine, categorie="", **k) -> str:
        self.m.cas.append(CasCharge(id=id_, nom=nom, nature=nature, origine=origine, categorie=categorie, genere=__version__, **k))
        return id_

    def repartie(self, cas, barre, d, q1, q2=None, a=0.0, b=None):
        """q1, q2 par mètre de barre, aux abscisses a, b, dans son sens i → j."""
        if abs(q1) < 1e-9 and abs(q2 if q2 is not None else q1) < 1e-9:
            return
        L = math.dist(self.P[self.b[barre].i], self.P[self.b[barre].j])
        if (b if b is not None else L) - a < 1e-6:
            return
        q2 = None if q2 is None or abs(q2 - q1) < 1e-9 else round(q2, 6)
        self.charges.append(ChargeBarre(source="Conception", cas=cas, barre=barre, direction=d, q1=round(q1, 6), q2=q2, a=round(a, 6), b=None if b is None or b > L - 1e-6 else round(b, 6)))

    def _le_long(self, cas, barre, axe, morceaux, vecteur):
        """morceaux : (t0, t1, q(t0), q(t1)), charges par mètre de la coordonnée globale `axe`."""
        i, j = self.P[self.b[barre].i], self.P[self.b[barre].j]
        s = 1 if j[axe] > i[axe] else -1
        k = math.dist(i, j) / abs(j[axe] - i[axe])
        for t0, t1, a, b in morceaux:
            u, v = (t0 - i[axe]) * k * s, (t1 - i[axe]) * k * s
            if u > v:
                u, v, a, b = v, u, b, a
            for d, c in zip("xyz", vecteur, strict=True):
                if abs(c) > 1e-12:
                    self.repartie(cas, barre, d, a * c / k, b * c / k, max(0.0, u), v)

    # -- toiture

    def toiture(self, cas, champ, normale=True, horizontal=False):
        """champ(k, x0, x1) → liste de (y0, y1, ∫ p dx) sur le versant k. Pression vers l'intérieur, ou verticale vers le bas.

        horizontal : charge par m² horizontal (neige) ; sinon par m² de versant."""
        for t in self.o.toit:
            b0, b1 = self.bande[t.x]
            for k, (xa, xb, za, zb) in enumerate(self.versants):
                u, v = max(b0, xa), min(b1, xb)
                if v - u < 1e-6:
                    continue
                pente = (zb - za) / (xb - xa)
                c = 1.0 if horizontal else math.hypot(1, pente)
                n = (pente / math.hypot(1, pente), 0.0, -1 / math.hypot(1, pente)) if normale else (0.0, 0.0, -1.0)
                m = [(max(y0, t.y0), min(y1, t.y1), q * c, q * c) for y0, y1, q in champ(k, u, v) if min(y1, t.y1) - max(y0, t.y0) > 1e-6]
                self._le_long(cas, t.barre, 1, m, n)

    # -- façades

    def _haut(self, f: Panneau, s: float) -> float:
        if f.face in ("avant", "arriere"):
            return self.p.cote_toit(min(max(s, 0.0), self.p.largeur))
        return self.p.cote_toit(0.0 if f.face == "gauche" else self.p.largeur)

    def facade(self, cas, face, pression, vertical=False):
        """pression(s) → p par m², constante entre les abscisses rendues par pression(None). Positive vers l'intérieur ; vertical : vers le bas."""
        dedans = {"gauche": (1, 0, 0), "droite": (-1, 0, 0), "avant": (0, 1, 0), "arriere": (0, -1, 0)}[face]
        axe = 1 if face in ("gauche", "droite") else 0
        coupures = pression(None)
        for f in self.o.facades:
            if f.face != face:
                continue
            z = [lambda s, n=n, f=f: n[0] + (n[1] - n[0]) * (s - f.s0) / (f.s1 - f.s0) for n in f.niveaux]
            bas = f.ouverture.hauteur if f.ouverture else 0.0
            g = sorted({f.s0, f.s1, *(c for c in coupures if f.s0 < c < f.s1), *(x for x in self.p.faitages() if axe == 0 and f.s0 < x < f.s1)})
            for a, b in zip(g, g[1:], strict=False):
                q = pression((a + b) / 2)
                for i, (_, _, barre) in enumerate(f.niveaux):
                    h = [max(0.0, ((z[i](s) + z[i + 1](s)) / 2 if i + 1 < len(z) else self._haut(f, s)) - ((z[i - 1](s) + z[i](s)) / 2 if i else bas)) for s in (a + 1e-9, b - 1e-9)]
                    if vertical:
                        self._le_long(cas, barre, axe, [(a, b, q * h[0], q * h[1])], (0, 0, -1))
                    else:
                        self._le_long(cas, barre, axe, [(a, b, q * h[0], q * h[1])], dedans)
                if f.ouverture and f.jambages:  # le vantail s'appuie sur ses jambages
                    w = (f.s1 - f.s0) / 2
                    for x, barre in zip((f.s0, f.s1), f.jambages, strict=True):
                        r = pression(x + (1e-3 if x == f.s0 else -1e-3)) * w * (b - a) / (f.s1 - f.s0)
                        if vertical:
                            continue
                        for d, c in zip("xyz", dedans, strict=True):
                            self.repartie(cas, barre, d, r * c)


def permanentes(c: _Charges) -> None:
    p = c.p
    c.cas("G", "Poids propre, couverture, bardage" + (", équipements" if p.equipements else "") + (", plancher" if p.mezzanines else ""), "Permanente", p.origine_charges or "Poids propre du catalogue", poids_propre=True)
    q = p.couverture + p.equipements
    if q:
        c.toiture("G", lambda k, a, b: [(-1e9, 1e9, q * (b - a))], normale=False)
    if p.bardage:
        for f in ("gauche", "droite", "avant", "arriere"):
            c.facade("G", f, lambda s: [] if s is None else p.bardage, vertical=True)
    if p.entretien:
        c.cas("QH", "Entretien de la toiture", "Exploitation", p.origine_charges, TOITS)
        c.toiture("QH", lambda k, a, b: [(-1e9, 1e9, p.entretien * (b - a))], normale=False, horizontal=True)
    for i, mz in enumerate(p.mezzanines):
        s = f"QP{i + 1}"
        c.cas(s, f"Exploitation du plancher {i + 1}", "Exploitation", mz.origine, mz.categorie)
        for barre, _, _, w, k in c.o.solives:
            if k == i:
                c.repartie("G", barre, "z", -mz.permanente * w)
                c.repartie(s, barre, "z", -mz.exploitation * w)


def neige(c: _Charges) -> None:
    p = c.p
    if not p.sk:
        return
    cat = "Neige, altitude > 1000 m" if p.altitude_haute else "Neige, altitude ≤ 1000 m"
    mu, s = ec1.mu1(p.angle, p.retenue_neige), p.sk * p.annexe.v("ce") * p.annexe.v("ct")
    o = f"{ec1.NORME_NEIGE}, 5.3 ; sk = {_fr(p.sk)} kN/m² ({p.origine_site})"
    jeux = [("Neige sans accumulation", lambda k, a, b: mu * (b - a))]
    n = len(c.versants)
    if n == 2 and p.angle > 0.1:
        for nom, f in (("gauche", (1, 0.5)), ("droit", (0.5, 1))):
            jeux.append((f"Neige redistribuée, versant {nom} chargé", lambda k, a, b, f=f: mu * f[k] * (b - a)))
    elif n > 2:
        m2 = ec1.mu2(p.angle)

        def noue(k, a, b):
            xa, xb, za, zb = c.versants[k]
            if (k == 0 and zb > za) or (k == n - 1 and zb < za):
                return mu * (b - a)
            g = lambda x: mu + (m2 - mu) * ((xb - x) if zb > za else (x - xa)) / (xb - xa)  # noqa: E731 — μ1 au faîtage, μ2 dans la noue
            return (g(a) + g(b)) / 2 * (b - a)

        jeux.append(("Neige accumulée dans les noues", noue))
        c.notes.append(f"Neige : μ2 = {_fr(m2)} dans les noues (5.3.4, cas (ii)).")
    for i, (nom, g) in enumerate(jeux, 1):
        c.cas(f"N{i}", nom, "Neige", o, cat)
        c.toiture(f"N{i}", lambda k, a, b, g=g: [(-1e9, 1e9, g(k, a, b) * s)], normale=False, horizontal=True)
    c.notes.append(f"Neige : μ1 = {_fr(mu)}, charge de {_fr(mu * s, 3)} kN/m² horizontal, Ce = {_fr(p.annexe.v('ce'))}, Ct = {_fr(p.annexe.v('ct'))}. Acrotères, obstacles et neige exceptionnelle non traités.")


def _zones_x(c: _Charges, sens: int, e: float) -> list[tuple[int, float, float, str]]:
    """Vent selon X : (versant, x0, x1, zone) ; les zones F et G occupent la même bande et se distinguent selon Y."""
    r, V = [], c.versants
    ordre = list(range(len(V)))[::sens]
    un = c.p.toiture in ("monopente", "terrasse")
    if c.p.angle < 5 and not un:  # moins de 5° : toiture-terrasse (7.2.3), zones comptées depuis la rive au vent de l'ensemble
        g, d = min(v[0] for v in V), max(v[1] for v in V)
        bandes = [(0.0, min(e / 10, d - g), "FG"), (min(e / 10, d - g), min(e / 2, d - g), "H"), (min(e / 2, d - g), d - g, "I")]
        for k, v in enumerate(V):
            for a, b, z in bandes:
                x0, x1 = (g + a, g + b) if sens > 0 else (d - b, d - a)
                r.append((k, max(x0, v[0]), min(x1, v[1]), z))
        return [z for z in r if z[2] - z[1] > 1e-9]
    tranche = lambda k, a, b: (k, *sorted((V[k][0] + a, V[k][0] + b) if sens > 0 else (V[k][1] - a, V[k][1] - b)))  # noqa: E731 — distances comptées depuis le bord au vent
    for rang, k in enumerate(ordre):
        L = V[k][1] - V[k][0]
        t = min(e / 10, L)
        monte = (V[k][3] > V[k][2]) == (sens > 0)
        if un:
            r.append((*tranche(k, 0, t), "FG"))
            if c.p.toiture == "terrasse" or c.p.angle < 5:
                u = min(e / 2, L)
                r += [(*tranche(k, t, u), "H"), (*tranche(k, u, L), "I")]
            else:
                r.append((*tranche(k, t, L), "H"))
        elif monte:
            r += [(*tranche(k, 0, t), "FG"), (*tranche(k, t, L), "H")] if rang == 0 else [(*tranche(k, 0, L), "H")]
        elif rang == 1:
            r += [(*tranche(k, 0, t), "J"), (*tranche(k, t, L), "I")]
        else:
            r.append((*tranche(k, 0, L), "I"))
    return [z for z in r if z[2] - z[1] > 1e-9]


def vent(c: _Charges, complet: bool = False) -> None:
    """complet : tous les jeux de coefficients de la norme. Sinon, pour chaque direction, le plus soulevant et le plus appuyant."""
    p = c.p
    if not p.vb:
        return
    H, D, L = p.faite, p.largeur, p.longueur
    q = ec1.pression(p.vb, p.terrain, H, p.annexe.v("rho"), p.c0, p.annexe.v("kl"))
    qp, al = q.qp, p.angle
    o = f"{ec1.NORME_VENT}, 7.2 ; vb = {_fr(p.vb, 1)} m/s ({p.origine_site}), terrain {p.terrain.split(' ')[0]}, qp = {_fr(qp, 3)} kN/m²"
    c.notes.append(f"Vent : qp({_fr(q.z, 1)} m) = {_fr(qp, 3)} kN/m², vm = {_fr(q.vm, 1)} m/s, Iv = {_fr(q.Iv, 3)}, cscd = 1.")
    if H >= 15:
        c.notes.append("Hauteur de 15 m ou plus : le coefficient structural cscd = 1 est à justifier (EN 1991-1-4, section 6).")
    plat = p.toiture == "terrasse" or al < 5
    num = 0
    for dr in DIRECTIONS:
        enx, sens = dr[1] == "X", 1 if dr[0] == "+" else -1
        e = min(L if enx else D, 2 * H)
        mu = ec1.murs(H, D if enx else L)
        # façades : au vent, sous le vent, parallèles
        nom = {"+X": ("gauche", "droite"), "-X": ("droite", "gauche"), "+Y": ("avant", "arriere"), "-Y": ("arriere", "avant")}[dr]
        cotes = ("avant", "arriere") if enx else ("gauche", "droite")
        P0 = D if enx else L
        bords = [e / 5, e] if sens > 0 else [P0 - e / 5, P0 - e]

        def zone(s, bords=bords, sens=sens):
            u = s * sens
            return "A" if u < bords[0] * sens else "B" if u < bords[1] * sens else "C"

        # toiture
        if enx:
            Z = _zones_x(c, sens, e)
            if plat:
                jeux = ec1.versants_0(0)
            elif p.toiture == "monopente":
                jeux = ec1.mono_0(al) if sens > 0 else ec1.mono_180(al)
            else:
                jeux = ec1.versants_0(al)
            qy = min(e / 4, L / 2)

            def champ(k, a, b, jeu, ci, Z=Z, qy=qy):
                r = {}
                for i, x0, x1, z in Z:
                    w = min(b, x1) - max(a, x0)
                    if i != k or w <= 1e-9:
                        continue
                    for y0, y1, zz in ((0, qy, "F"), (qy, L - qy, "G"), (L - qy, L, "F")):
                        r[(y0, y1)] = r.get((y0, y1), 0.0) + (jeu[zz if z == "FG" else z] - ci) * qp * w
                return [(y0, y1, v) for (y0, y1), v in r.items() if y1 - y0 > 1e-9]
        else:
            jeux = ec1.versants_0(0) if plat else ec1.mono_90(al) if p.toiture == "monopente" else ec1.versants_90(al)
            qx = min(e / 4, D / 2)

            def champ(k, a, b, jeu, ci, e=e, sens=sens, qx=qx):
                r = []
                for u, v, z in ((0, e / 10, "FG"), (e / 10, e / 2, "H"), (e / 2, L, "I")):
                    u, v = min(u, L), min(v, L)
                    if v - u < 1e-9:
                        continue
                    y0, y1 = (u, v) if sens > 0 else (L - v, L - u)
                    if z != "FG":
                        r.append((y0, y1, (jeu[z] - ci) * qp * (b - a)))
                        continue
                    fg = max(0, min(b, qx) - a) if a < qx else 0.0
                    fd = max(0, b - max(a, D - qx)) if b > D - qx else 0.0
                    jb, jh = jeu.get("F", jeu.get("Fb")), jeu.get("F", jeu.get("Fh"))  # monopente : égout bas à gauche
                    r.append((y0, y1, (jb * fg + jh * fd + jeu["G"] * (b - a - fg - fd) - ci * (b - a)) * qp))
                return r

        # pression intérieure
        if p.face_ouverte:
            f = p.face_ouverte
            ext = [mu["D"]] if f == nom[0] else [mu["E"]] if f == nom[1] else [mu["A"], mu["C"]]
            ints = sorted({round(ec1.cpi_dominante(v, p.rapport_ouvertures), 4) for v in ext})
        else:
            ints = sorted(set(p.cpi))
        paires = [(j, ci) for j in jeux for ci in ints]
        if not complet and len(paires) > 2:
            force = lambda t: sum(sum(v for *_, v in champ(k, V[0], V[1], *t)) if enx else sum((y1 - y0) * v for y0, y1, v in champ(k, V[0], V[1], *t)) for k, V in enumerate(c.versants))  # noqa: E731, B023
            paires = list({id(t[0]) + hash(t[1]): t for t in (min(paires, key=force), max(paires, key=force))}.values())
        for jeu, ci in paires:
            num += 1
            i = c.cas(f"V{num}", f"Vent {dr}, cpi {ci:+.2f}".replace(".", ",") + (f", toiture {jeux.index(jeu) + 1}" if len(jeux) > 1 else ""), "Vent", o, "Vent")
            c.toiture(i, lambda k, a, b, jeu=jeu, ci=ci: champ(k, a, b, jeu, ci))  # noqa: B023
            c.facade(i, nom[0], lambda s, ci=ci: [] if s is None else (mu["D"] - ci) * qp)  # noqa: B023
            c.facade(i, nom[1], lambda s, ci=ci: [] if s is None else (mu["E"] - ci) * qp)  # noqa: B023
            for f in cotes:
                c.facade(i, f, lambda s, ci=ci: bords if s is None else (mu[zone(s)] - ci) * qp)  # noqa: B023
            if not enx and p.frottement:
                _frottement(c, i, sens, qp)
        c.notes.append(f"Vent {dr} : e = {_fr(e)} m ; façades D {_fr(mu['D'])}, E {_fr(mu['E'])}, A {_fr(mu['A'])}, B {_fr(mu['B'])}, C {_fr(mu['C'])} ; toiture "
                       + " ; ".join(", ".join(f"{z} {v:+.2f}".replace(".", ",") for z, v in j.items()) for j in jeux) + f" ; cpi {', '.join(_fr(v) for v in ints)}.")
    if len(p.nefs) > 1 and p.toiture == "deux_versants":
        c.notes.append("Plusieurs nefs : zones F, G et J sur la première seulement, H et I sur toutes, sans la réduction permise (7.2.7).")
    if p.frottement and D > min(2 * L, 4 * H):
        c.notes.append("Frottement du vent perpendiculaire au faîtage sur la toiture et les pignons : non compté, alors que la largeur du bâtiment le demanderait (7.5).")
    if not complet:
        c.notes.append("Vent : pour chaque direction, seuls les cas le plus soulevant et le plus appuyant sont gardés pendant la recherche. La vérification finale les reprend tous.")
    c.notes.append("Vent non traité : acrotères, débords, cpe,1 des petits éléments, tourbillons, bâtiments voisins. Le défaut de corrélation des façades n'est pas déduit, côté sûr.")


def _frottement(c: _Charges, cas: str, sens: int, qp: float) -> None:
    """7.5 : surfaces parallèles au vent, au-delà de min(2b ; 4h). Négligé si elles ne dépassent pas 4 fois les surfaces perpendiculaires (5.3(4))."""
    p = c.p
    H, D, L = p.faite, p.largeur, p.longueur
    pignon = sum((b - a) * (za + zb) / 2 for a, b, za, zb in c.versants)
    toit = sum(math.hypot(b - a, zb - za) * L for a, b, za, zb in c.versants)
    if toit + L * (p.cote_toit(0) + p.cote_toit(D)) <= 4 * 2 * pignon:
        return
    d = min(2 * D, 4 * H)
    if d >= L:
        return
    y0, y1 = (d, L) if sens > 0 else (0.0, L - d)
    q = p.frottement * qp * sens
    for t in c.o.toit:
        b0, b1 = c.bande[t.x]
        w = sum(max(0.0, min(b1, xb) - max(b0, xa)) * math.hypot(1, (zb - za) / (xb - xa)) for xa, xb, za, zb in c.versants)
        if min(y1, t.y1) - max(y0, t.y0) > 1e-6:
            u, v = max(y0, t.y0), min(y1, t.y1)
            c._le_long(cas, t.barre, 1, [(u, v, q * w, q * w)], (0, 1, 0))
    for f in c.o.facades:
        if f.face not in ("gauche", "droite") or min(y1, f.s1) - max(y0, f.s0) <= 1e-6:
            continue
        z = [v for v, _, _ in f.niveaux]
        h = c._haut(f, f.s0)
        for i, (zi, _, barre) in enumerate(f.niveaux):
            w = ((zi + z[i + 1]) / 2 if i + 1 < len(z) else h) - ((z[i - 1] + zi) / 2 if i else (f.ouverture.hauteur if f.ouverture else 0.0))
            u, v = max(y0, f.s0), min(y1, f.s1)
            c._le_long(cas, barre, 1, [(u, v, q * w, q * w)], (0, 1, 0))


def ponts(c: _Charges) -> None:
    """Positions les plus défavorables : au droit d'un portique et au milieu d'une travée, chariot de chaque côté, freinage dans les deux sens."""
    p, Y = c.p, c.p.portees
    e = p.entraxe
    num = 0
    nefs = sorted({q.nef for q in p.ponts})
    if len(nefs) > 1:  # les ponts de deux nefs peuvent charger ensemble leur file commune
        c.m.groupes_charges += [GroupeCharges(nom=f"Ponts de la nef {n}", mode="un_seul", distincte=True) for n in nefs if f"Ponts de la nef {n}" not in {g.nom for g in c.m.groupes_charges}]
    if len(p.ponts) > len(nefs):
        c.o.notes.append("Deux ponts dans une même nef : ils ne sont jamais chargés ensemble ici. Étudiez-les avec le module Équipements, qui les rapproche.")
    for k, q in enumerate(p.ponts):
        n = p.portiques - 1
        t = max(1, (n + 1) // 2)
        larg = (q.galets - 1) * q.empattement if q.galets == 2 else q.empattement
        pas = larg / max(1, q.galets - 1)
        positions = {"au milieu d'une travée": Y[t - 1] + e / 2 - larg / 2 + (pas / 4 if q.galets == 2 and pas < e / 2 else 0)}
        if n > 1:
            positions["au droit d'un portique"] = Y[t if t < n + 1 and t > 0 else 1] - larg / 2
        for ou, y0 in positions.items():
            for cote in (0, 1):
                for h in (1, -1) if q.transversal else (0,):
                    num += 1
                    i = c.cas(f"P{num}", f"Pont {k + 1} {ou}, chariot à {'gauche' if cote == 0 else 'droite'}" + (f", effort transversal {'+' if h > 0 else '-'}X" if h else ""),
                              "Exploitation", q.origine, PONT, groupe=f"Ponts de la nef {q.nef}" if len(nefs) > 1 else "")
                    for s in (0, 1):
                        for g in range(q.galets):
                            y = min(max(y0 + g * pas, 0.0), p.longueur - 1e-6)
                            tr = min(int(y // e) + 1, n)
                            b = c.o.roulement[(k, s, tr)]
                            a = round(min(max(y - Y[tr - 1], 0.0), e), 6)
                            c.charges.append(ChargeBarre(source="Conception", cas=i, barre=b, genre="ponctuelle", direction="z", q1=-(q.galet_max if s == cote else q.galet_min), a=a))
                            if h:
                                c.charges.append(ChargeBarre(source="Conception", cas=i, barre=b, genre="ponctuelle", direction="x", q1=h * q.transversal, a=a))
                        if q.longitudinal:
                            tr = min(int(max(y0, 0) // e) + 1, n)
                            c.repartie(i, c.o.roulement[(k, s, tr)], "y", q.longitudinal / e)
        c.notes.append(f"Pont {k + 1} : positions étudiées au milieu d'une travée et au droit d'un portique, une à la fois ; effort transversal égal sur les deux rails. Freinage longitudinal dans un seul sens.")


def charger(o: Ouvrage, complet: bool = False) -> tuple[ModeleStructure, list[str]]:
    """Modèle avec tous ses cas de charge. Les notes disent ce qui a été appliqué et ce qui ne l'est pas."""
    c = _Charges(o)
    permanentes(c)
    neige(c)
    vent(c, complet)
    ponts(c)
    if not c.m.cas:
        raise DonneesInvalides("Aucune charge.")
    c.m.charges_barres = [*c.m.charges_barres, *c.charges]
    return c.m, c.notes


def resultante(m: ModeleStructure, cas: str) -> tuple[float, float, float]:
    """Somme des charges d'un cas, hors poids propre (kN)."""
    P = {q.id: q.xyz for q in m.points}
    B = {b.id: b for b in m.barres}
    s = {"x": 0.0, "y": 0.0, "z": 0.0}
    for c in m.charges_barres:
        if c.cas == cas:
            L = math.dist(P[B[c.barre].i], P[B[c.barre].j])
            s[c.direction] += c.q1 if c.genre == "ponctuelle" else (c.q1 + (c.q1 if c.q2 is None else c.q2)) / 2 * ((L if c.b is None else c.b) - c.a)
    return s["x"], s["y"], s["z"]


__all__ = ["DIRECTIONS", "Programme", "charger", "resultante"]
