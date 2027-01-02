"""Variantes d'une structure : mêmes charges, mêmes règles, autre disposition ou autres profilés. Chacune est un modèle complet, recalculé et vérifié en entier ; rien n'est extrapolé d'une autre.

Une variante est gardée dans le projet par sa définition : ce qu'elle change au modèle actuel, ou la révision d'un projet qu'elle reprend. Son modèle est refait à partir d'elle, et ses résultats portent l'empreinte de ce modèle,
des catalogues et du logiciel : si le modèle de base, un profilé du catalogue ou une règle change, ils sont périmés et le disent.

Le logiciel compare, il ne choisit pas. Il dit quelles variantes sont admissibles, lesquelles sont battues sur tous les critères à la fois, et calcule une note si l'utilisateur donne ses poids. La plus légère n'est pas mise en avant.
Le coût n'apparaît que si des prix sont donnés, avec leur origine. Les indices de fabrication et de montage sont des comptes tirés du modèle (pièces différentes, pièces à lever, encastrements), non des durées."""

from __future__ import annotations

import copy
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from .. import __version__ as VERSION_LOGICIEL
from ..domaine.erreurs import DonneesInvalides, ErreurCharpente
from .modele import APPUIS_USUELS, Appui, ModeleStructure
from .resultats import INEXPLOITABLE, analyser
from .solveur import VERSION
from .verification import verifier_modele

SATISFAIT = "Contrôles satisfaits"
BASE = "ACTUELLE"
ALPHA_COMBIS = 6  # combinaisons ELU pour lesquelles αcr est cherché


@dataclass(frozen=True)
class Critere:
    code: str
    nom: str
    unite: str
    groupe: str
    mieux: int = -1  # -1 : plus petit est mieux ; 1 : plus grand ; 0 : donné sans classement
    decimales: int = 0


CRITERES = {c.code: c for c in (
    Critere("masse", "Masse d'acier", "kg", "Masse"), Critere("taux", "Taux d'utilisation le plus fort", "", "Résistance", decimales=3), Critere("refusees", "Barres non satisfaites", "", "Résistance"), Critere("incompletes", "Barres dont un contrôle reste à faire", "", "Résistance"),
    Critere("alpha_cr", "αcr le plus faible", "", "Stabilité", 1, 2), Critere("fleche", "Flèche la plus forte, rapportée à sa limite", "", "Déplacements", decimales=3), Critere("tete", "Déplacement horizontal le plus fort (ELS)", "mm", "Déplacements", decimales=1), Critere("tete_h", "Déplacement horizontal, H /", "", "Déplacements", 1),
    Critere("N", "Effort normal le plus fort (ELU)", "kN", "Efforts", 0, 1), Critere("M", "Moment de flexion le plus fort (ELU)", "kN.m", "Efforts", 0, 1), Critere("appui", "Réaction d'appui verticale la plus forte (ELU)", "kN", "Efforts", 0, 1), Critere("souleve", "Soulèvement d'appui le plus fort (ELU)", "kN", "Efforts", -1, 1),
    Critere("pieces", "Barres à lever", "", "Montage"), Critere("lourde", "Pièce la plus lourde", "kg", "Montage"), Critere("encastrements", "Bouts de barre encastrés", "", "Montage"), Critere("bouts", "Bouts de barre à assembler", "", "Fabrication"),
    Critere("differentes", "Pièces différentes", "", "Fabrication"), Critere("profils", "Profilés différents", "", "Fabrication"), Critere("repetition", "Pièces identiques à une autre", "%", "Fabrication", 1), Critere("assemblages", "Assemblages définis", "", "Fabrication", 0), Critere("cout", "Coût estimé", "", "Coût"))}


def definition(ident: str, nom: str, hypotheses: str = "", batiment: dict | None = None, profils: dict[str, str] | None = None, appuis: str = "", revision: dict | None = None) -> dict:
    """batiment : champs du bâtiment à étages à changer. profils : groupe de barres → profilé. appuis : liaison de tous les pieds. revision : {projet, revision} d'un modèle déjà enregistré."""
    ident = ident.strip()
    if not ident or ident == BASE or any(c in ident for c in " ;,="):
        raise DonneesInvalides("Repère de variante : un mot court, sans espace ni ponctuation.")
    change = {k: v for k, v in (("batiment", batiment), ("profils", profils), ("appuis", appuis), ("revision", revision)) if v}
    if not change:
        raise DonneesInvalides("Cette variante ne change rien.")
    if "revision" in change and len(change) > 1:
        raise DonneesInvalides("Une variante tirée d'une révision la reprend telle quelle.")
    return {"id": ident, "nom": nom.strip(), "hypotheses": hypotheses.strip(), "change": change, "resultat": None}


def groupes(m: ModeleStructure) -> dict[str, list[str]]:
    """Barres qui changent de profilé ensemble : même groupe, sinon même nature, et même profilé."""
    from .optimisation import groupes_possibles

    return groupes_possibles(m)


ROLES = {"poteau": "poteaux", "poutre": "poutres selon X", "solive": "solives", "longeron": "poutres selon Y", "contreventement": "contreventements"}


def profils_actuels(m: ModeleStructure) -> tuple[dict[str, str], list[str]]:
    """Profilés que le modèle porte aujourd'hui, pour les rôles du générateur d'étages : une autre implantation part d'eux, et non des profilés saisis au premier jour. Et les rôles qui en ont plusieurs."""
    from . import etages

    b = {**copy.deepcopy(m.batiment), **{k: f"rôle {k}" for k in ROLES if m.batiment.get(k) or k == "longeron"}}  # chaque barre porte le nom de son rôle
    o, _ = etages.generer(ModeleStructure(), etages.Batiment.lire(b))
    role, vus = {x.id: x.profil.removeprefix("rôle ") for x in o.barres}, defaultdict(set)
    for x in m.barres:
        if x.id in role:
            vus[role[x.id]].add(x.profil)
    return {k: next(iter(v)) for k, v in vus.items() if len(v) == 1}, [ROLES[k] for k, v in vus.items() if len(v) > 1]


def reserves(m: ModeleStructure, d: dict | None) -> list[str]:
    """Ce que le passage du modèle actuel à la variante ne reprend pas."""
    if not (d or {}).get("change", {}).get("batiment") or not m.batiment:
        return []
    from . import etages

    t = []
    if x := profils_actuels(m)[1]:
        t.append(f"Plusieurs profilés aujourd'hui pour : {', '.join(x)}. La variante reprend pour eux celui du générateur.")
    o, _ = etages.generer(ModeleStructure(), etages.Batiment.lire(copy.deepcopy(m.batiment)))
    forme = lambda y: (sorted(p.xyz for p in y.points), sorted((b.i, b.j, tuple(b.relache_i), tuple(b.relache_j)) for b in y.barres), sorted((s.id, c.cas, c.q) for s in y.surfaces for c in s.charges))  # noqa: E731
    if forme(o) != forme(m):
        t.append("Le modèle actuel a été modifié à la main depuis sa génération : ces modifications ne sont pas dans la variante, qui repart du générateur.")
    return t


def appliquer(m: ModeleStructure, d: dict | None, P: dict, M: dict, lire=None) -> ModeleStructure:
    """Modèle complet de la variante, combinaisons refaites. lire(projet, révision) : rend un modèle enregistré."""
    from . import etages, selection

    x = m.model_copy(deep=True)
    x.variantes = []
    c = (d or {}).get("change", {})
    if r := c.get("revision"):
        if lire is None:
            raise DonneesInvalides("Révision illisible ici.")
        x = lire(r["projet"], r["revision"]).model_copy(deep=True)
        if not x.barres:
            raise DonneesInvalides("La révision demandée ne contient aucune barre.")
        x.variantes = []
    elif c:
        if b := c.get("batiment"):
            if not m.batiment:
                raise DonneesInvalides("Ce modèle ne vient pas du générateur de bâtiments à étages : sa géométrie ne peut pas être refaite par quelques paramètres. Créez la variante dans un autre projet, puis reprenez sa révision.")
            inconnus = set(b) - set(m.batiment)
            if inconnus:
                raise DonneesInvalides(f"Paramètre de bâtiment inconnu : {', '.join(sorted(inconnus))}.")
            options, reglages, annexe = x.options, x.reglages, x.annexe
            x, _ = etages.generer(x, etages.Batiment.lire({**copy.deepcopy(m.batiment), **profils_actuels(m)[0], **copy.deepcopy(b)}))
            x.options, x.reglages, x.annexe = options, reglages, annexe
        if p := c.get("profils"):
            g = groupes(x)
            if perdus := sorted(set(p) - set(g)):
                raise DonneesInvalides(f"Groupe de barres absent de cette variante : {', '.join(perdus)}.")
            for nom, cle in p.items():
                if cle not in P:
                    raise DonneesInvalides(f"Profilé absent du catalogue : {cle}.")
                for i in g[nom]:
                    x.barre(i).profil = cle
        if a := c.get("appuis"):
            bas = min(x.point(y.point).z for y in x.appuis)
            x.appuis = [Appui(point=y.point, bloques=APPUIS_USUELS[a]) if x.point(y.point).z < bas + 1e-3 else y for y in x.appuis]
        if c.get("batiment"):
            etages.preparer(x, P, M)
    if x.selection and selection.perimee(x):
        selection.regenerer(x, P, M)
    return x


def cle(x: ModeleStructure, P: dict, M: dict) -> str:
    """Tout ce dont dépendent les résultats d'une variante."""
    profils, aciers = sorted({b.profil for b in x.barres}), sorted({b.materiau for b in x.barres})
    return hashlib.sha256(json.dumps([x.empreinte(), {k: P.get(k) for k in profils}, {k: M.get(k) for k in aciers}, VERSION, VERSION_LOGICIEL], sort_keys=True).encode()).hexdigest()


# ------------------------------------------------------------------ mesures


def _pieces(x: ModeleStructure, kg: dict[str, float]) -> dict:
    sortes, masses = Counter(), []
    relie = defaultdict(int)
    for b in x.barres:
        L = x.longueur(b)
        sortes[b.profil, b.materiau, round(L, 3), tuple(b.relache_i), tuple(b.relache_j)] += 1
        masses.append(L * kg[b.profil])
        for p in (b.i, b.j):
            relie[p] += 1
    n = len(x.barres)
    encastres = sum(not ({"My", "Mz"} & set(r)) for b in x.barres if not (b.traction_seule or b.cable) for r, d in ((b.relache_i, b.raideur_i), (b.relache_j, b.raideur_j)) if not d)
    return {"masse": sum(masses), "pieces": n, "lourde": max(masses), "differentes": len(sortes), "profils": len({b.profil for b in x.barres}), "repetition": 100 * (1 - sum(v == 1 for v in sortes.values()) / n), "bouts": 2 * n, "encastrements": encastres,
            "assemblages": len(x.assemblages)}


def _stabilite(x: ModeleStructure, r, P: dict, M: dict) -> tuple[float | None, str]:
    """αcr sous les combinaisons ELU les plus chargées : verticalement, puis horizontalement."""
    elu = r.sources("ELU")
    R = np.array([r.reactions_noeuds(s)[:, :3].sum(axis=0) for s in elu])
    n = ALPHA_COMBIS // 2
    choix = list(dict.fromkeys(elu[i] for i in [*np.argsort(-R[:, 2])[:n], *np.argsort(-np.hypot(R[:, 0], R[:, 1]))[:n]]))
    y = x.model_copy(deep=True)
    y.combinaisons = [c for c in x.combinaisons if c.id in choix]
    y.options.second_ordre, y.options.grands_deplacements, y.options.charge_critique, y.options.defaut_arc = False, False, True, False
    a = {k: v for k, v in analyser(y, P, M).complements.get("alpha_cr", {}).items() if v}
    if not a:
        return None, ""
    pire = min(a, key=a.get)
    return a[pire], pire


def evaluer(x: ModeleStructure, P: dict, M: dict, prix: dict | None = None, avance=None) -> dict:
    """Analyse et vérification complètes. prix : {"kg": …, "bout": …, "piece": …, "devise": "€", "origine": …}, tous facultatifs."""
    from .optimisation import _masse

    dire = avance or (lambda *_: None)
    r = {"valeurs": {}, "ou": {}, "reserves": [], "etat": "", "dominant": ""}
    v = r["valeurs"]
    v |= _pieces(x, {k: _masse(P[k]) for k in {b.profil for b in x.barres}})
    dire(1, 4)
    try:
        a = analyser(x, P, M)
    except ErreurCharpente as e:
        return r | {"etat": "Analyse impossible", "reserves": [str(e)]}
    if t := next((t for t in a.avertissements if t.startswith(INEXPLOITABLE)), None):
        return r | {"etat": "Analyse inexploitable", "reserves": [t]}
    elu, els = a.sources("ELU"), a.sources("ELS")
    if not elu or not els:
        return r | {"etat": "Non comparable", "reserves": ["Il faut des combinaisons ELU et ELS."]}
    dire(2, 4)
    b = verifier_modele(x, a, P, M)
    etats = Counter(y.etat for y in b.values())
    tous = [(y.taux, y.barre, y.dominant.libelle if y.dominant else "") for y in b.values() if y.taux is not None]
    if tous:
        v["taux"], r["ou"]["taux"], r["dominant"] = max(tous)
    v["refusees"] = sum(n for e, n in etats.items() if e == "Non satisfait" or "impossible" in e.lower())
    v["incompletes"] = sum(n for e, n in etats.items() if e not in (SATISFAIT, "Non satisfait", "Exclue") and "impossible" not in e.lower())
    fl = [(c.taux, y.barre) for y in b.values() for c in y.controles if c.code.startswith("fleche") and c.taux is not None]
    if fl:
        v["fleche"], r["ou"]["fleche"] = max(fl)
    else:
        r["reserves"].append("Aucune limite de flèche dans ce modèle : les flèches ne sont pas comparées.")
    dire(3, 4)
    for k, nom in (("N", "N"), ("M", "My")):
        env = a.enveloppes(elu)
        pire = max(((max(abs(e[nom][0].valeur), abs(e[nom][1].valeur)), i) for i, e in env.items()), default=None)
        if pire:
            v[k], r["ou"][k] = pire
    Z = np.array([a.reactions_noeuds(s)[:, 2] for s in elu])
    v["appui"], v["souleve"] = float(max(0.0, Z.max())), float(max(0.0, -Z.min()))
    z = a.noeuds[:, 2]
    H = float(z.max() - z.min())
    D = max((float(np.hypot(u[:, 0], u[:, 1]).max()), s) for s in els for u in [a.deplacement_noeuds(s)])
    v["tete"], r["ou"]["tete"] = D[0] * 1000, D[1]
    v["tete_h"] = H / D[0] if D[0] > 1e-9 else None
    v["alpha_cr"], r["ou"]["alpha_cr"] = _stabilite(x, a, P, M)
    if prix and any(prix.get(k) for k in ("kg", "bout", "piece")):
        v["cout"] = (prix.get("kg") or 0) * v["masse"] + (prix.get("bout") or 0) * v["bouts"] + (prix.get("piece") or 0) * v["pieces"]
    second = bool(a.complements.get("second_ordre") or a.complements.get("grands_deplacements"))
    al = v["alpha_cr"]
    if not second and al is not None and al < x.annexe.v("alpha_cr"):
        r["reserves"].append(f"αcr = {al:.2f} : le premier ordre ne suffit pas (EN 1993-1-1, 5.2.1). Les taux donnés ne valent pas.".replace(".", ",", 1))
    r["reserves"] += [f"{n} barre(s) : {e.lower()}." for e, n in etats.items() if e != SATISFAIT]
    if x.assemblages == []:
        r["reserves"].append("Aucun assemblage défini : le nombre de bouts à assembler est compté, leur résistance ne l'est pas.")
    bon = not v["refusees"] and not (not second and al is not None and al < x.annexe.v("alpha_cr"))
    r["etat"] = "Non admissible" if not bon else "Admissible, contrôles incomplets" if v["incompletes"] or etats["Exclue"] else "Admissible"
    r["valeurs"] = {k: None if y is None else float(y) for k, y in v.items()}
    r["analyse"] = {"ordre": "second ordre" if second else "premier ordre", "combinaisons": len(x.combinaisons), "barres": len(x.barres), "solveur": a.solveur}
    dire(4, 4)
    return r


# ------------------------------------------------------------------ comparaison


def battues(lignes: dict[str, dict], codes: list[str]) -> dict[str, str]:
    """Variante → variante admissible au moins aussi bonne sur chaque critère, et meilleure sur un au moins."""
    sens = {k: CRITERES[k].mieux for k in codes if CRITERES[k].mieux}
    ok = {i: r["valeurs"] for i, r in lignes.items() if r["etat"].startswith("Admissible")}
    sortie = {}
    for i, a in ok.items():
        for j, b in ok.items():
            if i != j:
                e = [(b[k] - a[k]) * s for k, s in sens.items() if a.get(k) is not None and b.get(k) is not None]
                if e and min(e) >= 0 and max(e) > 1e-9:
                    sortie[i] = j
                    break
    return sortie


def notes(lignes: dict[str, dict], poids: dict[str, float]) -> dict[str, float]:
    """Moyenne pondérée, de 0 à 100, des variantes admissibles : 100 à la meilleure sur chaque critère, puis en proportion. Un critère absent d'une variante l'exclut de la note."""
    poids = {k: float(p) for k, p in poids.items() if p and CRITERES[k].mieux}
    if any(p < 0 for p in poids.values()):
        raise DonneesInvalides("Un poids est positif.")
    ok = {i: r["valeurs"] for i, r in lignes.items() if r["etat"].startswith("Admissible") and all(r["valeurs"].get(k) is not None for k in poids)}
    if not poids or not ok:
        return {}
    r = dict.fromkeys(ok, 0.0)
    for k, p in poids.items():
        vals = {i: v[k] for i, v in ok.items()}
        ref = max(vals.values()) if CRITERES[k].mieux > 0 else min(vals.values())
        for i, v in vals.items():
            x = 1.0 if abs(v - ref) < 1e-12 else v / ref if CRITERES[k].mieux > 0 else ref / v if v else 0.0
            r[i] += p * max(0.0, min(1.0, x))
    return {i: 100 * v / sum(poids.values()) for i, v in r.items()}


def tableau(lignes: dict[str, dict], noms: dict[str, str], poids: dict[str, float] | None = None) -> tuple[list[str], list[list]]:
    """Une ligne par critère, une colonne par variante : prêt pour l'écran et pour Excel."""
    ids = list(lignes)
    n, b = notes(lignes, poids or {}), battues(lignes, [k for k in CRITERES if k != "assemblages"])
    L = [["État", "", *(lignes[i]["etat"] for i in ids)]]
    for k, c in CRITERES.items():
        vals = [lignes[i]["valeurs"].get(k) for i in ids]
        if any(v is not None for v in vals):
            L.append([c.nom, c.unite, *(None if v is None else round(v, c.decimales) + 0.0 for v in vals)])
    L.append(["Contrôle dominant", "", *(f"{lignes[i]['dominant']} ({lignes[i]['ou'].get('taux', '')})" if lignes[i]["dominant"] else "" for i in ids)])
    if any(not lignes[i]["etat"].startswith("Admissible") for i in ids):
        L.insert(1, ["Pourquoi non admissible", "", *("" if lignes[i]["etat"].startswith("Admissible") else _motif(lignes[i]) for i in ids)])
    L.append(["Battue sur tous les critères par", "", *(noms.get(b[i], b[i]) if i in b else "" for i in ids)])
    if n:
        L.append(["Note selon vos poids", "/ 100", *(round(n[i], 1) if i in n else None for i in ids)])
    return ["Critère", "Unité", *(noms.get(i, i) for i in ids)], L


def _motif(r: dict) -> str:
    if n := r["valeurs"].get("refusees"):
        return f"{n:.0f} barre(s) ne passent pas"
    return next((t for t in r["reserves"] if "αcr" in t), r["reserves"][0] if r["reserves"] else "")
