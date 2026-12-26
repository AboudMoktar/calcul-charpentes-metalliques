"""Rejoue les projets de démonstration conservés et compare aux relevés de leur version. Sort en erreur au premier écart.

python outils/rejouer_demonstrations.py [0.12.1/EXEMPLE-1 ...]   (sans argument : tous)
Un écart ne dit pas qui a raison : il signale qu'une version ne donne plus les mêmes nombres, ce qui doit être expliqué dans le journal."""

import hashlib
import gzip
import json
import re
import sys
from pathlib import Path

RACINE = Path(__file__).parents[1]
DOSSIER = RACINE / "demonstrations"
CLES = ("cas", "combi", "nV", "nA", "nF", "V", "A", "F", "dep", "reac")


def ecarts(a, b, chemin="", tol=1e-6) -> list[str]:
    """Différences entre deux relevés ; nombres comparés à `tol` près, en relatif au-delà de 1."""
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return [] if abs(a - b) <= tol * max(1.0, abs(a)) else [f"{chemin} : {a} → {b}"]
    if isinstance(a, dict) and isinstance(b, dict):
        return [e for k in sorted({*a, *b}) for e in (ecarts(a[k], b[k], f"{chemin}/{k}", tol) if k in a and k in b else [f"{chemin}/{k} : présent d'un seul côté"])]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [e for i, (x, y) in enumerate(zip(a, b, strict=True)) for e in ecarts(x, y, f"{chemin}[{i}]", tol)]
    return [] if a == b else [f"{chemin} : {str(a)[:80]} → {str(b)[:80]}"]


# Colonnes qui désignent la pièce ou la combinaison la plus chargée, et le nombre de la même ligne : (motif, nombre).
DESIGNATIONS = ((r"(/V\[\d+\])\[[58]\]", "[4]"), (r"(/A\[\d+\])\[7\]", "[6]"), (r"(/dep/[xyz])\[[12]\]", "[0]"), (r"(/reac/\w+)\[1\]", "[0]"))


def separer(xs: list[str]) -> tuple[list[str], list[str]]:
    """Vrais écarts, puis ex æquo : même valeur extrême, mais une autre pièce symétrique ou une autre combinaison l'atteint aussi.

    Entre deux maximums égaux, le dernier chiffre de l'arrondi décide, et il change d'un système à l'autre. Tous les nombres restent comparés."""
    chemins, vrais, egaux = {x.split(" : ")[0] for x in xs}, [], []
    for x in xs:
        c = x.split(" : ")[0]
        m = next(((r.fullmatch(c), n) for r, n in ((re.compile(p), n) for p, n in DESIGNATIONS) if r.fullmatch(c)), None)
        (egaux if m and m[0][1] + m[1] not in chemins else vrais).append(x)
    return vrais, egaux


def manifeste() -> list[dict]:
    return json.loads((DOSSIER / "MANIFESTE.json").read_text("utf-8"))


def empreinte(e: dict) -> str:
    return hashlib.sha256(gzip.decompress((DOSSIER / e["version"] / f"{e['reference']}.modele.json.gz").read_bytes())).hexdigest()


def comparer(version: str, ref: str) -> list[str]:
    from relever_projet import relever

    d = DOSSIER / version
    avant, apres = json.loads((d / f"{ref}.releve.json").read_text("utf-8")), relever(d / f"{ref}.modele.json.gz")
    return ecarts({k: avant[k] for k in CLES}, {k: apres[k] for k in CLES})


if __name__ == "__main__":
    sys.path[:0] = [str(RACINE / "src"), str(RACINE / "outils")]
    faux = 0
    for e in manifeste():
        nom = f"{e['version']}/{e['reference']}"
        if sys.argv[1:] and nom not in sys.argv[1:]:
            continue
        if empreinte(e) != e["modele_json_sha256"]:
            print(f"{nom} : EMPREINTE DIFFÉRENTE")
            faux += 1
        elif not (DOSSIER / e["version"] / f"{e['reference']}.releve.json").exists():
            print(f"{nom} : empreinte correcte, sans relevé à comparer")
        else:
            x, egaux = separer(comparer(e["version"], e["reference"]))
            print(f"{nom} : " + (f"{len(x)} écart(s)\n  " + "\n  ".join(x[:20]) if x else "mêmes résultats") + (f" ; {len(egaux)} ex æquo désignés autrement" if egaux else ""), flush=True)
            faux += bool(x)
    sys.exit(bool(faux))
