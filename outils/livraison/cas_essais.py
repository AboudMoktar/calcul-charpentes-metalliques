"""Cas d'essai du protocole d'évaluation. Chaque cas est un modèle ; la fiche remise à l'ingénieur en est TIRÉE, donc ses données et celles du calcul ne peuvent pas diverger.

    python cas_essais.py <sortie.json>       (Python du logiciel, au commit livré)

`etat attendu` : ce que le logiciel doit répondre quand la réponse juste est un refus de conclure. Fixé avant le calcul."""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "src"))

from charpente import __version__  # noqa: E402
from charpente.sections import bibliotheque as bib  # noqa: E402
from charpente.structure import assemblages as sa  # noqa: E402
from charpente.structure.modele import Appui, Assemblage, Barre, CasCharge, ChargeBarre, ChargePoint, Combinaison, DeplacementImpose, ModeleStructure, OptionsAnalyse, ParametresBarre, Point  # noqa: E402
from charpente.structure.resultats import analyser  # noqa: E402
from charpente.structure.verification import section_du_catalogue, verifier_modele  # noqa: E402

P = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}
M = {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}
TOUT, ART, MM = ["dx", "dy", "dz", "rx", "ry", "rz"], ["dx", "dy", "dz"], ["My", "Mz"]
ORIGINE = "Cas d'essai, coefficients donnés"


class Cas:
    def __init__(self, code, famille, titre, plan=True, acier="S355", hypotheses="", attendu="", norme="EN 1993-1-1:2005 + AC:2009"):
        self.code, self.famille, self.titre, self.acier, self.hypotheses, self.attendu, self.norme = code, famille, titre, acier, hypotheses, attendu, norme
        self.m = ModeleStructure(type_analyse="plan" if plan else "espace")
        self.demandes, self.controles, self.noeuds, self.assem, self.frequences, self.alpha, self.climat = [], [], [], [], 0, False, False

    def p(self, i, x, y=0.0, z=0.0, appui=None, **ressorts):
        self.m.points.append(Point(id=i, x=x, y=y, z=z))
        if appui or ressorts:
            self.m.appuis.append(Appui(point=i, bloques=appui or [], ressorts=ressorts))
        return self

    def b(self, i, a, z, prof, **k):
        self.m.barres.append(Barre(id=i, i=a, j=z, profil=prof, materiau=k.pop("acier", self.acier), **k))
        return self

    def cas(self, i, nature="Exploitation", pp=False):
        self.m.cas.append(CasCharge(id=i, nature=nature, poids_propre=pp))
        return self

    def q(self, cas, barre, q1, **k):
        self.m.charges_barres.append(ChargeBarre(cas=cas, barre=barre, q1=q1, **k))
        return self

    def f(self, cas, point, **k):
        self.m.charges_points.append(ChargePoint(cas=cas, point=point, **k))
        return self

    def combi(self, nom="ELU1", type="ELU", **k):  # noqa: A002
        self.m.combinaisons.append(Combinaison(id=nom, type=type, facteurs=k, origine=ORIGINE))
        return self

    def options(self, **k):
        self.m.options = OptionsAnalyse(**k)
        return self

    def regle(self, barre, **k):
        self.m.verifications.append(ParametresBarre(barre=barre, **k))
        return self

    def attache(self, i, type_, barre, bout="i", support="", d=20, classe="8.8", **cotes):
        s = section_du_catalogue(self.m.barre(barre).profil, P[self.m.barre(barre).profil])
        su = section_du_catalogue(self.m.barre(support).profil, P[self.m.barre(support).profil]) if support else None
        self.m.assemblages.append(Assemblage(id=i, type=type_, barre=barre, bout=bout, support=support, diametre=d, classe=classe, cotes=sa.proposer(type_, s, su, d) | cotes))
        self.assem.append(i)
        return self

    def lire(self, noeuds=(), barres=(), controles=(), grandeurs=("N", "My"), combi="ELU1", reactions=True):
        self.demandes.append((list(noeuds), list(barres), list(grandeurs), combi, reactions))
        self.controles += [c for c in controles if c not in self.controles]
        return self


def cas_bibliotheque() -> list[Cas]:
    """Structures d'ensemble : celles de outils/validation/modeles_independants.py, écrites avec les mêmes données."""
    r = []
    for code, second in (("B03", False), ("B04", True)):
        c = Cas(code, "Portique à deux nefs", "Portique plan à deux nefs, " + ("second ordre, défaut d'aplomb et 900 kN en tête de chaque poteau" if second else "premier ordre, console de pont excentrée"))
        for i, x in enumerate((0, 6, 15)):
            c.p(f"P{i}", x, appui=TOUT if i != 1 else ART).p(f"T{i}", x, z=5).b(f"PO{i}", f"P{i}", f"T{i}", "HEB300")
        c.b("TR", "T0", "T2", "IPE400").cas("G", "Permanente", True).cas("Q").cas("V", "Vent")
        c.q("G", "TR", -8).q("Q", "TR", -12).q("V", "PO0", 3, direction="x").f("Q", "T1", fz=-60, my=18).combi(G=1.35, Q=1.5, V=0.9)
        if second:
            for i in range(3):
                c.f("G", f"T{i}", fz=-900 / 1.35)
            c.options(second_ordre=True, defaut_aplomb=1 / 200, direction_aplomb="+X", origine_aplomb="cas d'essai", charge_critique=True)
            c.alpha = True
        r.append(c.lire(["T0", "T1", "T2"], ["PO0", "PO1", "PO2", "TR"]))
    c = Cas("B05", "Portique à versants", "Portique à deux versants : neige projetée dissymétrique, échauffement, tassement d'un pied", hypotheses="Dilatation 12·10⁻⁶ par °C.")
    for i, (x, z) in {"A": (0, 0), "B": (0, 5), "C": (8, 6.6), "D": (16, 5), "F": (16, 0)}.items():
        c.p(i, x, z=z, appui=ART if i in "AF" else None)
    c.b("PG", "A", "B", "HEA200").b("VG", "B", "C", "IPE300").b("VD", "C", "D", "IPE300").b("PD", "F", "D", "HEA200")
    c.cas("G", "Permanente", True).cas("S", "Neige").cas("T", "Thermique").cas("D", "Autre").q("S", "VG", -3.2, repere="projete").q("S", "VD", -1.6, repere="projete")
    for i in ("PG", "VG", "VD", "PD"):
        c.q("T", i, 30, genre="thermique")
    c.m.deplacements_imposes = [DeplacementImpose(cas="D", point="F", dz=-12)]
    r.append(c.combi(G=1.35, S=1.5, T=0.9, D=1.0).lire(["B", "C", "D"], ["PG", "VG", "VD", "PD"]))

    c, H = Cas("B06", "Bâtiment à niveaux, 3D", "Ossature spatiale à quatre niveaux : appuis élastiques, poutres semi-rigides et articulées, diagonales", plan=False), 3.6
    for i, x in enumerate((0, 6, 12)):
        for j, y in enumerate((0, 5, 10)):
            for k in range(5):
                c.p(f"N{i}{j}{k}", x, y, k * H, **({"appui": ["dx", "dy", "rx", "ry", "rz"], "dz": 80000} if k == 0 else {}))
            c.b(f"C{i}{j}", f"N{i}{j}0", f"N{i}{j}4", "HEB200")
    c.cas("G", "Permanente", True).cas("Q").cas("V", "Vent")
    for k in range(1, 5):
        for j in range(3):
            larg = 5 if j == 1 else 2.5
            for i in range(2):
                c.b(f"X{i}{j}{k}", f"N{i}{j}{k}", f"N{i + 1}{j}{k}", "IPE300", raideur_i={"My": 15000}, raideur_j={"My": 15000}).q("G", f"X{i}{j}{k}", -5 * larg).q("Q", f"X{i}{j}{k}", -3 * larg)
        for i in range(3):
            for j in range(2):
                c.b(f"Y{i}{j}{k}", f"N{i}{j}{k}", f"N{i}{j + 1}{k}", "IPE240", relache_i=MM, relache_j=MM)
        for i in (0, 2):
            c.b(f"D{i}{k}", f"N{i}0{k - 1}", f"N{i}1{k}", "IPE200", relache_i=MM, relache_j=MM)
        c.b(f"DM{k}", f"N10{k - 1}", f"N11{k}", "IPE200", relache_i=MM, relache_j=MM)
        aire = H if k < 4 else H / 2
        for i in range(3):
            c.f("V", f"N{i}0{k}", fy=0.9 * aire * (6 if i == 1 else 3))
        for j in range(3):
            c.f("V", f"N0{j}{k}", fx=0.9 * aire * (5 if j == 1 else 2.5))
    r.append(c.combi(G=1.35, Q=1.5, V=0.9).lire(["N004", "N114", "N224"], ["C00", "C11", "X011", "D01"]))

    c = Cas("B07", "Ferme, treillis", "Ferme Pratt de 24 m, membrures continues, âme articulée")
    for k in range(9):
        c.p(f"I{k}", 3 * k, appui=ART if k == 0 else ["dy", "dz"] if k == 8 else None).p(f"S{k}", 3 * k, z=2)
    c.b("MI", "I0", "I8", "HEA200").b("MS", "S0", "S8", "HEA200")
    for k in range(9):
        c.b(f"M{k}", f"I{k}", f"S{k}", "IPE200", relache_i=MM, relache_j=MM)
    for k in range(8):
        a, z = (f"S{k}", f"I{k + 1}") if k < 4 else (f"I{k}", f"S{k + 1}")
        c.b(f"D{k}", a, z, "IPE200", relache_i=MM, relache_j=MM)
    r.append(c.cas("G", "Permanente", True).cas("Q").q("Q", "MS", -14).combi(G=1.35, Q=1.5).lire(["I4", "S4"], ["MI", "MS", "D0", "D3", "M1"]))

    c = Cas("B08", "Passerelle, modes propres", "Passerelle de 20 m : charge excentrée, vent horizontal, six fréquences propres", plan=False, hypotheses="Masses : barres seules. Fréquences : écart admis plus large, la discrétisation compte.")
    for k in range(9):
        c.p(f"A{k}", 2.5 * k, appui=ART if k == 0 else ["dy", "dz"] if k == 8 else None).p(f"B{k}", 2.5 * k, 2, appui=["dx", "dz"] if k == 0 else ["dz"] if k == 8 else None).b(f"E{k}", f"A{k}", f"B{k}", "IPE200")
    c.b("PA", "A0", "A8", "IPE400").b("PB", "B0", "B8", "IPE400")
    for k in range(8):
        c.b(f"H{k}", f"A{k}", f"B{k + 1}", "IPE200", relache_i=MM, relache_j=MM)
    c.cas("G", "Permanente", True).cas("Q").cas("V", "Vent").q("Q", "PA", -3.75).q("Q", "PB", -1.25).q("V", "PA", 1.2, direction="y").combi(G=1.35, Q=1.5, V=0.9).options(modes=6)
    c.frequences = 6
    r.append(c.lire(["A4", "B4"], ["PA", "PB", "E4", "H0"]))

    c = Cas("B09", "Excentricités", "Plateforme d'équipement : poteaux décalés de 150 mm par rapport aux poutres", plan=False, hypotheses="Décalages pris en compte par des bras rigides (option « excentricités »).")
    for i, (x, y) in enumerate(((0, 0), (5, 0), (0, 4), (5, 4))):
        c.p(f"P{i}", x, y, appui=TOUT).p(f"T{i}", x, y, 4).b(f"PO{i}", f"P{i}", f"T{i}", "HEA200", decalage_z=150.0 if i % 2 == 0 else -150.0)
    c.p("G1", 2.5, 0, 4).p("G2", 2.5, 4, 4).p("K", 2.5, 2, 4)
    c.b("PX0", "T0", "T1", "IPE300").b("PX1", "T2", "T3", "IPE300").b("PY0", "T0", "T2", "IPE240").b("PY1", "T1", "T3", "IPE240").b("PM", "G1", "G2", "IPE400", relache_i=MM, relache_j=MM)
    r.append(c.cas("G", "Permanente", True).cas("Q").f("Q", "K", fz=-200, fx=15).combi(G=1.35, Q=1.5).options(excentricites=True).lire(["K", "T0"], ["PO0", "PX0", "PM"]))
    return r


def cas_simples() -> list[Cas]:
    r = []
    c = Cas("B01", "Poutre, contrôle à la main", "Poutre sur deux appuis, charge répartie, sans poids propre").p("A", 0, appui=ART).p("B", 8, appui=["dz"]).p("C", 4).b("P", "A", "B", "IPE300")
    r.append(c.cas("Q").q("Q", "P", -10).combi(Q=1.0).lire(["C"], ["P"], grandeurs=("My", "Vz")))
    c = Cas("B02", "Portique simple, ELU et ELS", "Portique articulé de 12 m : ELU et ELS, charge critique").p("A", 0, appui=ART).p("B", 0, z=5).p("C", 6, z=6).p("D", 12, z=5).p("F", 12, appui=ART)
    c.b("PG", "A", "B", "HEA240").b("AG", "B", "C", "IPE330").b("AD", "D", "C", "IPE330").b("PD", "F", "D", "HEA240").cas("G", "Permanente", True).cas("S", "Neige").cas("W", "Vent")
    for i in ("AG", "AD"):
        c.q("G", i, -2.5).q("S", i, -4.0, repere="projete")
    c.q("W", "PG", 3.0, direction="x").q("W", "PD", 1.5, direction="x").combi(G=1.35, S=1.5, W=0.9).combi("ELU2", G=1.0, W=1.5).combi("ELS1", "ELS", G=1.0, S=1.0, W=0.6).options(charge_critique=True)
    c.alpha = True
    r.append(c.lire([], ["PG", "AG"]).lire([], ["PG"], combi="ELU2").lire(["B", "C"], [], combi="ELS1", reactions=False))
    c = Cas("B10", "Stabilité, P-Δ et P-δ", "Poteau encastré en pied, libre en tête : charge critique et amplification").p("A", 0, appui=TOUT).p("B", 0, z=6).b("P", "A", "B", "HEB200")
    c.alpha = True
    r.append(c.cas("Q").f("Q", "B", fz=-350, fx=5).combi(Q=1.0).options(second_ordre=True, charge_critique=True).lire(["B"], ["P"]))

    c = Cas("B11", "Neige et vent", "Hall fermé 12 × 20 m, deux versants : charges climatiques", plan=False, acier="S235", norme="EN 1991-1-3:2003 ; EN 1991-1-4:2005",
            hypotheses="vb = 26 m/s, terrain de catégorie II, c0 = 1, ρ = 1,25 kg/m³ ; sk = 0,65 kN/m², Ce = Ct = 1. Faîtage selon Y. Coefficients cpe,10 recommandés.")
    from charpente.structure import generateurs

    c.m, c.climat = generateurs.portiques(c.m, 12, 5, 6.2, "HEA200", "IPE300", "S235", "Encastrement", 5, 5, "IPE160", 4), True
    r.append(c.cas("G", "Permanente", True))

    t = lambda code, titre, prof, L, acier, controles, attendu="", hyp="", **reg: _barre(code, titre, prof, L, acier, controles, attendu, hyp, reg)  # noqa: E731
    r += [t("C01", "Traction", "IPE200", 4, "S235", ["traction"]).f("Q", "B", fx=400), t("C02", "Compression, flambement par l'axe faible", "HEA200", 5, "S235", ["flambement_z", "flambement_y"]).f("Q", "B", fx=-500)]
    c = t("C03", "Flexion simple, déversement empêché, et tranchant", "IPE300", 6, "S235", ["flexion_y", "tranchant_z"], hyp="Déversement empêché sur toute la longueur.", deversement="empeche")
    r.append(c.q("Q", "P", -25))
    r.append(t("C04", "Déversement, charge sur la semelle supérieure", "IPE300", 6, "S235", ["deversement"], hyp="Appuis à fourche, aucun maintien intermédiaire. Courbes du cas général, 6.3.2.2.").q("Q", "P", -12))
    r.append(t("C05", "Compression et flexion : interaction de l'annexe B", "HEA240", 5, "S355", ["interaction_stabilite", "flambement_z", "deversement"], hyp="Nœuds fixes, appuis à fourche. Annexe B.").f("Q", "B", fx=-500).q("Q", "P", -15))
    r.append(t("C06", "Flexion déviée", "IPE200", 5, "S235", ["deversement_deviee", "interaction", "deversement"], hyp="Appuis à fourche. Charge verticale et horizontale réparties.").q("Q", "P", -4).q("Q", "P", 0.8, direction="y"))
    r.append(t("C07", "Section élancée (classe 4) en compression", "IPE600", 4, "S355", ["compression", "flambement_z"], hyp="Aire efficace selon l'EN 1993-1-5, 4.4.").f("Q", "B", fx=-1500))
    r.append(t("C08", "Barre très élancée en compression", "HEA120", 7, "S235", ["flambement_z"]).f("Q", "B", fx=-50))
    for code, maintien, attendu in (("C09", "inconnu", "Incomplet"), ("C10", "etabli", "")):
        c = Cas(code, "Cornière par une aile (D56)", f"Diagonale L 80×80×8 comprimée, deux boulons par bout, maintien des bouts {'non déclaré' if maintien == 'inconnu' else 'déclaré'}", acier="S235", attendu=attendu,
                hypotheses="EN 1993-1-1, annexe BB.1.2(1)B. " + ("La réponse juste est un refus de conclure." if attendu else "L'évaluateur juge aussi si ce maintien peut être admis ici."))
        c.p("A1", 0, appui=TOUT).p("A", 0, z=1).p("B1", 2, appui=["dy", "dz", "rx", "ry", "rz"]).p("B", 2, z=1).b("M1", "A1", "A", "HEA200").b("M2", "B1", "B", "HEA200").b("D", "A", "B", "L80X80X8", relache_i=MM, relache_j=MM)
        c.cas("Q").f("Q", "B", fx=-60).combi(Q=1.0).attache("G1", "gousset", "D", "i", "M1").attache("G2", "gousset", "D", "j", "M2")
        c.assem = []
        c.regle("D", **({"maintien_bouts": "etabli", "origine_maintien": "Goussets sur semelles de HEA 200, cas d'essai"} if maintien == "etabli" else {}))
        r.append(c.lire([], ["D"], ["corniere_excentree"], reactions=False))
    c = Cas("C11", "Défaut en arc (D64)", "Poteau très comprimé, encastré en pied, au second ordre", plan=False, attendu="Incomplet", hypotheses="EN 1993-1-1, 5.3.2(6). NEd dépasse 0,25·Ncr : le défaut en arc est exigé et n'est pas modélisé. La réponse juste est un refus de conclure.")
    c.p("A", 0, appui=TOUT).p("B", 0, z=6, appui=["dx", "dy"]).b("P", "A", "B", "HEA200").cas("Q").f("Q", "B", fz=-300).combi(Q=1.0).options(second_ordre=True)
    r.append(c.lire([], ["P"], ["defaut_en_arc", "flambement_z"], reactions=False))
    return r


def _barre(code, titre, prof, L, acier, controles, attendu, hyp, reg):
    c = Cas(code, "Barre seule", titre, plan=False, acier=acier, attendu=attendu, hypotheses=hyp).p("A", 0, appui=["dx", "dy", "dz", "rx"]).p("B", L, appui=["dy", "dz"]).b("P", "A", "B", prof)
    c.cas("Q").combi(Q=1.0).regle("P", **reg)
    return c.lire([], ["P"], controles, grandeurs=("N", "My", "Mz", "Vz"), reactions=False)


def cas_assemblages() -> list[Cas]:
    r, N8 = [], "EN 1993-1-8:2005 + AC:2009"

    def poutre(code, famille, titre, prof="IPE300", poteau="HEB200", **k):
        c = Cas(code, famille, titre, plan=False, acier="S235", norme=N8, **k).p("A", 0, appui=TOUT).p("B", 0, z=3).p("H", 0, z=6, appui=["dx", "dy"]).p("C", 2, z=3)
        return c.b("P1", "A", "B", poteau).b("P2", "B", "H", poteau).b("T", "B", "C", prof).cas("Q").combi(Q=1.0)

    for code, type_, nom in (("D01", "plat_ame", "Plat d'âme"), ("D02", "platine_articulee", "Platine d'about articulée")):
        c = Cas(code, nom, f"{nom}, tranchant seul", plan=False, acier="S235", norme=N8).p("A", 0, appui=TOUT).p("B", 0, z=3).p("H", 0, z=6, appui=["dx", "dy"]).p("C", 5, z=3, appui=["dy", "dz"])
        c.b("P1", "A", "B", "HEB200").b("P2", "B", "H", "HEB200").b("T", "B", "C", "IPE300", relache_i=MM).cas("Q").q("Q", "T", -32).combi(Q=1.0)
        r.append(c.attache("E1", type_, "T", "i", "P1").lire([], ["T"], grandeurs=("N", "Vz"), reactions=False))
    r.append(poutre("D03", "Encastrement poutre-poteau", "Platine boulonnée d'IPE 300 sur HEB 200, moment et tranchant dans le plan").f("Q", "C", fz=-20).attache("E1", "encastrement", "T", "i", "P1").lire([], ["T"], grandeurs=("My", "Vz"), reactions=False))
    r.append(poutre("D04", "Encastrement, deux moments (D23)", "Platine boulonnée d'IPE 300 sur HEB 200, moment principal et petit moment horizontal", attendu="Partiel", hypotheses="Hors EN 1993-1-8. La réponse juste est « Partiel » : le taux n'est pas une vérification.")
             .f("Q", "C", fz=-10, fy=0.5).attache("E1", "encastrement", "T", "i", "P1").lire([], ["T"], grandeurs=("My", "Mz", "Vz"), reactions=False))
    r.append(poutre("D05", "Barre soudée", "IPE 200 soudé sur la semelle d'un HEB 200, moment et tranchant", prof="IPE200").f("Q", "C", fz=-8).attache("E1", "soude", "T", "i", "P1").lire([], ["T"], grandeurs=("My", "Vz"), reactions=False))
    c = Cas("D06", "Gousset boulonné", "Diagonale L 80×80×8 tendue sur gousset, trois boulons M20", plan=False, acier="S235", norme=N8, hypotheses="EN 1993-1-8, 3.10.3 pour la cornière.")
    c.p("A", 0, appui=["dx", "dy", "dz", "rz"]).p("B", 0, z=3).p("H", 0, z=4, appui=["dy"]).p("E", 3, appui=["dx", "dy", "dz", "rz"]).p("F", 3, z=3).p("G", 3, z=4, appui=["dy"])
    c.b("P1", "A", "H", "HEB200").b("P2", "E", "G", "HEB200").b("T", "B", "F", "IPE200", relache_i=MM, relache_j=MM).b("D", "B", "E", "L80X80X8", relache_i=MM, relache_j=MM).cas("Q").f("Q", "B", fx=-65).combi(Q=1.0)
    r.append(c.attache("G1", "gousset", "D", "i", "P1", n=3).lire([], ["D"], grandeurs=("N",), reactions=False))
    c = Cas("D07", "Éclissage", "Éclissage boulonné d'une poutre IPE 300 au quart de la portée", plan=False, acier="S235", norme=N8).p("A", 0, appui=["dx", "dy", "dz", "rx"]).p("J", 1.5).p("B", 6, appui=["dy", "dz", "rx"])
    r.append(c.b("T1", "A", "J", "IPE300").b("T2", "J", "B", "IPE300").cas("Q").q("Q", "T1", -10).q("Q", "T2", -10).combi(Q=1.0).attache("E1", "eclisse", "T2", "i", "T1").lire([], ["T2"], grandeurs=("My", "Vz"), reactions=False))
    beton = {"hef": 500, "dh": 60, "cx": 400, "cy": 400, "hb": 800, "fendage": 1}
    for code, fam, titre, fz, fx, fy, attendu, hyp in (
            ("D08", "Pied de poteau et ancrages", "Pied encastré : compression, moment, tranchant ; tiges M24 à tête dans un massif", -200, 8, 0, "", "EN 1993-1-8, 6.2.5 et 6.2.8 ; EN 1992-4 pour le béton. Béton C25/30 fissuré, sans armature d'ancrage ; une armature de surface limite les fissures à 0,3 mm."),
            ("D09", "Pied de poteau et ancrages", "Pied encastré soulevé : traction, moment, tranchant", 60, 4, 0, "", "Traction des tiges et cône de béton."),
            ("D10", "Pied sous deux moments (D38)", "Pied encastré : compression, moments dans les deux plans", -200, 6, 2, "Partiel", "Hors EN 1993-1-8 pour Mz. La réponse juste est « Partiel ».")):
        c = Cas(code, fam, titre, plan=False, acier="S235", norme=N8 + " ; EN 1992-4:2018", attendu=attendu, hypotheses=hyp).p("A", 0, appui=TOUT).p("B", 0, z=4).b("P1", "A", "B", "HEA200").cas("Q").f("Q", "B", fz=fz, fx=fx, fy=fy).combi(Q=1.0)
        r.append(c.attache("PI", "pied", "P1", "i", d=24, **beton).lire([], ["P1"], grandeurs=("N", "My", "Mz")))
    c = Cas("D11", "Nœud de tubes", "Diagonale SHS soudée sur une membrure SHS", plan=False, acier="S355", norme=N8, hypotheses="EN 1993-1-8, partie 7.").p("A", 0, appui=TOUT).p("B", 0.5).p("C", 1, appui=["dy", "dz"]).p("D", 0.5, z=2)
    c.b("ME", "A", "C", "SHS100X100X6H").b("MO", "B", "D", "SHS60X60X5H", relache_i=MM).cas("Q").f("Q", "D", fz=-40).combi(Q=1.0)
    c.m.appuis.append(Appui(point="D", bloques=["dx", "dy"]))
    r.append(c.attache("N1", "noeud_tube", "MO", "i", "ME").lire([], ["MO"], grandeurs=("N",), reactions=False))
    return r


def tous() -> list[Cas]:
    return sorted([*cas_simples(), *cas_bibliotheque(), *cas_assemblages()], key=lambda c: c.code)


UNITE = {"N": "kN", "Vy": "kN", "Vz": "kN", "My": "kN.m", "Mz": "kN.m"}


def climat_du_hall(c: Cas) -> dict:
    """Neige et vent : valeurs lues dans le compte rendu du logiciel."""
    from charpente.structure import climat

    notes = climat.generer(c.m, climat.Reglages(vb=26, sk=0.65, origine=ORIGINE)).notes
    nombre = lambda t: float(t.strip(",").replace(",", ".").replace("+", ""))  # noqa: E731
    dans = lambda debut, motif: re.search(motif, next(n for n in notes if n.startswith(debut)))  # noqa: E731
    g = [["Coefficient de forme de la neige μ1", "-", nombre(dans("Neige : μ1", r"μ1 = ([\d,]+)")[1])], ["Neige sur le toit, sans accumulation", "kN/m²", nombre(dans("Neige : μ1", r"s = ([\d,]+)")[1])],
         ["Vitesse moyenne du vent au faîtage", "m/s", nombre(dans("Vent : qp", r"vm = ([\d,]+)")[1])], ["Intensité de turbulence au faîtage", "-", nombre(dans("Vent : qp", r"Iv = ([\d,]+)")[1])],
         ["Pression dynamique de pointe au faîtage", "kN/m²", nombre(dans("Vent : qp", r"= ([\d,]+) kN")[1])]]
    for sens, nom in (("+X", "perpendiculaire au faîtage"), ("+Y", "parallèle au faîtage")):
        t = next(n for n in notes if n.startswith(f"Vent {sens} :"))
        toit, murs = t.split("cpe,10 de toiture ")[1].split(" ; murs ")
        g += [[f"cpe,10 zone {z}, vent {nom}" + (" (dépression)" if sens == "+X" else ""), "-", nombre(v)] for z, v in re.findall(r"([A-J]) ([-+][\d,]+)", toit.split(" ; ")[0])]
        g += [[f"cpe,10 mur {z}, vent {nom}", "-", nombre(v)] for z, v in re.findall(r"([A-J]) ([-+][\d,]+)", murs)]
    return {"grandeurs": g, "états": {}}


def calculer(c: Cas) -> dict:
    from charpente.structure.assemblages import verifier_assemblages

    if c.climat:
        return climat_du_hall(c)

    r = analyser(c.m, P, M)
    g, qual = [], {}
    for noeuds, barres, grandeurs, combi, reactions in c.demandes:
        U, R = r.deplacement_noeuds(combi), r.reactions_noeuds(combi)
        plan = c.m.type_analyse == "plan"
        for n in noeuds:
            g += [[f"Déplacement u{a} du point {n}, {combi}", "mm", U[r.points.index(n), k] * 1e3] for k, a in enumerate("xyz") if not (plan and a == "y")]
        if reactions:
            for a in c.m.appuis:
                g += [[f"Réaction {q} en {a.point}, {combi}", "kN" if k < 3 else "kN.m", R[r.points.index(a.point), k]] for k, q in enumerate(("Rx", "Ry", "Rz", "Mx", "My", "Mz"))
                      if (("dx", "dy", "dz", "rx", "ry", "rz")[k] in a.bloques or ("dx", "dy", "dz", "rx", "ry", "rz")[k] in a.ressorts) and not (plan and k in (1, 3, 5))]
        for i in barres:
            e = r.enveloppe(i, [combi])
            for q in grandeurs:
                g += [[f"{q} {t}, barre {i}, {combi}", UNITE[q], v.valeur] for t, v in zip(("minimal", "maximal"), e[q], strict=False) if abs(v.valeur) > 1e-6]
    if c.alpha:
        g += [[f"Facteur critique αcr, {k}", "-", v] for k, v in (r.complements.get("alpha_cr") or {}).items() if v]
    for k, f in enumerate((r.complements.get("modes") or [])[:c.frequences]):
        g.append([f"Fréquence propre {k + 1}", "Hz", f["frequence"]])
    if c.controles or c.assem:
        v = verifier_modele(c.m, r, P, M)
        for i in dict.fromkeys(b for d in c.demandes for b in d[1]) if c.controles else ():
            qual[f"Barre {i}"] = v[i].etat
            for x in v[i].controles:
                if x.code in c.controles:
                    g.append([f"Taux « {x.libelle} », barre {i} ({x.article})", "-", x.taux])
        a = verifier_assemblages(c.m, r, P, M) if c.assem else {}
        for i in c.assem:
            qual[f"Assemblage {i}"] = a[i].etat
            for x in sorted((x for x in a[i].controles if x.taux is not None and not x.libelle.startswith(("Distance", "Gorge minimale"))), key=lambda x: -x.taux)[:6]:
                g.append([f"Taux « {x.libelle} », assemblage {i} ({x.article})", "-", x.taux])
    return {"grandeurs": [[n, u, None if x is None else (0.0 if abs(x) < 1e-9 else float(f"{x:.6g}"))] for n, u, x in g], "états": qual}


def decrire(c: Cas) -> dict:
    """Données de la fiche, lues dans le modèle."""
    m = c.m
    nb = lambda x: f"{x:g}".replace(".", ",")  # noqa: E731
    long_ = len(m.points) > 20
    liaisons = lambda b: ", ".join(filter(None, [f"origine articulée ({'/'.join(b.relache_i)})" if b.relache_i else "", f"extrémité articulée ({'/'.join(b.relache_j)})" if b.relache_j else "",  # noqa: E731
                                                 *(f"{q} semi-rigide aux deux bouts, {nb(v)} kN.m/rad" for q, v in b.raideur_i.items()), f"décalage z local {nb(b.decalage_z)} mm" if b.decalage_z else ""])) or "continue"
    charges = [f"{q.cas} : barre {q.barre}, " + (f"échauffement {nb(q.q1)} °C" if q.genre == "thermique" else f"{nb(q.q1)} kN/m selon {q.direction.upper()}" + (", en projection horizontale" if q.repere == "projete" else "")) for q in m.charges_barres]
    charges += [f"{q.cas} : point {q.point}, " + ", ".join(f"{k.upper()[0]}{k[1]} = {nb(round(v, 4))} {'kN' if k[0] == 'f' else 'kN.m'}" for k in ("fx", "fy", "fz", "mx", "my", "mz") if (v := getattr(q, k)))for q in m.charges_points]
    charges += [f"{d.cas} : tassement du point {d.point}, dz = {nb(d.dz)} mm" for d in m.deplacements_imposes]
    charges += [f"{k.id} : poids propre des barres (g = 9,81 m/s²)" for k in m.cas if k.poids_propre]
    o = m.options
    ana = ["plan vertical XZ" if m.type_analyse == "plan" else "espace", "second ordre" if o.second_ordre else "premier ordre", *(["excentricités prises en compte"] if o.excentricites else []),
           *([f"défaut d'aplomb {nb(o.defaut_aplomb)} rad selon {o.direction_aplomb}"] if o.defaut_aplomb else []), *(["charge critique"] if o.charge_critique else []), *([f"{o.modes} modes propres"] if o.modes else [])]
    return {"code": c.code, "famille": c.famille, "titre": c.titre, "normes": c.norme, "états attendus": c.attendu, "hypothèses": "Analyse : " + ", ".join(ana) + ". γM0 = γM1 = 1,0 ; γM2 = 1,25. E = 210 000 MPa. " + c.hypotheses,
            "géométrie": [f"{p.id} ({nb(p.x)} ; {nb(p.y)} ; {nb(p.z)})" for p in m.points], "barres": [f"{b.id} : {b.i} → {b.j}, {b.profil}, {b.materiau}, {liaisons(b)}" for b in m.barres], "nombreux": long_,
            "matériaux": sorted({b.materiau for b in m.barres}), "sections": sorted({b.profil for b in m.barres}), "appuis": [f"{a.point} : {a.texte}" for a in m.appuis], "chargements": charges,
            "combinaisons": [f"{k.id} ({k.type}) = " + " + ".join(f"{nb(v)} {q}" for q, v in k.facteurs.items()) for k in m.combinaisons],
            "assemblages": [f"{a.id} : {sa.TYPES_ASSEMBLAGE[a.type].lower()}, barre {a.barre} ({'origine' if a.bout == 'i' else 'extrémité'})" + (f" sur {a.support}" if a.support else "") + f", M{a.diametre} {a.classe} ; "
                            + " ; ".join(f"{sa.COTES[a.type][k][0]} : {nb(v)}{' ' + sa.COTES[a.type][k][1] if sa.COTES[a.type][k][1] else ''}" for k, v in a.cotes.items() if v and k in sa.COTES[a.type]) for a in m.assemblages],
            "paramètres": [f"{v.barre} : " + ", ".join(f"{k} = {x}" for k, x in v.model_dump(exclude_defaults=True).items() if k != "barre") for v in m.verifications if v.model_dump(exclude_defaults=True).keys() - {"barre"}]}


if __name__ == "__main__":
    lots = []
    for c in tous():
        x = {"fiche": decrire(c), "logiciel": calculer(c)}
        lots.append(x)
        faux = c.attendu and c.attendu not in x["logiciel"]["états"].values()
        print(c.code, c.titre, "|", x["logiciel"]["états"], "| ATTENDU NON OBTENU" if faux else "", flush=True)
    Path(sys.argv[1]).write_text(json.dumps({"version": __version__, "cas": lots}, ensure_ascii=False, indent=1), "utf-8")
