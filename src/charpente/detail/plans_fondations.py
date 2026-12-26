"""Plans des fondations : implantation, puis coffrage et ferraillage de chaque type de semelle."""

from __future__ import annotations

import math

import numpy as np

from ..cao import metal
from ..cao.document import calque
from ..normes.ec7_fondations import HA
from ..structure.fondations import quantites
from ..structure.modele import Fondation, ModeleStructure
from .plans import Options, PlanGenere, _Feuille, _rect, files, nombre

RESERVE = "Plan de principe tiré du calcul. Recouvrements, façonnage et attentes à préciser par le bureau d'études béton."


def _coche(f: _Feuille, p, q):
    f.m.add_line(p, q, {"layer": calque(f.doc, "BOULONS")})


def plan_implantation(m: ModeleStructure, o: Options, numero: str) -> PlanGenere:
    """Semelles et fûts à leur place, cotés de file à file."""
    pts = {p.id: np.array(p.xyz) * 1000 for p in m.points}
    fs = [(f, pts[p][:2]) for f in m.fondations for p in f.points if p in pts]
    P = np.array([c for _, c in fs])
    marge = max(max(f.Bx, f.By) for f, _ in fs) * 1000
    fl, fh = metal.FORMATS[o.format]
    n = metal.echelle_pour(np.ptp(P[:, 0]) + marge, np.ptp(P[:, 1]) + marge, fl - 95, fh - 2 * metal.MARGE - metal.CARTOUCHE[1] - 55)
    g = _Feuille(o, numero, "Implantation des fondations", n)
    zx0, zy0, zx1, zy1 = g.zone
    ox, oy = (zx0 + zx1 - P[:, 0].min() - P[:, 0].max()) / 2, (zy0 + zy1 - P[:, 1].min() - P[:, 1].max()) / 2 + 9 * n
    for f, c in fs:
        s = (ox + c[0] - f.dx * 1000, oy + c[1] - f.dy * 1000)
        g.m.add_lwpolyline(_rect(s, f.Bx * 1000, f.By * 1000, 0), close=True, dxfattribs={"layer": calque(g.doc, "PROFILES")})
        g.m.add_lwpolyline(_rect((ox + c[0], oy + c[1]), f.ax * 1000, f.ay * 1000, 0), close=True, dxfattribs={"layer": calque(g.doc, "PLATINES")})
        metal.repere(g.m, (s[0] + f.Bx * 500, s[1] + f.By * 500), (s[0] + f.Bx * 500 + 4 * n, s[1] + f.By * 500 + 4 * n), f.id, n)
    fx, fy = files(m)
    fx, fy = {x: t for x, t in fx.items() if (abs(P[:, 0] - x) < 20).any()}, {y: t for y, t in fy.items() if (abs(P[:, 1] - y) < 20).any()}
    bas, ga = oy + P[:, 1].min() - marge / 2, ox + P[:, 0].min() - marge / 2
    for x, t in fx.items():
        metal.file(g.m, (ox + x, bas - 24 * n), (ox + x, oy + P[:, 1].max() + marge), t, n)
    for y, t in fy.items():
        metal.file(g.m, (ga - 24 * n, oy + y), (ox + P[:, 0].max() + marge, oy + y), t, n)
    g.chaine([ox + x for x in fx], bas - 2 * n, bas - 10 * n)
    g.chaine([oy + y for y in fy], ga - 2 * n, ga - 10 * n, vertical=True)
    lignes = []
    for f in m.fondations:
        b, a = quantites(f)
        lignes.append([f.id, len(f.points), f"{nombre(f.Bx * 1000)} x {nombre(f.By * 1000)} x {nombre(f.h * 1000)}", f"{nombre(f.ax * 1000)} x {nombre(f.ay * 1000)}" + (f" x {nombre(f.hf * 1000)}" if f.hf else ""), f"-{f.D:.2f}".replace(".", ","), f"{b * len(f.points):.2f}".replace(".", ","), f"{a * len(f.points):.0f}"])
    b, a = sum(quantites(f)[0] * len(f.points) for f in m.fondations), sum(quantites(f)[1] * len(f.points) for f in m.fondations)
    lignes.append(["Total", sum(len(f.points) for f in m.fondations), "", "", "", f"{b:.2f}".replace(".", ","), f"{a:.0f}"])
    metal.tableau(g.m, ((metal.MARGE + 4) * n, (metal.MARGE + 10 + 5 * (len(lignes) + 1)) * n), [("Type", 14), ("Nombre", 16), ("Semelle (mm)", 40), ("Fût ou platine (mm)", 36), ("Sous-face (m)", 24), ("Béton (m³)", 20), ("Acier (kg)", 20)], lignes, n, titre="Fondations")
    g.remarques.append("Sous-face comptée depuis le terrain fini. " + RESERVE)
    g.ecrire((zx0, zy0 - 3 * n), g.remarques[0], 2.2)
    return g.rendre()


def _barres(larg: float, enrobage: float, esp: float) -> np.ndarray:
    """Positions des barres d'une nappe sur la largeur, en mm : espacement au plus égal à celui du calcul."""
    u = larg - 2 * enrobage
    return np.linspace(enrobage, larg - enrobage, math.ceil(u / esp - 1e-9) + 1)


def plan_type(f: Fondation, o: Options, numero: str) -> PlanGenere:
    """Vue en plan des nappes et coupe parallèle à X, à la même échelle ; tableau des aciers."""
    Bx, By, h, hf, ax, ay, e = (v * 1000 for v in (f.Bx, f.By, f.h, f.hf, f.ax, f.ay, f.enrobage / 1000))
    fl, fh = metal.FORMATS[o.format]
    haut = By + h + hf
    n = metal.echelle_pour(Bx, haut, fl / 2 - 30, fh - 2 * metal.MARGE - metal.CARTOUCHE[1] - 100)
    g = _Feuille(o, numero, f"Fondation {f.id} : coffrage et ferraillage", n)
    zx0, zy0, zx1, zy1 = g.zone
    ox, oy = zx0 + 34 * n, zy1 - By - 22 * n
    beton, plaque, acier = calque(g.doc, "PROFILES"), calque(g.doc, "PLATINES"), calque(g.doc, "BOULONS")
    cx, cy = ox + Bx / 2 + f.dx * 1000, oy + By / 2 + f.dy * 1000
    # plan
    g.m.add_lwpolyline([(ox, oy), (ox + Bx, oy), (ox + Bx, oy + By), (ox, oy + By)], close=True, dxfattribs={"layer": beton})
    g.m.add_lwpolyline(_rect((cx, cy), ax, ay, 0), close=True, dxfattribs={"layer": plaque})
    if f.phix and f.phiy:
        for y in _barres(By, e, f.sx):
            _coche(g, (ox + e, oy + y), (ox + Bx - e, oy + y))
        for x in _barres(Bx, e, f.sy):
            _coche(g, (ox + x, oy + e), (ox + x, oy + By - e))
    g.chaine([ox, cx - ax / 2, cx + ax / 2, ox + Bx], oy, oy - 7 * n)
    g.chaine([ox, ox + Bx], oy, oy - 14 * n)
    g.chaine([oy, cy - ay / 2, cy + ay / 2, oy + By], ox, ox - 7 * n, vertical=True)
    g.chaine([oy, oy + By], ox, ox - 14 * n, vertical=True)
    g.ecrire((ox, oy + By + 5 * n), "Vue en plan, nappe inférieure", 3.5, gras=True)
    # coupe
    sx, sy = ox, oy - 32 * n - h - hf
    g.m.add_lwpolyline([(sx, sy), (sx + Bx, sy), (sx + Bx, sy + h), *([(cx + ax / 2, sy + h), (cx + ax / 2, sy + h + hf), (cx - ax / 2, sy + h + hf), (cx - ax / 2, sy + h)] if hf else []), (sx, sy + h)], close=True, dxfattribs={"layer": beton})

    def nappe(phi_l, phi_t, esp_t, bas: bool):
        """Barres parallèles à X vues en long, barres parallèles à Y vues en bout."""
        z = e + phi_l / 2 if bas else h - e - phi_l / 2
        r = 15 * phi_l if f.crochets and bas else 0
        ligne = [(sx + e, sy + z + r), (sx + e, sy + z), (sx + Bx - e, sy + z), (sx + Bx - e, sy + z + r)] if r else [(sx + e, sy + z), (sx + Bx - e, sy + z)]
        g.m.add_lwpolyline(ligne, dxfattribs={"layer": acier})
        zt = z + (phi_l + phi_t) / 2 * (1 if bas else -1)
        for x in _barres(Bx, e, esp_t):
            g.m.add_circle((sx + x, sy + zt), phi_t / 2, {"layer": acier})

    if f.phix and f.phiy:
        nappe(f.phix, f.phiy, f.sy, True)
    if f.phixs and f.phiys:
        nappe(f.phixs, f.phiys, f.sys, False)
    if hf and f.fut_n:
        c = e + f.fut_cadre + f.fut_phi / 2
        bas = e + f.phix + f.phiy + f.fut_phi / 2
        for i in range(f.fut_n // 4 + 1):
            x = cx - ax / 2 + c + i * (ax - 2 * c) / (f.fut_n // 4)
            s = -1 if i <= f.fut_n // 8 else 1
            g.m.add_lwpolyline([(x + s * 300, sy + bas), (x, sy + bas), (x, sy + h + hf - e)], dxfattribs={"layer": acier})
        for z in np.arange(h + 50, h + hf - e + 1, f.fut_esp):
            _coche(g, (cx - ax / 2 + e, sy + z), (cx + ax / 2 - e, sy + z))
    g.chaine([sy, sy + h, *([sy + h + hf] if hf else [])], sx, sx - 7 * n, vertical=True)
    g.ecrire((sx, sy - 7 * n), "Coupe parallèle à X", 3.5, gras=True)
    # nomenclature
    b, kg = quantites(f)
    lignes = []
    for nom, ph, esp, long, larg in (("Inférieure X", f.phix, f.sx, Bx, By), ("Inférieure Y", f.phiy, f.sy, By, Bx), ("Supérieure X", f.phixs, f.sxs, Bx, By), ("Supérieure Y", f.phiys, f.sys, By, Bx)):
        if ph and esp:
            xs = _barres(larg, e, esp)
            lignes.append([nom, f"{len(xs)} HA{ph}", nombre(xs[1] - xs[0]), nombre(long - 2 * e + (30 * ph if f.crochets and nom.startswith("Inf") else 0)), nombre(round(len(xs) * HA[ph] / (larg / 1000)))])
    if hf and f.fut_n:
        lignes += [["Fût, verticales", f"{f.fut_n} HA{f.fut_phi}", "", nombre(hf + h - e + 300), ""], ["Fût, cadres", f"HA{f.fut_cadre}", nombre(f.fut_esp), nombre(2 * (ax + ay - 4 * e) + 200), ""]]
    tx = ox + Bx + 24 * n
    metal.tableau(g.m, (tx, zy1 - 10 * n), [("Armature", 32), ("Barres", 24), ("Espacement (mm)", 28), ("Longueur (mm)", 26), ("mm²/m", 18)], lignes, n, titre=f"Aciers, une fondation {f.id}")
    y = zy1 - (10 + 5 * (len(lignes) + 3) + 8) * n
    for t in (f"Nombre de fondations : {len(f.points)} ({', '.join(f.points)[:70]})", f"Béton fck {nombre(f.fck)} MPa, acier fyk {nombre(f.fyk)} MPa, enrobage {nombre(e)} mm", f"Sous-face à {nombre(f.D * 1000)} mm sous le terrain fini",
              f"Une fondation : {b:.2f} m³ de béton, {kg:.1f} kg d'acier".replace(".", ","), f"Sol {f.sol} : à confirmer par le géotechnicien à l'ouverture des fouilles"):
        g.ecrire((tx, y), t, 2.5)
        y -= 5 * n
    g.remarques.append(RESERVE)
    g.ecrire((zx0, zy0 - 3 * n), RESERVE, 2.2)
    return g.rendre()


def plans_fondations(m: ModeleStructure, o: Options, premier: str = "040") -> list[PlanGenere]:
    if not m.fondations:
        return []
    k = int(premier)
    return [plan_implantation(m, o, f"{k:03d}"), *(plan_type(f, o, f"{k + i:03d}") for i, f in enumerate(m.fondations, 1))]
