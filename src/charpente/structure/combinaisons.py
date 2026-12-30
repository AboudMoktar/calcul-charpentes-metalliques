"""Combinaisons d'actions selon l'EN 1990:2002 : expression (6.10), états limites de service, situations accidentelles (6.11b) et sismiques (6.12b).

Les coefficients proposés sont les valeurs RECOMMANDÉES de la norme, avec leur tableau. L'annexe nationale peut les changer : l'utilisateur les confirme
ou les remplace avant de générer, et l'origine est inscrite dans chaque combinaison.
"""

from __future__ import annotations

import itertools
import math
import re
from dataclasses import dataclass, field

from ..domaine.erreurs import DonneesInvalides
from .modele import CasCharge, Combinaison, ModeleStructure

# EN 1990:2002, tableau A1.1 : (ψ0, ψ1, ψ2)
PSI = {
    "A : habitation": (0.7, 0.5, 0.3), "B : bureaux": (0.7, 0.5, 0.3), "C : réunion": (0.7, 0.7, 0.6), "D : commerce": (0.7, 0.7, 0.6), "E : stockage": (1.0, 0.9, 0.8),
    "F : véhicules ≤ 30 kN": (0.7, 0.7, 0.6), "G : véhicules de 30 à 160 kN": (0.7, 0.5, 0.3), "H : toits": (0.0, 0.0, 0.0),
    "Neige, altitude > 1000 m": (0.7, 0.5, 0.2), "Neige, altitude ≤ 1000 m": (0.5, 0.2, 0.0), "Vent": (0.6, 0.2, 0.0), "Température (hors incendie)": (0.6, 0.5, 0.0),
    "Pont roulant": (1.0, 0.9, 0.9),  # EN 1991-3:2006, tableau A.2 ; ψ2 : part permanente du pont, prise égale à ψ1 faute de donnée
}
TOITS, PONT, APLOMB, STABILISATION, SEISME = "H : toits", "Pont roulant", "Défaut d'aplomb", "Stabilisation", "Séisme"
ORIGINE = "EN 1990:2002, (6.10) et valeurs recommandées des tableaux A1.1 et A1.2(B)"
LIMITE = 1000


@dataclass
class Reglages:
    gamma_g_sup: float = 1.35
    gamma_g_inf: float = 1.0
    gamma_q: float = 1.5
    gamma_pont: float = 1.35  # EN 1991-3, A.2
    psi: dict[str, tuple[float, float, float]] = field(default_factory=lambda: dict(PSI))
    elu: bool = True
    els_caracteristique: bool = True
    els_frequente: bool = False
    els_quasi_permanente: bool = False
    accidentelles: bool = True  # (6.11b), une action accidentelle à la fois
    damiers: bool = False  # chaque cas d'exploitation présent ou absent, et non tous ensemble
    origine: str = ORIGINE


def reglages(m: ModeleStructure) -> Reglages:
    """Coefficients de l'annexe nationale du modèle, ou valeurs recommandées."""
    a = m.annexe
    neuf = Reglages(a.v("gamma_g_sup"), a.v("gamma_g_inf"), a.v("gamma_q"), a.v("gamma_pont"), {**PSI, **a.psi})
    if a.valeurs or a.psi or a.nom:
        neuf.origine = a.origine("EN 1990:2002, (6.10)")
    return neuf


def categorie_probable(c: CasCharge) -> str:
    """Seules les natures sans ambiguïté sont reconnues ; une charge d'exploitation doit être classée par l'utilisateur."""
    return c.categorie or {"Vent": "Vent", "Thermique": "Température (hors incendie)"}.get(c.nature, "")


def generer(m: ModeleStructure, r: Reglages | None = None, limite: int = LIMITE) -> list[Combinaison]:
    """Neiges, vents et températures : un seul cas de chaque nature à la fois. Charges d'exploitation : ensemble ou absentes, ou en damier.

    Ponts roulants : une position à la fois. Entretien des toitures : jamais avec la neige ou le vent."""
    r = r or reglages(m)
    G = [c.id for c in m.cas if c.nature == "Permanente"]
    var = [c for c in m.cas if c.nature not in ("Permanente", "Accidentelle") and c.categorie not in (APLOMB, STABILISATION, SEISME)]
    if not G:
        raise DonneesInvalides("Aucun cas permanent : la combinaison (6.10) n'a pas de sens sans lui.")
    sans = [c.id for c in var if categorie_probable(c) not in r.psi]
    if sans:
        raise DonneesInvalides("Choisissez la catégorie EN 1990 (tableau A1.1) des cas : " + ", ".join(sans) + ".")
    psi = {c.id: r.psi[categorie_probable(c)] for c in var}
    groupes: list[list[tuple[str, ...]]] = []
    exploitation = tuple(c.id for c in var if c.nature in ("Exploitation", "Autre") and categorie_probable(c) not in (TOITS, PONT))
    toits = tuple(c.id for c in var if c.nature in ("Exploitation", "Autre") and categorie_probable(c) == TOITS)
    ponts = [(c.id,) for c in var if categorie_probable(c) == PONT]
    climat = {c.id for c in var if c.nature in ("Neige", "Vent")}
    gq = {c.id: r.gamma_pont if categorie_probable(c) == PONT else r.gamma_q for c in var}
    if exploitation:
        if r.damiers:
            if 2 ** len(exploitation) > limite:
                raise DonneesInvalides(f"{len(exploitation)} cas d'exploitation en damier : trop de combinaisons. Regroupez des cas.")
            groupes.append([c for n in range(len(exploitation) + 1) for c in itertools.combinations(exploitation, n)])
        else:
            groupes.append([(), exploitation])
    if toits:
        groupes.append([(), toits])
    if ponts:  # une seule position du pont à la fois
        groupes.append([(), *ponts])
    for nature in ("Neige", "Vent", "Thermique"):
        cas = [(c.id,) for c in var if c.nature == nature]
        if cas:
            groupes.append([(), *cas])
    sorties: dict[tuple, Combinaison] = {}
    rang = {"ELU": 0, "ELS": 0, "ACC": 0}
    accidents = [c.id for c in m.cas if c.nature == "Accidentelle" and c.categorie != SEISME] if r.accidentelles else []

    def ajouter(type_, facteurs, nom, article, prefixe=""):
        p = prefixe or type_
        f = {k: round(v, 6) for k, v in facteurs.items() if v}
        cle = (p, tuple(sorted(f.items())))
        if not f or cle in sorties:
            return
        rang[p] += 1
        sorties[cle] = Combinaison(id=f"{p}{rang[p]}", nom=nom, type=type_, facteurs=f, origine=f"{r.origine} — {article}")
        if len(sorties) > limite:
            raise DonneesInvalides(f"Plus de {limite} combinaisons : regroupez des cas de charge.")

    for choix in itertools.product(*groupes) if groupes else [()]:
        actifs = [g for g in choix if g]
        if toits and toits in actifs and any(climat & set(g) for g in actifs):
            continue  # l'entretien des toitures ne se cumule ni avec la neige ni avec le vent (EN 1991-1-1, 3.3.2(1))
        meneurs = actifs or [()]
        for gg, nom_g in ((r.gamma_g_sup, "G défavorable"), (r.gamma_g_inf, "G favorable")):
            if r.elu:
                for tete in meneurs:
                    f = dict.fromkeys(G, gg)
                    for g in actifs:
                        for q in g:
                            f[q] = gq[q] * (1.0 if g == tete else psi[q][0])
                    ajouter("ELU", f, nom_g + (f", {' + '.join(tete)} dominant" if tete else ""), "STR/GEO, (6.10)")
        for a in accidents:  # dominante à ψ1, la plus forte des deux valeurs permises (tableau A1.3) ; le choix de ψ2 revient à l'annexe nationale
            for tete in meneurs:
                f = {**dict.fromkeys(G, 1.0), a: 1.0}
                for g in actifs:
                    for q in g:
                        f[q] = psi[q][1 if g == tete else 2]
                ajouter("ELU", f, f"Accident {a}" + (f", {' + '.join(tete)} dominant" if tete else ""), "(6.11b)", "ACC")
        for tete in meneurs:
            for oui, titre, article, a, b in ((r.els_caracteristique, "caractéristique", "(6.14b)", None, 0), (r.els_frequente, "fréquente", "(6.15b)", 1, 2),
                                              (r.els_quasi_permanente, "quasi permanente", "(6.16b)", 2, 2)):
                if oui:
                    f = dict.fromkeys(G, 1.0)
                    for g in actifs:
                        for q in g:
                            f[q] = (1.0 if a is None else psi[q][a]) if g == tete else psi[q][b]
                    ajouter("ELS", f, titre.capitalize() + (f", {' + '.join(tete)} dominant" if tete else ""), article)
    return [*_avec_aplomb(m, list(sorties.values())), *_sismiques(m, G, exploitation + toits + tuple(p[0] for p in ponts[:1]), psi)]


def _sismiques(m: ModeleStructure, G: list[str], exploitation: tuple[str, ...], psi: dict) -> list[Combinaison]:
    """G + Σψ2·Q ± E (EN 1990, (6.12b)), E = ±EX ± 0,3·EY et ±0,3·EX ± EY (EN 1998-1, 4.3.3.5.1). Neige : son ψ2, s'il n'est pas nul. Une seule position de pont. Imperfections dans le sens de E."""
    ids = {c.id for c in m.cas if c.categorie == SEISME}
    vecteurs = [v for v in (m.seisme or {}).get("vecteurs", []) if set(v) <= ids]
    if not vecteurs and not {"SX", "SY"} <= ids:
        return []
    aplomb, stab = {c.id for c in m.cas if c.categorie == APLOMB}, [c.id for c in m.cas if c.categorie == STABILISATION]
    neige = max(((c.id, psi[c.id][2]) for c in m.cas if c.nature == "Neige"), key=lambda x: x[1], default=None)
    base = {**dict.fromkeys(G, 1.0), **{q: psi[q][2] for q in exploitation if psi[q][2]}, **({neige[0]: neige[1]} if neige and neige[1] else {})}
    r = []
    if vecteurs:
        return _modales(m, vecteurs, base, aplomb, stab)
    for x, y in ((1, 0.3), (0.3, 1)):
        for sx in (1, -1):
            for sy in (1, -1):
                f = {**base, "SX": x * sx, "SY": y * sy}
                for q, v in base.items():
                    if x == 1 and f"{q}_AX" in aplomb:
                        f[f"{q}_AX"] = v * sx
                    if y == 1 and f"{q}_AY" in aplomb:
                        f[f"{q}_AY"] = v * sy
                f |= dict.fromkeys(stab, float(sy))
                r.append(Combinaison(id=f"SIS{len(r) + 1}", type="ELU", nom=f"Séisme {'+' if sx > 0 else '-'}{x:g} X {'+' if sy > 0 else '-'}{y:g} Y".replace(".", ","), facteurs={k: round(v, 6) for k, v in f.items()},
                                     origine="EN 1990:2002, (6.12b) ; EN 1998-1:2004, 4.3.3.5.1"))
    return r


def _modales(m: ModeleStructure, vecteurs: list[dict[str, float]], base: dict[str, float], aplomb: set[str], stab: list[str]) -> list[Combinaison]:
    """G + Σψ2·Q ± chaque répartition de l'analyse modale (structure.seisme_modal). Imperfections dans le sens de la plus forte résultante horizontale."""
    H: dict[str, list[float]] = {}
    for c in m.charges_points:
        h = H.setdefault(c.cas, [0.0, 0.0])
        h[0], h[1] = h[0] + c.fx, h[1] + c.fy
    r = []
    for n, v in enumerate(vecteurs, 1):
        h = [sum(k * H.get(q, (0.0, 0.0))[d] for q, k in v.items()) for d in (0, 1)]
        axe = "X" if abs(h[0]) >= abs(h[1]) else "Y"
        for s in (1, -1):
            sens = float(s if h["XY".index(axe)] >= 0 else -s)
            f = {**base, **{q: s * k for q, k in v.items()}, **{f"{q}_A{axe}": k * sens for q, k in base.items() if f"{q}_A{axe}" in aplomb}, **dict.fromkeys(stab, sens)}
            r.append(Combinaison(id=f"SIS{len(r) + 1}", type="ELU", nom=f"Séisme modal, répartition {n}, sens {'+' if s > 0 else '-'}", facteurs={q: round(k, 6) for q, k in f.items()},
                                 origine="EN 1990:2002, (6.12b) ; EN 1998-1:2004, 4.3.3.3 et 4.3.3.5"))
    return r


def _avec_aplomb(m: ModeleStructure, combis: list[Combinaison]) -> list[Combinaison]:
    """Effets des imperfections aux ELU, avec le coefficient 1 : ils sont déjà tirés des efforts de calcul, ou suivent ceux de leur cas.

    Défaut d'aplomb (5.3.2(7)) : cas « X_AX » et « X_AY » qui accompagnent chaque cas X, dans le sens du vent s'il y en a un, sinon dans les quatre directions, une à la fois.
    Stabilisation (5.3.3) : cas STAB, dans le sens du vent longitudinal ; avec un vent transversal, un seul sens est étudié."""
    ids = {c.id for c in m.cas if c.categorie == APLOMB}
    stab = [c.id for c in m.cas if c.categorie == STABILISATION]
    if not ids and not stab:
        return combis
    noms, r = {c.id: c.nom for c in m.cas}, []
    for c in combis:
        if c.type != "ELU":
            r.append(c)
            continue
        vent = next((t.group(1) for q in c.facteurs if (t := re.match(r"Vent ([+-][XY])", noms.get(q, "")))), None)
        for k, d in enumerate([vent] if vent else ["+X", "-X", "+Y", "-Y"]):
            s = 1 if d[0] == "+" else -1
            plus = {f"{q}_A{d[1]}": round(s * v, 6) for q, v in c.facteurs.items() if f"{q}_A{d[1]}" in ids}
            plus |= dict.fromkeys(stab, float(s) if d[1] == "Y" else 1.0)
            r.append(c.model_copy(update={"id": c.id + ("" if vent else "abcd"[k]), "nom": f"{c.nom}, imperfections {d}", "facteurs": {**c.facteurs, **plus}}))
    return r


def defaut_aplomb(hauteur: float, poteaux: int, phi0: float = 1 / 200) -> tuple[float, str]:
    """φ = φ0·αh·αm (EN 1993-1-1, 5.3.2(3)a). hauteur en m, poteaux : nombre de poteaux d'une file portant au moins 50 % de la charge moyenne."""
    if hauteur <= 0 or poteaux < 1:
        raise DonneesInvalides("Hauteur et nombre de poteaux : valeurs positives attendues.")
    ah = min(1.0, max(2 / 3, 2 / math.sqrt(hauteur)))
    am = math.sqrt(0.5 * (1 + 1 / poteaux))
    return phi0 * ah * am, "EN 1993-1-1, 5.3.2(3)a : " + f"φ0 = 1/{1 / phi0:.0f} ; αh = {ah:.3f} ; αm = {am:.3f}".replace(".", ",")
