"""Combinaisons d'actions selon l'EN 1990:2002 : expressions (6.10), ou (6.10a) et (6.10b), états limites de service, situations accidentelles (6.11b) et sismiques (6.12b).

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
EXPLOITATION = "exploitation des planchers"
TOITS, PONT, APLOMB, STABILISATION, SEISME = "H : toits", "Pont roulant", "Défaut d'aplomb", "Stabilisation", "Séisme"
ORIGINE = "EN 1990:2002, (6.10) et valeurs recommandées des tableaux A1.1 et A1.2(B)"
LIMITE = 1500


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
    expression: str = "6.10"  # « 6.10 », « 6.10ab », ou « 6.10a permanentes seules » (EN 1990, tableau A1.2(B), note 1)
    xi: float = 0.85
    geo: bool = False  # jeu C du tableau A1.2(C), pour le sol
    gamma_g_geo: float = 1.0
    gamma_q_geo: float = 1.3
    accident: str = "psi1"


def reglages(m: ModeleStructure) -> Reglages:
    """Coefficients de l'annexe nationale du modèle, ou valeurs recommandées."""
    a = m.annexe
    neuf = Reglages(a.v("gamma_g_sup"), a.v("gamma_g_inf"), a.v("gamma_q"), a.v("gamma_pont"), {**PSI, **a.psi}, expression=a.expression, xi=a.v("xi"), geo=m.approche_sol == "1", gamma_g_geo=a.v("gamma_g_geo"), gamma_q_geo=a.v("gamma_q_geo"), accident=a.accident)
    if a.valeurs or a.psi or a.nom or a.expression != "6.10" or a.accident != "psi1":
        neuf.origine = a.origine("EN 1990:2002, " + ("(6.10)" if a.expression == "6.10" else "(6.10a) et (6.10b)"))
    return neuf


def categorie_probable(c: CasCharge) -> str:
    """Seules les natures sans ambiguïté sont reconnues ; une charge d'exploitation doit être classée par l'utilisateur."""
    return c.categorie or {"Vent": "Vent", "Thermique": "Température (hors incendie)"}.get(c.nature, "")


def alternees(ids: list[str]) -> list[tuple[str, ...]]:
    """Dispositions de travées chargées et vides qui donnent les extrêmes d'une poutre continue : aucune, toutes, une sur deux dans les deux ordres, et autour de chaque appui, deux travées voisines puis une sur deux (moment et réaction les plus forts), et la disposition contraire (réaction la plus faible, soulèvement).

    Les cas se suivent dans l'ordre des travées. 2n + 2 dispositions au plus, au lieu de 2ⁿ ; l'essai test_groupes_charges montre qu'elles donnent la même enveloppe."""
    n = len(ids)
    motifs = [set(), set(range(n)), set(range(0, n, 2)), set(range(1, n, 2))]
    voisines = [{*range(k, -1, -2), *range(k + 1, n, 2)} for k in range(n - 1)]
    motifs += voisines + [set(range(n)) - x for x in voisines]
    return list(dict.fromkeys(tuple(ids[k] for k in sorted(x)) for x in motifs))


def _options(ids: list[str], mode: str, limite: int) -> list[tuple[str, ...]]:
    if mode == "ensemble":
        return [(), tuple(ids)]
    if mode == "un_seul":
        return [(), *((i,) for i in ids)]
    if mode == "alternes":
        return alternees(ids)
    if 2 ** len(ids) > limite:
        raise DonneesInvalides(f"{len(ids)} cas d'exploitation en damier : trop de combinaisons. Regroupez des cas, ou choisissez des travées alternées.")
    return [c for n in range(len(ids) + 1) for c in itertools.combinations(ids, n)]


def _avec_compagnons(options: list[tuple[str, ...]], m: ModeleStructure, limite: int) -> list[tuple[str, ...]]:
    """Ajoute à chaque choix les cas qui n'existent qu'avec un autre (CasCharge.avec), présents ou absents, selon leur propre groupe."""
    modes = {g.nom: g.mode for g in m.groupes_charges}
    suite: dict[str, list[list[tuple[str, ...]]]] = {}
    for porteur in {c.avec for c in m.cas if c.avec}:
        siens = [c for c in m.cas if c.avec == porteur and c.nature != "Permanente"]
        lots: dict[str, list[str]] = {}
        for c in siens:
            lots.setdefault(c.groupe or f"\0{c.id}", []).append(c.id)
        suite[porteur] = [_options(v, modes.get(g, "ensemble"), limite) for g, v in lots.items()]
    if not suite:
        return options

    def suivre(choix: tuple[str, ...]) -> list[tuple[str, ...]]:
        """Ce choix, avec chaque suite possible de ses cas ; un cas lié peut en porter d'autres à son tour. Les boucles sont refusées avant."""
        pile = [choix]
        for i in choix:
            for lot in suite.get(i, ()):
                prolonges = [w for q in lot for w in suivre(q)]
                pile = [(*p, *w) for p in pile for w in prolonges]
        return pile

    return list(dict.fromkeys(x for o in options for x in suivre(o)))


def nature_de(c: CasCharge) -> str:
    """Nature qui règle le cumul. Un cas « Autre » rangé dans une catégorie de vent, de neige ou de température suit cette catégorie : deux vents n'agissent jamais ensemble."""
    if c.nature != "Autre":
        return c.nature
    cat = categorie_probable(c)
    return "Vent" if cat.startswith("Vent") else "Neige" if cat.startswith("Neige") else "Thermique" if cat.startswith("Temp") else c.nature


def _groupes(m: ModeleStructure, r: Reglages, limite: int) -> list[tuple[str, list[tuple[str, ...]]]]:
    """(action, choix possibles) : ce qui peut agir ensemble. Deux groupes de même action sont dominants ensemble."""
    var = [c for c in m.cas if c.nature not in ("Permanente", "Accidentelle") and c.categorie not in (APLOMB, STABILISATION, SEISME) and not c.avec]
    cat = {c.id: categorie_probable(c) for c in var}
    connus = {g.nom: g for g in m.groupes_charges}
    if perdus := sorted({c.groupe for c in m.cas if c.groupe and c.groupe not in connus}):
        raise DonneesInvalides(f"Groupe de charges non défini : {', '.join(perdus)}.")
    libres = [c for c in var if not c.groupe]
    exploit = [c for c in libres if nature_de(c) in ("Exploitation", "Autre")]
    g: list[tuple[str, list[tuple[str, ...]]]] = []
    if x := [c.id for c in exploit if cat[c.id] not in (TOITS, PONT)]:
        g.append((EXPLOITATION, _options(x, "independants" if r.damiers else "ensemble", limite)))
    for nom, d in connus.items():
        x = [c for c in var if c.groupe == nom]
        if x:
            commun = not d.distincte and all(nature_de(c) in ("Exploitation", "Autre") and cat[c.id] not in (TOITS, PONT) for c in x)
            g.append((EXPLOITATION if commun else f"groupe {nom}", _options([c.id for c in x], d.mode, limite)))
    if x := [c.id for c in exploit if cat[c.id] == TOITS]:
        g.append((TOITS, _options(x, "ensemble", limite)))
    if x := [c.id for c in exploit if cat[c.id] == PONT]:  # une seule position du pont à la fois
        g.append((PONT, _options(x, "un_seul", limite)))
    for nature in ("Neige", "Vent", "Thermique"):
        if x := [c.id for c in libres if nature_de(c) == nature]:
            g.append((nature, _options(x, "un_seul", limite)))
    return [(a, _avec_compagnons(o, m, limite)) for a, o in g]


def generer(m: ModeleStructure, r: Reglages | None = None, limite: int = LIMITE) -> list[Combinaison]:
    """Neiges, vents et températures : un seul cas de chaque nature à la fois. Charges d'exploitation : ensemble ou absentes, ou selon leurs groupes.

    Ponts roulants : une position à la fois, groupe par groupe ; les ponts de deux nefs, ou de deux voies, ont chacun leur groupe et agissent ensemble. Entretien des toitures : jamais avec la neige ou le vent. Un cas « avec » un autre n'apparaît qu'en sa présence."""
    r = r or reglages(m)
    G = [c.id for c in m.cas if c.nature == "Permanente"]
    var = [c for c in m.cas if c.nature not in ("Permanente", "Accidentelle") and c.categorie not in (APLOMB, STABILISATION, SEISME)]
    if not G:
        raise DonneesInvalides("Aucun cas permanent : la combinaison (6.10) n'a pas de sens sans lui.")
    sans = [c.id for c in var if categorie_probable(c) not in r.psi]
    if sans:
        raise DonneesInvalides("Choisissez la catégorie EN 1990 (tableau A1.1) des cas : " + ", ".join(sans) + ".")
    ids = {c.id for c in m.cas}
    if perdus := [f"{c.id} (avec {c.avec})" for c in m.cas if c.avec and (c.avec not in {v.id for v in var} or c.avec == c.id)]:
        raise DonneesInvalides("Cas liés à un cas qui n'est pas une action variable du modèle : " + ", ".join(perdus) + ".")
    porteurs = {c.id: c.avec for c in m.cas if c.avec}
    for i in porteurs:
        vus = [i]
        while (suivant := porteurs.get(vus[-1])) and suivant not in vus:
            vus.append(suivant)
        if suivant:
            raise DonneesInvalides(f"Cas liés en boucle, qu'aucune combinaison ne prendrait jamais : {', '.join(vus)}.")
    psi = {c.id: r.psi[categorie_probable(c)] for c in var}
    toits, climat = {c.id for c in var if categorie_probable(c) == TOITS}, {c.id for c in var if nature_de(c) in ("Neige", "Vent")}
    de_groupe = {c.id: c.groupe for c in m.cas}
    paires = [tuple({n} if n in ids else {c for c, g in de_groupe.items() if g == n} for n in x) for x in m.incompatibles if len(x) == 2]
    gq = {c.id: r.gamma_pont if categorie_probable(c) == PONT else r.gamma_q for c in var}
    gc = {c.id: r.gamma_pont if categorie_probable(c) == PONT else r.gamma_q_geo for c in var}  # l'EN 1991-3 ne réduit pas les ponts dans le jeu C : valeur gardée
    groupes = _groupes(m, r, limite)
    if math.prod(len(o) for _, o in groupes) > 200 * limite:
        raise DonneesInvalides("Trop de dispositions de charges possibles : regroupez des cas, ou remplacez « indépendants » par « travées alternées ».")
    sorties: dict[tuple, Combinaison] = {}
    rang = {"ELU": 0, "ELS": 0, "ACC": 0, "GEO": 0}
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

    autres = list(dict.fromkeys(c.famille or c.id for c in m.cas if c.nature == "Permanente" and c.source_distincte))  # permanentes d'une autre origine : favorables ou défavorables à part (tableau A1.2(B), note 3)
    siens = {a: {c.id for c in m.cas if c.nature == "Permanente" and c.source_distincte and (c.famille or c.id) == a} for a in autres}

    def fondamentales(type_, gsup, ginf, q, texte, ab):
        for gg, nom_g in ((gsup, "G défavorable"), (ginf, "G favorable")):
            defavorable = nom_g == "G défavorable"
            for a in autres if gsup != ginf and len(siens) + any(k not in {x for s in siens.values() for x in s} for k in G) > 1 else ():  # cette origine seule au coefficient contraire
                contraire, xi = ginf if defavorable else gsup, r.xi if ab else 1.0
                poids = lambda xi: {k: (contraire if k in siens[a] else gg) * (xi if (k in siens[a]) != defavorable else 1.0) for k in G}  # noqa: B023, E731
                if ab:
                    f = poids(1.0) | ({k: q[k] * psi[k][0] for g in actifs for k in g} if ab == "6.10ab" else {})
                    ajouter(type_, f, f"{nom_g} sauf {a}", f"{texte}, (6.10a), tableau A1.2(B), note 3")
                for tete in meneurs:
                    f = poids(xi) | {k: q[k] * (1.0 if g == tete else psi[k][0]) for g in actifs for k in g}
                    ajouter(type_, f, f"{nom_g} sauf {a}" + (f", {' + '.join(tete)} dominant" if tete else ""), f"{texte}, (6.10{'b' if ab else ''}), tableau A1.2(B), note 3")
            if ab and (defavorable or ab == "6.10ab" and len({psi[k][0] for g in actifs for k in g}) > 1):  # (6.10a) avec G favorable : utile dès que deux charges à ψ0 différents s'opposent, même réunies en une seule action ; sinon (6.10b) l'encadre
                f = dict.fromkeys(G, gg)
                if ab == "6.10ab":
                    f |= {k: q[k] * psi[k][0] for g in actifs for k in g}
                ajouter(type_, f, nom_g, f"{texte}, (6.10a)")
            for tete in meneurs:
                f = dict.fromkeys(G, gg * (r.xi if ab and defavorable else 1.0))
                for g in actifs:
                    for k in g:
                        f[k] = q[k] * (1.0 if g == tete else psi[k][0])
                ajouter(type_, f, nom_g + (f", {' + '.join(tete)} dominant" if tete else ""), f"{texte}, (6.10{'b' if ab else ''})")

    for choix in itertools.product(*(o for _, o in groupes)) if groupes else [()]:
        par: dict[str, tuple[str, ...]] = {}
        for (action, _), g in zip(groupes, choix, strict=True):
            if g:
                par[action] = (*par.get(action, ()), *g)
        actifs = list(par.values())
        tous = {k for g in actifs for k in g}
        if tous & toits and tous & climat:
            continue  # l'entretien des toitures ne se cumule ni avec la neige ni avec le vent (EN 1991-1-1, 3.3.2(1))
        if any(tous & x and tous & y for x, y in paires):
            continue
        meneurs = actifs or [()]
        if r.elu:
            fondamentales("ELU", r.gamma_g_sup, r.gamma_g_inf, gq, "STR/GEO", "" if r.expression == "6.10" else r.expression)
        if r.geo:
            fondamentales("GEO", r.gamma_g_geo, 1.0, gc, "GEO, jeu C", "")
        for a in accidents:  # dominante à ψ1, la plus forte des deux valeurs permises (tableau A1.3), ou à ψ2 si l'annexe nationale le dit
            for tete in meneurs:
                f = {**dict.fromkeys(G, 1.0), a: 1.0}
                for g in actifs:
                    for q in g:
                        f[q] = psi[q][1 if g == tete and r.accident == "psi1" else 2]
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
    return [*_avec_aplomb(m, list(sorties.values())), *_sismiques(m, G, lambda sens: _accompagnements_sismiques(groupes, paires, psi, sens, limite), psi)]


def _accompagnements_sismiques(groupes, paires, psi, sens: int, limite: int) -> list[tuple[str, ...]]:
    """Charges variables présentes pendant un séisme, à ψ2. Chaque groupe y est au complet ; d'un groupe dont un seul cas agit à la fois (positions d'un pont, cuve en service ou en épreuve, neiges), chaque cas à son tour, croisé avec ceux des autres groupes : deux ponts près du même poteau comptent ensemble.

    sens : combinaisons sismiques par situation. Au-delà de la limite, refus : en écarter serait choisir à la place du calcul."""
    listes = []
    for _, options in groupes:
        utiles = list(dict.fromkeys(tuple(i for i in o if psi[i][2]) for o in options))
        pleins = [o for o in utiles if o and not any(set(o) < set(q) for q in utiles)]
        if pleins:
            listes.append(pleins)
    n = math.prod(len(x) for x in listes)
    if n * sens > limite:
        raise DonneesInvalides(f"Séisme : {n} situations de charge (positions des ponts, neiges) pour {sens} sens du séisme, soit plus de {limite} combinaisons. "
                               + ("Cochez « Ne garder que celles qui peuvent gouverner » : toutes seront étudiées, puis triées." if limite <= LIMITE else "Réduisez le nombre de positions des ponts, ou employez la méthode des forces latérales."))
    r = [tuple(i for o in c for i in o) for c in itertools.product(*listes)]
    for x, y in paires:  # incompatibles : l'un, puis l'autre
        r = [z for o in r for z in ([tuple(i for i in o if i not in x), tuple(i for i in o if i not in y)] if set(o) & set(x) and set(o) & set(y) else [o])]
    return list(dict.fromkeys(r)) or [()]


def _sismiques(m: ModeleStructure, G: list[str], situations, psi: dict) -> list[Combinaison]:
    """G + Σψ2·Q ± E (EN 1990, (6.12b)), E = ±EX ± 0,3·EY et ±0,3·EX ± EY (EN 1998-1, 4.3.3.5.1). Imperfections dans le sens de E."""
    ids = {c.id for c in m.cas if c.categorie == SEISME}
    vecteurs = [v for v in (m.seisme or {}).get("vecteurs", []) if set(v) <= ids]
    if not vecteurs and not {"SX", "SY"} <= ids:
        return []
    aplomb, stab = {c.id for c in m.cas if c.categorie == APLOMB}, [c.id for c in m.cas if c.categorie == STABILISATION]
    bases = [{**dict.fromkeys(G, 1.0), **{q: psi[q][2] for q in o}} for o in situations(2 * len(vecteurs) or 8)]
    r = []
    if vecteurs:
        for base in bases:
            r += _modales(m, vecteurs, base, aplomb, stab, len(r))
        return r
    for base, (x, y) in itertools.product(bases, ((1, 0.3), (0.3, 1))):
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


def _modales(m: ModeleStructure, vecteurs: list[dict[str, float]], base: dict[str, float], aplomb: set[str], stab: list[str], rang: int = 0) -> list[Combinaison]:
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
            r.append(Combinaison(id=f"SIS{rang + len(r) + 1}", type="ELU", nom=f"Séisme modal, répartition {n}, sens {'+' if s > 0 else '-'}", facteurs={q: round(k, 6) for q, k in f.items()},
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
        if c.type not in ("ELU", "GEO"):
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
