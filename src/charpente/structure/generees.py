"""Charges posées par une version antérieure du logiciel, dont la règle a été corrigée depuis.

Les combinaisons, l'analyse et les vérifications se refont d'elles-mêmes après une mise à jour. Les charges, non : l'utilisateur a pu les retoucher. Elles sont donc signalées, et le dossier ne peut pas être visé tant qu'elles restent.
"""

from __future__ import annotations

from ..normes import ec1_climat as ec1
from .modele import ModeleStructure

MARQUEES = (0, 26, 0)  # première version qui inscrit la sienne sur les charges qu'elle pose
# dernière version qui a changé le résultat de chaque générateur
CLIMAT, SEISME = (0, 26, 0), (0, 26, 0)


def _version(v: str) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in v.split(".")[:3])
    except ValueError:
        return (0,)


def anciennes(m: ModeleStructure) -> list[str]:
    from .combinaisons import PONT
    from .combinaisons import SEISME as CAS_SEISME

    concues = {c.cas for c in m.charges_barres if c.source == "Conception"}
    dit = lambda x: ", ".join(x[:8]) + ("…" if len(x) > 8 else "")  # noqa: E731
    r = []
    climat = [c.id for c in m.cas if c.nature in ("Neige", "Vent") and c.origine.startswith((ec1.NORME_NEIGE, ec1.NORME_VENT)) and c.id not in concues and _version(c.genere) < CLIMAT]
    if climat:
        r.append(f"Neige et vent ({dit(climat)}) : charges générées par une version antérieure à la 0.26.0. Elle pouvait en perdre une partie (pannes à pas inégaux, trémie en toiture, poteau ou arbalétrier manquant) et ne demandait pas l'orographie. Générez-les de nouveau.")
    seisme = [c.id for c in m.cas if c.categorie == CAS_SEISME and c.origine.strip() and _version(c.genere) < SEISME]
    if seisme:
        r.append(f"Séisme ({dit(seisme)}) : forces établies par une version antérieure à la 0.26.0, qui comptait autrement la masse des ponts roulants, des neiges et des charges qui s'excluent. Refaites « Générer > Séisme ».")
    nefs = {q.get("nef") for q in (m.programme or {}).get("ponts", ()) if isinstance(q, dict)}
    if len(nefs) > 1 and (seuls := [c.id for c in m.cas if c.categorie == PONT and c.id in concues and not c.groupe]):
        r.append(f"Ponts roulants de deux nefs ({dit(seuls)}) : cette conception date d'une version qui ne les chargeait jamais ensemble. Mettez les ponts de chaque nef dans leur propre groupe de charges, ou refaites la conception.")
    return r
