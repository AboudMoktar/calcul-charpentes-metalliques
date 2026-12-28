"""Les réponses jointes au dossier sont-elles celles du code, sur un autre système ? Écart relatif admis : 1e-5, celui de l'arrondi à six chiffres."""

import json
import sys

a, b = (json.load(open(f, encoding="utf-8")) for f in sys.argv[1:3])
assert a["version"] == b["version"] and [x["fiche"] for x in a["cas"]] == [x["fiche"] for x in b["cas"]], "fiches différentes"
n, pires = 0, []
for x, y in zip(a["cas"], b["cas"], strict=True):
    assert x["logiciel"]["états"] == y["logiciel"]["états"], x["fiche"]["code"]
    for (p, u, v), (q, w, t) in zip(x["logiciel"]["grandeurs"], y["logiciel"]["grandeurs"], strict=True):
        assert (p, u) == (q, w) and (v is None) == (t is None), (x["fiche"]["code"], p, q)
        n += 1
        if v is not None and abs(v - t) > 1e-5 * max(abs(v), abs(t)) + 1e-6:
            pires.append((x["fiche"]["code"], p, v, t))
print(f"{len(a['cas'])} cas, {n} grandeurs comparées, {len(pires)} écart(s)", *pires[:20], sep="\n")
sys.exit(bool(pires))
