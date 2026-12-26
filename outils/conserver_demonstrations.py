"""Conserve dans demonstrations/<version>/ les modèles et les relevés des projets exportés par creer_exemples.py.

python outils/conserver_demonstrations.py <dossier des .ccproj>
Refuse d'écraser une version déjà conservée. Seuls les projets fictifs EXEMPLE-n sont admis : aucun autre projet ne doit entrer dans le dépôt."""

import gzip
import hashlib
import json
import sys
import zipfile
from pathlib import Path

RACINE = Path(__file__).parents[1]
sys.path[:0] = [str(RACINE / "src"), str(RACINE / "outils")]


def main(source: Path) -> None:
    from creer_exemples import exemples
    from relever_projet import relever

    from charpente import __version__

    D = RACINE / "demonstrations"
    cible, manifeste = D / __version__, json.loads((D / "MANIFESTE.json").read_text("utf-8"))
    if cible.exists():
        raise SystemExit(f"{cible} existe déjà : une version conservée ne se réécrit pas.")
    lots = []
    for ref, nom, _ in exemples():
        f = source / f"{ref}.ccproj"
        modele = json.loads(zipfile.ZipFile(f).read("projet.json"))["structure"]["contenu"]
        brut = json.dumps({"reference": ref, "designation": nom, "fictif": True, "logiciel": __version__, "modele": modele}, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        lots.append((ref, nom, f, brut))
    cible.mkdir()
    for ref, nom, f, brut in lots:
        g = cible / f"{ref}.modele.json.gz"
        g.write_bytes(gzip.compress(brut, 9, mtime=0))
        o = relever(g)
        (cible / f"{ref}.releve.json").write_text(json.dumps(o, ensure_ascii=False, indent=1, sort_keys=True), "utf-8")
        manifeste.append({"version": __version__, "reference": ref, "designation": nom, "ccproj_sha256": hashlib.sha256(f.read_bytes()).hexdigest(), "ccproj_octets": f.stat().st_size, "modele_json_sha256": hashlib.sha256(brut).hexdigest()})
        print(ref, manifeste[-1]["modele_json_sha256"], flush=True)
    (D / "MANIFESTE.json").write_text(json.dumps(manifeste, ensure_ascii=False, indent=1) + "\n", "utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
