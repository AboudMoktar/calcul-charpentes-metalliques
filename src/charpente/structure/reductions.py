"""Réductions αA et αn des charges d'exploitation (EN 1991-1-1, 6.3.1.2(10) et (11)), barre par barre, après contrôle de leur domaine.

αA = 5/7·ψ0 + A0/A, au plus 1, A0 = 10 m² ; au moins 0,6 pour les catégories C et D. Poutres d'un seul étage (6.2.1), d'après l'aire chargée qu'elles portent. A est géométrique : largeurs que les surfaces donnent aux barres, puis
chemin d'une barre à l'autre par la règle du levier, sans continuité. Une poutre à plusieurs travées garde la plus petite de leurs aires : la somme réduirait trop l'effort d'une seule travée.
αn = (2 + (n - 2)·ψ0)/n. Poteaux, d'après le nombre n d'étages de même catégorie au-dessus, plus de deux. Ces étages sont ceux qui chargent vraiment le poteau, relevés le long de sa file. S'ils sont inégaux, n devient la somme de
leurs charges divisée par la plus grande : jamais plus que le nombre d'étages, donc jamais plus de réduction que la formule.
L'annexe nationale peut donner d'autres valeurs (écran Hypothèses) : αA = k·ψ0 + A0/A, αn = a + b/n.

Rien n'est réduit par défaut. L'utilisateur le demande pour une barre ; la valeur est recalculée à chaque vérification, et refusée avec sa raison si une condition manque : catégories A à D seulement, toutes les charges du cas
venues de surfaces d'une même catégorie et d'une même valeur, analyse où les cas se superposent, charge dominante seulement. Une charge déjà réduite par ψ ne l'est pas une seconde fois : 3.3.2(2)P l'interdit pour αn, et le logiciel
s'en tient à la même règle pour αA. Jamais les deux ensemble. Les assemblages, les fondations et les flèches gardent les charges entières."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .combinaisons import categorie_probable, reglages
from .modele import ModeleStructure
from .resultats import ResultatAnalyse

ARTICLES = {"alpha_A": "EN 1991-1-1, 6.3.1.2(10)", "alpha_n": "EN 1991-1-1, 6.3.1.2(11)"}
SYMBOLES = {"alpha_A": "αA", "alpha_n": "αn"}


@dataclass
class Reduction:
    barre: str
    genre: str
    alpha: float = 1.0
    motif: str = ""  # pourquoi elle est refusée ; vide : elle s'applique
    cas: list[str] = field(default_factory=list)
    grandeur: float = 0.0  # A en m², ou n
    categorie: str = ""
    texte: str = ""

    @property
    def permise(self) -> bool:
        return not self.motif


def _refus(b: str, genre: str, motif: str) -> Reduction:
    return Reduction(b, genre, motif=motif, texte=f"{SYMBOLES[genre]} non appliqué : {motif}")


def _lettre(categorie: str) -> str:
    return categorie[:1]


def _cas_reductibles(m: ModeleStructure) -> tuple[dict[str, tuple[str, float]], dict[str, str]]:
    """(cas → (catégorie, q en kN/m²), cas → raison du refus)."""
    bons, refus = {}, {}
    directes = {c.cas for c in [*m.charges_barres, *m.charges_points, *m.charges_panneaux]}
    for c in m.cas:
        if c.nature != "Exploitation":
            continue
        ch = [(s, k) for s in m.surfaces for k in s.charges if k.cas == c.id]
        lettres, q = {_lettre(s.categorie) for s, _ in ch}, {(round(k.q, 9), k.direction, k.projete) for _, k in ch}
        psi = _lettre(categorie_probable(c))
        if not ch:
            continue  # équipement, pont, charge posée à la main : jamais réduite
        if c.id in directes:
            refus[c.id] = "ce cas porte aussi des charges directes, qui ne sont pas au m²"
        elif lettres - set("ABCD") or not lettres:
            refus[c.id] = "l'usage d'une surface n'est pas renseigné, ou n'est pas dans les catégories A à D"
        elif len({s.categorie for s, _ in ch}) > 1 or psi != next(iter(lettres)):
            refus[c.id] = "les surfaces de ce cas n'ont pas toutes la même catégorie, ou le cas en annonce une autre"
        elif len(q) > 1 or next(iter(q))[1] != "z" or next(iter(q))[0] >= 0:
            refus[c.id] = "les charges de ce cas n'ont pas toutes la même valeur vers le bas"
        else:
            bons[c.id] = (ch[0][0].categorie, abs(ch[0][1].q))
    return bons, refus


def _a_part(m: ModeleStructure, cas: str) -> bool:
    """Cas d'un autre usage, connu et hors des catégories A à D (une toiture, un stockage), sans charge directe. Un poteau le garde entier, et il ne compte pas comme étage : 6.3.1.2(11) ne réduit que les catégories A à D."""
    lettres = {_lettre(s.categorie) for s in m.surfaces if any(c.cas == cas for c in s.charges)}
    return bool(lettres) and not lettres & {*"ABCD", ""} and not any(c.cas == cas for c in [*m.charges_barres, *m.charges_points, *m.charges_panneaux])


PART_NEGLIGEABLE = 0.01  # cas dont la barre ne reçoit presque rien : ni réduit, ni motif de refus


def _verticales(r: ResultatAnalyse, cas: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """(tronçons, 2) : force verticale que le nœud de chaque bout exerce sur le tronçon, et (tronçons) résultante verticale des charges réparties, pour la somme de ces cas. kN, vers le haut."""
    bouts, poids = np.zeros((len(r.barres), 2)), np.zeros(len(r.barres))
    for c in cas:
        _, e, q = r._combiner(c)
        z = r.rotation[:, :, 2]  # composante verticale de chaque axe local
        bouts += np.stack([(z * e[:, :3]).sum(axis=1), (z * e[:, 6:9]).sum(axis=1)], axis=1)
        poids += (z * q.mean(axis=2)).sum(axis=1) * r.longueur
    return bouts, poids


def _recu(r: ResultatAnalyse, barre: str, cas: str) -> float:
    """Charge verticale que la barre reçoit sous ce cas (kN), d'après l'analyse. Sert à savoir quels cas la chargent, non à mesurer l'aire."""
    t = r._t[barre]
    v, w = _verticales(r, [cas])
    noeuds = v[t[:-1], 1] + v[t[1:], 0]  # vers le bas quand une autre barre s'y pose
    return -float(w[t].sum()) + float(np.maximum(0.0, -noeuds).sum())


class _Chemin:
    """Aire de plancher portée par chaque travée de chaque barre, sous les mailles que ces cas chargent : chaque maille compte une fois.

    L'analyse, sous ces cas et les charges permanentes, dit seulement qui s'appuie sur qui ; les aires viennent de la géométrie. Là où des poutres se portent les unes les autres, ce qui reviendrait à son point de départ n'est pas compté :
    l'aire est alors minorée, et la réduction avec elle."""

    def __init__(self, m: ModeleStructure, r: ResultatAnalyse, cas: list[str]):
        from .surfaces import _bandes, _bissectrices, _reunir, mailles, zone_chargee

        self.m, self.r = m, r
        self.largeurs: dict[str, list] = {}
        for f in m.surfaces:
            siens = [c for c in f.charges if c.cas in cas]
            if siens:
                ks = mailles(m, f)
                pris = {id(k): k for c in siens for k in zone_chargee(ks, c)}
                for x in _reunir([x for k in pris.values() for x in (_bandes(m, f, k) if f.report == "une" else _bissectrices(f, k))]):
                    self.largeurs.setdefault(x.barre, []).append(x)
        v, _ = _verticales(r, [*cas, *(c.id for c in m.cas if c.nature == "Permanente" and c.id in r.cas)])
        self.seuil = 1e-6 * max(1e-9, float(np.abs(v).max(initial=0.0)))
        # force de chaque nœud sur chaque barre, et son abscisse
        self.noeuds: dict[str, list[tuple[int, float, float]]] = {}
        self.sur: dict[int, list[tuple[str, float]]] = {}
        for b, t in r._t.items():
            ici = [(int(r.connexion[t[0], 0]), 0.0, float(v[t[0], 0]))]
            ici += [(int(r.connexion[i, 1]), float(r.debut[i] + r.longueur[i]), float(v[i, 1] + (v[j, 0] if j is not None else 0.0))) for i, j in zip(t, [*t[1:], None], strict=True)]
            self.noeuds[b] = ici
            for n, _, F in ici:
                self.sur.setdefault(n, []).append((b, F))
        self._faits: dict[str, tuple[list[float], list[tuple[float, float]]]] = {}
        self._en_cours: list[str] = []

    def appuis(self, barre: str) -> list[float]:
        return [x for _, x, F in self.noeuds[barre] if F > self.seuil]

    def charges(self, barre: str) -> list[tuple[float, float]]:
        """(abscisse, m²) : tranches de plancher et barres posées dessus."""
        if barre in self._faits:
            return self._faits[barre]
        if barre in self._en_cours:
            return []
        self._en_cours.append(barre)
        try:
            sortie = self._charges(barre)
        finally:  # même refusée, l'étude d'une barre ne doit rien laisser derrière elle : la réponse pour une autre en dépendrait
            self._en_cours.pop()
        self._faits[barre] = sortie
        return sortie

    def _charges(self, barre: str) -> list[tuple[float, float]]:
        appuis = self.appuis(barre)
        sortie = []
        for w in self.largeurs.get(barre, ()):
            bornes = sorted({w.a, w.b, *(x for x in appuis if w.a < x < w.b)})
            for a, b in zip(bornes, bornes[1:], strict=False):  # largeur linéaire : aire et centre de chaque tranche
                l1, l2 = (w.l1 + (w.l2 - w.l1) * (x - w.a) / (w.b - w.a) for x in (a, b))
                aire = (l1 + l2) / 2 * (b - a)
                if aire > 0:
                    sortie.append((a + (b - a) * (l1 + 2 * l2) / (3 * (l1 + l2)), aire))
        for n, x, F in self.noeuds[barre]:
            if F < -self.seuil:  # quelque chose s'y pose
                porteurs = -sum(G for _, G in self.sur[n] if G < -self.seuil)
                for autre, G in self.sur[n]:
                    if autre != barre and G > self.seuil:
                        sortie.append((x, -F / porteurs * self.reaction(autre, n)))
        return sortie

    def reaction(self, barre: str, noeud: int) -> float:
        """Aire que la barre apporte à cet appui, par la règle du levier entre ses appuis voisins ; en porte-à-faux, tout va à l'appui le plus proche."""
        A, B = (np.array(self.m.point(p).xyz) for p in (self.m.barre(barre).i, self.m.barre(barre).j))
        if abs((B - A)[2]) > 0.1 * float(np.linalg.norm(B - A)):
            raise _Indetermine("un poteau, une suspente ou une barre inclinée tire ou s'appuie sur cette poutre : 6.2.1 vise une poutre chargée par un seul étage")
        appuis = self.appuis(barre)
        ici = next(x for n, x, _ in self.noeuds[barre] if n == noeud)
        total = 0.0
        for x, aire in self.charges(barre):
            g, d = max((a for a in appuis if a <= x + 1e-9), default=None), min((a for a in appuis if a >= x - 1e-9), default=None)
            if g is None or d is None or abs(d - g) < 1e-9:
                total += aire * (abs((d if g is None else g) - ici) < 1e-9)
            elif abs(ici - g) < 1e-9:
                total += aire * (d - x) / (d - g)
            elif abs(ici - d) < 1e-9:
                total += aire * (x - g) / (d - g)
        return total

    def travees(self, barre: str) -> list[float]:
        """Aire portée par chaque travée entre deux appuis, et par chaque porte-à-faux ; les charges posées juste sur un appui n'y entrent pas."""
        appuis, r = self.appuis(barre), {}
        for x, aire in self.charges(barre):
            if all(abs(x - a) > 1e-6 for a in appuis):
                k = sum(a < x for a in appuis)
                r[k] = r.get(k, 0.0) + aire
        return [v for _, v in sorted(r.items()) if v > 1e-6]


class _Indetermine(Exception):
    pass


ETAGE_MIN = 2.0  # m : deux planchers plus proches que cela sont les deux parts d'un même étage (marche, décalage entre travées)


def _chemin(m: ModeleStructure, r: ResultatAnalyse, cas: list[str]) -> _Chemin:
    memoire = r.memoire("aires")
    cle = (tuple(sorted(cas)), tuple(s.model_dump_json() for s in m.surfaces))
    if cle not in memoire:
        while len(memoire) >= 12:  # quelques ensembles de cas à la fois : un par disposition des charges
            memoire.pop(next(iter(memoire)))
        memoire[cle] = _Chemin(m, r, cas)
    return memoire[cle]


def _etages(m: ModeleStructure, r: ResultatAnalyse, barre: str, cas: list[str]) -> list[float]:
    """Charge que chaque étage chargé par ces cas apporte à la file du poteau, de bas en haut, kN. Lève _Indetermine si la barre traverse elle-même un étage : αn n'est pas le même dans ses deux parts."""
    z = {p.id: p.z for p in m.points}
    niveaux = {round(z[p], 2) for f in m.surfaces if any(c.cas in cas for c in f.charges) for i in f.barres for p in (m.barre(i).i, m.barre(i).j)}
    v, _ = _verticales(r, cas)
    Z = r.noeuds[:, 2]
    monte = {}  # nœud du bas → (tronçon, nœud du haut, effort qui le comprime)
    for t, (i, j) in enumerate(r.connexion):
        if abs(Z[j] - Z[i]) > 0.98 * r.longueur[t]:
            bas, haut, k = (i, j, 0) if Z[i] < Z[j] else (j, i, 1)
            monte[int(bas)] = (t, int(haut), float(v[t, k]))
    ids = r._t[barre]
    pied = min((int(n) for t in ids for n in r.connexion[t]), key=lambda n: Z[n])
    sortie, n = [], pied
    while n in monte:
        _, haut, N = monte[n]
        F = N - (monte[haut][2] if haut in monte else 0.0)
        if any(abs(Z[haut] - x) < 0.02 for x in niveaux):
            sortie.append((float(Z[haut]), F))
        n = haut
    plus = max((F for _, F in sortie), default=0.0)
    sortie = [(z_, F) for z_, F in sortie if F > PART_NEGLIGEABLE * plus and F > 1e-6]
    tete = max(float(Z[n]) for t in ids for n in r.connexion[t])
    if any(z_ < tete - 1e-3 for z_, _ in sortie):
        raise _Indetermine("ce poteau est saisi d'un seul tenant à travers un étage chargé : αn change d'un étage à l'autre, et celui du pied serait trop favorable en haut. Saisissez une barre par étage")
    reunis: list[list[float]] = []
    for z_, F in sortie:
        if reunis and z_ - reunis[-1][0] < ETAGE_MIN:
            reunis[-1][1] += F
        else:
            reunis.append([z_, F])
    return [F for _, F in reunis]


def _n(v: float, d: int = 3) -> str:
    return f"{v:.{d}f}".rstrip("0").rstrip(".").replace(".", ",")


def etudier(m: ModeleStructure, r: ResultatAnalyse, barre: str, genre: str) -> Reduction:
    b = m.barre(barre)
    if not r.combinaisons or any("facteurs_origine" in c for c in r.combinaisons.values()):
        return _refus(barre, genre, "chaque combinaison est calculée à part (second ordre, grands déplacements, barres en traction seule ou montage par phases) : la part de l'exploitation ne peut pas en être retirée")
    bons, refus = _cas_reductibles(m)
    A, B = (np.array(m.point(p).xyz) for p in (b.i, b.j))
    pente = abs((B - A)[2]) / float(np.linalg.norm(B - A))
    a = m.annexe
    psi0 = lambda cat: reglages(m).psi[next(k for k in reglages(m).psi if _lettre(k) == _lettre(cat))][0]  # noqa: E731
    charge = {c: _recu(r, barre, c) for c in [*bons, *refus]} if genre == "alpha_A" else {}
    compte = lambda d: [c for c, v in d.items() if v > max(1e-6, PART_NEGLIGEABLE * max(d.values()))]  # noqa: E731
    if genre == "alpha_A":
        if pente > 0.1:
            return _refus(barre, genre, "αA vaut pour une poutre ou un plancher, non pour une barre inclinée ou verticale")
        siens = compte(charge)
        if x := next((c for c in siens if c in refus), None):
            return _refus(barre, genre, f"{x} : {refus[x]}")
        if not siens:
            return _refus(barre, genre, "aucune charge d'exploitation au m² de catégorie A à D n'arrive sur cette barre")
        cats = {bons[c][0] for c in siens}
        if len(cats) > 1:
            return _refus(barre, genre, "cette barre porte plusieurs catégories d'usage")
        cat = cats.pop()
    else:
        if pente < 0.98:
            return _refus(barre, genre, "αn vaut pour un poteau ou un voile, non pour une poutre")
        rang = {c: k for k, c in enumerate(r.cas)}
        t = r._t[barre]
        t0, bout, s = (t[0], 0, 1.0) if A[2] < B[2] else (t[-1], 6, -1.0)
        siens = compte({c: s * float(r.extremites[rang[c], t0, bout]) for c in [*bons, *refus]}) if bons or refus else []
        entiers = [c for c in siens if c in refus and _a_part(m, c)]
        siens = [c for c in siens if c not in entiers]
        if x := next((c for c in siens if c in refus), None):
            return _refus(barre, genre, f"{x} : {refus[x]}")
        cats = {bons[c][0] for c in siens}
        if len(cats) != 1:
            return _refus(barre, genre, "les étages au-dessus n'ont pas tous la même catégorie d'usage" if cats else "aucune charge d'exploitation au m² de catégorie A à D n'arrive sur ce poteau")
        cat = cats.pop()
    try:
        alpha, grandeur, texte = _valeur(m, r, barre, genre, siens, cat)
    except _Indetermine as e:
        return _refus(barre, genre, str(e))
    if genre == "alpha_n" and entiers:
        texte += f" ; {', '.join(entiers)}, d'un autre usage, gardé entier"
    if alpha >= 1:
        return Reduction(barre, genre, 1.0, "la formule donne 1 : rien à réduire", siens, grandeur, cat, texte)
    return Reduction(barre, genre, alpha, "", siens, grandeur, cat, texte + f" ; retenu {_n(alpha, 2)} ({ARTICLES[genre]}, {a.intitule}), sur la charge dominante seulement"
                     + (", et recalculé pour chaque combinaison d'après les charges qu'elle contient" if len(siens) > 1 else "") + (". Seul l'effort normal est réduit ; les moments gardent leur valeur entière" if genre == "alpha_n" else ""))


def _valeur(m: ModeleStructure, r: ResultatAnalyse, barre: str, genre: str, siens: list[str], cat: str) -> tuple[float, float, str]:
    """(α arrondi vers le haut, aire ou nombre d'étages, explication) quand ces cas seuls sont présents. Lève _Indetermine hors du domaine."""
    a = m.annexe
    psi0 = lambda cat: reglages(m).psi[next(k for k in reglages(m).psi if _lettre(k) == _lettre(cat))][0]  # noqa: E731
    if genre == "alpha_A":
        travees = _chemin(m, r, siens).travees(barre)
        if not travees:
            raise _Indetermine("l'aire portée par cette poutre n'a pas pu être établie")
        aire = min(travees)
        k, A0 = a.valeurs.get("alpha_A_k", 5 / 7), a.v("alpha_A_0")
        alpha = k * psi0(cat) + A0 / aire
        bas = a.v("alpha_A_min") if _lettre(cat) in "CD" else 0.0
        alpha = min(1.0, max(bas, alpha))
        texte = f"αA = {_n(k)} × {_n(psi0(cat))} + {_n(A0)}/{_n(aire, 1)} = {_n(alpha)}{', valeur minimale' if alpha == bas else ''}, aire chargée {_n(aire, 1)} m²{f' (la plus petite de ses {len(travees)} travées)' if len(travees) > 1 else ''}, catégorie {_lettre(cat)}"
        grandeur = aire
    else:
        F = _etages(m, r, barre, siens)
        n = len(F)
        if n <= 2:
            raise _Indetermine(f"{n} étage(s) de même catégorie chargent ce poteau au-dessus : il en faut plus de deux")
        egaux = sum(F) / max(F)  # autant d'étages égaux au plus chargé
        egaux = float(n) if egaux > n * (1 - 1e-4) else egaux
        if egaux <= 2:
            raise _Indetermine(f"{n} étages au-dessus, si inégaux qu'ils n'en valent que {_n(egaux, 2)} : il en faut plus de deux")
        p0 = psi0(cat)
        ca, cb = a.valeurs.get("alpha_n_a", p0), a.valeurs.get("alpha_n_b", 2 * (1 - p0))
        alpha = min(1.0, ca + cb / egaux)
        texte = f"αn = {_n(ca)} + {_n(cb)}/{_n(egaux, 2)} = {_n(alpha)}, {n} étages de catégorie {_lettre(cat)} au-dessus" + (f", inégaux, qui en valent {_n(egaux, 2)}" if egaux < n else "")
        grandeur = egaux
    return min(1.0, math.ceil(alpha * 100 - 1e-9) / 100), grandeur, texte  # arrondi vers le haut


def vue(m: ModeleStructure, r: ResultatAnalyse, x: Reduction) -> ResultatAnalyse:
    """Les mêmes résultats, où ces cas portent α dans les combinaisons ELU dont ils sont la charge dominante. α est celui des seuls cas présents dans chaque combinaison : deux cas qui n'agissent jamais ensemble n'additionnent pas leurs aires, et un étage vide ne compte pas."""
    memoire = r.memoire("réductions")
    gq, siens = reglages(m).gamma_q, set(x.cas)
    dominants = {i: tuple(sorted(k for k, v in c["facteurs"].items() if k in siens and abs(v - gq) < 1e-9)) for i, c in r.combinaisons.items() if c["type"] == "ELU"}
    alphas = {(): 1.0, tuple(sorted(siens)): x.alpha}
    for d in dominants.values():
        if d not in alphas:
            try:
                alphas[d] = _valeur(m, r, x.barre, x.genre, list(d), x.categorie)[0]
            except _Indetermine:
                alphas[d] = 1.0
    cle = tuple(sorted(alphas.items()))
    if cle not in memoire:
        combis = {i: {**c, "facteurs": {k: v * alphas[dominants[i]] if k in dominants.get(i, ()) else v for k, v in c["facteurs"].items()}} for i, c in r.combinaisons.items()}
        v = object.__new__(ResultatAnalyse)
        v.__dict__.update({k: y for k, y in r.__dict__.items() if k not in ("_memoires", "_empreinte")})
        v.__dict__["combinaisons"] = combis
        v.oublier()
        memoire[cle] = v
    return memoire[cle]


def possibles(m: ModeleStructure, r: ResultatAnalyse) -> list[Reduction]:
    """Ce que chaque poutre et chaque poteau permettrait, pour l'écran. Rien n'est appliqué."""
    sortie = []
    for b in m.barres:
        A, B = (np.array(m.point(p).xyz) for p in (b.i, b.j))
        pente = abs((B - A)[2]) / float(np.linalg.norm(B - A))
        if pente < 0.1 or pente > 0.98:
            sortie.append(etudier(m, r, b.id, "alpha_n" if pente > 0.98 else "alpha_A"))
    return sortie
