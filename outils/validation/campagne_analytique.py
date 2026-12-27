"""Campagne de vérification du solveur et des résistances de base sur des solutions connues, indépendantes du logiciel.

python outils/validation/campagne_analytique.py [sortie.md]
Les tolérances sont celles fixées avant l'essai par la mission d'audit de la 0.15.1 (paragraphe 7) : résidus 0,1 %, déplacements, réactions et efforts 1 %, fréquences 2 %, résistances 2 %, reproductibilité 0,01 %.
Les formules de référence sont écrites ici en entier, sans rien emprunter au logiciel."""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[2] / "src"))
from charpente.normes import ec3_assemblages as ea
from charpente.normes import ec3_barres as ec
from charpente.structure.modele import Appui, Barre, CasCharge, ChargeBarre, ChargePoint, Combinaison, ModeleStructure, Point
from charpente.structure.resultats import analyser

E, G = 210e6, 210e6 / 2.6  # kN/m²
A, IY, IZ, IT = 53.8e-4, 8356e-8, 604e-8, 20.1e-8  # IPE 300, valeurs de catalogue
MASSE = 42.2
TOL = {"equilibre": 0.1, "deplacement": 1.0, "reaction": 1.0, "effort": 1.0, "frequence": 2.0, "resistance": 2.0, "reproductibilite": 0.01}
T6 = ("dx", "dy", "dz", "rx", "ry", "rz")


@dataclass
class Cas:
    id: str
    objectif: str
    donnees: str  # géométrie, appuis, charges
    hypotheses: str
    reference: str
    grandeur: str
    genre: str
    logiciel: float
    attendu: float
    unite: str

    @property
    def ecart(self) -> float:
        return 100 * abs(self.logiciel - self.attendu) / abs(self.attendu) if self.attendu else 100 * abs(self.logiciel)

    @property
    def verdict(self) -> str:
        return "satisfait" if self.ecart <= TOL[self.genre] else "ÉCART"


def _v(x, u):
    return {"valeur": x, "unite": u}


P = {"P": {"A": _v(A * 1e4, "cm²"), "Iy": _v(IY * 1e8, "cm⁴"), "Iz": _v(IZ * 1e8, "cm⁴"), "It": _v(IT * 1e8, "cm⁴"), "masse": _v(MASSE, "kg/m")}}
M = {"S": {"E": _v(210000, "MPa"), "G": _v(210000 / 2.6, "MPa"), "alpha": _v(1.2e-5, "1/K")}}


def modele(points, barres, appuis, cb=(), cp=(), **options):
    m = ModeleStructure(type_analyse="espace", points=[Point(id=i, x=x, y=y, z=z) for i, x, y, z in points], barres=[Barre(id=b[0], i=b[1], j=b[2], profil="P", materiau="S", **(b[3] if len(b) > 3 else {})) for b in barres],
                        appuis=[Appui(point=p, bloques=list(b)) for p, b in appuis], cas=[CasCharge(id="Q", nom="Q", nature="Autre")], charges_barres=[ChargeBarre(cas="Q", **c) for c in cb], charges_points=[ChargePoint(cas="Q", **c) for c in cp],
                        combinaisons=[Combinaison(id="C", facteurs={"Q": 1.0}, origine="campagne")])
    for k, v in options.items():
        setattr(m.options, k, v)
    return m, analyser(m, P, M)


def equilibre(m, r, source="C") -> tuple[float, float]:
    """Résidus des forces et des moments en %, recalculés à partir des charges du modèle et des seules réactions rendues. Charges réparties et ponctuelles en repère global."""
    X = {p.id: np.array(p.xyz) for p in m.points}
    F, Mo, ref = np.zeros(3), np.zeros(3), 0.0
    for c in m.charges_points:
        f = np.array([c.fx, c.fy, c.fz])
        F, Mo, ref = F + f, Mo + np.cross(X[c.point], f) + np.array([c.mx, c.my, c.mz]), ref + np.abs(f).sum()
    for c in m.charges_barres:
        b = m.barre(c.barre)
        a, d = X[b.i], X[b.j] - X[b.i]
        f = np.eye(3)["xyz".index(c.direction)] * c.q1 * np.linalg.norm(d)
        F, Mo, ref = F + f, Mo + np.cross(a + d / 2, f), ref + np.abs(f).sum()
    R = r.reactions_noeuds(source)
    F, Mo = F + R[:, :3].sum(0), Mo + (R[:, 3:] + np.cross(r.noeuds, R[:, :3])).sum(0)
    return 100 * float(np.abs(F).max()) / ref, 100 * float(np.abs(Mo).max()) / (ref * max(float(np.ptp(r.noeuds, axis=0).max()), 1e-9))


def campagne() -> list[Cas]:
    s: list[Cas] = []
    ENC, ROT, PLAN = T6, ("dx", "dy", "dz", "rx"), ("dy", "dz", "rx")
    acier = "IPE 300 (A 53,8 cm², Iy 8 356 cm⁴), E 210 000 MPa"
    rdm, un = "Résistance des matériaux", "Euler-Bernoulli, premier ordre"
    bord = lambda r, p, s_="C": r.deplacement_noeuds(s_)[r.points.index(p)]  # noqa: E731
    reac = lambda r, p, s_="C": r.reactions_noeuds(s_)[r.points.index(p)]  # noqa: E731

    def ajoute(i, *z):
        s.append(Cas(i, *z))

    # S1 console
    L, F = 4.0, 10.0
    m, r = modele([("A", 0, 0, 0), ("B", L, 0, 0)], [("b", "A", "B")], [("A", ENC)], cp=[dict(point="B", fz=-F)])
    d = f"console de {L:g} m, {acier} ; {F:g} kN au bout"
    ajoute("S1a", "Flèche d'une console", d, un, f"{rdm} : F·L³/(3·E·I)", "flèche au bout", "deplacement", -bord(r, "B")[2] * 1e3, F * L**3 / (3 * E * IY) * 1e3, "mm")
    ajoute("S1b", "Moment d'encastrement", d, un, f"{rdm} : F·L", "moment à l'appui", "reaction", abs(reac(r, "A")[4]), F * L, "kN.m")
    # S2 poutre simple
    L, q = 6.0, 12.0
    m, r = modele([("A", 0, 0, 0), ("C", L / 2, 0, 0), ("B", L, 0, 0)], [("b", "A", "B")], [("A", ROT), ("B", PLAN)], cb=[dict(barre="b", q1=-q)])
    d = f"poutre sur deux appuis de {L:g} m, {acier} ; {q:g} kN/m"
    ajoute("S2a", "Flèche sous charge répartie", d, un, f"{rdm} : 5·q·L⁴/(384·E·I)", "flèche à mi-portée", "deplacement", -bord(r, "C")[2] * 1e3, 5 * q * L**4 / (384 * E * IY) * 1e3, "mm")
    ajoute("S2b", "Moment en travée", d, un, f"{rdm} : q·L²/8", "My maximal", "effort", r.enveloppe("b", ["C"])["My"][1].valeur, q * L**2 / 8, "kN.m")
    # S3 bi-encastrée
    m, r = modele([("A", 0, 0, 0), ("B", L, 0, 0)], [("b", "A", "B")], [("A", ENC), ("B", ENC)], cb=[dict(barre="b", q1=-q)])
    ajoute("S3", "Moment d'encastrement parfait", f"poutre bi-encastrée de {L:g} m ; {q:g} kN/m", un, f"{rdm} : q·L²/12", "moment à l'appui", "reaction", abs(reac(r, "A")[4]), q * L**2 / 12, "kN.m")
    # S4 continue
    m, r = modele([("A", 0, 0, 0), ("B", L, 0, 0), ("C", 2 * L, 0, 0)], [("b", "A", "C")], [("A", ROT), ("B", PLAN), ("C", PLAN)], cb=[dict(barre="b", q1=-q)])
    ajoute("S4", "Réaction d'un appui intermédiaire", f"deux travées de {L:g} m ; {q:g} kN/m", un, "Théorème des trois moments : 1,25·q·L", "réaction centrale", "reaction", reac(r, "B")[2], 1.25 * q * L, "kN")
    # S5 portique encastré, force horizontale en tête (Kleinlogel)
    h, lp, H = 5.0, 8.0, 20.0
    k = h / lp
    m, r = modele([("A", 0, 0, 0), ("B", 0, 0, h), ("C", lp, 0, h), ("D", lp, 0, 0)], [("p1", "A", "B"), ("t", "B", "C"), ("p2", "D", "C")], [("A", ENC), ("D", ENC)], cp=[dict(point="B", fx=H)])
    d = f"portique encastré, h {h:g} m, l {lp:g} m, même profilé ; {H:g} kN en tête"
    ajoute("S5a", "Portique hyperstatique", d, un + " ; raccourcissement des barres compris dans le logiciel, négligé dans la référence", "Kleinlogel, Rahmenformeln : H·h/2·(3k+1)/(6k+1), k = h/l", "moment en pied", "reaction", abs(reac(r, "A")[4]), H * h / 2 * (3 * k + 1) / (6 * k + 1), "kN.m")
    f_, mo = equilibre(m, r)
    ajoute("S5b", "Équilibre global des forces", d, "somme refaite à partir des charges et des réactions", "0", "résidu relatif, %", "equilibre", f_ / 100, 0.0, "-")
    ajoute("S5c", "Équilibre global des moments", d, "idem, moments par rapport à l'origine", "0", "résidu relatif, %", "equilibre", mo / 100, 0.0, "-")
    # S6 treillis
    m, r = modele([("A", 0, 0, 0), ("B", 6, 0, 0), ("C", 3, 0, 4)], [(i, a, b, dict(relache_i=["My", "Mz"], relache_j=["My", "Mz"])) for i, a, b in (("ab", "A", "B"), ("ac", "A", "C"), ("bc", "B", "C"))], [("A", ("dx", "dy", "dz", "rx", "ry", "rz")), ("B", ("dy", "dz", "rx", "ry", "rz")), ("C", ("dy", "rx", "ry", "rz"))], cp=[dict(point="C", fz=-60.0)])
    ajoute("S6", "Barre de treillis", "triangle 6 × 4 m articulé ; 60 kN au sommet", "barres articulées", "Équilibre du nœud : F/2·5/4", "compression de la barre inclinée", "effort", -r.enveloppe("ac", ["C"])["N"][0].valeur, 60 / 2 * 5 / 4, "kN")
    # S7 torsion
    m, r = modele([("A", 0, 0, 0), ("B", 3, 0, 0)], [("b", "A", "B")], [("A", ENC)], cp=[dict(point="B", mx=0.5)])
    ajoute("S7", "Torsion uniforme", "console de 3 m ; 0,5 kN.m autour de son axe", "Saint-Venant, sans gauchissement", f"{rdm} : T·L/(G·It)", "rotation au bout", "deplacement", bord(r, "B")[3] * 1e3, 0.5 * 3 / (G * IT) * 1e3, "mrad")
    # S8 second ordre, console comprimée
    L, F, N = 5.0, 5.0, 600.0
    m, r = modele([("A", 0, 0, 0), ("B", 0, 0, L)], [("b", "A", "B")], [("A", ENC), ("B", ("dy", "rx", "rz"))], cp=[dict(point="B", fx=F, fz=-N)], second_ordre=True)
    a = math.sqrt(N / (E * IY))
    d = f"poteau en console de {L:g} m ; {N:g} kN en tête et {F:g} kN horizontaux"
    ajoute("S8a", "Effet P-Δ", d, "second ordre, matériau élastique, barre droite", "Équation différentielle : F/(N·k)·(tan kL - kL), k = √(N/EI)", "déplacement en tête", "deplacement", bord(r, "B")[0] * 1e3, F / (N * a) * (math.tan(a * L) - a * L) * 1e3, "mm")
    ajoute("S8b", "Moment du second ordre en pied", d, "idem", "F·tan(kL)/k", "moment en pied", "reaction", abs(reac(r, "A")[4]), F * math.tan(a * L) / a, "kN.m")
    # S9 P-δ
    L, q, N = 8.0, 5.0, 1000.0
    tenus = [(f"T{i}", float(i), 0, 0) for i in range(1, 8)]
    m, r = modele([("A", 0, 0, 0), *tenus, ("B", L, 0, 0)], [("b", "A", "B")], [("A", ROT), ("B", PLAN), *((t[0], ("dy",)) for t in tenus)], cb=[dict(barre="b", q1=-q)], cp=[dict(point="B", fx=-N)], second_ordre=True)
    a = math.sqrt(N / (E * IY))
    ajoute("S9", "Effet P-δ", f"poutre simple de {L:g} m, tenue latéralement tous les mètres ; {q:g} kN/m et {N:g} kN de compression", "second ordre, barre droite", "q/k²·(sec(kL/2) - 1)", "My maximal", "effort", r.enveloppe("b", ["C"])["My"][1].valeur, q / a**2 * (1 / math.cos(a * L / 2) - 1), "kN.m")
    # S10 charges critiques
    for i, nom, app, beta in (("S10a", "bi-articulée", [("A", ("dx", "dy", "dz", "rz")), ("B", ("dx", "dy"))], 1.0), ("S10b", "en console", [("A", ENC), ("B", ("dy", "rx", "rz"))], 2.0)):
        m, r = modele([("A", 0, 0, 0), ("B", 0, 0, 5)], [("b", "A", "B")], [(p, b) for p, b in app], cp=[dict(point="B", fz=-100.0)], charge_critique=True)
        I = IZ if beta == 1.0 else IY  # noqa: E741 — la console est tenue dans l'autre plan
        ajoute(i, f"Charge critique, barre {nom}", "poteau de 5 m, 100 kN en tête", "élastique, barre droite", "Euler : π²·E·I/(β·L)²", "αcr", "effort", r.complements["alpha_cr"]["C"], math.pi**2 * E * I / (beta * 5) ** 2 / 100, "-")
    # S11 fréquences
    L, n = 6.0, 24
    pts = [(f"P{i}", L * i / n, 0, 0) for i in range(n + 1)]
    m, r = modele(pts, [("b", "P0", f"P{n}")], [("P0", ("dx", "dy", "dz", "rx", "rz")), (f"P{n}", ("dy", "dz"))] + [(f"P{i}", ("dy",)) for i in range(1, n)], modes=2)
    for k in (1, 2):
        ajoute(f"S11{'ab'[k - 1]}", f"Fréquence propre n° {k}", f"poutre simple de {L:g} m, masse 42,2 kg/m", "masses concentrées, 24 parties", "k²·π/(2·L²)·√(E·I/m)", "fréquence", "frequence", r.complements["modes"][k - 1]["frequence"], k * k * math.pi / (2 * L * L) * math.sqrt(E * 1e3 * IY / MASSE), "Hz")
    f1, f2 = (r.formes[f"Mode {k}"][:, 2] for k in (1, 2))
    masses = np.ones(len(r.noeuds))
    masses[[r.points.index("P0"), r.points.index(f"P{n}")]] = 0.5
    ajoute("S11c", "Orthogonalité des deux modes", "idem", "produit par la matrice de masse", "0", "φ1·M·φ2 normé", "equilibre", float(abs((f1 * masses * f2).sum()) / math.sqrt((f1**2 * masses).sum() * (f2**2 * masses).sum())), 0.0, "-")
    # S12 excentricité
    m, r = modele([("A", 0, 0, 0), ("B", 0, 0, 4)], [("b", "A", "B", dict(decalage_z=200))], [("A", ENC)], cp=[dict(point="B", fz=-50.0)], excentricites=True)
    ajoute("S12", "Barre décalée par bras rigides", "poteau de 4 m, axe décalé de 0,20 m ; 50 kN au point", un, "Statique : N·e, constant", "My de la barre", "effort", max(abs(x.valeur) for x in r.enveloppe("b", ["C"])["My"]), 50 * 0.2, "kN.m")
    # S13 reproductibilité
    m, r1 = modele([("A", 0, 0, 0), ("B", 0, 0, h), ("C", lp, 0, h), ("D", lp, 0, 0)], [("p1", "A", "B"), ("t", "B", "C"), ("p2", "D", "C")], [("A", ENC), ("D", ENC)], cp=[dict(point="B", fx=H, fz=-60)], second_ordre=True)
    r2 = analyser(m, P, M)
    ajoute("S13", "Reproductibilité", "portique du cas S5, second ordre, calculé deux fois", "—", "même calcul", "plus grand écart sur les efforts", "reproductibilite", float(np.abs(r1.extremites - r2.extremites).max()), 0.0, "kN")
    # -- résistances
    k = ec.Coefficients()
    S235 = ec.Acier("S235", 235, 360)
    ipe300 = ec.Section.creer("IPE300", "I", dict(h=300, b=150, tw=7.1, tf=10.7, r=15))
    ajoute("R1", "Module plastique", "IPE 300, congés compris", "contour exact", "Catalogue ArcelorMittal : 628,4 cm³", "Wpl,y", "resistance", ipe300.c.Wply / 1e3, 628.4, "cm³")
    ajoute("R2", "Aire de cisaillement", "IPE 300", "EN 1993-1-1, 6.2.6(3)a", "Catalogue ArcelorMittal : 25,68 cm²", "Avz", "resistance", ipe300.c.Avz / 100, 25.68, "cm²")
    b = ea.Boulon(16, "8.8")
    ajoute("R3", "Boulon tendu", "M16 classe 8.8", "tableau 3.4, γM2 = 1,25", "Manuel SCIA Engineer « Steel Connections » : 90,43 kN", "Ft,Rd", "resistance", b.Ft(k) / 1e3, 90.43, "kN")
    ajoute("R4", "Boulon cisaillé", "M16 classe 8.8, filetage cisaillé", "tableau 3.4", "Même manuel : 60,29 kN", "Fv,Rd", "resistance", b.Fv(k) / 1e3, 60.29, "kN")
    lam = 1.0
    phi = 0.5 * (1 + 0.34 * (lam - 0.2) + lam**2)
    ajoute("R5", "Courbe de flambement b", "élancement réduit 1,0", "EN 1993-1-1, 6.3.1.2", "Formule (6.49) à la main ; tables publiées : 0,597", "χ", "resistance", ec.chi(lam, 0.34), 1 / (phi + math.sqrt(phi**2 - lam**2)), "-")
    ajoute("R6", "Cordon d'angle", "gorge 1 mm, S235", "EN 1993-1-8, 4.5.3.3", "360/(√3·0,8·1,25) à la main", "fvw,d", "resistance", ea.soudure_simplifiee(S235, k), 360 / (math.sqrt(3) * 0.8 * 1.25), "MPa")
    return s


def tableau(s: list[Cas]) -> str:
    n = lambda v: f"{v:.5g}".replace(".", ",")  # noqa: E731
    t = ["| Cas | Objectif | Données | Hypothèses | Référence | Grandeur | Logiciel | Référence | Écart | Tolérance | Verdict |", "|" + "---|" * 11]
    t += [f"| {c.id} | {c.objectif} | {c.donnees} | {c.hypotheses} | {c.reference} | {c.grandeur} ({c.unite}) | {n(c.logiciel)} | {n(c.attendu)} | {n(c.ecart)} % | {n(TOL[c.genre])} % | {c.verdict} |" for c in s]
    return "\n".join(t)


if __name__ == "__main__":
    c = campagne()
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(tableau(c) + "\n", "utf-8")
    for x in c:
        print(f"{x.id:5} {x.grandeur:38} {x.logiciel:12.6g} {x.attendu:12.6g} {x.unite:5} écart {x.ecart:.4g} %  {x.verdict}")
    sys.exit(any(x.verdict != "satisfait" for x in c))
