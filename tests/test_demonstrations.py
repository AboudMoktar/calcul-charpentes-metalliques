"""Démonstrations conservées : fichiers intacts, et mêmes nombres que le relevé de leur version. Un écart voulu s'explique dans docs/JOURNAL.md."""

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "outils"))
import rejouer_demonstrations as rj  # noqa: E402


def test_les_modeles_conserves_n_ont_pas_change():
    m = rj.manifeste()
    assert {(e["version"], e["reference"]) for e in m} >= {(v, f"EXEMPLE-{k}") for v in ("0.12.0", "0.12.1", "0.13.0", "0.14.0", "0.15.0", "0.16.0", "0.17.1", "0.17.2") for k in (1, 2, 3)} | {("0.12.0", "HALL-14-MINUTES")}
    for e in m:
        assert rj.empreinte(e) == e["modele_json_sha256"], e


def test_la_comparaison_voit_un_ecart():
    a = {"x": [1.0, {"y": 0.5}], "z": "ok"}
    assert rj.ecarts(a, a) == [] and len(rj.ecarts(a, {"x": [1.0, {"y": 0.500002}], "z": "non"})) == 2


def test_petit_hall_rejoue():
    assert rj.separer(rj.comparer("0.17.2", "EXEMPLE-1"))[0] == []


@pytest.mark.parametrize("version", ["0.15.0", "0.16.0", "0.17.1"])
def test_depuis_la_0_15_0_seul_l_etat_partiel_differe(version):
    """0.17.1, D23 : les assemblages sous deux moments ne sont plus dits « Contrôles satisfaits » mais « Partiel ». Aucun nombre ne change : ni taux, ni effort, ni déplacement, ni réaction, ni barre, ni fondation.

    0.17.2, D22, D32 et D44 : de même pour les plats soudés sur une âme et les platines prolongées."""
    x = rj.separer(rj.comparer(version, "EXEMPLE-1"))[0]
    etats = {e.split(" : ")[0] for e in x}
    assert x and all(re.fullmatch(r"/A\[\d+\]\[5\]/(Contrôles satisfaits|Partiel)|/nA/(Contrôles satisfaits|Partiel)", c) for c in etats), x
    a, b, c = (json.loads(Path(rj.DOSSIER / v / "EXEMPLE-1.releve.json").read_text("utf-8"))["nA"] for v in (version, "0.17.1", "0.17.2"))
    assert a == ({"Contrôles satisfaits": 143} if version < "0.17" else b) and b == {"Contrôles satisfaits": 128, "Partiel": 15} and c == {"Contrôles satisfaits": 30, "Partiel": 113}


def test_un_ex_aequo_n_est_pas_un_ecart_mais_un_nombre_change_en_est_un():
    """Relevé sous Windows : mêmes taux, mais SA1 désignée au lieu de SA3, sa symétrique."""
    assert rj.separer(["/V[2][5] : SA3 → SA1", "/V[2][8] : ELU102 → ELU144"]) == ([], ["/V[2][5] : SA3 → SA1", "/V[2][8] : ELU102 → ELU144"])
    for x in (["/V[2][4] : 0.44 → 0.45", "/V[2][5] : SA3 → SA1"], ["/V[2][6] : Traction → Flambement"], ["/A[4][8] : Gorge → Paroi"], ["/nV/Non satisfait : présent d'un seul côté"], ["/reac/compression[0] : 1.0 → 2.0"]):
        assert rj.separer(x) == (x, [])


@pytest.mark.parametrize("version", ["0.12.1", "0.13.0", "0.14.0"])
def test_les_versions_passees_ne_different_que_par_leurs_assemblages(version):
    """Charges, combinaisons, réactions, déplacements et fondations sont inchangés. Diffèrent : les contrôles d'assemblage (D22, D23, D25, D28, D31 à D33, D38) et ceux des bracons (D34).

    Les bracons des modèles passés n'ont pas de patte : leurs arbalétriers deviennent « Incomplet ». Aucun taux de barre ne change, sauf celui que donnait un bracon."""
    x = rj.separer(rj.comparer(version, "EXEMPLE-1"))[0]
    reste = [e for e in x if not e.startswith(("/A", "/nA"))]
    assert x and not [e for e in reste if not e.startswith(("/V", "/nV"))], reste
    bracon = {e.split("]")[0] for e in reste if "bracon" in e}  # lignes du relevé dont le contrôle déterminant était celui d'un bracon
    for e in reste:
        assert e.startswith("/nV/") or e.split("]")[1].startswith("[3") or e.split("]")[0] in bracon, e  # [3] : nombre de barres par état
    etats = {e.split("/")[-1].split(" :")[0] for e in reste if not e.startswith("/nV/") and e.split("]")[1].startswith("[3")}
    assert etats == {"Contrôles satisfaits", "Incomplet"}


def test_petit_hall_sans_interference():
    """Interférences recalculées sur les solides exacts et percés, boulons et tiges compris, au-delà de 1 mm³. Le même contrôle retrouve les heurts des versions passées, tracées avec le code actuel."""
    import gzip
    import json

    from charpente.conception.atelier import bilan_interferences
    from charpente.sections import bibliotheque as bib
    from charpente.structure.modele import ModeleStructure

    P = {p["cle"]: p["caracteristiques"] for p in bib.lignes()}
    r = {}
    for v in ("0.12.1", "0.13.0", "0.14.0", "0.15.0"):
        d = json.loads(gzip.decompress((rj.DOSSIER / v / "EXEMPLE-1.modele.json.gz").read_bytes()))["modele"]
        r[v] = bilan_interferences(ModeleStructure.model_validate(d), P)
    if r["0.14.0"] is None:
        pytest.skip("noyau géométrique absent")
    assert r["0.15.0"]["nombre"] == 0 and r["0.14.0"]["nombre"] == 0 and r["0.13.0"]["nombre"] >= 24 and r["0.12.1"]["nombre"] > 100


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
