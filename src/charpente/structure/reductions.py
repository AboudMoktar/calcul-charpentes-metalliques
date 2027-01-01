"""Réductions αA et αn des charges d'exploitation (EN 1991-1-1, 6.3.1.2(10) et (11)), barre par barre, après contrôle de leur domaine.

αA = 5/7·ψ0 + A0/A, au plus 1, A0 = 10 m² ; au moins 0,6 pour les catégories C et D. Poutres et planchers, d'après l'aire chargée qu'ils portent.
αn = (2 + (n - 2)·ψ0)/n. Poteaux, d'après le nombre n d'étages de même catégorie au-dessus, plus de deux.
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


def _recu(r: ResultatAnalyse, barre: str, cas: str) -> float:
    """Charge verticale que la barre reçoit sous ce cas (kN) : ses charges réparties, et ce que lui apportent les barres qui s'appuient sur elle. Les appuis intermédiaires, qui poussent vers le haut, n'y entrent pas."""
    t = r._t[barre]
    _, e, q = r._combiner(cas)
    R = r.rotation[t]
    z = lambda v: np.einsum("tji,tj->ti", R, v)[:, 2]  # noqa: E731 — composante verticale globale
    repartie = -float((z(q[t].mean(axis=2)) * r.longueur[t]).sum())
    debut, fin = z(e[t, :3]), z(e[t, 6:9])
    noeuds = fin[:-1] + debut[1:]  # effort que chaque nœud intermédiaire exerce sur la barre : vers le bas quand une autre barre s'y pose
    return repartie + float(np.maximum(0.0, -noeuds).sum())


def _aire(m: ModeleStructure, parts: dict[str, float]) -> float:
    """Aire chargée, d'après celle de chaque cas. Des cas qui chargent des mailles différentes s'ajoutent ; s'ils peuvent se recouvrir, seul le plus grand compte : compter deux fois la même aire réduirait trop."""
    vues: set = set()
    for f in m.surfaces:
        for k in f.charges:
            if k.cas in parts:
                for x in [(f.id, tuple(sorted(y))) for y in k.zone] or [(f.id, "toute")]:
                    if x in vues or (f.id, "toute") in vues or x[1] == "toute" and any(i == f.id for i, _ in vues):
                        return max(parts.values())
                    vues.add(x)
    return sum(parts.values())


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
    if genre == "alpha_A":
        if pente > 0.1:
            return _refus(barre, genre, "αA vaut pour une poutre ou un plancher, non pour une barre inclinée ou verticale")
        siens = [c for c in charge if charge[c] > 1e-6]
        if x := next((c for c in siens if c in refus), None):
            return _refus(barre, genre, f"{x} : {refus[x]}")
        if not siens:
            return _refus(barre, genre, "aucune charge d'exploitation au m² de catégorie A à D n'arrive sur cette barre")
        cats = {bons[c][0] for c in siens}
        if len(cats) > 1:
            return _refus(barre, genre, "cette barre porte plusieurs catégories d'usage")
        cat = cats.pop()
        aire = _aire(m, {c: charge[c] / bons[c][1] for c in siens})
        k, A0 = a.valeurs.get("alpha_A_k", 5 / 7), a.v("alpha_A_0")
        alpha = k * psi0(cat) + A0 / aire
        bas = a.v("alpha_A_min") if _lettre(cat) in "CD" else 0.0
        alpha = min(1.0, max(bas, alpha))
        texte = f"αA = {_n(k)} × {_n(psi0(cat))} + {_n(A0)}/{_n(aire, 1)} = {_n(alpha)}{', valeur minimale' if alpha == bas else ''}, aire chargée {_n(aire, 1)} m², catégorie {_lettre(cat)}"
        grandeur = aire
    else:
        if pente < 0.98:
            return _refus(barre, genre, "αn vaut pour un poteau ou un voile, non pour une poutre")
        bas_z = min(A[2], B[2])
        rang = {c: k for k, c in enumerate(r.cas)}
        t = r._t[barre]
        t0, bout, s = (t[0], 0, 1.0) if A[2] < B[2] else (t[-1], 6, -1.0)
        siens = [c for c in [*bons, *refus] if s * float(r.extremites[rang[c], t0, bout]) > 1e-6]
        if x := next((c for c in siens if c in refus), None):
            return _refus(barre, genre, f"{x} : {refus[x]}")
        cats = {bons[c][0] for c in siens}
        if len(cats) != 1:
            return _refus(barre, genre, "les étages au-dessus n'ont pas tous la même catégorie d'usage" if cats else "aucune charge d'exploitation au m² de catégorie A à D n'arrive sur ce poteau")
        cat = cats.pop()
        z = {p.id: p.z for p in m.points}
        niveaux = sorted({round(float(np.mean([z[p] for i in f.barres for p in (m.barre(i).i, m.barre(i).j)])), 2) for f in m.surfaces if any(c.cas in siens for c in f.charges)})
        n = sum(v > bas_z + 1e-3 for v in niveaux)
        if n <= 2:
            return _refus(barre, genre, f"{n} étage(s) de même catégorie au-dessus : il en faut plus de deux")
        p0 = psi0(cat)
        ca, cb = a.valeurs.get("alpha_n_a", p0), a.valeurs.get("alpha_n_b", 2 * (1 - p0))
        alpha = min(1.0, ca + cb / n)
        texte = f"αn = {_n(ca)} + {_n(cb)}/{n} = {_n(alpha)}, {n} étages de catégorie {_lettre(cat)} au-dessus"
        grandeur = float(n)
    alpha = min(1.0, math.ceil(alpha * 100 - 1e-9) / 100)  # arrondi vers le haut
    if alpha >= 1:
        return Reduction(barre, genre, 1.0, "la formule donne 1 : rien à réduire", siens, grandeur, cat, texte)
    return Reduction(barre, genre, alpha, "", siens, grandeur, cat, texte + f" ; retenu {_n(alpha, 2)} ({ARTICLES[genre]}, {a.intitule}), sur la charge dominante seulement")


def vue(m: ModeleStructure, r: ResultatAnalyse, x: Reduction) -> ResultatAnalyse:
    """Les mêmes résultats, où ces cas portent α dans les combinaisons ELU dont ils sont la charge dominante."""
    memoire = r.memoire("réductions")
    cle = (x.alpha, tuple(sorted(x.cas)))
    if cle not in memoire:
        gq, siens = reglages(m).gamma_q, set(x.cas)
        combis = {}
        for i, c in r.combinaisons.items():
            f = c["facteurs"]
            if c["type"] == "ELU" and any(k in siens and abs(v - gq) < 1e-9 for k, v in f.items()):
                f = {k: v * x.alpha if k in siens and abs(v - gq) < 1e-9 else v for k, v in f.items()}
            combis[i] = {**c, "facteurs": f}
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
