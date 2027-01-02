"""Action sismique par l'analyse modale spectrale, EN 1998-1:2004, 4.3.3.3.

Chaque mode donne une déformée et des efforts sans signe commun. On les combine par la combinaison quadratique complète (4.3.3.3.2(3)), puis les directions par la racine de la somme des carrés
(4.3.3.5.1(2)b et 4.3.3.5.2(4)). Le résultat est une enveloppe : pour chaque effort, une valeur maximale, sans dire quels autres efforts l'accompagnent.

Pour vérifier des barres et des assemblages, il faut des efforts qui existent ensemble et s'équilibrent. Chaque maximum de l'enveloppe est atteint par une répartition connue des forces d'inertie
(Menun et Der Kiureghian, « Envelopes for seismic response vectors », 2000) : avec e les effets des cas élémentaires et Q leur matrice de combinaison, c'est a = Q·e / √(eᵀ·Q·e), et l'effet vaut
alors exactement √(eᵀ·Q·e). Ces répartitions sont des combinaisons ordinaires de cas statiques. On en retient assez pour couvrir tous les efforts notables de toutes les barres et de tous les appuis,
puis on les majore du défaut de couverture : aucun de ces efforts n'est sous-estimé.

Masse non atteinte par les modes retenus : un cas statique par direction, avec la plus forte ordonnée du spectre aux périodes qui restent. La somme des masses vaut donc toujours 100 %.
Torsion accidentelle (4.3.3.3.3) : forces de résultante nulle et de moment 5 % de la longueur fois l'effort sismique, ajoutées en valeur absolue.
Domaine : comme `seisme`, acier peu dissipatif (DCL, q de 1 à 2). Un bâtiment irrégulier est admis. Non traité : zones dissipatives, interaction avec le sol, mouvement différentiel des appuis.
"""

from __future__ import annotations

import numpy as np

from .. import __version__
from ..domaine.erreurs import DonneesInvalides
from . import nonlineaire as nl
from . import solveur as sv
from .analytique import construire
from .combinaisons import SEISME
from .modele import CasCharge, ChargePoint, ModeleStructure
from .panneaux import masses_aux_coins
from .seisme import NORME, Seisme, Spectre, correlation, participations, retirer

MODES, MODES_MAX = 20, 160
MASSE_VISEE = 0.90  # 4.3.3.3.1(3)
MASSE_RETENUE = 0.001  # un mode qui porte moins que cela dans toutes les directions rejoint le cas résiduel
COUVERTURE = 0.95
VECTEURS_MAX = 450
NOTABLE = 0.01  # part de la résistance élastique de la barre en dessous de laquelle un effort n'est pas suivi
EXCENTRICITE = 0.05
AXES = "XYZ"


def masses_aux_points(a, masses: np.ndarray) -> np.ndarray:
    """Masses reportées sur les points du modèle, seuls à pouvoir porter une force : un nœud créé par une charge partage la sienne entre les deux points voisins de sa barre, selon les distances."""
    m, points = masses.copy(), set(a.noeud_du_point.values())
    for ts in a.troncons.values():
        noeuds = [int(a.connexion[ts[0], 0]), *(int(a.connexion[t, 1]) for t in ts)]
        x = np.concatenate([[0.0], np.cumsum(a.longueur[ts])])
        fixes = [k for k, i in enumerate(noeuds) if i in points]
        for g, d in zip(fixes, fixes[1:], strict=False):
            for k in range(g + 1, d):
                p = (x[k] - x[g]) / (x[d] - x[g])
                m[noeuds[g]] += (1 - p) * masses[noeuds[k]]
                m[noeuds[d]] += p * masses[noeuds[k]]
                m[noeuds[k]] = 0.0
    return m


class Enveloppe:
    """Combinaison des cas élémentaires. Q[d] : matrice de la direction d ; torsion[d] : effets ajoutés en valeur absolue."""

    def __init__(self, Q: list[np.ndarray], torsion: list[np.ndarray]):
        self.Q, self.torsion = Q, torsion

    def _directions(self, e: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        quadratique = np.stack([np.sqrt(np.maximum(np.einsum("ti,ij,tj->t", e, Q, e), 0.0)) for Q in self.Q], 1)
        return quadratique, np.stack([e @ t for t in self.torsion], 1)

    def __call__(self, e: np.ndarray) -> np.ndarray:
        """Valeur maximale de chaque effet. e : (effets, cas)."""
        c, t = self._directions(e)
        return np.sqrt(((c + np.abs(t)) ** 2).sum(1))

    def vecteur(self, e: np.ndarray) -> np.ndarray:
        """Coefficients des cas pour lesquels cet effet atteint sa valeur maximale."""
        c, t = self._directions(e[None])
        c, t = c[0], t[0]
        total = np.sqrt(((c + np.abs(t)) ** 2).sum())
        return sum((c[d] + abs(t[d])) / total * ((Q @ e / c[d] if c[d] > 1e-12 * total else 0.0) + np.sign(t[d]) * self.torsion[d]) for d, Q in enumerate(self.Q))


def couvrir(env: Enveloppe, e: np.ndarray, suivis: np.ndarray, couverture: float = COUVERTURE) -> tuple[np.ndarray, float]:
    """Répartitions qui portent chaque effet suivi à `couverture` de son maximum au moins, et majoration qui comble le reste."""
    E = env(e)
    qui = np.nonzero(suivis)[0]
    if not len(qui):
        raise DonneesInvalides("Séisme : aucune barre n'est sollicitée. Contrôlez les masses et ag.")
    e, E = e[qui], E[qui]
    atteint, r = np.zeros(len(e)), []
    while len(r) < VECTEURS_MAX:
        j = int(np.argmin(atteint / E))
        if atteint[j] >= couverture * E[j]:
            break
        r.append(env.vecteur(e[j]))
        atteint = np.maximum(atteint, np.abs(e @ r[-1]))
    return np.array(r), max(1.0, float((E / atteint).max()))


def _effets(m, a, s, cas: list[int], profils, materiaux) -> tuple[np.ndarray, np.ndarray]:
    """(effets, cas) efforts aux deux bouts de chaque tronçon, contraintes aux quatre coins de sa section, réactions ; et ce qui mérite d'être suivi, à partir des valeurs rapportées aux résistances."""
    from .selection import _fy, _section
    from .verification import section_du_catalogue

    par_id = {b.id: b for b in m.barres}
    sec = [_section(par_id[b].profil, profils, section_du_catalogue) for b in a.barre_du_troncon]
    fy = np.array([_fy(materiaux[par_id[b].materiau]) for b in a.barre_du_troncon])
    A, Wy, Wz = (np.array([getattr(x.c, k) for x in sec]) * fy / u for k, u in (("A", 1e3), ("Wely", 1e6), ("Welz", 1e6)))
    x = s.extremites[cas].transpose(1, 0, 2)  # (t, cas, 12)
    resist = np.stack([A, A / 2, A / 2, Wy, Wy, Wz], 1)
    bouts = [x[:, :, 6 * b + k] / resist[:, k, None] for b in (0, 1) for k in range(6)]
    coins = [x[:, :, 6 * b] / A[:, None] + sy * x[:, :, 6 * b + 4] / Wy[:, None] + sz * x[:, :, 6 * b + 5] / Wz[:, None] for b in (0, 1) for sy in (1, -1) for sz in (1, -1)]
    barres = np.concatenate([*bouts, *coins])
    if a.coques is not None:  # panneaux : contraintes de chaque face au centre des mailles, rapportées à la limite élastique
        t, p_id = a.coques.prop[:, 0], {p.id: p for p in m.panneaux}
        fp = np.array([_fy(materiaux[p_id[i].materiau]) for i in a.panneaux]) * 1000
        z = np.stack([a.coques.efforts(s.deplacements[c]) for c in cas], 1) / fp[:, None, None]  # (mailles, cas, 8)
        for face in (1, -1):
            sx, sy, xy = (z[..., k] / t[:, None] + face * 6 * z[..., k + 3] / t[:, None] ** 2 for k in range(3))
            barres = np.concatenate([barres, sx, sy, sx - sy, np.sqrt(3) * xy])
    R = s.reactions[cas].transpose(1, 2, 0)  # (n, 6, cas)
    tenus = [a.noeud_du_point[p.point] for p in m.appuis if p.point in a.noeud_du_point]
    R = R[tenus].reshape(-1, len(cas))
    return np.concatenate([barres, R]), np.concatenate([np.ones(len(barres), bool), np.zeros(len(R), bool)])


def generer(m0: ModeleStructure, profils: dict, materiaux: dict, sp: Spectre, origine: str, vertical: Spectre | None = None, excentricite: float = EXCENTRICITE,
            couverture: float = COUVERTURE) -> Seisme:
    """Copie du modèle avec les cas sismiques élémentaires et les répartitions qui les combinent (`seisme.vecteurs`). Les combinaisons (EN 1990, (6.12b)) suivent à la génération des combinaisons."""
    if not origine.strip():
        raise DonneesInvalides("Indiquez l'origine de ag et de la classe de sol : carte, annexe nationale, étude.")
    if any(b.cable for b in m0.barres):
        raise DonneesInvalides("Séisme : les modes de vibration d'une structure à câbles ne sont pas calculés.")
    m = retirer(m0)
    a = construire(m, profils, materiaux, 1)
    tendues = {b.id for b in m.barres if b.traction_seule}

    def demi(x):
        x.proprietes = x.proprietes.copy()
        x.proprietes[np.array([b in tendues for b in x.barre_du_troncon], bool), 0] *= 0.5  # croix : une diagonale sur deux travaille (6.7.2(2))
        return x

    demi(a)
    parts = participations(m)
    poids = np.array([parts.get(c.id, 0.0) for c in m.cas])
    brutes = nl.masses_nodales(a, poids, m.gravite, sum(parts.get(c.id, 0.0) for c in m.cas if c.poids_propre))
    masses = masses_aux_points(a, brutes)
    if a.coques is not None:
        masses = masses_aux_coins(m, a, masses)
    libre = ~a.bloque.reshape(-1, 6)[:, :3] & (masses > 0)[:, None]
    actives = masses @ libre
    dirs = [d for d in ((0, 1, 2) if vertical else (0, 1)) if actives[d] > 1e-6 * masses.sum()]
    if not {0, 1} & set(dirs):
        raise DonneesInvalides("Séisme : aucune masse libre de bouger horizontalement.")
    spectres = {0: sp, 1: sp, 2: vertical}
    borne, n = min(MODES_MAX, max(1, int(libre.sum()) - 2)), MODES
    while True:
        f, phi, _ = nl.modes_propres(a, poids, min(n, borne), m.gravite, masses=masses)
        bon = np.isfinite(f) & (f > 0)
        f, phi = f[bon], phi[bon, :, :3] * libre
        if not len(f):
            raise DonneesInvalides("Séisme : aucun mode de vibration trouvé.")
        phi = phi / np.sqrt(np.einsum("i,kid->k", masses, phi**2))[:, None, None]  # φᵀ·M·φ = 1 t
        gamma = np.einsum("i,kid->kd", masses, phi)
        part = gamma**2 / np.where(actives > 0, actives, 1.0)
        if n >= borne or all(part[:, d].sum() >= MASSE_VISEE for d in dirs):
            break
        n *= 2
    T = 1 / f
    garde = part[:, dirs].max(1) >= MASSE_RETENUE
    if not garde.any():
        raise DonneesInvalides("Séisme : aucun mode ne porte 0,1 % de la masse. La structure n'est sans doute pas reliée : cherchez une partie qui vibre seule.")
    reste = max([*T[~garde], T.min()])
    forces, noms, titres = [], [], []
    for k in np.nonzero(garde)[0]:
        forces.append(masses[:, None] * phi[k])
        noms.append(f"SM{len(noms) + 1}")
        titres.append(f"Séisme, mode {k + 1}, T = {T[k]:.3f} s".replace(".", ","))
    Tk, Gk = T[garde], gamma[garde]
    nm = len(noms)
    residu = {}
    for d in dirs:
        e = np.zeros((len(masses), 3))
        e[:, d] = 1.0
        F = masses[:, None] * (e * libre - np.einsum("k,kid->id", Gk[:, d], phi[garde]))
        manque = float(actives[d] - (Gk[:, d] ** 2).sum())
        if np.abs(F).sum() > 1e-3 * actives[d]:
            grille = np.concatenate([np.linspace(0, reste, 200), [x for x in (spectres[d].TB, spectres[d].TC) if x <= reste]])
            residu[d] = (len(noms), max(spectres[d].Sd(x) for x in grille), manque)
            forces.append(F)
            noms.append(f"SR{AXES[d]}")
            titres.append(f"Séisme, masse hors des modes retenus, selon {AXES[d]}")
    rho = correlation(Tk)
    base = float(a.noeuds[:, 2].min())
    Q0, Fb = {}, {}
    for d in dirs:
        q = np.zeros((nm, nm)) + rho * np.outer(c := Gk[:, d] * np.array([spectres[d].Sd(x) for x in Tk]), c)
        Fb[d] = float(np.sqrt(max(0.0, Gk[:, d] @ q @ Gk[:, d]) + (residu[d][1] * residu[d][2]) ** 2 if d in residu else max(0.0, Gk[:, d] @ q @ Gk[:, d])))
        Q0[d] = q
    tors = {}
    for d in dirs:
        y = a.noeuds[:, 1 - d] if d < 2 else None
        if d == 2 or m.type_analyse == "plan" or not excentricite or np.ptp(y[libre[:, d]]) < 0.1:
            continue
        s = masses * libre[:, d] * np.maximum(a.noeuds[:, 2] - base, 0.0)
        if s.sum() <= 0:
            continue
        s = Fb[d] * s / s.sum()
        c = float((s * y).sum() / s.sum())
        F = np.zeros((len(masses), 3))
        F[:, d] = s * excentricite * float(np.ptp(y[libre[:, d]])) * (y - c) / float((s * (y - c) ** 2).sum() / s.sum())
        tors[d] = len(noms)
        forces.append(F)
        noms.append(f"ST{AXES[d]}")
        titres.append(f"Séisme, torsion accidentelle, forces selon {AXES[d]}")
    nc = len(noms)
    Q, t = [], []
    for d in dirs:
        q = np.zeros((nc, nc))
        q[:nm, :nm] = Q0[d]
        if d in residu:
            q[residu[d][0], residu[d][0]] = residu[d][1] ** 2
        Q.append(q)
        t.append(np.eye(nc)[tors[d]] if d in tors else np.zeros(nc))
    env = Enveloppe(Q, t)
    au_point = {k: p for p, k in a.noeud_du_point.items()}
    fort = max(float(np.abs(F).max()) for F in forces)
    for nom, titre, F in zip(noms, titres, forces, strict=True):
        m.cas.append(CasCharge(id=nom, nom=titre, nature="Accidentelle", categorie=SEISME, origine=f"{NORME}, 4.3.3.3. {origine.strip()}", genere=__version__))
        for i in np.nonzero(np.abs(F).max(1) > 1e-7 * fort)[0]:
            fx, fy, fz = (float(f"{v:.9g}") for v in F[i])
            m.charges_points.append(ChargePoint(source="Séisme", cas=nom, point=au_point[int(i)], fx=fx, fy=fy, fz=fz))
    b = demi(construire(m, profils, materiaux, 1))
    rang = [k for k, c in enumerate(m.cas) if c.id in set(noms)]
    e, est_barre = _effets(m, b, sv.resoudre(b), rang, profils, materiaux)
    E = env(e)
    R = E[~est_barre].reshape(-1, 6)
    suivis = np.where(est_barre, E > NOTABLE, False)
    suivis[~est_barre] = (R > 0.02 * np.maximum(R.max(0, initial=0.0), 1e-9)).ravel() & (R > 1e-3).ravel()
    vecteurs, plus = couvrir(env, e, suivis, couverture)
    x = Seisme(m, masse=float(masses.sum()))
    m.seisme = {"methode": "modale", "vecteurs": [{n_: round(float(v * plus), 6) for n_, v in zip(noms, w, strict=True) if abs(v) > 1e-7} for w in vecteurs], "empreinte": m.empreinte_dynamique()}
    v = lambda y, k=2: f"{y:.{k}f}".replace(".", ",")  # noqa: E731
    x.notes.append(f"Masse prise en compte : {v(x.masse, 1)} t (permanentes et ψ2·Q). Spectre : ag = {v(sp.ag)} m/s², S = {v(sp.S)}, TB = {v(sp.TB)} s, TC = {v(sp.TC)} s, TD = {v(sp.TD)} s, q = {v(sp.q)}."
                   + (f" Vertical : avg = {v(vertical.ag)} m/s², q = {v(vertical.q)}." if vertical else ""))
    x.notes.append(f"{len(T)} modes calculés, de {v(T.max(), 3)} à {v(T.min(), 3)} s ; {nm} retenus. Combinaison quadratique complète, amortissement 5 %.")
    for d in dirs:
        k = int(part[:, d].argmax())
        x.T1[AXES[d]], x.Fb[AXES[d]], x.Fb_modal[AXES[d]] = float(T[k]), Fb[d], Fb[d]
        x.notes.append(f"Selon {AXES[d]} : mode principal T = {v(T[k], 3)} s ({100 * part[k, d]:.0f} % de la masse) ; {100 * part[garde, d].sum():.0f} % par les modes retenus"
                       + (f", le reste par un cas statique à {v(residu[d][1])} m/s²" if d in residu else "") + f". Effort à la base : {v(Fb[d], 1)} kN."
                       + (" Torsion accidentelle comprise à part." if d in tors else ""))
    x.notes.append(f"{len(vecteurs)} répartitions de forces, dans les deux sens, couvrent {int(suivis.sum())} efforts et réactions : chacun atteint au moins sa valeur modale combinée"
                   + (f" (majoration de {v(100 * (plus - 1), 1)} %)." if plus > 1.0005 else "."))
    x.notes.append("Limites : structure peu dissipative (DCL) ; zones dissipatives non traitées. Bâtiment irrégulier en élévation : la norme réduit q de 20 % (4.2.3.1(7)), le logiciel ne le fait pas à votre place. Les déplacements réels valent q fois ceux de l'analyse (4.4.2.2 et 4.4.3 à contrôler)."
                   + (" Barres en traction seule : modes calculés avec une diagonale active sur deux." if tendues else "")
                   + (" Panneaux : leur masse est reportée à leurs quatre coins, leurs vibrations propres ne sont pas comptées." if m.panneaux else ""))
    return x
