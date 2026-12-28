"""Bracons : cornières obliques qui tiennent la semelle inférieure d'un arbalétrier en s'appuyant sur une panne.

Chaque bracon est une pièce du modèle : géométrie, profilé, boulon et patte. Il figure dans la maquette, le débit et les plans, et il est vérifié :
- effort Fm = 2,5 % de la plus forte compression de la semelle inférieure (EN 1993-1-1, 6.3.5.2(5)B), pris entièrement par un seul bracon, en traction comme en compression ;
- cornière : flambement et section nette à un boulon ; boulon : cisaillement et pression diamétrale ; patte soudée ;
- panne : flexion ajoutée par le couple qui tient la semelle, et rigidité offerte à la semelle, comparée à celle qu'exige un appui rigide.

Il n'entre pas dans l'analyse d'ensemble : sa raideur n'y est pas comptée, et aucun effort des cas de charge ne lui est attribué. C'est une limite déclarée.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from ..domaine.qualification import Controle, etat_global, garder_le_pire, ordonner
from ..normes import ec3_barres as ec
from ..normes.ec3_assemblages import BOULONS, CLASSES, beta_w
from .modele import Barre, Bracon, ModeleStructure, ParametresBarre, Point
from .resultats import ResultatAnalyse

PART = 0.025
E1 = 2.0  # pince e1 en nombre de d0
TROU = lambda d: d + (1 if d <= 14 else 2 if d <= 24 else 3)  # noqa: E731
CORNIERES = ("L40X40X4", "L45X45X4", "L45X45X5", "L50X50X5", "L60X60X5", "L60X60X6", "L70X70X6", "L70X70X7", "L80X80X8", "L90X90X9", "L100X100X10")
PATTES = ((6.0, 80.0), (6.0, 120.0), (8.0, 120.0), (8.0, 160.0), (10.0, 160.0), (10.0, 200.0), (12.0, 200.0))  # pattes essayées : épaisseur, longueur soudée des deux côtés (mm)


def gorge(t: float) -> float:
    """Gorge des cordons d'une patte d'épaisseur t : 0,6·t, de 4 à 7 mm."""
    return float(min(7, max(4, math.ceil(0.6 * t))))




@dataclass(frozen=True)
class Geometrie:
    """Bracon entre deux pattes : au bord de la semelle inférieure de l'arbalétrier, et sous la panne. Cotes en m, depuis l'axe commun à la panne et à l'arbalétrier."""

    a: float  # bras : de l'axe de la panne à l'effort horizontal transmis
    ya: float  # départ, le long de la panne
    za: float
    d: float  # arrivée sous la panne
    zb: float
    L: float  # longueur de la panne

    @property
    def longueur(self) -> float:
        return math.hypot(self.d - self.ya, self.zb - self.za)

    @property
    def cos(self) -> float:
        return (self.d - self.ya) / self.longueur


def geometrie(m: ModeleStructure, b: Bracon, arba, panne, aile: float = 50.0) -> Geometrie:
    """arba, panne : sections ; aile de la cornière en mm. Le bracon passe à côté de la semelle de l'arbalétrier et reste sous la panne : il ne traverse ni l'une ni l'autre."""
    h, tf, hp = arba.d.get("h"), arba.d.get("tf"), panne.d.get("h")
    if not h or not tf:
        raise DonneesInvalides(f"{b.id} : l'arbalétrier n'a pas de semelle inférieure à tenir.")
    if not hp:
        raise DonneesInvalides(f"{b.id} : la panne doit être un profilé en I ou en U.")
    zb = -(hp / 2 + 0.75 * aile + 3)
    za = min(-(h / 2 - max(1.5 * TROU(b.diametre), 20.0)), zb)  # la patte ne descend pas sous l'arbalétrier : un potelet peut s'y attacher au même endroit
    ya = arba.d["b"] / 2 + 10 + 0.6 * aile
    d = b.d * 1e3 or max(350.0, math.ceil((ya + max(200.0, zb - za)) / 50 - 1e-9) * 50)
    L = m.longueur(m.barre(b.panne))
    if d / 1e3 > L / 2:
        raise DonneesInvalides(f"{b.id} : il dépasse le milieu de la panne {b.panne}.")
    if d < ya + 100:
        raise DonneesInvalides(f"{b.id} : il arrive trop près de l'arbalétrier, il faut au moins {ya + 100:.0f} mm.")
    return Geometrie(round(max((h - tf) / 2, -za) / 1e3, 4), round(ya / 1e3, 4), round(za / 1e3, 4), d / 1e3, round(zb / 1e3, 4), L)


@dataclass(frozen=True)
class Pattes:
    """Les deux pattes d'un bracon, dans le plan qui contient l'axe de la panne et la verticale de l'arbalétrier ; origine au nœud, (w le long de la panne, z vers le haut), mm.

    Patte de l'arbalétrier : plat soudé sur le dessus de la semelle inférieure et le long de l'âme, qui déborde de la semelle. Patte de la panne : plat soudé sous la semelle, dans le plan de l'âme de la panne :
    l'effort passe droit dans l'âme et ne fléchit pas la semelle."""

    boulon_a: tuple[float, float]
    contour_a: tuple[tuple[float, float], ...]
    cordons_a: tuple[tuple[tuple[float, float], tuple[float, float]], ...]
    boulon_p: tuple[float, float]
    contour_p: tuple[tuple[float, float], ...]
    cordons_p: tuple[tuple[tuple[float, float], tuple[float, float]], ...]


def pattes(b: Bracon, g: Geometrie, arba, panne) -> Pattes:
    d0, d, q = TROU(b.diametre), arba.d, panne.d
    L = g.longueur * 1e3
    u = ((g.d - g.ya) * 1e3 / L, (g.zb - g.za) * 1e3 / L)
    e = max(1.5 * d0, 20.0)
    ba = (g.ya * 1e3 + u[0] * E1 * d0, g.za * 1e3 + u[1] * E1 * d0)
    bp = (g.d * 1e3 - u[0] * E1 * d0, g.zb * 1e3 - u[1] * E1 * d0)
    zf, c, w0 = -(d["h"] / 2 - d["tf"]), (d.get("r") or 0.0) + 2, d["tw"] / 2
    haut = max(min(zf + b.patte_l, -q["h"] / 2 - 10), ba[1] + e)
    if haut > -q["h"] / 2 - 5 or haut - zf - c < 10:
        raise DonneesInvalides(f"{b.id} : pas de place pour sa patte entre la semelle inférieure de l'arbalétrier et la panne.")
    bord = d["b"] / 2 + 3
    ca = ((w0, zf + c), (w0 + c, zf), (bord, zf), (bord, min(zf, ba[1] - e)), (ba[0] + e, min(zf, ba[1] - e)), (ba[0] + e, haut), (w0, haut))
    zp, l_ = -q["h"] / 2, b.patte_l / 2
    cp = ((bp[0] - l_, zp), (bp[0] - l_, bp[1] - e), (bp[0] + l_, bp[1] - e), (bp[0] + l_, zp))
    return Pattes(ba, ca, (((w0 + c, zf), (d["b"] / 2 - 2, zf)), ((w0, zf + c), (w0, haut))), bp, cp, (((bp[0] - l_, zp), (bp[0] + l_, zp)),))


def contrainte_cordons(cordons, a: float, P: tuple[float, float], F: tuple[float, float]) -> float:
    """Plus forte contrainte, en MPa, dans des cordons droits doublés (un de chaque côté du plat) sous une force F appliquée en P, dans le plan du plat. Répartition élastique, gorges rabattues."""
    A = [2 * a * math.dist(p, q) for p, q in cordons]
    G = [((p[0] + q[0]) / 2, (p[1] + q[1]) / 2) for p, q in cordons]
    S = sum(A)
    x0, y0 = (sum(k * c[i] for k, c in zip(A, G, strict=True)) / S for i in (0, 1))
    J = sum(k * (math.dist(p, q) ** 2 / 12 + (c[0] - x0) ** 2 + (c[1] - y0) ** 2) for k, c, (p, q) in zip(A, G, cordons, strict=True))
    M = (P[0] - x0) * F[1] - (P[1] - y0) * F[0]
    return max(math.hypot(F[0] / S - M * (v[1] - y0) / J, F[1] / S + M * (v[0] - x0) / J) for c in cordons for v in c)


def _noeud(m: ModeleStructure, b: Bracon) -> str:
    q, a = m.barre(b.panne), m.barre(b.barre)
    A, B = (np.array(m.point(k).xyz) for k in (a.i, a.j))
    X = A + (B - A) * b.x / np.linalg.norm(B - A)
    for n in (q.i, q.j):
        if np.linalg.norm(np.array(m.point(n).xyz) - X) < 2e-3:
            return n
    raise DonneesInvalides(f"{b.id} : la panne {b.panne} n'arrive pas sur {b.barre} à {b.x:.2f} m.".replace(".", ",", 1))


def compression_inferieure(r: ResultatAnalyse, barre: str, bras: float) -> float:
    """Plus forte compression de la semelle inférieure sur toute la barre et sous tous les ELU, kN : max(0, -My/h - N/2)."""
    from .selection import _extremites
    from .stabilisation import moments

    e, q = _extremites(r, r.sources("ELU"))
    t = list(r._t[barre])
    N1, N2 = -e[:, t, 0], e[:, t, 6]  # traction positive ; My positif tend la semelle inférieure
    N = np.stack([N1, (N1 + N2) / 2, N2], -1)
    return float(np.maximum(0, -moments(e, q, r.longueur, t) / bras - N / 2).max())


def _boulon(d: int, classe: str, e2: float, t: float, fu: float, gm2: float) -> tuple[float, float]:
    """(cisaillement, pression diamétrale) d'un boulon isolé, filetage dans le plan, en N. e1 = 2·d0."""
    fub, d0 = CLASSES[classe][1], TROU(d)
    k1, ab = min(2.8 * e2 / d0 - 1.7, 2.5), min(E1 / 3, fub / fu, 1.0)
    av = 0.6 if classe in ("4.6", "5.6", "8.8") else 0.5
    return av * fub * BOULONS[d][0] / gm2, min(k1 * ab, 1.5) * fu * d * t / gm2  # 1,5·fu·d·t : un seul boulon (3.6.1(10))


def _verifier_un(m, b: Bracon, F: float, s, ac, arba, aa, panne, ap, espacement: float) -> tuple[list[Controle], list[Controle]]:
    """(contrôles du bracon, contrôles de la panne). F : effort transversal à la semelle, kN."""
    g, k = geometrie(m, b, arba, panne, s.d.get("h", 0.0)), m.reglages
    N = F / g.cos
    v = {"Fm": (F, "kN"), "N": (N, "kN"), "longueur": (g.longueur, "m")}
    src = b.id
    lcr, ha, t = g.longueur * 1e3, s.d.get("h", 0.0), s.d.get("t", 0.0)
    if s.forme != "L" or abs(ha - s.d.get("b", ha)) > 0.1:
        raise DonneesInvalides(f"{b.id} : une cornière à ailes égales est attendue.")
    d0, e2 = TROU(b.diametre), ha / 2  # boulon au milieu de l'aile
    if e2 < 1.2 * d0 or e2 < t + 1.05 * b.diametre:
        raise DonneesInvalides(f"{b.id} : aile trop courte pour un boulon M{b.diametre}.")
    # un seul boulon : longueur entière et excentricités prises en compte (BB.1.2(1))
    lam = lcr / math.sqrt(s.c.Iv / s.c.A) / (math.pi * math.sqrt(ac.E / ac.fy))
    Nb = ec.chi(lam, 0.34) * s.c.A * ac.fy / k.gamma_m1
    zg = s.c.zs
    ampli = 1 / max(1e-9, 1 - N * 1e3 / (math.pi**2 * ac.E * s.c.Iv / lcr**2))
    flex = N * 1e3 * ((zg - t / 2) + abs(e2 - zg)) / (s.c.Wely * ac.fy / k.gamma_m1) * ampli if ampli < 1e6 else math.inf
    Fv, Fb = _boulon(b.diametre, b.classe, e2, min(t, b.patte_t), min(ac.fu, aa.fu), k.gamma_m2)
    Nu = 2 * (e2 - 0.5 * d0) * t * ac.fu / k.gamma_m2
    faible = min((ac, aa, ap), key=lambda x: x.fu)  # pattes de l'acier du bracon, soudées à l'arbalétrier et à la panne : le plus faible des trois, avec son propre βw (4.5.3.2(6))
    fw = faible.fu / (math.sqrt(3) * beta_w(faible) * k.gamma_m2)
    pt = pattes(b, g, arba, panne)
    F_ = (N * 1e3 * g.cos, N * 1e3 * (pt.boulon_p[1] - pt.boulon_a[1]) / math.dist(pt.boulon_a, pt.boulon_p))
    sa, sp = contrainte_cordons(pt.cordons_a, gorge(b.patte_t), pt.boulon_a, F_), contrainte_cordons(pt.cordons_p, gorge(b.patte_t), pt.boulon_p, F_)
    a1 = "EN 1993-1-8, "
    r = [Controle("bracon_flambement", "Bracon comprimé, excentré sur ses boulons", "BB.1.2(1), 6.3.1 et 6.2.9", N * 1e3 / Nb + flex, src, formule="N/Nb,Rd + N·(ey + ez)/(Wel·fy)·amplification", valeurs={**v, "Nb,Rd": (Nb / 1e3, "kN"), "part de flexion": (flex, "-")}),
         Controle("bracon_net", "Bracon tendu, section nette à un boulon", a1 + "3.10.3 (3.11)", N * 1e3 / min(Nu, s.c.A * ac.fy / k.gamma_m0), src, formule="N / [2·(e2 - 0,5·d0)·t·fu/γM2]", valeurs={"Nu,Rd": (Nu / 1e3, "kN")}),
         Controle("bracon_boulon", "Bracon, boulon", a1 + "tableau 3.4", N * 1e3 / min(Fv, Fb), src, formule="N / min(Fv,Rd ; Fb,Rd)", valeurs={"Fv,Rd": (Fv / 1e3, "kN"), "Fb,Rd": (Fb / 1e3, "kN")}),
         Controle("bracon_soudure", "Bracon, soudures des deux pattes, excentrement du boulon compris", a1 + "4.5.3.3, répartition élastique", max(sa, sp) / fw, src, formule="max √(τx² + τz²) / fvw,d",
                  valeurs={"patte de l'arbalétrier": (sa, "MPa"), "patte de la panne": (sp, "MPa"), "fvw,d": (fw, "MPa"), "a": (gorge(b.patte_t), "mm")})]
    # pattes : section au bord de la semelle de l'arbalétrier, section sous la panne, plastification sous flexion et effort combinés en élastique
    ta, bo = b.patte_t, arba.d["b"] / 2 + 3
    ha_ = pt.contour_a[5][1] - pt.contour_a[3][1]
    zc = (pt.contour_a[5][1] + pt.contour_a[3][1]) / 2
    Ma = abs((pt.boulon_a[0] - bo) * F_[1] - (pt.boulon_a[1] - zc) * F_[0])
    ua = math.hypot(abs(F_[0]) / (ha_ * ta) + 6 * Ma / (ha_**2 * ta), math.sqrt(3) * F_[1] / (ha_ * ta)) / min(ac.fy, aa.fy, ap.fy)
    zp, lp = -panne.d["h"] / 2, b.patte_l
    Mp = abs(F_[0]) * (zp - pt.boulon_p[1])
    up = math.hypot(abs(F_[1]) / (lp * ta) + 6 * Mp / (lp**2 * ta), math.sqrt(3) * F_[0] / (lp * ta)) / min(ac.fy, aa.fy, ap.fy)
    r.append(Controle("bracon_patte", "Pattes du bracon, sections les plus chargées", "EN 1993-1-1, 6.2.1(5)", max(ua, up), src, formule="√((N/A + M/W)² + 3·τ²) / fy", valeurs={"arbalétrier": (ua, "-"), "panne": (up, "-"), "t": (ta, "mm")}))
    # panne : la semelle est tenue par le couple Fm·a que la panne équilibre en flexion, compté en entier au droit de l'arbalétrier
    M = F * g.a
    MR = panne.c.Wely * ap.fy / k.gamma_m1 / 1e6
    kp = 3 * ap.E * panne.c.Iy / (g.L * 1e3 * (g.a * 1e3) ** 2)  # N/mm : poutre simple sous un couple d'extrémité, rotation M·L/(3·E·I), ramenée à la semelle
    kb = ac.E * s.c.A / lcr * g.cos**2
    C = 1 / (1 / kp + 1 / kb)
    h, tw, tf, l_ = arba.d["h"], arba.d["tw"], arba.d["tf"], arba.d["b"]
    # panne, au droit de la patte : l'effort entre dans l'âme par la semelle, diffusé à 2,5 pour 1 de chaque côté (6.2.6.2) ; la patte est dans le plan de l'âme, la semelle ne fléchit pas en travers
    bp_, qd = lp + 5 * (panne.d["tf"] + (panne.d.get("r") or 0.0)), panne.d
    sw = (abs(F_[1]) / (bp_ * qd["tw"]) + 6 * Mp / (bp_**2 * qd["tw"])) / ap.fy
    lam_w = 0.932 * math.sqrt(bp_ * (qd["h"] - 2 * (qd["tf"] + (qd.get("r") or 0.0))) * ap.fy / (ap.E * qd["tw"] ** 2))
    local = Controle("bracon_panne_ame", "Panne : âme au droit de la patte du bracon", a1 + "6.2.6.2 et 6.2.6.3", sw / (1.0 if lam_w <= 0.72 else (lam_w - 0.2) / lam_w**2), src, formule="(F/(beff·tw) + 6·M/(beff²·tw)) / (ρ·fy)",
                     valeurs={"beff": (bp_, "mm"), "F": (abs(F_[1]) / 1e3, "kN"), "M": (Mp / 1e6, "kN.m")})
    If = tf * l_**3 / 12 + (h / 6 - tf) * tw**3 / 12
    a_ = espacement * 1e3
    NE = math.pi**2 * aa.E * If / a_**2
    return r, [local, Controle("bracon_panne", "Panne : flexion ajoutée par un bracon", "6.2.5", M / MR, src, formule="Fm·a / (Wel·fy/γM1)", valeurs={"a": (g.a, "m"), "M": (M, "kN.m"), "MRd": (MR, "kN.m")}),
               Controle("bracon_raideur", "Panne : rigidité offerte au bracon", "EN 1993-2, 6.3.4.2", 4 * NE / a_ / C, src, formule="(4·NE/a) / C, semelle seule et sixième d'âme", valeurs={"C": (C / 1e3, "kN/mm"), "NE": (NE / 1e3, "kN"), "a": (espacement, "m")})]


def controler(m: ModeleStructure, r: ResultatAnalyse, sorties: dict, section_de) -> None:
    """Complète les vérifications des arbalétriers et des pannes. Un maintien de semelle inférieure que rien ne matérialise rend l'arbalétrier incomplet."""
    par = {}
    for b in m.bracons:
        par.setdefault(b.barre, []).append(b)
    B = {b.id: b for b in m.barres}
    nouveaux: dict[str, dict[str, Controle]] = {}
    pose = lambda i, c: garder_le_pire(nouveaux.setdefault(i, {}), c) if i in sorties and sorties[i].etat not in ("Impossible", "Exclue") else None  # noqa: E731
    efforts: dict[str, float] = {}
    saisis = m.tous_parametres()
    for i in {v.barre for v in m.verifications if v.maintiens} | set(par):
        v = saisis.get(i) or ParametresBarre(barre=i)
        tenus = [t for t in v.maintiens if t.position in ("section", "inferieure") and 1e-3 < t.x < m.longueur(B[i]) - 1e-3] if v.deversement != "empeche" else []
        concernes = i in sorties or any(b.panne in sorties for b in par.get(i, ()))
        if not concernes:
            continue
        sans = [t.x for t in tenus if not any(abs(b.x - t.x) < 0.02 for b in par.get(i, ()))]
        if sans:
            pose(i, Controle("bracon", "Maintien de la semelle inférieure", "6.3.5.2 et 5.3.3", None, motif=f"aucun bracon ne matérialise {len(sans)} maintien(s), le premier à {sans[0]:.2f} m".replace(".", ",", 1)))
        if not par.get(i):
            continue
        xs = [0.0, *sorted({round(b.x, 3) for b in par[i]}), m.longueur(B[i])]
        for b in par[i]:
            try:
                arba, aa = section_de(B[i])
                panne, ap = section_de(B[b.panne])
                s, ac = section_de(Barre(id=b.id, i="x", j="y", profil=b.profil, materiau=b.materiau))
                _noeud(m, b)
                if i not in efforts:
                    efforts[i] = compression_inferieure(r, i, (arba.d["h"] - arba.d["tf"]) / 1e3)
                k = min(range(1, len(xs) - 1), key=lambda q: abs(xs[q] - b.x))
                du, de = _verifier_un(m, b, PART * efforts[i], s, ac, arba, aa, panne, ap, max(xs[k] - xs[k - 1], xs[k + 1] - xs[k]))
            except (DonneesInvalides, KeyError) as e:
                pose(i, Controle("bracon", "Bracon", "—", None, b.id, motif=str(e) if isinstance(e, DonneesInvalides) else f"donnée absente : {e.args[0]}"))
                continue
            for c in du:
                pose(i, c)
            for c in de:
                if c.code == "bracon_panne" and b.panne in sorties:  # s'ajoute à ce que la panne porte déjà
                    propre = sorties[b.panne].taux or 0.0
                    c.taux, c.formule = c.taux + propre, "taux propre + " + c.formule
                    c.valeurs["taux propre"] = (propre, "-")
                pose(b.panne, c)
    for i, cs in nouveaux.items():
        x = sorties[i]
        x.controles = ordonner([*x.controles, *cs.values()])
        x.etat = etat_global(x.controles)
        x.taux = max((c.taux for c in x.controles if c.taux is not None), default=None)


def generer(m: ModeleStructure, profil: str = "", materiau: str = "") -> list[Bracon]:
    """Un bracon vers chaque panne qui arrive à un maintien de semelle inférieure, de part et d'autre de l'arbalétrier."""
    P = {p.id: np.array(p.xyz) for p in m.points}
    r = []
    for v in m.verifications:
        b = next((x for x in m.barres if x.id == v.barre), None)
        if b is None:
            continue
        a, c = P[b.i], P[b.j]
        u = (c - a) / np.linalg.norm(c - a)
        for t in v.maintiens:
            if t.position not in ("section", "inferieure"):
                continue
            X = a + u * t.x
            for q in m.barres:
                if q.id == b.id or min(np.linalg.norm(P[q.i] - X), np.linalg.norm(P[q.j] - X)) > 2e-3:
                    continue
                w = (P[q.j] - P[q.i]) / np.linalg.norm(P[q.j] - P[q.i])
                if abs(w[2]) < 0.2 and abs(float(w @ u)) < 0.2:
                    r.append(Bracon(id=f"BR{len(r) + 1}", barre=b.id, x=round(t.x, 4), panne=q.id, profil=profil, materiau=materiau or q.materiau))
    return r


def dimensionner(m: ModeleStructure, r: ResultatAnalyse, section_de, disponibles) -> str:
    """Même cornière, même boulon et mêmes pattes pour tous les bracons : les plus légers qui conviennent. Rend un compte rendu."""
    if not m.bracons:
        return ""
    B = {b.id: b for b in m.barres}
    candidats = [c for c in CORNIERES if c in disponibles]
    if not candidats:
        raise DonneesInvalides("Aucune cornière à ailes égales au catalogue pour les bracons.")
    F = {}
    for profil in candidats:
        for d, (pt_, pl_) in ((d, q) for d in (12, 16, 20) for q in PATTES):
            choix = {"profil": profil, "diametre": d, "patte_t": pt_, "patte_l": pl_}
            ok = True
            for b in m.bracons:
                try:
                    arba, aa = section_de(B[b.barre])
                    panne, ap = section_de(B[b.panne])
                    if b.barre not in F:
                        F[b.barre] = compression_inferieure(r, b.barre, (arba.d["h"] - arba.d["tf"]) / 1e3)
                    s, ac = section_de(Barre(id=b.id, i="x", j="y", profil=profil, materiau=b.materiau))
                    du, _ = _verifier_un(m, b.model_copy(update=choix), PART * F[b.barre], s, ac, arba, aa, panne, ap, 1.0)
                except DonneesInvalides:
                    ok = False
                    break
                if any(c.taux > 1 for c in du):
                    ok = False
                    break
            if ok:
                for b in m.bracons:
                    b.profil, b.diametre, b.patte_t, b.patte_l = profil, d, pt_, pl_
                return f"{len(m.bracons)} bracons {profil}, un boulon M{d} {m.bracons[0].classe} et une patte soudée de {pt_:g} mm à chaque bout, effort jusqu'à {PART * max(F.values()):.1f} kN".replace(".", ",")
    for b in m.bracons:
        b.profil, b.diametre, b.patte_t, b.patte_l = candidats[-1], 20, *PATTES[-1]
    return f"{len(m.bracons)} bracons : aucune cornière du catalogue ne suffit"


def en_barres(m: ModeleStructure, section_de) -> ModeleStructure:
    """Copie du modèle où chaque bracon est une barre entre la semelle inférieure et la panne : pour la maquette, le débit et les plans, jamais pour l'analyse."""
    if not any(b.profil for b in m.bracons):
        return m
    n = m.model_copy(update={"points": list(m.points), "barres": list(m.barres)})
    P = {p.id: np.array(p.xyz) for p in m.points}
    from .analytique import axes_locaux

    for b in m.bracons:
        if not b.profil:
            continue
        a, q = m.barre(b.barre), m.barre(b.panne)
        arba, panne = section_de(a)[0], section_de(q)[0]
        g, k = geometrie(m, b, arba, panne, section_de(Barre(id=b.id, i="x", j="y", profil=b.profil, materiau=b.materiau))[0].d["h"]), _noeud(m, b)
        R = axes_locaux(P[a.i], P[a.j], a.angle)
        w = P[q.j] - P[q.i] if k == q.i else P[q.i] - P[q.j]
        w = w / np.linalg.norm(w)
        bas, haut = P[k] + w * g.ya + R[2] * g.za, P[k] + w * g.d + R[2] * g.zb
        n.points += [Point(id=f"{b.id}.a", x=bas[0], y=bas[1], z=bas[2]), Point(id=f"{b.id}.b", x=haut[0], y=haut[1], z=haut[2])]
        # aile boulonnée (axe z de la cornière) dans le plan des pattes, tournée vers la panne
        u = (haut - bas) / np.linalg.norm(haut - bas)
        v = R[2] - (R[2] @ u) * u
        v = v / np.linalg.norm(v)
        A0 = axes_locaux(bas, haut, 0.0)
        ang = max((math.degrees(math.atan2(e * float(v @ A0[1]), float(v @ A0[2]))) for e in (1, -1)), key=lambda q: float(axes_locaux(bas, haut, q)[2] @ v))
        n.barres.append(Barre(id=b.id, i=f"{b.id}.a", j=f"{b.id}.b", profil=b.profil, materiau=b.materiau, nature="Bracon", groupe="Bracons", angle=ang))
    return n
