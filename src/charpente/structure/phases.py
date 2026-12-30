"""Calcul par phases de montage : la structure grandit, et chaque charge n'agit que sur ce qui est déjà posé.

À chaque phase, on cherche l'accroissement des déplacements et des efforts de la structure du moment sous les charges nouvelles, puis on l'ajoute à ce qui existait (analyse linéaire, petits déplacements).
- Une barre posée sur une structure déjà déformée est sans effort au moment de sa pose. Son poids agit dès cette phase.
- Une barre retirée rend à la structure les efforts qu'elle portait : ils sont appliqués aux nœuds, changés de sens, et se reportent sur ce qui reste. Son poids s'en va avec elle.
- Un appui posé ne reprend que ce qui vient après lui ; un appui retiré rend sa réaction de la même façon.

Tout est linéaire à phases données : chaque cas de charge garde ses propres résultats, et les combinaisons les superposent comme à l'ordinaire. Avec des barres en traction seule, on ne peut plus
superposer : `suivre` reprend toute l'histoire du montage pour chaque combinaison. Il l'écrit autrement, en déplacements totaux, chaque barre gardant la position de ses nœuds au moment de sa pose.
Non traité : effets du second ordre et câbles pendant le montage ; reprise de la géométrie entre deux phases ; réglage par vérins ; actions propres à l'exécution (EN 1991-1-6), que
l'utilisateur ajoute dans des cas à lui.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from . import nonlineaire as nl
from . import solveur as sv
from .analytique import Analytique
from .combinaisons import reglages
from .modele import ModeleStructure, Phase
from .nonlineaire import Etat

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
    troncons: np.ndarray  # rang des tronçons en place
    posees: np.ndarray  # tronçons posés à cette phase
    appuis: np.ndarray  # nœuds dont l'appui est mis en place à cette phase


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
    if any(b.cable for b in m.barres):
        r.append("Calcul par phases : les câbles ne sont pas traités. Supprimez les phases.")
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


def absentes(m: ModeleStructure, phase: str) -> set[str]:
    """Barres qui ne sont pas en place à la fin de cette phase. Aucune si ce nom n'est pas celui d'une phase."""
    rang = next((k for k, f in enumerate(m.phases, 1) if f.id == phase), None)
    if rang is None:
        return set()
    la: set[str] = set()
    for f in m.phases[:rang]:
        la = (la | set(f.barres)) - set(f.retirees)
    return {b.id for b in m.barres} - la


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
        sorties.append(Etape(phase, U.copy(), R.copy(), ext.copy(), q.copy(), cumul, list(fait), ts, np.nonzero(pose == p)[0], np.nonzero(ap_pose == p)[0]))
    # contrôle d'ensemble, à chaque étape : les réactions cumulées équilibrent toutes les charges présentes, forces et moments
    eq = max(sv._equilibre(x.a, np.where(x.a.bloque[None] | ((x.a.ressorts > 0)[None] if x.a.ressorts is not None else False), x.R, 0.0)) for x in sorties)
    if eq > sv.EQUILIBRE_MAX:
        raise sv.Instabilite("Calcul par phases : l'équilibre n'est pas vérifié avec une précision suffisante, aucun résultat n'est rendu.", nature=sv.Diagnostic.NUMERIQUE)
    return Resultat(sorties, rcond, residu, eq, avert)


def suivre(etapes: list[Etape], facteurs: np.ndarray, traction: set[str], nom: str = "") -> list[Etat]:
    """États successifs du montage sous une combinaison, barres en traction seule détendues ou tendues à chaque phase.

    Une barre détendue n'a plus d'effort normal ; c'est la distance entre ses nœuds, comparée à celle de sa pose, qui la retend. Elle garde sa flexion et son poids."""
    a = etapes[-1]
    n, nt = a.U.shape[1], a.ext.shape[1]
    U, U0, S0 = np.zeros((n, 6)), np.zeros((nt, 12)), np.zeros((n, 6))  # déplacements ; ceux des bouts de chaque barre à sa pose ; ceux de chaque appui à la sienne
    molles: set[str] = set()
    sorties = []
    for e in etapes:
        ici = f"{nom}, phase {e.phase.id}" if e.phase.id not in ("FIN", nom) else nom
        b = nl._restreindre(e.a, facteurs)
        t = e.troncons
        ddl = np.concatenate([6 * b.connexion[:, :1] + np.arange(6), 6 * b.connexion[:, 1:] + np.arange(6)], axis=1)
        plein = np.zeros((nt, 12), int)
        plein[t] = ddl
        U0[e.posees] = U.ravel()[plein[e.posees]]
        S0[e.appuis] = U[e.appuis]
        T, bouts = sv.transformation(b), None
        ul0 = np.einsum("tij,tj->ti", T, U0[t])
        imposes = (U + (b.imposes[0] if b.imposes is not None else 0.0))[None]  # un mouvement bloqué ne change que par un tassement
        souples = {x: np.array(ts) for x, ts in b.troncons.items() if x in traction}
        for tour in range(1, nl.ITERATIONS + 1):
            mou = np.array([x in molles for x in b.barre_du_troncon])
            prop = b.proprietes.copy()
            prop[mou, 0] *= nl.DETENDUE
            x = replace(b, proprietes=prop, thermique=np.where(mou, 0.0, b.thermique), imposes=imposes)
            k = sv._rigidites(x)
            sv._condenser(x, k, np.zeros((1, len(t), 12)))
            g0 = np.einsum("tij,tj->ti", k, ul0)  # une barre posée sur des nœuds déjà déplacés est sans effort dans cette position
            f = x.f_noeuds.copy()
            np.add.at(f[0].reshape(-1), ddl.ravel(), np.einsum("tji,tj->ti", T, g0).ravel())
            if x.ressorts is not None:
                f[0] += x.ressorts * S0
            try:
                s = sv.resoudre(replace(x, f_noeuds=f), 1e-17 if mou.any() else None)
            except sv.Instabilite as err:
                raise sv.Instabilite(f"{ici} : {err}", err.noeuds, err.nature) from None
            bouts = s.extremites[0] - g0
            d = np.einsum("tij,tj->ti", T, s.deplacements[0].ravel()[ddl]) - ul0
            allonge = d[:, 6] - d[:, 0] - b.thermique[0] * b.longueur / b.proprietes[:, 0]
            ref = 1e-7 * max(float(np.abs((bouts[:, 6] - bouts[:, 0])[~mou]).max(initial=0)) / 2, 1e-6)
            ecarts = []
            for i, ts in souples.items():
                essai = float(allonge[ts].sum() / b.longueur[ts].sum() * b.proprietes[ts[0], 0])
                if (essai <= ref if i in molles else essai >= -ref) is False:
                    ecarts.append((abs(essai), i))
            if not ecarts:
                break
            for _, i in ecarts if tour <= 8 else [max(ecarts)]:  # si les états oscillent, une seule barre change à la fois
                molles ^= {i}
        else:
            raise DonneesInvalides(f"{ici} : aucune répartition stable des barres tendues et détendues n'a été trouvée (barres en traction seule).")
        U = s.deplacements[0]
        R = s.reactions[0] + (b.ressorts * S0 if b.ressorts is not None else 0.0)
        ext, q = np.zeros((nt, 12)), np.zeros((nt, 3, 2))
        ext[t], q[t] = bouts, b.q[0]
        en_place = np.zeros(n, bool)
        en_place[b.connexion.ravel()] = True
        R = np.where(en_place[:, None], R, 0.0)
        eq = sv._equilibre(b, np.where(b.bloque | ((b.ressorts > 0) if b.ressorts is not None else False), R, 0.0)[None])
        if eq > sv.EQUILIBRE_MAX:
            raise sv.Instabilite(f"{ici} : l'équilibre n'est pas vérifié avec une précision suffisante, aucun résultat n'est rendu.", nature=sv.Diagnostic.NUMERIQUE)
        sorties.append(nl.Etat(U, R, ext, q, tour, sorted(molles & set(b.troncons)), s.rcond, eq, s.avertissements))
    return sorties


def coefficients(m: ModeleStructure, e: Etape) -> dict[str, float]:
    """ELU d'un état provisoire : charges permanentes et variables déjà en place, avec leurs coefficients défavorables (EN 1990, 6.4.3.2). Les autres cas comptent pour leur valeur."""
    g = reglages(m)
    return {c.id: g.gamma_g_sup if c.nature == "Permanente" else g.gamma_q if c.nature in ("Exploitation", "Neige", "Vent", "Thermique") else 1.0 for c, x in zip(m.cas, e.charges, strict=True) if x}
