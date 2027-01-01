"""Pourquoi une charge est dans une combinaison, avec quel coefficient, et pourquoi une autre n'y est pas.

Le coefficient de chaque cas est refait à partir de l'expression citée et des réglages du projet. S'il ne se retrouve pas, le module le dit : la combinaison a été saisie ou modifiée à la main.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .combinaisons import APLOMB, EXPLOITATION, PONT, SEISME, STABILISATION, TOITS, Reglages, categorie_probable, reglages
from .modele import CasCharge, Combinaison, ModeleStructure

MODES = {"ensemble": "tous ensemble ou aucun", "independants": "chacun présent ou absent", "alternes": "travées alternées", "un_seul": "un seul à la fois"}


@dataclass
class Terme:
    cas: str
    nom: str
    nature: str
    role: str  # permanente, dominante, accompagnatrice, accidentelle, imperfection, absente…
    coefficient: float
    decomposition: str  # « γQ 1,5 × ψ0 0,7 »
    raison: str
    sur: bool = True  # le coefficient a été retrouvé


def _f(v: float) -> str:
    return f"{v:.4g}".replace(".", ",")


def reglages_du_modele(m: ModeleStructure) -> Reglages:
    """Ceux qui ont servi à générer les combinaisons, sinon ceux de l'annexe."""
    s = (m.selection or {}).get("reglages")
    return Reglages(**{**s, "psi": {k: tuple(v) for k, v in s["psi"].items()}}) if s else reglages(m)


def _article(c: Combinaison) -> str:
    x = re.findall(r"\((6\.\d+[ab]?)\)", c.origine.split("—")[-1])
    return x[-1] if x else ""


def _meneurs(c: Combinaison) -> set[str]:
    return set(x.group(1).split(" + ")) if (x := re.search(r"(?:^|, )([^,]+) dominant", c.nom)) else set()


def expliquer(m: ModeleStructure, c: Combinaison, r: Reglages | None = None) -> list[Terme]:
    r = r or reglages_du_modele(m)
    par = {x.id: x for x in m.cas}
    art, tete, geo = _article(c), _meneurs(c), c.type == "GEO"
    groupes = {g.nom: g for g in m.groupes_charges}
    sortie = []
    for i, k in c.facteurs.items():
        q = par.get(i)
        if q is None:
            sortie.append(Terme(i, "", "", "cas inexistant", k, _f(k), "Ce cas n'est plus dans le modèle.", False))
            continue
        role, morceaux, raison = _terme(q, art, c, i in tete, geo, r)
        produit = 1.0
        for _, v in morceaux:
            produit *= v
        sur = bool(morceaux) and abs(produit - k) < 1e-5
        texte = " × ".join(f"{n} {_f(v)}".strip() for n, v in morceaux) if sur else "coefficient saisi ou modifié à la main"
        if q.groupe in groupes:
            raison += f" Groupe « {q.groupe} » : {MODES[groupes[q.groupe].mode]}."
        if q.avec:
            raison += f" N'existe qu'avec {q.avec}."
        sortie.append(Terme(i, q.nom, q.nature, role if sur else "non reconnu", k, texte, raison.strip(), sur))
    return sortie


def _terme(q: CasCharge, art: str, c: Combinaison, dominant: bool, geo: bool, r: Reglages) -> tuple[str, list[tuple[str, float]], str]:
    k = c.facteurs[q.id]
    cat = categorie_probable(q)
    if q.categorie == APLOMB or q.categorie == STABILISATION:
        porteur = q.id.rsplit("_A", 1)[0]
        v = abs(c.facteurs.get(porteur, k)) if q.categorie == APLOMB else abs(k)
        return "imperfection", [("sens", 1.0 if k >= 0 else -1.0), (f"même coefficient que {porteur}" if q.categorie == APLOMB else "effort déjà de calcul", v)], "Imperfection de la structure, un sens à la fois (EN 1993-1-1, 5.3.2 et 5.3.3)."
    if q.categorie == SEISME:
        return "sismique", [("part de cette direction", k)], "Action sismique, avec sa part dans cette direction (EN 1998-1, 4.3.3.5)."
    if q.nature == "Accidentelle":
        return "accidentelle", [("Ad", 1.0)], "Action accidentelle prise avec sa valeur de calcul, une à la fois."
    if q.nature == "Permanente":
        if art in ("6.10", "6.10a", "6.10b"):
            fav = "G favorable" in c.nom
            if (x := re.search(r" sauf ([^,]+)", c.nom)) and q.source_distincte and (q.famille or q.id) == x.group(1):
                fav = not fav
            g = (1.0 if fav else r.gamma_g_geo) if geo else (r.gamma_g_inf if fav else r.gamma_g_sup)
            m = [("γG,inf" if fav else "γG,sup", g), *([("ξ", r.xi)] if art == "6.10b" and not fav else [])]
            return "permanente", m, ("Toujours présente, favorable ici." if fav else "Toujours présente, défavorable ici.") + (" Origine distincte du poids de l'ouvrage : son coefficient est choisi à part (EN 1990, tableau A1.2(B), note 3)." if " sauf " in c.nom else "")
        return "permanente", [("G", 1.0)], "Toujours présente, avec sa valeur caractéristique."
    psi = r.psi.get(cat)
    if psi is None:
        return "variable", [], "Catégorie EN 1990 absente."
    gamma = r.gamma_pont if cat == PONT else r.gamma_q_geo if geo else r.gamma_q
    if art in ("6.10", "6.10b"):
        return ("dominante", [("γQ", gamma)], "Action variable dominante de cette combinaison.") if dominant else ("accompagnatrice", [("γQ", gamma), ("ψ0", psi[0])], "Accompagne l'action dominante, avec sa valeur de combinaison.")
    if art == "6.10a":
        return "accompagnatrice", [("γQ", gamma), ("ψ0", psi[0])], "Dans (6.10a), aucune action variable n'est dominante."
    if art == "6.11b":
        n = 1 if dominant and r.accident == "psi1" else 2
        return ("dominante" if dominant else "accompagnatrice"), [(f"ψ{n}", psi[n])], "Valeur fréquente ou quasi permanente, pendant l'accident."
    if art == "6.12b":
        return "accompagnatrice", [("ψ2", psi[2])], "Part quasi permanente présente pendant le séisme."
    if art == "6.14b":
        return ("dominante", [("", 1.0)], "Valeur caractéristique.") if dominant else ("accompagnatrice", [("ψ0", psi[0])], "Valeur de combinaison.")
    if art == "6.15b":
        return ("dominante", [("ψ1", psi[1])], "Valeur fréquente.") if dominant else ("accompagnatrice", [("ψ2", psi[2])], "Valeur quasi permanente.")
    if art == "6.16b":
        return "quasi permanente", [("ψ2", psi[2])], "Part présente presque en permanence."
    return "variable", [], ""


def absents(m: ModeleStructure, c: Combinaison, r: Reglages | None = None) -> list[Terme]:
    """Les cas du modèle que cette combinaison ne contient pas, avec la raison."""
    r = r or reglages_du_modele(m)
    par, dedans, art = {x.id: x for x in m.cas}, set(c.facteurs), _article(c)
    present = [par[i] for i in dedans if i in par]
    toit, climat = any(categorie_probable(x) == TOITS for x in present), any(x.nature in ("Neige", "Vent") for x in present)
    groupes = {g.nom: g.mode for g in m.groupes_charges}
    paires = [tuple(x) for x in m.incompatibles if len(x) == 2]
    noms = {n for x in present for n in (x.id, x.groupe) if n}
    r_ = []
    for q in m.cas:
        if q.id in dedans:
            continue
        cat, psi = categorie_probable(q), r.psi.get(categorie_probable(q))
        n = {"6.11b": 2, "6.12b": 2, "6.15b": 2, "6.16b": 2, "6.10a": 0, "6.10": 0, "6.10b": 0, "6.14b": 0}.get(art)
        meme = next((x.id for x in present if x.nature == q.nature), "")
        if q.nature == "Accidentelle":
            t = "Une action accidentelle ou sismique n'entre que dans ses propres combinaisons." if art not in ("6.11b", "6.12b") else "Une seule action accidentelle à la fois."
        elif q.categorie in (APLOMB, STABILISATION, SEISME):
            t = "Imperfections prises aux états limites ultimes seulement, un sens à la fois."
        elif q.nature == "Permanente":
            t = "ABSENTE à tort : une action permanente est dans toutes les combinaisons."
        elif q.avec and q.avec not in dedans:
            t = f"N'existe qu'avec {q.avec}, qui est absent."
        elif x := next((b if q.id == a or q.groupe == a else a for a, b in paires if (q.id == a or q.groupe == a) and b in noms or (q.id == b or q.groupe == b) and a in noms), ""):
            t = f"Déclarée incompatible avec {x}."
        elif cat == TOITS and climat or q.nature in ("Neige", "Vent") and toit:
            t = "L'entretien des toitures ne se cumule ni avec la neige ni avec le vent (EN 1991-1-1, 3.3.2(1))."
        elif q.nature in ("Neige", "Vent", "Thermique") and meme and not q.groupe:
            t = f"Un seul cas de cette nature à la fois : {meme} est pris ici."
        elif cat == PONT and any(categorie_probable(x) == PONT for x in present):
            t = "Une seule position du pont à la fois."
        elif q.groupe and groupes.get(q.groupe) == "un_seul" and any(x.groupe == q.groupe for x in present):
            t = f"Un seul cas du groupe « {q.groupe} » à la fois."
        elif q.groupe and groupes.get(q.groupe) == "alternes" and any(x.groupe == q.groupe for x in present):
            t = "Zone laissée vide dans cette disposition de travées alternées."
        elif psi and n is not None and psi[n] == 0:
            t = f"Son coefficient ψ{n} est nul : elle peut accompagner sans rien ajouter, ou être absente."
        else:
            t = "Une action variable n'est prise que si elle aggrave : d'autres combinaisons la contiennent."
        r_.append(Terme(q.id, q.nom, q.nature, "absente", 0.0, "", t, not t.startswith("ABSENTE")))
    return r_


def compatibilites(m: ModeleStructure) -> list[tuple[str, str, str]]:
    """(groupe, cas, règle) : comment les cas variables se combinent, règles habituelles comprises."""
    r = []
    var = [c for c in m.cas if c.nature not in ("Permanente", "Accidentelle") and c.categorie not in (APLOMB, STABILISATION, SEISME)]
    damiers = ((m.selection or {}).get("reglages") or {}).get("damiers")
    libres = [c for c in var if not c.groupe and not c.avec]
    ex = [c for c in libres if c.nature in ("Exploitation", "Autre")]
    for t, x, regle in ((EXPLOITATION, [c for c in ex if categorie_probable(c) not in (TOITS, PONT)], MODES["independants" if damiers else "ensemble"]), ("entretien des toitures", [c for c in ex if categorie_probable(c) == TOITS], "jamais avec la neige ni le vent"),
                        ("ponts roulants", [c for c in ex if categorie_probable(c) == PONT], "une position à la fois"), *((n.lower(), [c for c in libres if c.nature == n], MODES["un_seul"]) for n in ("Neige", "Vent", "Thermique"))):
        if x:
            r.append((t.capitalize(), ", ".join(c.id for c in x), regle))
    for g in m.groupes_charges:
        r.append((f"Groupe « {g.nom} »", ", ".join(c.id for c in var if c.groupe == g.nom and not c.avec) or "aucun cas", MODES[g.mode] + ("; action distincte" if g.distincte else "")))
    r += [("Cas liés", f"{c.id} avec {c.avec}", "présent seulement avec l'autre, ou absent") for c in m.cas if c.avec]
    return r + [("Incompatibles", " et ".join(x), "jamais ensemble") for x in m.incompatibles]
