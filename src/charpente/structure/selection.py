"""Combinaisons déterminantes : recherche par lots, pour les barres d'un côté, pour chaque bout de barre assemblé de l'autre.

Un modèle peut compter des milliers de combinaisons. Toutes sont analysées ; seules celles qui peuvent gouverner un contrôle sont gardées pour les vérifications.
- Barres : la combinaison qui rend maximal chacun de neuf indicateurs, par tronçon, puis la flexion déviée sans compression, par barre.
- Assemblages : frontière des efforts du bout (N, V, M, par signes). Une combinaison n'est écartée que si une autre, de mêmes signes, est au moins aussi forte sur
  les trois efforts, à TOLERANCE près. S'y ajoutent les plus forts efforts hors plan, le plus fort cumul des deux moments, et la plus forte traction ou poussée nette que les barres d'un même nœud
  exercent ensemble dans l'axe du bout : c'est elle que reçoit la paroi du support, seule puis cumulée avec la compression de ce support. La recherche ne dépend pas de ce qui gouverne les barres.

La sélection porte l'empreinte du modèle qui l'a produite. Si la géométrie, un profilé, un appui, une liaison, une charge ou l'annexe nationale change, elle est refaite
avant l'analyse suivante (`regenerer`) : aucune vérification ne s'appuie sur des combinaisons choisies pour un autre modèle.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from dataclasses import asdict, dataclass, field

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from .analytique import construire
from ..normes.referentiels import Annexe
from .. import __version__
from .combinaisons import APLOMB, PONT, Reglages, defaut_aplomb, generer
from .modele import CasCharge, ChargePoint, Combinaison, ModeleStructure
from .resultats import ResultatAnalyse, analyser
from .solveur import resoudre

LOT = 400
LIMITE = 40000
TOLERANCE = 0.01  # part de l'effort : écart que peut coûter une combinaison écartée


def frontiere(E: np.ndarray, appui: bool = False, tolerance: float = TOLERANCE) -> np.ndarray:
    """Lignes (N, V, M) de E qu'aucune autre ne couvre. appui : pied de poteau, où la compression aide ou nuit ; les deux sens de N sont alors étudiés."""
    ech = np.maximum(np.abs(E).max(0), 1e-9)
    X = E / ech
    if appui:
        lots = [(np.arange(len(X)), np.column_stack([s * X[:, 0] + 1, np.abs(X[:, 1:])])) for s in (1, -1)]
    else:
        g = (X[:, 0] > 0) * 2 + (X[:, 2] > 0)
        lots = [(np.flatnonzero(g == s), np.abs(X[g == s])) for s in np.unique(g)]
    garde = []
    for ids, A in lots:
        reste = np.argsort(-A.sum(1), kind="stable")
        while len(reste):
            k, reste = reste[0], reste[1:]
            garde.append(ids[k])
            reste = reste[(A[reste] > A[k] + tolerance).any(1)]
    return np.unique(garde)


@dataclass
class Etude:
    """Accumule, lot après lot, ce qui peut gouverner. sections : barre → section EC3 ; fy : barre → limite d'élasticité (MPa)."""

    m: ModeleStructure
    sections: dict
    fy: dict[str, float]
    longueurs: dict[str, float]
    assemblages: bool = True
    pires: dict[str, tuple] = field(default_factory=dict)  # ELU, ELS → (valeur, combinaison, barre) par tronçon et indicateur
    deviee: list[tuple] = field(default_factory=list)  # flexion déviée sans compression : (combinaisons, valeurs par combinaison et par barre, barres)
    appuis_fondes: tuple[str, ...] = ()
    appuis: dict[tuple[str, str], tuple[list[str], np.ndarray]] = field(default_factory=dict)  # (appui, ELU ou ELS) → combinaisons et réactions, pour les fondations
    bouts: dict[tuple[str, str], tuple[list[str], np.ndarray]] = field(default_factory=dict)  # (barre, bout) → combinaisons et efforts (N, V, M, Vy, Mz, Mt, puis efforts nets au nœud, seuls et majorés)
    _noeuds: dict = field(default_factory=dict, repr=False)

    def ajouter(self, r: ResultatAnalyse, type_: str, sources: list[str]) -> None:
        ind, noms = indicateurs(r, sources, self.sections, self.longueurs, self.fy)
        k = ind.argmax(0)
        v, q = np.take_along_axis(ind, k[None], 0)[0], np.array(sources, dtype=object)[k]
        if type_ in self.pires:
            v0, q0, _ = self.pires[type_]
            v, q = np.maximum(v, v0), np.where(v > v0, q, q0)
        self.pires[type_] = (v, q, noms)
        if type_ == "ELU":
            self.deviee.append((sources, *flexion_deviee(r, sources, self.sections, self.fy)))
        if self.appuis_fondes:
            self._appuis(r, type_, sources)
        if self.assemblages and type_ == "ELU":
            self._bouts(r, sources)

    def _appuis(self, r: ResultatAnalyse, type_: str, sources: list[str]) -> None:
        """Réactions qu'aucune autre ne couvre, dans les deux sens verticaux et pour chaque direction horizontale."""
        noeud, cas = {n: k for k, n in enumerate(r.points) if n}, {c: k for k, c in enumerate(r.cas)}
        for p in self.appuis_fondes:
            R = r.reactions[:, noeud[p]]
            R = R[[cas["=" + s] for s in sources]] if "=" + sources[0] in cas else np.array([r.facteurs(s) for s in sources]) @ R
            noms = list(sources)
            if (p, type_) in self.appuis:
                n0, R0 = self.appuis[p, type_]
                noms, R = [*n0, *noms], np.vstack([R0, R])
            ids: set[int] = set()
            for sx in (1, -1):  # direction du renversement : effort horizontal et moment de même sens s'ajoutent à la base
                for h, m, k in ((0, 4, 1), (1, 3, -1)):
                    ids |= set(frontiere(np.column_stack([R[:, 2], np.maximum(0, sx * R[:, h]), np.maximum(0, sx * k * R[:, m])]), True, 0.02).tolist())
            ids |= set(frontiere(np.column_stack([R[:, 2], np.hypot(R[:, 0], R[:, 1]), np.hypot(R[:, 3], R[:, 4])]), True, 0.02).tolist())
            tri = sorted(ids)
            self.appuis[p, type_] = ([noms[i] for i in tri], R[tri])

    def des_appuis(self) -> set[str]:
        return {c for noms, _ in self.appuis.values() for c in noms}

    def _voisins(self, r: ResultatAnalyse) -> dict[tuple[str, str], tuple]:
        """(barre, bout) → bouts de barre du même nœud, avec le cosinus signé et la traction seule ou non, puis tronçons des barres qui peuvent porter ce bout. Un effort positif tire le nœud dans le sens de la barre."""
        if not self._noeuds:
            X = {q.id: np.array(q.xyz) for q in self.m.points}
            au_noeud, passent, axe = defaultdict(list), defaultdict(list), {}
            for b in self.m.barres:
                u = axe[b.id] = (X[b.j] - X[b.i]) / np.linalg.norm(X[b.j] - X[b.i])
                au_noeud[b.i].append(((b.id, "i"), u, b.traction_seule))
                au_noeud[b.j].append(((b.id, "j"), -u, b.traction_seule))
                for t in r._t[b.id]:
                    for cote in (0, 1):
                        passent[r.points[r.connexion[t][cote]]].append((b.id, int(t), cote))
            for p, v in au_noeud.items():
                for k, u, _ in v:
                    portent = [(t, cote) for q, t, cote in passent[p] if q != k[0] and abs(float(u @ axe[q])) < 0.98]
                    self._noeuds[k] = ([(k2, float(u @ u2), seule) for k2, u2, seule in v if abs(float(u @ u2)) > 0.05], np.array(portent, int).reshape(-1, 2))
        return self._noeuds

    def _compressions(self, r: ResultatAnalyse, e: np.ndarray) -> np.ndarray:
        """(combinaisons, tronçons, 2) contrainte de compression extrême à chaque bout de tronçon, rapportée à fy. Sert à classer les combinaisons, non à vérifier."""
        prof, f = [self.sections[b] for b in r.barres], np.array([self.fy[b] for b in r.barres])
        A, W = np.array([s.c.A for s in prof]) * f / 1e3, np.array([s.c.Wely for s in prof]) * f / 1e6
        return np.stack([np.abs(e[..., 4]) / W + e[..., 0] / A, np.abs(e[..., 10]) / W - e[..., 6] / A], -1)

    def _bouts(self, r: ResultatAnalyse, sources: list[str]) -> None:
        e = _extremites(r, sources)[0]
        appuis = {a.point for a in self.m.appuis}
        brut = {}
        for b in self.m.barres:
            t = r._t[b.id]
            for bout, x, s in (("i", e[:, t[0], :6], (-1, 1, -1, -1, 1, -1)), ("j", e[:, t[-1], 6:], (1, 1, 1, 1, 1, 1))):
                N, Vy, Vz, Mt, My, Mz = (x[:, q] * s[q] for q in range(6))
                brut[b.id, bout] = np.column_stack([np.maximum(N, 0.0) if b.traction_seule else N, Vz, My, Vy, Mz, Mt])
        voisins, comprime = self._voisins(r), self._compressions(r, e)
        for b in self.m.barres:
            for bout in "ij":
                k = (b.id, bout)
                net, plus, moins = (np.zeros(len(sources)) for _ in range(3))
                bouts, portent = voisins[k]
                for k2, c, seule in bouts:
                    f = brut[k2][:, 0] * c
                    if seule:  # diagonale sur gousset : elle charge ou non la même zone de paroi que le plat
                        plus, moins = plus + np.maximum(f, 0), moins + np.minimum(f, 0)
                    else:
                        net = net + f
                fort = np.maximum(np.abs(brut[k][:, 0]), np.maximum(np.abs(net), np.maximum(np.abs(net + plus), np.abs(net + moins))))
                n = np.clip(comprime[:, portent[:, 0], portent[:, 1]].max(1), 0.0, 0.95) if len(portent) else np.zeros(len(sources))
                E = np.column_stack([brut[k], net, net + plus, net + moins, fort / np.sqrt(1 - n**2), fort / (1 - n)])  # deux formes sous lesquelles la compression réduit la paroi
                noms = list(sources)
                if k in self.bouts:
                    n0, E0 = self.bouts[k]
                    noms, E = [*n0, *noms], np.vstack([E0, E])
                ids = set(frontiere(E[:, :3], (b.i if bout == "i" else b.j) in appuis).tolist())
                ids |= {int(np.abs(E[:, q]).argmax()) for q in range(3, 11)}
                M = np.abs(E[:, [2, 4]])
                ids.add(int((M / np.maximum(M.max(0), 1e-9)).sum(1).argmax()))
                tri = sorted(ids)
                self.bouts[k] = ([noms[i] for i in tri], E[tri])

    def des_barres(self, type_: str) -> dict[str, set[str]]:
        """Barre → combinaisons les plus sévères."""
        par: dict[str, set[str]] = defaultdict(set)
        if type_ in self.pires:
            x, qui, noms = self.pires[type_]
            for t, j in np.argwhere(x > 1e-6):
                par[str(noms[t])].add(str(qui[t, j]))
        if type_ == "ELU" and self.deviee:
            # flexion déviée sans compression (6.3.3, NEd = 0) : un contrôle à part, qu'aucun indicateur ne vise. Une combinaison n'est ajoutée que si aucune de celles déjà gardées ne l'approche
            noms, E, barres = [c for x in self.deviee for c in x[0]], np.vstack([x[1] for x in self.deviee]), self.deviee[0][2]
            garde = {c for v in par.values() for c in v}
            G = np.array([c in garde for c in noms])
            deja = E[G].max(0) if G.any() else np.zeros(E.shape[1])
            for j in np.flatnonzero(E.max(0) > np.maximum((1 + TOLERANCE / 2) * deja, 1e-3)):
                par[str(barres[j])].add(noms[int(E[:, j].argmax())])
        return par

    def des_assemblages(self, bouts=None) -> set[str]:
        return {c for k, (noms, _) in self.bouts.items() if bouts is None or k in bouts for c in noms}


def _extremites(r: ResultatAnalyse, sources: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """(combinaisons, tronçons, 12) efforts d'extrémité et (combinaisons, tronçons, 3, 2) charges réparties."""
    cas = {c: k for k, c in enumerate(r.cas)}
    if sources and "=" + sources[0] in cas:
        k = np.array([cas["=" + s] for s in sources])
        k = slice(int(k[0]), int(k[-1]) + 1) if (np.diff(k) == 1).all() else k  # à la suite : une vue, sans copie
        return r.extremites[k], r.q[k]
    F = np.array([r.facteurs(s) for s in sources])
    return np.tensordot(F, r.extremites, 1), np.tensordot(F, r.q, 1)


def indicateurs(r: ResultatAnalyse, sources: list[str], sections: dict, longueurs: dict[str, float], fy: dict[str, float]) -> tuple[np.ndarray, np.ndarray]:
    """(combinaisons, tronçons, indicateurs) : traction, compression, moments et effort tranchant extrêmes, sommes pondérées ; et barre de chaque tronçon.

    Ces formules classent les combinaisons, elles ne vérifient rien : les taux viennent toujours de normes.ec3_barres."""
    e, q = _extremites(r, sources)
    L = r.longueur
    N1, N2 = -e[..., 0], e[..., 6]
    My = np.stack([e[..., 4], -e[..., 10], (e[..., 4] - e[..., 10]) / 2 - (q[..., 2, 0] + q[..., 2, 1]) / 16 * L**2], -1)
    Mz = np.stack([-e[..., 5], e[..., 11], (-e[..., 5] + e[..., 11]) / 2 - (q[..., 1, 0] + q[..., 1, 1]) / 16 * L**2], -1)
    prof, f = [sections[b] for b in r.barres], np.array([fy[b] for b in r.barres])
    Wy = np.array([(s.c.Wply or s.c.Wely) for s in prof]) * f / 1e6
    Wz = np.array([(s.c.Wplz or s.c.Welz) for s in prof]) * f / 1e6
    A = np.array([s.c.A for s in prof]) * f / 1e3
    lo = np.array([longueurs[b] for b in r.barres]) * 1e3
    iz = np.array([math.sqrt(s.c.Iz / s.c.A) for s in prof])
    chi = np.minimum(1.0, 1 / (1 + (lo / iz / (94 * np.sqrt(235 / f))) ** 2))
    t, c = np.maximum(0, np.maximum(N1, N2)), np.maximum(0, np.maximum(-N1, -N2))
    y, z = np.abs(My).max(-1) / Wy, np.abs(Mz).max(-1) / Wz
    v = np.maximum(np.abs(e[..., 2]), np.abs(e[..., 8]))
    mt = np.maximum(np.abs(e[..., 3]), np.abs(e[..., 9])) * np.array([s.t_max / s.c.It / (f_ / math.sqrt(3)) * 1e6 if s.ouverte and s.c.It else 0.0 for s, f_ in zip(prof, f, strict=True)])  # torsion d'une section ouverte
    ind = np.stack([t / A, c / (chi * A), np.maximum(0, My).max(-1) / Wy, np.maximum(0, -My).max(-1) / Wy, z, v * L / Wy / 100, t / A + y + z, c / (chi * A) + y + z, c / (chi * A) + 1.5 * y + 0.6 * z, mt, c / (chi * A) + y + z + mt], -1)
    return ind, np.array(r.barres)


def flexion_deviee(r: ResultatAnalyse, sources: list[str], sections: dict, fy: dict[str, float]) -> tuple[np.ndarray, np.ndarray]:
    """(combinaisons, barres) : plus forte somme My/My,Rd + Mz/Mz,Rd d'une barre en I ou en U qu'aucune compression ne sollicite ; 0 sinon. Et les barres. Classe, ne vérifie pas."""
    e, q = _extremites(r, sources)
    L, prof, f = r.longueur, [sections[b] for b in r.barres], np.array([fy[b] for b in r.barres])
    Wy, Wz = (np.array([getattr(s.c, "Wpl" + a) or getattr(s.c, "Wel" + a) for s in prof]) * f / 1e6 for a in "yz")
    y = np.abs(np.stack([e[..., 4], e[..., 10], (e[..., 4] - e[..., 10]) / 2 - (q[..., 2, 0] + q[..., 2, 1]) / 16 * L**2], -1)).max(-1) / Wy
    z = np.abs(np.stack([e[..., 5], e[..., 11], (-e[..., 5] + e[..., 11]) / 2 - (q[..., 1, 0] + q[..., 1, 1]) / 16 * L**2], -1)).max(-1) / Wz
    c = np.maximum(0, np.maximum(e[..., 0], -e[..., 6])) / (np.array([s.c.A for s in prof]) * f / 1e3)
    ouverte = np.array([s.forme in ("I", "IPN", "PRS", "U", "UPN") for s in prof])
    barres, rang = np.unique(np.array(r.barres), return_inverse=True)
    Y, Z, C = (np.zeros((len(e), len(barres))) for _ in range(3))  # la vérification prend le plus fort de chaque effort sur toute la barre
    for S, v in ((Y, y * ouverte), (Z, z), (C, c)):
        np.maximum.at(S, (slice(None), rang.ravel()), v)
    return np.where((C < 1e-3) & (np.minimum(Y, Z) > 1e-3), Y + Z, 0.0), barres


# ------------------------------------------------------------------ défaut d'aplomb


def poser_aplomb(m: ModeleStructure, P: dict, M: dict, tetes: list[tuple[str, str]], hauteur: float, files: int, portiques: int) -> str:
    """Cas X_AX et X_AY : φ fois l'effort vertical de chaque poteau sous chaque cas gravitaire, en tête de poteau (EN 1993-1-1, 5.3.2(7)). tetes : (pied, tête)."""
    m.cas = [c for c in m.cas if c.categorie != APLOMB]
    ids = {c.id for c in m.cas}
    m.combinaisons = [c for c in m.combinaisons if set(c.facteurs) <= ids]
    m.charges_points = [c for c in m.charges_points if c.cas in ids]
    p0 = m.annexe.v("phi0")
    phi = {"X": defaut_aplomb(hauteur, files, p0), "Y": defaut_aplomb(hauteur, portiques, p0)}
    if not m.combinaisons:
        m.combinaisons = generer(m, limite=LIMITE)
    a = construire(m, P, M, 1)
    R = resoudre(a).reactions
    for k, c in enumerate(list(m.cas)):
        if c.nature not in ("Permanente", "Exploitation", "Neige"):
            continue
        for axe in "XY":
            m.cas.append(CasCharge(id=f"{c.id}_A{axe}", nom=f"Défaut d'aplomb selon {axe}, sous {c.id}", nature="Autre", origine=phi[axe][1], categorie=APLOMB))
            for pied, tete in tetes:
                v = max(0.0, float(R[k, a.noeud_du_point[pied], 2]))
                if v:
                    m.charges_points.append(ChargePoint(source="Défaut d'aplomb", cas=f"{c.id}_A{axe}", point=tete, **{f"f{axe.lower()}": round(phi[axe][0] * v, 6)}))
    return " ; ".join(f"selon {x} : φ = 1/{1 / phi[x][0]:.0f}" for x in "XY")


# ------------------------------------------------------------------ traçabilité et régénération


def empreinte(m: ModeleStructure, fondations: bool = True) -> str:
    """Tout ce dont dépendent les combinaisons et leur choix : géométrie, profilés, liaisons, appuis, cas, charges, options et annexe. Pas les combinaisons elles-mêmes."""
    d = m.model_dump(mode="json", include={"type_analyse", "gravite", "points", "barres", "appuis", "cas", "charges_points", "charges_barres", "panneaux", "charges_panneaux", "surfaces", "deplacements_imposes", "annexe", "groupes_charges", "incompatibles"})
    if m.fondations and fondations:
        d["appuis_fondes"] = m.appuis_fondes
    if m.seisme and "vecteurs" in m.seisme:
        d["vecteurs"] = m.seisme["vecteurs"]
    d["options"] = m.options.model_dump(mode="json", include={"second_ordre", "excentricites", "cisaillement"} | ({"grands_deplacements"} if m.options.grands_deplacements else set()))
    if m.approche_sol == "1":  # demande le jeu C
        d["approche_sol"] = "1"
    return hashlib.sha256(json.dumps(ModeleStructure._sans_etiquettes(ModeleStructure._sans_neuf(d)), sort_keys=True).encode()).hexdigest()


def empreinte_catalogue(m: ModeleStructure, P: dict, M: dict) -> str:
    """Valeurs des profilés et des aciers employés : une section corrigée sous le même nom change les efforts, donc le choix des combinaisons, les forces d'aplomb et αcr."""
    return hashlib.sha256(json.dumps([{k: P.get(k) for k in sorted({b.profil for b in m.barres})}, {k: M.get(k) for k in sorted({b.materiau for b in m.barres} | {x.materiau for x in m.panneaux})}], sort_keys=True).encode()).hexdigest()


def _marque(c: Combinaison) -> str:
    return hashlib.sha256(json.dumps([c.type, c.facteurs, c.origine], sort_keys=True).encode()).hexdigest()[:12]


def siennes(m: ModeleStructure) -> list[Combinaison]:
    """Combinaisons de l'utilisateur : ajoutées à la main, ou générées puis modifiées. Le logiciel ne les refait ni ne les efface.

    Un projet d'avant la 0.26.0 n'a pas gardé l'état des combinaisons générées : une combinaison y est tenue pour modifiée si un de ses coefficients ne se retrouve pas, ou si son origine n'est plus celle du logiciel."""
    from .explication import expliquer

    s = m.selection or {}
    generees, marques, ids = set(s.get("generees", ())), s.get("marques"), {c.id for c in m.cas}

    def modifiee(c: Combinaison) -> bool:
        if marques is not None:
            return marques.get(c.id) != _marque(c)
        return not c.origine.startswith("EN 1990") and not (s.get("reglages") or {}).get("origine", "\0") in c.origine or any(not t.sur and t.cas in ids for t in expliquer(m, c))

    return [c for c in m.combinaisons if c.id not in generees or modifiee(c)]


def _remettre(m: ModeleStructure, manuelles: list[Combinaison]) -> str:
    """Ajoute les combinaisons de l'utilisateur à celles qui viennent d'être générées. Si son numéro est repris, la sienne en reçoit un autre. Rend ce qu'il faut en dire."""
    pris, connues, dit = {c.id for c in m.combinaisons}, {(c.type, tuple(sorted(c.facteurs.items()))) for c in m.combinaisons}, []
    for c in manuelles:
        if c.id in pris:
            if (c.type, tuple(sorted(c.facteurs.items()))) in connues:  # la même, désormais générée
                continue
            n, k = f"{c.id[:17]}m", 1
            while n in pris:
                n, k = f"{c.id[:15]}m{k}", k + 1
            dit.append(f"{c.id} devient {n}")
            c = c.model_copy(update={"id": n})
        pris.add(c.id)
        m.combinaisons.append(c)
    return f" ; {len(manuelles)} saisie(s) ou modifiée(s) par vous, gardée(s)" + (f" ({', '.join(dit[:6])}{'…' if len(dit) > 6 else ''}, numéro repris par une combinaison générée)" if dit else "") if manuelles else ""


def tracer(m: ModeleStructure, genre: str, etudiees: int, aplomb: dict | None = None, reglages: Reglages | None = None, P: dict | None = None, M: dict | None = None) -> None:
    """Inscrit dans le modèle d'où viennent ses combinaisons. genre : « complete » (toutes générées) ou « determinantes » (les plus sévères seulement)."""
    m.selection = {"genre": genre, "empreinte": empreinte(m), "structure": empreinte(m, False), "etudiees": etudiees, "generees": [c.id for c in m.combinaisons], "marques": {c.id: _marque(c) for c in m.combinaisons}, "aplomb": aplomb,
                   "reglages": asdict(reglages) if reglages else None, "annexe": m.annexe.model_dump(mode="json"), "version": __version__, **({"catalogue": empreinte_catalogue(m, P, M)} if P is not None and M is not None else {})}


def perimee(m: ModeleStructure, P: dict | None = None, M: dict | None = None) -> bool:
    """Vrai si le modèle, le logiciel ou, quand ils sont donnés, les catalogues ont changé depuis que les combinaisons ont été générées et triées."""
    s = m.selection
    return bool(s) and (s["empreinte"] != empreinte(m) or s.get("version") != __version__ or P is not None and "catalogue" in s and s["catalogue"] != empreinte_catalogue(m, P, M))


def a_trier(m: ModeleStructure) -> bool:
    """Un pont roulant multiplie les dispositions : toutes les garder coûterait des milliers d'analyses. Elles sont toutes étudiées, et les plus sévères gardées."""
    return not m.panneaux and not any(b.cable for b in m.barres) and sum(c.categorie == PONT for c in m.cas) > 8


def creer(m: ModeleStructure, P: dict, M: dict, r: Reglages, trier: bool | None = None, gardees: list[Combinaison] | None = None) -> str:
    """Premières combinaisons d'un modèle. trier : ne garder que celles qui peuvent gouverner une barre, un assemblage ou un appui ; d'office avec un pont roulant. gardees : ajoutées à la main."""
    gardees = gardees or []
    if a_trier(m) if trier is None else trier:
        m.combinaisons = []
        tracer(m, "determinantes", 0, reglages=r, P=P, M=M)
        m.combinaisons = []
        t = regenerer(m, P, M)
        return t + _remettre(m, gardees)
    m.combinaisons = generer(m, r)
    n = len(m.combinaisons)
    tracer(m, "complete", n, reglages=r, P=P, M=M)
    return f"{n} combinaisons générées" + _remettre(m, gardees)


def regenerer(m: ModeleStructure, P: dict, M: dict, sections: dict | None = None, avance=None) -> str:
    """Refait les combinaisons et leur choix pour le modèle actuel. Les combinaisons ajoutées à la main sont gardées. Rend un compte rendu."""
    s = m.selection
    if not s:
        raise DonneesInvalides("Ce modèle n'a pas de combinaisons générées par le logiciel.")
    ids = {c.id for c in m.cas}
    manuelles = [c for c in siennes(m) if set(c.facteurs) <= ids]
    m.combinaisons = []
    if s.get("aplomb"):
        a = s["aplomb"]
        if a.get("genre") == "etages":
            from .etages import poser_aplomb as par_etage

            par_etage(m, P, M)
        else:
            pts = {p.id for p in m.points}
            tetes = [tuple(t) for t in a["tetes"] if set(t) <= pts]
            poser_aplomb(m, P, M, tetes, a["hauteur"], a["files"], a["portiques"])
    choix = None  # coefficients saisis à la génération, tant que l'annexe nationale n'a pas changé depuis ; sinon, ceux de l'annexe
    if s.get("reglages") and s.get("annexe") is not None and Annexe.model_validate(s["annexe"]) == m.annexe:
        choix = Reglages(**{**s["reglages"], "psi": {k: tuple(v) for k, v in s["reglages"]["psi"].items()}})
        choix.geo = choix.geo or m.approche_sol == "1"
    from .stabilisation import Stabilisation, _bras
    from .verification import section_du_catalogue

    stab = Stabilisation.lire((s.get("aplomb") or {}).get("stabilisation"), m)
    if stab.lignes:
        stab.poser(m)  # derniers efforts relevés ; sans eux (projets d'avant la 0.15.0), retire l'ancien cas
    for _ in range(8):  # les efforts de stabilisation dépendent de l'analyse, et l'analyse d'eux
        toutes = generer(m, choix, limite=LIMITE)
        if s["genre"] == "determinantes" and not m.panneaux:  # le tri ne lit que les barres : avec des panneaux, toutes les combinaisons sont gardées
            e = etudier(m, P, M, toutes, sections, avance=avance)
            garde = set().union(*e.des_barres("ELU").values(), *e.des_barres("ELS").values(), e.des_assemblages(), e.des_appuis())
            m.combinaisons = [c for c in toutes if c.id in garde or c.type == "GEO"]  # celles du sol sont peu nombreuses à lire : toutes gardées
        else:
            m.combinaisons = toutes
        if not stab.lignes or stab.relever(m, analyser(m, P, M), {b.id: _bras((sections or {}).get(b.id) or _section(b.profil, P, section_du_catalogue)) for b in m.barres}):
            break
        stab.poser(m)
    else:
        raise DonneesInvalides("Les efforts de stabilisation (EN 1993-1-1, 5.3.3) ne convergent pas : la poutre au vent est trop souple.")
    if stab.lignes or (s.get("aplomb") or {}).get("stabilisation"):
        s["aplomb"]["stabilisation"] = stab.en_dict()
    tracer(m, "complete" if m.panneaux else s["genre"], len(toutes), s.get("aplomb"), choix, P, M)
    if s.get("alpha_cr") and s.get("structure", s["empreinte"]) == m.selection["structure"] and s.get("catalogue") == m.selection["catalogue"] and s.get("version") == __version__:  # seuls les appuis à justifier ont changé : la stabilité d'ensemble reste celle déjà calculée
        m.selection["alpha_cr"] = s["alpha_cr"]
    gardees = len(m.combinaisons)
    return f"{len(toutes)} combinaisons régénérées, {gardees} gardées" + _remettre(m, manuelles) + (" ; αcr de la conception effacé : cochez la charge critique pour le recalculer" if s.get("alpha_cr") and not m.selection.get("alpha_cr") else "")


def etudier(m: ModeleStructure, P: dict, M: dict, combis: list[Combinaison], sections: dict | None = None, assemblages: bool = True, avance=None, suivi=None) -> Etude:
    """Analyse toutes les combinaisons par lots, au premier ordre, et retient ce qui peut gouverner. suivi(r, type, sources) : relevés propres à l'appelant."""
    from .verification import section_du_catalogue

    ec = sections or {b.id: s for b in m.barres for s in [_section(b.profil, P, section_du_catalogue)]}
    e = Etude(m, ec, {b.id: _fy(M[b.materiau]) for b in m.barres}, {b.id: m.longueur(b) for b in m.barres}, assemblages, appuis_fondes=tuple(m.appuis_fondes))
    if any(b.cable for b in m.barres):
        raise DonneesInvalides("Structure à câbles : les combinaisons ne peuvent pas être triées au premier ordre, qui ne connaît pas les câbles. Définissez vous-même celles à calculer.")
    base, ordre = m.combinaisons, (m.options.second_ordre, m.options.charge_critique, m.options.modes, m.options.grands_deplacements)
    m.options.second_ordre, m.options.charge_critique, m.options.modes, m.options.grands_deplacements = False, False, 0, False
    try:
        for i in range(0, len(combis), LOT):
            m.combinaisons = combis[i:i + LOT]
            r = analyser(m, P, M)
            for type_ in ("ELU", "ELS"):
                s = r.sources(type_)
                if s:
                    e.ajouter(r, type_, s)
                    if suivi:
                        suivi(r, type_, s)
            if avance:
                avance(min(i + LOT, len(combis)), len(combis))
    finally:
        m.combinaisons = base
        m.options.second_ordre, m.options.charge_critique, m.options.modes, m.options.grands_deplacements = ordre
    return e


_sections: dict[str, object] = {}


def _section(cle: str, P: dict, lire):
    k = cle + json.dumps(P[cle], sort_keys=True)
    if k not in _sections:
        if len(_sections) > 2000:
            _sections.clear()
        _sections[k] = lire(cle, P[cle])
    return _sections[k]


def _fy(car: dict) -> float:
    from .verification import _v

    return _v(car, "fy", "MPa") or 235.0
