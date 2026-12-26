"""Rigidité en rotation des assemblages : méthode des composants, EN 1993-1-8:2005, 6.3, et classement, 5.2.

Chaque composant est un ressort de raideur E·ki (tableau 6.11). Leur assemblage donne la rigidité initiale Sj,ini, puis la courbe moment-rotation (6.27 et 6.28b).
Unités : N, mm. Domaine : I et H, platines d'about boulonnées, barres soudées sur la semelle d'un poteau, pieds de poteau à deux files de tiges ; un seul côté tendu ; boulons non précontraints ou
précontraints (la raideur du tableau est la même tant qu'ils ne décollent pas). La norme demande un effort normal d'au plus 5 % de la résistance de la poutre (6.3.1(1)) ; au-delà, la rigidité n'est pas rendue.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..domaine.erreurs import DonneesInvalides
from ..domaine.qualification import Methode, Statut, declarer
from . import ec3_assemblages as ea
from .ec3_barres import Acier, Coefficients, Section

E = 210000.0
INFINI = math.inf
# hauteur de tête (ISO 4014), hauteur d'écrou (ISO 4032), épaisseur de rondelle (ISO 7089)
VISSERIE = {12: (7.5, 10.8, 2.5), 14: (8.8, 12.8, 2.5), 16: (10, 14.8, 3), 18: (11.5, 15.8, 3), 20: (12.5, 18, 3), 22: (14, 19.4, 3), 24: (15, 21.5, 4), 27: (17, 23.8, 4), 30: (18.7, 25.6, 4), 36: (22.5, 31, 5)}


@dataclass
class Rigidite:
    """Comportement en rotation. Sini en N.mm/rad, MRd en N.mm."""

    Sini: float
    MRd: float
    psi: float  # exposant de la courbe (tableau 6.8)
    eta: float  # coefficient de rigidité de l'analyse élastique (tableau 5.2)
    composants: dict[str, float] = field(default_factory=dict)  # raideurs ki, mm
    z: float = 0.0
    notes: list[str] = field(default_factory=list)

    def mu(self, M: float) -> float:
        m = abs(M)
        return 1.0 if m <= 2 / 3 * self.MRd else (1.5 * min(m, self.MRd) / self.MRd) ** self.psi

    def secante(self, M: float) -> float:
        """Sj à prendre pour le moment M (6.27). Au-delà de Mj,Rd, la courbe est un palier : la valeur rendue est celle de Mj,Rd."""
        return self.Sini / self.mu(M)

    def courbe(self, n: int = 12) -> list[tuple[float, float]]:
        """Points (rotation en rad, moment en N.mm) jusqu'à Mj,Rd."""
        ms = [0.0, *(self.MRd * (2 / 3 + i / (3 * n)) for i in range(n + 1))]
        return [(m / self.secante(m), m) for m in ms]

    def classe(self, I: float, L: float, kb: float = 25.0) -> str:
        """Classement par rigidité d'un assemblage poutre-poteau (5.2.2.5). kb : 8 si un contreventement réduit d'au moins 80 % les déplacements horizontaux, 25 sinon."""
        k = E * I / L
        return "rigide" if self.Sini >= kb * k else "articulé" if self.Sini <= 0.5 * k else "semi-rigide"

    def classe_pied(self, I: float, L: float, elancement: float | None = None) -> str:
        """Classement d'un pied de poteau (5.2.2.5(2)). elancement : λ̄0 du poteau supposé articulé aux deux bouts, dans une ossature contreventée ; None : ossature déplaçable."""
        k = E * I / L
        if elancement is None:
            r = self.Sini >= 30 * k
        else:
            r = elancement <= 0.5 or elancement < 3.93 and self.Sini >= 7 * (2 * elancement - 1) * k or self.Sini >= 48 * k
        return "rigide" if r else "semi-rigide"


def longueur_boulon(d: int, serrage: float) -> float:
    """Lb (tableau 6.11) : serrage, deux rondelles, demi-hauteurs de tête et d'écrou."""
    tete, ecrou, rondelle = VISSERIE[d]
    return serrage + 2 * rondelle + (tete + ecrou) / 2


def _serie(*k: float) -> float:
    s = sum(0.0 if math.isinf(x) else 1 / x for x in k)
    return 1 / s if s else INFINI


def _parts(rangs: list[float], m: float, e: float, premiere: float | None = None) -> list[float]:
    """Longueur efficace de chaque rangée : la plus petite de celle de la rangée seule et de sa part dans le groupe (tableaux 6.4 et 6.6). premiere : αm de la rangée voisine d'une semelle."""
    r = []
    for i in range(len(rangs)):
        bas = rangs[i + 1] - rangs[i] if i + 1 < len(rangs) else None
        haut = rangs[i] - rangs[i - 1] if i else None
        nc = premiere if i == 0 and premiere else 4 * m + 1.25 * e
        x = [2 * math.pi * m, nc]
        if haut and bas:
            x += [(haut + bas) / 2]
        elif haut or bas:
            p = haut or bas
            x += [math.pi * m + p, 0.5 * p + (nc - (2 * m + 0.625 * e))]
        r.append(min(x))
    return r


def encastrement(p: ea.PlatineEncastrement, poutre: Section, ap: Acier, poteau: ea.Poteau | None, k: Coefficients, Lb: float | None = None) -> Rigidite:
    """Platine d'about boulonnée. poteau None : joint de continuité entre deux platines identiques. Lb : longueur de calcul du boulon, sinon celle des boulons normalisés."""
    r = ea.encastrement(p, poutre, ap, poteau, k)
    b, d, comp, notes = p.boulon, poutre.d, {}, []
    rangs = sorted(p.rangees)
    y_c = p.u_haut + d["h"] - d["tf"] / 2
    ids = [i for i, y in enumerate(rangs) if y_c - y > 0.05 * d["h"]]
    actives = [q for q, f in enumerate(r.FRd) if f > 1e-6]  # rangées qui travaillent en traction dans le calcul de résistance
    if not actives:
        raise DonneesInvalides("Aucune rangée de boulons tendue : rigidité non calculable.")
    e = (p.bp - p.w) / 2
    m = (p.w - d["tw"]) / 2 - 0.8 * math.sqrt(2) * p.a_w
    hors = [q for q, i in enumerate(ids) if rangs[i] < p.u_haut]
    dedans = [q for q, i in enumerate(ids) if rangs[i] >= p.u_haut]
    parts: dict[int, tuple[float, float]] = {q: (r.detail[q]["platine"].l1, r.detail[q]["platine"].m) for q in hors}
    if dedans:
        al = r.detail[dedans[0]]["alpha"]
        for q, L in zip(dedans, _parts([rangs[ids[q]] for q in dedans], m, e, max(al * m, 4 * m + 1.25 * e) if al else None), strict=True):
            parts[q] = (L, m)
    serrage = p.tp + (poteau.section.d["tf"] if poteau else p.tp)
    k10 = 1.6 * b.As / (Lb or longueur_boulon(b.d, serrage))
    keffs, zs = [], []
    if poteau:
        s = poteau.section.d
        dc, rc = s["h"] - 2 * (s["tf"] + (s.get("r") or 0.0)), s.get("r") or 0.0
        mc, ec = (p.w - s["tw"]) / 2 - 0.8 * rc, (s["b"] - p.w) / 2
        lc = _parts([rangs[i] for i in ids], mc, ec)
    for q in actives:
        L, mm = parts[q]
        k5 = 0.9 * L * p.tp**3 / mm**3
        if poteau:
            k3, k4 = 0.7 * lc[q] * s["tw"] / dc, 0.9 * lc[q] * s["tf"] ** 3 / mc**3
            keffs.append(_serie(k3, k4, k5, k10))
            comp |= {f"k3, rangée {q + 1}": k3, f"k4, rangée {q + 1}": k4}
        else:
            keffs.append(_serie(k5, k5, k10))
        comp[f"k5, rangée {q + 1}"] = k5
        zs.append(r.z[q])
    comp["k10"] = k10
    zeq = sum(a * z * z for a, z in zip(keffs, zs, strict=True)) / sum(a * z for a, z in zip(keffs, zs, strict=True))
    keq = sum(a * z for a, z in zip(keffs, zs, strict=True)) / zeq
    k1 = k2 = INFINI
    if poteau:
        k1, k2 = _ame(p, poutre, poteau, zeq)
        if p.raidisseur_comprime:
            k2 = INFINI
            notes.append("Âme raidie en compression : k2 infini (tableau 6.10).")
    comp |= {"k1": k1, "k2": k2, "keq": keq}
    return Rigidite(E * zeq**2 * _serie(k1, k2, keq), r.MRd, 2.7, 2.0 if poteau else 3.0, comp, zeq, notes)


def _ame(p: ea.PlatineEncastrement, poutre: Section, poteau: ea.Poteau, z: float) -> tuple[float, float]:
    s, rc = poteau.section.d, poteau.section.d.get("r") or 0.0
    k1 = 0.38 * poteau.section.c.Avz / (poteau.beta * z) if poteau.beta > 0 else INFINI
    debord = max(0.0, p.hp - p.u_haut - poutre.d["h"])
    sp = p.tp + max(0.0, min(p.tp, debord - math.sqrt(2) * p.a_f))
    beff = poutre.d["tf"] + 2 * math.sqrt(2) * p.a_f + 5 * (s["tf"] + rc) + sp
    return k1, 0.7 * beff * s["tw"] / (s["h"] - 2 * (s["tf"] + rc))


def soude(poutre: Section, af: float, poteau: ea.Poteau, MRd: float) -> Rigidite:
    """Poutre soudée sur la semelle d'un poteau en I ou H : composants 1, 2 et 3 (tableau 6.9)."""
    if poutre.forme not in ("I", "IPN", "PRS") or poteau.section.forme not in ("I", "IPN", "PRS"):
        raise DonneesInvalides("Rigidité d'un assemblage soudé : poutre et poteau en I ou H attendus.")
    s, rc, z = poteau.section.d, poteau.section.d.get("r") or 0.0, poutre.d["h"] - poutre.d["tf"]
    beff = poutre.d["tf"] + 2 * math.sqrt(2) * af + 5 * (s["tf"] + rc)
    k2 = 0.7 * beff * s["tw"] / (s["h"] - 2 * (s["tf"] + rc))
    k1 = 0.38 * poteau.section.c.Avz / (poteau.beta * z) if poteau.beta > 0 else INFINI
    return Rigidite(E * z**2 * _serie(k1, k2, k2), MRd, 2.7, 2.0, {"k1": k1, "k2": k2, "k3": k2}, z)


def pied(p: ea.PiedPoteau, s: Section, k: Coefficients, N: float, M: float) -> Rigidite:
    """Pied de poteau en I ou H (6.3.4 et tableau 6.12). N : compression positive. La rigidité dépend de l'excentricité e = M/N."""
    if s.forme not in ("I", "IPN", "PRS") or not p.entraxe or p.tiges < 4:
        raise DonneesInvalides("Rigidité d'un pied : profilé en I ou H et deux files de tiges attendus.")
    h, tf, b = s.d["h"], s.d["tf"], s.d["b"]
    c, As = p.c(k), ea.BOULONS[p.d_tige][0]
    Ec = 22000 * ((p.fck + 8) / 10) ** 0.3
    beff, leff_c = tf + c + min(c, (p.hp - h) / 2), min(p.bp, b + 2 * c)
    k13 = Ec * math.sqrt(beff * leff_c) / (1.275 * E)
    mx = (p.entraxe - h) / 2 - 0.8 * math.sqrt(2) * p.a
    if mx <= 0:
        raise DonneesInvalides("Rigidité d'un pied : tiges placées entre les semelles, cas non programmé.")
    ex, w, e_ = p.pince, p.ecart, (p.bp - p.ecart) / 2
    leff = min(4 * mx + 1.25 * ex, 2 * math.pi * mx, 0.5 * p.bp, 0.5 * w + 2 * mx + 0.625 * ex, e_ + 2 * mx + 0.625 * ex, math.pi * mx + 2 * e_, math.pi * mx + w)
    Lb = 8 * p.d_tige + 30 + p.tp + (VISSERIE[p.d_tige][1] / 2 + VISSERIE[p.d_tige][2] if p.d_tige in VISSERIE else p.d_tige)
    levier = Lb <= 8.8 * mx**3 * As / (leff * p.tp**3)  # tableau 6.2
    k15, k16 = (0.85 if levier else 0.425) * leff * p.tp**3 / mx**3, (1.6 if levier else 2.0) * As / Lb
    nf = p.tiges / 4  # paires de tiges par file
    kT, kC = _serie(k15 * nf, k16 * nf), k13
    zc, zt = (h - tf) / 2, p.entraxe / 2
    comp = {"k13": k13, "k15": k15, "k16": k16}
    MRd, _ = ea.moment_pied(p, s, k, N)
    M = abs(M)
    ecc = M / N if abs(N) > 1.0 else INFINI
    # sous faible excentricité les deux semelles restent comprimées ; sinon une file de tiges travaille
    if N > 0 and M <= N * zc:
        z, S, ek = 2 * zc, _serie(kC, kC), 0.0
    elif N < 0 and M <= -N * zt:
        z, S, ek = 2 * zt, _serie(kT, kT), 0.0
    else:
        z, S, ek = zc + zt, _serie(kT, kC), (zc * kC - zt * kT) / (kT + kC)
    # tableau 6.12 : e/(e + ek), où la norme compte N positif en traction ; ici la compression est positive, d'où le signe
    f = 1.0 if math.isinf(ecc) else ecc / (ecc - ek)
    if not f > 0:
        raise DonneesInvalides("Rigidité d'un pied : excentricité hors du domaine du tableau 6.12.")
    return Rigidite(E * z**2 * S * f, MRd, 2.7, 3.0, comp, z, ["Effet de levier dans la platine." if levier else "Pas d'effet de levier dans la platine."])


def rotation_suffisante(p: ea.PlatineEncastrement, r: ea.ResultatEncastrement, poteau: ea.Poteau | None) -> tuple[bool, str]:
    """Capacité de rotation pour une analyse plastique (6.4.2(2)) : la flexion de la semelle du poteau ou de la platine gouverne, et t ≤ 0,36·d·√(fub/fy)."""
    flexion = [("platine", p.tp, p.acier.fy)] + ([("semelle du poteau", poteau.section.d["tf"], poteau.acier.fy)] if poteau else [])
    qui = {"Platine": "platine", "Semelle du poteau": "semelle du poteau"}
    g = next((v for k_, v in qui.items() if r.dominant.startswith(k_)), None)
    if g is None:
        return False, f"composant déterminant : {r.dominant.lower()}"
    t, fy = next((t, fy) for n, t, fy in flexion if n == g)
    lim = 0.36 * p.boulon.d * math.sqrt(p.boulon.fub / fy)
    return t <= lim, f"{g} : t = {t:g} mm pour {lim:.1f} mm au plus".replace(".", ",")


_WJ = "Weynand et Jaspart, IPE 220 / HEB 140 ; SCIA, platine débordante IPE 220 / HEB 140"
declarer(Methode(Statut.CAS_REFERENCE, _WJ, "Platine d'about, poteau en I ou H, une ou deux rangées tendues"), "encastrement:rigidite")
declarer(Methode(Statut.IMPLEMENTE), "pied:rigidite", "soude:rigidite", "continuite:rigidite")
