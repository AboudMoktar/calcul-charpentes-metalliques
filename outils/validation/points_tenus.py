"""Flambement d'ensemble des points supposés tenus (structure.maintiens_reels), contre la charge critique exacte, sur des ossatures tirées au hasard.

Structures écrites par un relecteur séparé (agent d'intelligence artificielle, 02/01/2027). Cadres, étages contreventés, files de poteaux à lisses, treillis, halls. Pour chacune : le plus petit Ncr/N que le logiciel retient pour une barre, rapporté au αcr de
l'ossature entière (K + λ·Kg, quatre tronçons par barre : solveur.ChargeCritique, autre module). Au-dessus de 1, aucune barre ne verrait le flambement d'ensemble.

    python outils/validation/points_tenus.py <graine> <tirages par famille>
"""

import sys
import warnings
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).parents[2] / d) for d in ("src", "tests")]
from test_audit_0_26_0 import _ART, _B3, FX, HEA, M, P, _halle, _structure  # noqa: E402

from charpente.structure import maintiens_reels as mr  # noqa: E402
from charpente.structure.modele import Appui, Barre, ChargePoint, Combinaison  # noqa: E402
from charpente.structure.resultats import analyser  # noqa: E402
from charpente.structure.verification import verifier_modele  # noqa: E402

warnings.filterwarnings("ignore")
CAT = P | HEA
rng = np.random.default_rng(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
ch = lambda *x: x[int(rng.integers(len(x)))]  # noqa: E731


def etude(m) -> tuple[float | None, list, bool]:
    """(αcr exact, [(Ncr/N, barre, plan)] du plus petit au plus grand, des points ne sont pas fixes)."""
    m.options.charge_critique = True
    r = analyser(m, CAT, M)
    v = verifier_modele(m, r, CAT, M)
    barres, tous = mr.compressions(r, r.sources("ELU"))
    N = dict(zip(barres, tous.max(0), strict=True))
    al = [(c.valeurs[f"Ncr,{c.code[-1]}"][0] / N[b], b, c.code[-1]) for b, x in v.items() for c in x.controles if c.code in ("flambement_y", "flambement_z") and f"Ncr,{c.code[-1]}" in c.valeurs and N[b] > 1e-3]
    return r.complements["alpha_cr"]["U"], sorted(al), any("laisse se déplacer" in t for x in v.values() for t in x.reserves)


def etages(nx, ny, nz, mode):
    L, h = ch(5.,6.,8.), ch(3.,4.,5.)
    pts = {f"N{i}{j}{k}":(i*L,j*L,k*h) for i in range(nx+1) for j in range(ny+1) for k in range(nz+1)}
    b = []; app = {}; nd = []
    pot, tr = ch("HEA200","HEB200","HEA160","IPE300"), ch("IPE300","IPE200","HEA200","IPE450")
    for i in range(nx+1):
        for j in range(ny+1):
            app[f"N{i}{j}0"] = ch(_B3+["rz"], FX) if mode != "contrevente" else _B3+["rz"]
            for k in range(nz):
                b.append((f"P{i}{j}{k}", f"N{i}{j}{k}", f"N{i}{j}{k+1}", pot, dict(angle=float(ch(0,0,90)))))
                nd.append(dict(point=f"N{i}{j}{k+1}", fz=-float(rng.uniform(5,400)), fx=float(ch(0,0,2.))))
                art = _ART if mode == "contrevente" else {}
                if i < nx: b.append((f"TX{i}{j}{k}", f"N{i}{j}{k+1}", f"N{i+1}{j}{k+1}", tr, art))
                if j < ny: b.append((f"TY{i}{j}{k}", f"N{i}{j}{k+1}", f"N{i}{j+1}{k+1}", tr, art if ny else {}))
    if mode == "contrevente":
        t = ch("CHS48.3X3.2H","CHS33.7X3H","CHS60.3X3.2H"); o = ch(dict(traction_seule=True), dict(_ART))
        for k in range(nz):
            for j in range(ny+1): b += [(f"XA{j}{k}",f"N0{j}{k}",f"N1{j}{k+1}",t,o),(f"XB{j}{k}",f"N1{j}{k}",f"N0{j}{k+1}",t,o)]
            for i in range(nx+1): b += [(f"YA{i}{k}",f"N{i}0{k}",f"N{i}1{k+1}",t,o),(f"YB{i}{k}",f"N{i}1{k}",f"N{i}0{k+1}",t,o)]
            b += [(f"HA{k}",f"N00{k+1}",f"N11{k+1}",t,o),(f"HB{k}",f"N10{k+1}",f"N01{k+1}",t,o)]
    return _structure(pts, b, app, nd)
def lisses():
    n, h, q = int(rng.integers(2,5)), ch(6.,8.,10.), int(rng.integers(2,4))
    pts, b, app, nd = {}, [], {}, []
    for i in range(n):
        for s in range(q+1): pts[f"M{i}{s}"] = (0, 6.*i, h*s/q)
        for s in range(q):
            b.append((f"P{i}{s}", f"M{i}{s}", f"M{i}{s+1}", ch("HEA200","IPE300")if s==0 and i==0 else "HEA200"))
            if i: b.append((f"L{i}{s}", f"M{i-1}{s+1}", f"M{i}{s+1}", ch("HEA100","CHS60.3X3.2H"), _ART))
        app[f"M{i}0"] = ch(_B3+["rz"], FX, _B3+["rx","rz"]); app[f"M{i}{q}"] = ["dx","rz"]
        nd.append(dict(point=f"M{i}{q}", fz=-float(rng.uniform(50,500))))
    t, o = ch("CHS48.3X3.2H","CHS26.9X3.2H"), ch(dict(traction_seule=True), dict(_ART))
    if ch(0,1): b += [("X1","M00",f"M1{q}",t,o),("X2","M10",f"M0{q}",t,o)]
    else:
        for s in range(q): b += [(f"X1{s}",f"M0{s}",f"M1{s+1}",t,o)]
    return _structure(pts, b, app, nd)
def treillis():
    n, h, L = int(rng.integers(4,9)), ch(1.,1.5,2.), ch(1.5,2.,2.5)
    pts = {f"S{i}":(i*L,0,h) for i in range(n+1)} | {f"I{i}":(i*L,0,0) for i in range(n+1)}
    m, d = ch("HEA100","HEA120","CHS88.9X4H","HEA160"), ch("CHS48.3X3.2H","CHS42.4X3.2H","CHS60.3X3.2H")
    b = [(f"MS{i}",f"S{i}",f"S{i+1}",m) for i in range(n)]+[(f"MI{i}",f"I{i}",f"I{i+1}",m) for i in range(n)]
    b += [(f"V{i}",f"S{i}",f"I{i}",d,ch(_ART,{})) for i in range(n+1)] + [(f"D{i}",f"S{i}",f"I{i+1}",d,_ART) if i < n/2 else (f"D{i}",f"I{i}",f"S{i+1}",d,_ART) for i in range(n)]
    app = {"S0":_B3+["rx","rz"], f"S{n}":["dy","dz","rx"]}
    app["I0"] = ["dy"]; app[f"I{n}"]=["dy"]
    nd = [dict(point=f"S{i}", fz=-float(rng.uniform(5,40))) for i in range(1,n)]
    mo = _structure(pts, b, app, nd)
    for i in range(1,n):
        if ch(0,1,1): mo.appuis.append(Appui(point=f"S{i}", ressorts={"dy": float(10**rng.uniform(0,4))}))
    return mo
def halle():
    m = _halle([3,3] if ch(0,1) else [3,3,3], he=ch(5.,7.))
    k = max(int(p.id[1:]) for p in m.points if p.id[0]=="A")
    pot, tr = ch("HEA200","IPE300","HEA160"), ch("IPE300","IPE200","IPE360")
    for b in m.barres:
        if b.nature == "Poteau": b.profil = pot
        elif b.nature != "Panne": b.profil = tr
        else: b.relache_i = b.relache_j = ["My","Mz"]
    t = ch("CHS48.3X3.2H","CHS33.7X3H")
    art = ch(dict(traction_seule=True), dict(_ART))
    for s, (u, v) in enumerate((("A","B"),("D","C"),("B","F"),("C","F"))):
        m.barres += [Barre(id=f"X{s}a", i=f"{u}0", j=f"{v}1", profil=t, materiau="S235", **art), Barre(id=f"X{s}b", i=f"{u}1", j=f"{v}0", profil=t, materiau="S235", **art)]
    for p in m.points:
        if p.id[0] in "AD" : m.appuis.append(Appui(point=p.id, bloques=ch(_B3+["rz"], FX) if 0 else _B3+["rz"]))
    for p in m.points:
        if p.id[0] in "BCF": m.charges_points.append(ChargePoint(cas="G", point=p.id, fz=-float(rng.uniform(20,250))))
    m.combinaisons=[Combinaison(id="U", facteurs={"G": 1.0}, origine="Essai"), Combinaison(id="S", type="ELS", facteurs={"G": 1.0}, origine="Essai")]
    return m
genres = {"cadre": lambda: etages(ch(1,2), ch(0,1), ch(1,2,3), "cadre") , "contrevente": lambda: etages(ch(1,2), ch(1,2), ch(1,2,3), "contrevente"), "lisses": lisses, "treillis": treillis, "halle": halle}
def force0(m):
    # etages plans (ny = 0) : tenus hors du plan en tete
    ys = {p.y for p in m.points}
    if len(ys) == 1 and not any(a.bloques == ["dy"] for a in m.appuis):
        for p in m.points:
            if p.z > 0 and not any(a.point == p.id for a in m.appuis): m.appuis.append(Appui(point=p.id, bloques=["dy"]))
    return m


if __name__ == "__main__":
    n, souples, fixes = int(sys.argv[2]) if len(sys.argv) > 2 else 20, [], []
    for nom, faire in genres.items():
        q = []
        for _ in range(n):
            a, al, souple = etude(force0(faire()))
            if a and al and a < 10:
                q.append(al[0][0] / a)
                (souples if souple else fixes).append((q[-1], round(a, 2)))
        print(f"{nom} : {len(q)} ossatures où αcr < 10 ; Ncr/N retenu rapporté à αcr : {min(q):.3f} au plus bas, {np.median(q):.3f} médian, {max(q):.3f} au plus haut", flush=True)
    print(f"{len(souples)} ossatures dont des points ne sont pas fixes : au plus haut {max(souples, default=(0, 0))} (rapport, αcr) ; {sum(x > 1.01 for x, _ in souples)} au-dessus de 1,01")
    print(f"{len(fixes)} ossatures dites à points fixes (5.2.1) : au plus haut {max(fixes, default=(0, 0))} ; {sum(x > 1.01 for x, _ in fixes)} au-dessus de 1,01")
    sys.exit(max(souples, default=(0, 0))[0] > 1.1)
