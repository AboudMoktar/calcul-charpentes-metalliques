"""Calcul par phases de montage : la structure grandit, et chaque charge n'agit que sur ce qui est déjà posé.

À chaque phase, on cherche l'accroissement des déplacements et des efforts de la structure du moment sous les charges nouvelles, puis on l'ajoute à ce qui existait (analyse linéaire, petits déplacements).
- Une barre posée sur une structure déjà déformée est sans effort au moment de sa pose. Son poids agit dès cette phase.
- Une barre retirée rend à la structure les efforts qu'elle portait : ils sont appliqués aux nœuds, changés de sens, et se reportent sur ce qui reste. Son poids s'en va avec elle.
- Un appui posé ne reprend que ce qui vient après lui ; un appui retiré rend sa réaction de la même façon.

Tout est linéaire à phases données : chaque cas de charge garde ses propres résultats, et les combinaisons les superposent comme à l'ordinaire.
Non traité : effets du second ordre, barres en traction seule et câbles pendant le montage ; reprise de la géométrie entre deux phases ; réglage par vérins ; actions propres à l'exécution (EN 1991-1-6), que
l'utilisateur ajoute dans des cas à lui.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from . import solveur as sv
from .analytique import Analytique
from .combinaisons import reglages
from .modele import ModeleStructure, Phase

FINALE = "Ouvrage terminé"


@dataclass
class Etape:
    """État cumulé à la fin d'une phase. Tableaux par cas de charge."""

    phase: Phase
    U: np.ndarray
    R: np.ndarray
    ext: np.ndarray
    q: np.ndarray
    a: Analytique  # structure en place
    charges: list[bool]  # cas déjà appliqués, au moins en partie


@dataclass
class Resultat:
    etapes: list[Etape]  # la dernière est l'ouvrage terminé
    rcond: float
    residu: float
    equilibre: float
    avertissements: list[str]


def constats(m: ModeleStructure) -> list[str]:
    """Ce qui empêche ce calcul, en clair."""
    if not m.phases:
        return []
    r, o = [], m.options
    if o.second_ordre or o.grands_deplacements:
        r.append("Calcul par phases : il se fait au premier ordre. Décochez le second ordre et les grands déplacements.")
    if any(b.traction_seule or b.cable for b in m.barres):
        r.append("Calcul par phases : les barres en traction seule et les câbles ne sont pas traités. Décochez cette option sur les barres concernées, ou supprimez les phases.")
    if o.modes:
        r.append("Calcul par phases : les modes propres se calculent sur l'ouvrage terminé. Retirez d'abord les phases, ou mettez le nombre de modes à zéro.")
    ids = [f.id for f in m.phases]
    pris = {c.id for c in m.cas} | {c.id for c in m.combinaisons}
    r += [f"Deux phases portent le nom « {i} »." for i in sorted({i for i in ids if ids.count(i) > 1})]
    r += [f"La phase « {i} » porte le nom d'un cas ou d'une combinaison : renommez-la." for i in ids if i in pris]
    connus = {"barres": {b.id for b in m.barres}, "retirees": {b.id for b in m.barres}, "appuis": {a.point for a in m.appuis}, "appuis_retires": {a.point for a in m.appuis}, "cas": {c.id for c in m.cas}}
    quoi = {"barres": "barre posée", "retirees": "barre retirée", "appuis": "appui posé", "appuis_retires": "appui retiré", "cas": "cas appliqué"}
    for k, noms in connus.items():
        vus: dict[str, int] = {}
        for n, f in enumerate(m.phases):
            for x in getattr(f, k):
                if x not in noms:
                    r.append(f"Phase {f.id}, {quoi[k]} : {x} n'existe pas.")
                elif x in vus:
                    r.append(f"Phase {f.id}, {quoi[k]} : {x} figure déjà en phase {m.phases[vus[x]].id}.")
                vus.setdefault(x, n)
    pose, ote = ({x: n for n, f in enumerate(m.phases) for x in getattr(f, k)} for k in ("barres", "retirees"))
    r += [f"{x} : retirée en phase {m.phases[n].id} sans avoir été posée avant." for x, n in ote.items() if pose.get(x, len(ids)) >= n]
    pose, ote = ({x: n for n, f in enumerate(m.phases) for x in getattr(f, k)} for k in ("appuis", "appuis_retires"))
    r += [f"Appui en {x} : retiré en phase {m.phases[n].id} sans avoir été en place avant." for x, n in ote.items() if x in pose and pose[x] >= n]
    if not r and not m.phases[0].barres:
        r.append(f"La première phase ({ids[0]}) ne pose aucune barre.")
    return r


def _partie(a: Analytique, t: np.ndarray, bloque: np.ndarray, ressorts, f, q, thermique, imposes) -> Analytique:
    """Les tronçons `t` seuls, avec leurs charges. Les nœuds gardent leur rang."""
    troncons: dict[str, list[int]] = {}
    for k, i in enumerate(t):
        troncons.setdefault(a.barre_du_troncon[i], []).append(k)
    prendre = lambda x: None if x is None else x[t]  # noqa: E731
    return replace(a, connexion=a.connexion[t], barre_du_troncon=[a.barre_du_troncon[i] for i in t], debut=a.debut[t], longueur=a.longueur[t], rotation=a.rotation[t], proprietes=a.proprietes[t], relache=a.relache[t],
                   bloque=bloque, f_noeuds=f, q=q[:, t], thermique=thermique[:, t], troncons=troncons, excentre=prendre(a.excentre), raideur=prendre(a.raideur), ressorts=ressorts, imposes=imposes)


def calculer(m: ModeleStructure, a: Analytique) -> Resultat:
    fin, n, nc, nt = len(m.phases), len(a.noeuds), len(a.cas), len(a.longueur)
    etapes = [*m.phases, Phase(id="FIN", nom=FINALE)]
    rang = lambda k, defaut, noms: np.array([next((p for p, f in enumerate(m.phases) if x in getattr(f, k)), defaut) for x in noms])  # noqa: E731
    pose, ote = rang("barres", fin, a.barre_du_troncon), rang("retirees", fin + 1, a.barre_du_troncon)
    quand = rang("cas", fin, a.cas)
    noeud_point = {k: p for p, k in a.noeud_du_point.items()}
    noms = [noeud_point.get(k, "") for k in range(n)]
    ap_pose, ap_ote = rang("appuis", 0, noms), rang("appuis_retires", fin + 1, noms)
    plan = np.zeros((n, 6), bool)
    if m.type_analyse == "plan":
        plan[:, [1, 3, 5]] = True
    qp = np.zeros_like(a.q)  # poids propre, à part : il agit dès la pose
    for c, x in enumerate(m.cas):
        if x.poids_propre:
            qp[c] = (a.rotation[:, :, 2] * (-np.nan_to_num(a.proprietes[:, 5]) * m.gravite / 1000)[:, None])[..., None]
    qa = a.q - qp
    U, R, ext, q, f = np.zeros((nc, n, 6)), np.zeros((nc, n, 6)), np.zeros((nc, nt, 12)), np.zeros_like(a.q), np.zeros((nc, n, 6))
    T = sv.transformation(a)
    ddl = np.concatenate([6 * a.connexion[:, :1] + np.arange(6), 6 * a.connexion[:, 1:] + np.arange(6)], axis=1)
    sorties, rcond, residu, avert, fait = [], 1.0, 0.0, [], [False] * nc
    for p, phase in enumerate(etapes):
        ici = f"Phase {phase.id}" if p < fin else FINALE
        la = (pose <= p) & (ote > p)
        ts = np.nonzero(la)[0]
        if not len(ts):
            raise DonneesInvalides(f"{ici} : aucune barre n'est en place.")
        en_place = np.zeros(n, bool)
        en_place[a.connexion[ts].ravel()] = True
        tenu = (ap_pose <= p) & (ap_ote > p)
        bloque = (a.bloque & tenu[:, None]) | plan
        neufs = quand == p
        # charges nouvelles
        df = np.zeros((nc, n, 6))
        df[neufs] = a.f_noeuds[neufs]
        perdu = np.argwhere(np.abs(df).max(axis=2) * ~en_place > 0)
        if len(perdu):
            c, k = perdu[0]
            raise DonneesInvalides(f"{ici} : le cas {a.cas[c]} charge {a.points[k]}, où aucune barre n'est en place.")
        dq = np.zeros_like(q)
        arrive = (quand[:, None] == p) & (pose[None] <= p) | (pose[None] == p) & (quand[:, None] < p)
        dq[arrive] = qa[arrive]
        dq[:, pose == p] += qp[:, pose == p]
        dth = np.where(arrive, a.thermique, 0.0)
        if (tard := np.argwhere((np.abs(qa).max(axis=(2, 3)) + np.abs(a.thermique) > 0) & (quand[:, None] == p) & (ote[None] <= p))).size:
            raise DonneesInvalides(f"{ici} : le cas {a.cas[tard[0][0]]} charge {a.barre_du_troncon[tard[0][1]]}, déjà retirée.")
        imposes = np.zeros((nc, n, 6))
        if a.imposes is not None:
            imposes[neufs] = np.where(bloque, a.imposes[neufs], 0.0)
        f += df
        q += dq
        # ce qui part rend ce qu'il portait
        partent = np.nonzero(ote == p)[0]
        if len(partent):
            e = np.einsum("tji,ctj->cti", T[partent], ext[:, partent])
            for c in range(nc):
                np.add.at(df[c].reshape(-1), ddl[partent].ravel(), e[c].ravel())
            ext[:, partent], q[:, partent] = 0.0, 0.0
        lache = (ap_ote == p)[:, None] & (a.bloque | ((a.ressorts > 0) if a.ressorts is not None else False)) & ~plan
        df -= np.where(lache, R, 0.0)
        R[:, lache] = 0.0
        R[:, ~en_place] = 0.0
        f[:, ~en_place] = 0.0
        df[:, ~en_place] = 0.0
        ressorts = np.where(tenu[:, None] & en_place[:, None], a.ressorts, 0.0) if a.ressorts is not None else None
        b = _partie(a, ts, np.where(en_place[:, None], bloque, True), ressorts, df, dq, dth, imposes)
        try:
            s = sv.resoudre(b)
        except sv.Instabilite as x:
            raise sv.Instabilite(f"{ici} : {x}", x.noeuds, x.nature) from None
        U += s.deplacements
        R += np.where(en_place[None, :, None], s.reactions, 0.0)
        ext[:, ts] += s.extremites
        rcond, residu = min(rcond, s.rcond), max(residu, s.residu)
        avert += [f"{ici} : {x}" for x in s.avertissements if not x[0].isdigit()]
        fait = [y or bool(x <= p) or m.cas[c].poids_propre for c, (y, x) in enumerate(zip(fait, quand, strict=True))]
        cumul = replace(b, f_noeuds=f.copy(), q=q[:, ts].copy(), thermique=np.where(quand[:, None] <= p, a.thermique, 0.0)[:, ts])
        sorties.append(Etape(phase, U.copy(), R.copy(), ext.copy(), q.copy(), cumul, list(fait)))
    # contrôle d'ensemble, à chaque étape : les réactions cumulées équilibrent toutes les charges présentes, forces et moments
    eq = max(sv._equilibre(x.a, np.where(x.a.bloque[None] | ((x.a.ressorts > 0)[None] if x.a.ressorts is not None else False), x.R, 0.0)) for x in sorties)
    if eq > sv.EQUILIBRE_MAX:
        raise sv.Instabilite("Calcul par phases : l'équilibre n'est pas vérifié avec une précision suffisante, aucun résultat n'est rendu.", nature=sv.Diagnostic.NUMERIQUE)
    return Resultat(sorties, rcond, residu, eq, avert)


def coefficients(m: ModeleStructure, e: Etape) -> dict[str, float]:
    """ELU d'un état provisoire : charges permanentes et variables déjà en place, avec leurs coefficients défavorables (EN 1990, 6.4.3.2). Les autres cas comptent pour leur valeur."""
    g = reglages(m)
    return {c.id: g.gamma_g_sup if c.nature == "Permanente" else g.gamma_q if c.nature in ("Exploitation", "Neige", "Vent", "Thermique") else 1.0 for c, x in zip(m.cas, e.charges, strict=True) if x}
