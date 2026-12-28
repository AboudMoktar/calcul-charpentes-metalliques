"""Couleurs des barres dans la vue : taux de travail, contrainte, état des contrôles, profilé, groupe, nature, niveau. Aucun calcul de résistance ici.

Une barre sans résultat reste grise et la légende le dit : elle n'est jamais montrée comme vérifiée."""

from __future__ import annotations

import math
from collections import Counter

from ..domaine.unites import convertir
from ..rapports.donnees import nombre_fr
from ..structure.modele import ModeleStructure

GRIS = "#C9D1D6"
VIOLET = "#7A4E9E"
# bornes hautes, couleurs distinctes même sans percevoir le rouge et le vert : du bleu pâle au rouge sombre
CLASSES = [(0.5, "#7FB2D1"), (0.7, "#3E86B5"), (0.85, "#E3B23C"), (1.0, "#D9772B"), (math.inf, "#A8261C")]
PALETTE = ["#2C5F8A", "#D9772B", "#2B8A6E", "#8C4A8F", "#B59A2E", "#4AA3B8", "#A8261C", "#6B7F2A", "#C25E8C", "#5A6BB0", "#8A6240", "#37474F"]
ETATS = {"Contrôles satisfaits": "#3E86B5", "Non satisfait": "#A8261C", "Incomplet": "#E3B23C", "Partiel": "#D98032", "Impossible": VIOLET, "Exclue": "#8496A3"}
MODES = {"Aucune couleur": "", "Taux de travail (EC3)": "taux", "État des contrôles": "etat", "Contrainte normale, enveloppe ELU": "contrainte", "Profilé": "profil", "Groupe": "groupe", "Nature": "nature", "Matériau": "materiau"}


def _classes(valeurs: dict[str, float], textes: list[str], bornes: list[float], autres: dict[str, str], reste: int):
    r, n = {}, Counter()
    for b, v in valeurs.items():
        k = next(i for i, x in enumerate(bornes) if v <= x)
        r[b] = CLASSES[k][1]
        n[k] += 1
    legende = [(CLASSES[k][1], f"{textes[k]} : {n[k]}") for k in range(len(bornes))]
    for c, t in autres.items():
        legende.append((c, t))
    if reste:
        legende.append((GRIS, f"Non calculé : {reste}"))
    return r, legende


def par_taux(m: ModeleStructure, verif: dict | None):
    """Taux maximal de chaque barre. Un contrôle incomplet est violet, quel que soit son taux."""
    verif = verif or {}
    complets = {b: v.taux for b, v in verif.items() if v.taux is not None and v.etat != "Incomplet"}
    partiels = [b for b, v in verif.items() if v.etat in ("Incomplet", "Impossible")]
    bornes = [x for x, _ in CLASSES]
    textes = ["jusqu'à 0,50", "0,50 à 0,70", "0,70 à 0,85", "0,85 à 1,00", "plus de 1,00"]
    r, legende = _classes(complets, textes, bornes, {VIOLET: f"Incomplet ou impossible : {len(partiels)}"} if partiels else {}, len(m.barres) - len(set(complets) | set(partiels)))
    return r | dict.fromkeys(partiels, VIOLET), "Taux de travail", legende


def par_etat(m: ModeleStructure, verif: dict | None):
    verif = verif or {}
    n = Counter(v.etat for v in verif.values())
    legende = [(c, f"{e} : {n[e]}") for e, c in ETATS.items() if n[e]]
    if len(m.barres) > len(verif):
        legende.append((GRIS, f"Non vérifié : {len(m.barres) - len(verif)}"))
    return {b: ETATS.get(v.etat, GRIS) for b, v in verif.items()}, "État des contrôles", legende


def modules(m: ModeleStructure, profils: dict) -> dict[str, tuple[float, float]]:
    """Wel,y et Wel,z des barres (m³), lus au catalogue."""
    lus = {}
    for cle, c in profils.items():
        if all(isinstance(c.get(k), dict) and c[k].get("valeur") for k in ("Wely", "Welz")):
            lus[cle] = tuple(convertir(float(c[k]["valeur"]), c[k]["unite"], "m³") for k in ("Wely", "Welz"))
    return {b.id: lus[b.profil] for b in m.barres if b.profil in lus}


def par_contrainte(m: ModeleStructure, r, profils: dict):
    """|N|/A + |My|/Wel,y + |Mz|/Wel,z, enveloppe des ELU. Rend aussi les valeurs : barre → (MPa, combinaison)."""
    sources = r.sources("ELU") or r.cas_reels
    barres = [b.id for b in m.barres if b.id in r._t]
    s, qui = r.contraintes(barres, sources, modules(m, profils))
    lus = {b: float(x) for b, x in zip(barres, s, strict=True) if x == x}
    haut = max(lus.values(), default=0.0) or 1.0
    bornes = [haut * k / 5 for k in range(1, 5)] + [math.inf]
    textes = [f"{nombre_fr(haut * k / 5, 3)} à {nombre_fr(haut * (k + 1) / 5, 3)} MPa" for k in range(5)]
    c, legende = _classes(lus, textes, bornes, {}, len(m.barres) - len(lus))
    return c, "|N|/A + |My|/Wy + |Mz|/Wz, ELU", legende, {b: (lus[b], sources[qui[k]]) for k, b in enumerate(barres) if b in lus}


def par_champ(m: ModeleStructure, champ: str):
    """Une couleur par profilé, groupe, nature ou matériau, les plus nombreux d'abord. Au-delà de la palette, une couleur commune, dite dans la légende."""
    n = Counter(getattr(b, champ) or "Non renseigné" for b in m.barres)
    ordre = [k for k, _ in n.most_common()]
    c = {k: PALETTE[i] if i < len(PALETTE) - 1 or len(ordre) == len(PALETTE) else PALETTE[-1] for i, k in enumerate(ordre)}
    tete = ordre if len(ordre) <= len(PALETTE) else ordre[:len(PALETTE) - 1]
    legende = [(c[k], f"{k} : {n[k]}") for k in tete]
    if len(ordre) > len(tete):
        legende.append((PALETTE[-1], f"{len(ordre) - len(tete)} autres : {sum(n[k] for k in ordre[len(tete):])}"))
    return {b.id: c[getattr(b, champ) or "Non renseigné"] for b in m.barres}, {"profil": "Profilé", "groupe": "Groupe", "nature": "Nature", "materiau": "Matériau"}[champ], legende
