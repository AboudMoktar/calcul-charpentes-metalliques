"""Démonstrations conservées : fichiers intacts, et mêmes nombres que le relevé de leur version. Un écart voulu s'explique dans docs/JOURNAL.md."""

import json
import re
import sys
from functools import lru_cache
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "outils"))
import rejouer_demonstrations as rj  # noqa: E402
from relever_projet import relever  # noqa: E402


def test_les_modeles_conserves_n_ont_pas_change():
    m = rj.manifeste()
    assert {(e["version"], e["reference"]) for e in m} >= {(v, f"EXEMPLE-{k}") for v in ("0.12.0", "0.12.1", "0.13.0", "0.14.0", "0.15.0", "0.16.0", "0.17.1", "0.17.2") for k in (1, 2, 3)} | {("0.12.0", "HALL-14-MINUTES")}
    for e in m:
        assert rj.empreinte(e) == e["modele_json_sha256"], e


def test_la_comparaison_voit_un_ecart():
    a = {"x": [1.0, {"y": 0.5}], "z": "ok"}
    assert rj.ecarts(a, a) == [] and len(rj.ecarts(a, {"x": [1.0, {"y": 0.500002}], "z": "non"})) == 2


@lru_cache
def _comparer(version):
    """Vrais écarts avec le relevé d'une version, sans ceux que la 0.26.0 a voulus ; ceux-ci sont contrôlés ici, un par un.

    Poinçonnement : contours coupés par le bord de la semelle (6.4.4) ; son taux ne peut que monter. Cornières : contraintes normales et de cisaillement ensemble au lieu des seules normales, au plus 0,03 de taux. Torsion faible ajoutée à la stabilité d'un arbalétrier, jusqu'à la 0.13.0 : au plus 0,05.

    Poteaux tordus par des bracons excentrés (0.13.0) : contraintes élastiques avec gauchissement (6.2.1(5)), plus sévères que l'interaction plastique d'avant. PO2, ELU30, à la main : N/A = 1,81, My/Wel,y = 76,75, Mz/Wel,z = 74,44, B·ω/Iw = 4,09 ; au coin le plus
    sollicité, 76,75 + 74,44 - 1,81 + 4,09 = 153,5 MPa sur 235, soit 0,653."""
    d = rj.DOSSIER / version
    avant, apres = json.loads((d / "EXEMPLE-1.releve.json").read_text("utf-8")), json.loads(json.dumps(relever(d / "EXEMPLE-1.modele.json.gz")))
    voulus = 0
    for x, y in zip(avant["F"], apres["F"], strict=True):
        a, b = ({c[0]: c[1:] for c in z[8]} for z in (x, y))
        assert a.keys() == b.keys() and a.pop("poinconnement")[0] <= b.pop("poinconnement")[0] < 0.6 and a == b
        voulus += x[8] != y[8]
        x[8] = y[8] = []
    for x, y in zip(avant["V"], apres["V"], strict=True):
        if (x[6], y[6]) in (("Contraintes normales (axes principaux)", "Contraintes normales et de cisaillement"), ("Flambement avec flexion", "Stabilité avec une torsion faible")) or version == "0.13.0" and y[6] == "Flexion, torsion et gauchissement, contraintes":
            assert x[4] < y[4] < x[4] + (0.15 if "gauchissement" in y[6] else 0.05 if "torsion" in y[6] else 0.04), (x, y)
            voulus += 1
            x[4:9] = y[4:9] = []
    for x, y in zip(avant["A"], apres["A"], strict=True):  # pied : béton contrôlé avec tout l'effort tranchant, sans déduire le frottement (EN 1992-4)
        if x[0] == "Pied de poteau" and x[8] == y[8] == "Béton, traction et cisaillement ensemble":
            assert x[6] < y[6] < x[6] + 0.003, (x, y)
            voulus += 1
            x[6] = y[6] = 0.0
    assert voulus
    return rj.separer(rj.ecarts({k: avant[k] for k in rj.CLES}, {k: apres[k] for k in rj.CLES}))[0]


def test_petit_hall_rejoue():
    assert _comparer("0.17.2") == []


@pytest.mark.parametrize("version", ["0.15.0", "0.16.0", "0.17.1"])
def test_depuis_la_0_15_0_seul_l_etat_partiel_differe(version):
    """0.17.1, D23 : les assemblages sous deux moments ne sont plus dits « Contrôles satisfaits » mais « Partiel ». Aucun nombre ne change : ni taux, ni effort, ni déplacement, ni réaction, ni barre, ni fondation.

    0.17.2, D22, D32 et D44 : de même pour les plats soudés sur une âme et les platines prolongées."""
    x = _comparer(version)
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
    x = _comparer(version)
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
