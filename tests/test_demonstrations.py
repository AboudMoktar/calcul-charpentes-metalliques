"""Démonstrations conservées : fichiers intacts, et mêmes nombres que le relevé de leur version. Un écart voulu s'explique dans docs/JOURNAL.md."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "outils"))
import rejouer_demonstrations as rj  # noqa: E402


def test_les_modeles_conserves_n_ont_pas_change():
    m = rj.manifeste()
    assert {(e["version"], e["reference"]) for e in m} >= {(v, f"EXEMPLE-{k}") for v in ("0.12.0", "0.12.1", "0.13.0") for k in (1, 2, 3)} | {("0.12.0", "HALL-14-MINUTES")}
    for e in m:
        assert rj.empreinte(e) == e["modele_json_sha256"], e


def test_la_comparaison_voit_un_ecart():
    a = {"x": [1.0, {"y": 0.5}], "z": "ok"}
    assert rj.ecarts(a, a) == [] and len(rj.ecarts(a, {"x": [1.0, {"y": 0.500002}], "z": "non"})) == 2


def test_petit_hall_rejoue():
    assert rj.separer(rj.comparer("0.13.0", "EXEMPLE-1"))[0] == []


def test_un_ex_aequo_n_est_pas_un_ecart_mais_un_nombre_change_en_est_un():
    """Relevé sous Windows : mêmes taux, mais SA1 désignée au lieu de SA3, sa symétrique."""
    assert rj.separer(["/V[2][5] : SA3 → SA1", "/V[2][8] : ELU102 → ELU144"]) == ([], ["/V[2][5] : SA3 → SA1", "/V[2][8] : ELU102 → ELU144"])
    for x in (["/V[2][4] : 0.44 → 0.45", "/V[2][5] : SA3 → SA1"], ["/V[2][6] : Traction → Flambement"], ["/A[4][8] : Gorge → Paroi"], ["/nV/Non satisfait : présent d'un seul côté"], ["/reac/compression[0] : 1.0 → 2.0"]):
        assert rj.separer(x) == (x, [])


def test_petit_hall_0_12_1_ne_differe_que_par_ses_assemblages():
    """Étape 2 : contrôles d'assemblage ajoutés (D22, D23). Charges, efforts, réactions, déplacements, barres et fondations sont inchangés."""
    x = rj.separer(rj.comparer("0.12.1", "EXEMPLE-1"))[0]
    assert x and all(e.startswith(("/A", "/nA")) for e in x), x


def test_petit_hall_ne_garde_que_les_croisements_declares():
    """Interférences recalculées sur les solides exacts : seules des diagonales croisent encore des pannes ou des lisses en travée (limite déclarée de D21)."""
    import gzip
    import json

    from charpente.conception.atelier import bilan_interferences
    from charpente.sections import bibliotheque as bib
    from charpente.structure.modele import ModeleStructure

    P = {p["cle"]: p["caracteristiques"] for p in bib.lignes()}
    n = {}
    for v in ("0.12.1", "0.13.0"):
        d = json.loads(gzip.decompress((rj.DOSSIER / v / "EXEMPLE-1.modele.json.gz").read_bytes()))["modele"]
        n[v] = d["conception"]["interferences"]["nombre"]
    r = bilan_interferences(ModeleStructure.model_validate(d), P)
    if r is None:
        pytest.skip("noyau géométrique absent")
    assert r["nombre"] == n["0.13.0"] < n["0.12.1"] / 5
    assert {g[0] for g in r["groupes"]} <= {"Contreventements / Pannes", "Contreventements / Lisses"}


def test_le_fichier_journal_est_libere_a_la_fermeture(tmp_path):
    """Windows refuse de supprimer un dossier dont un fichier reste ouvert : l'outil de rejeu y échouait depuis l'étape 1."""
    from charpente.donnees.journalisation import journal
    from charpente.noyau import Noyau
    from charpente.paths import Emplacements

    n = Noyau(Emplacements(tmp_path), sauvegarde_auto=False)
    h = next(x for x in journal.handlers if getattr(x, "baseFilename", "").startswith(str(tmp_path)))
    assert h.stream is not None
    n.fermer()
    assert h.stream is None
    journal.info("après la fermeture")  # rien n'est perdu : le fichier se rouvre
    assert "après la fermeture" in (tmp_path / "journaux" / "application.log").read_text("utf-8")
    n.fermer()
