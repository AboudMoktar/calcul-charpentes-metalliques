"""Bibliothèque de dimensions normalisées, installée seulement à la demande. Les caractéristiques sont calculées, jamais recopiées."""

from __future__ import annotations

import csv
from functools import lru_cache

from ..paths import ressource
from .geometrie import FORMES, pour_catalogue

SOURCE = ("Dimensions nominales des normes de produits (EN 10365, EN 10056-1, EN 10210-2, DIN 1025-1, DIN 1026-1). "
          "Caractéristiques calculées par le logiciel à partir de ces dimensions. À comparer au catalogue du fournisseur.")
SOURCE_ACIERS = "EN 1993-1-1:2005, tableau 3.1 (EN 10025-2) et 3.2.6"
# Nuance : fy et fu pour t ≤ 40 mm, puis pour 40 < t ≤ 80 mm (MPa)
ACIERS = {"S235": (235, 360, 215, 360), "S275": (275, 430, 255, 410), "S355": (355, 490, 335, 470), "S450": (440, 550, 410, 550)}


def lire() -> list[dict]:
    with open(ressource("profiles_europeens.csv"), encoding="utf-8") as f:
        return [{**{k: li[k] for k in ("famille", "designation", "forme")},
                 "dims": {k: float(v) for k, v in li.items() if k not in ("famille", "designation", "forme") and v}} for li in csv.DictReader(f, delimiter=";")]


def familles() -> dict[str, int]:
    r: dict[str, int] = {}
    for x in lire():
        r[x["famille"]] = r.get(x["famille"], 0) + 1
    return r


def lignes(familles_voulues=None) -> list[dict]:
    from ..donnees.catalogues import normaliser

    r = []
    for x in lire():
        if familles_voulues is None or x["famille"] in familles_voulues:
            r.append({"designation": x["designation"], "cle": normaliser(x["designation"]), "famille": x["famille"],
                      "caracteristiques": {**pour_catalogue(x["forme"], x["dims"]), "forme": {"valeur": x["forme"], "unite": "-"}}})
    return r


@lru_cache(maxsize=1)
def tubes_a_chaud() -> dict[str, dict[str, float]]:
    """Tubes de la bibliothèque, tous de l'EN 10210 (finis à chaud) : clé du catalogue et dimensions."""
    from ..donnees.catalogues import normaliser

    return {normaliser(x["designation"]): x["dims"] for x in lire() if x["forme"] in ("RHS", "CHS")}


FABRICATIONS = {"": "Non précisée", "lamine": "Fini à chaud (EN 10210)", "forme_a_froid": "Formé à froid (EN 10219)"}


def lignes_aciers() -> list[dict]:
    v = lambda x, u: {"valeur": float(x), "unite": u}  # noqa: E731
    return [{"designation": n, "cle": n, "caracteristiques": {
        "fy": v(a, "MPa"), "fu": v(b, "MPa"), "fy_80": v(c, "MPa"), "fu_80": v(d, "MPa"), "E": v(210000, "MPa"), "G": v(210000 / 2.6, "MPa"), "nu": v(0.3, "-"),
        "rho": v(7850, "kg/m³"), "alpha": v(12e-6, "1/K"), "ep_max": v(80, "mm")}} for n, (a, b, c, d) in ACIERS.items()]


__all__ = ["ACIERS", "FORMES", "SOURCE", "SOURCE_ACIERS", "familles", "lignes", "lignes_aciers", "lire"]
