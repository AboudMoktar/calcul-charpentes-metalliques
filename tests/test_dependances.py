"""Un résultat dépend de tout ce que son calcul lit : chaque calcul tourne sur un modèle qui note ses lectures."""

import gzip
import json
from pathlib import Path

import pytest

from charpente.sections import bibliotheque as bib
from charpente.structure import dependances
from charpente.structure.modele import ModeleStructure
from charpente.structure.resultats import analyser

LUS: set[str] = set()


class Espion(ModeleStructure):
    def __getattribute__(self, nom):
        if nom in ModeleStructure.model_fields:
            LUS.add(nom)
        return super().__getattribute__(nom)


@pytest.fixture(scope="module")
def hall():
    f = Path(__file__).parents[1] / "demonstrations/0.17.2/EXEMPLE-1.modele.json.gz"
    m = ModeleStructure.model_validate(json.loads(gzip.decompress(f.read_bytes()))["modele"])
    P, M = {x["cle"]: x["caracteristiques"] for x in bib.lignes()}, {x["cle"]: x["caracteristiques"] for x in bib.lignes_aciers()}
    garde = [c for c in m.combinaisons if c.type == "ELU"][::12] + [c for c in m.combinaisons if c.type == "ELS"][:3]
    m.combinaisons = garde
    return m, P, M, analyser(m, P, M)


def _lectures(m, faire) -> set[str]:
    e = Espion.model_validate(m.model_dump())
    LUS.clear()
    faire(e)
    return set(LUS)


@pytest.mark.parametrize("resultat", list(dependances.EXCLUS))
def test_rien_de_ce_qui_est_lu_n_est_exclu(hall, resultat, monkeypatch):
    from charpente import parallele
    from charpente.detail import plans
    from charpente.detail.nomenclature import tableaux
    from charpente.detail.pieces import modele_detail
    from charpente.structure import assemblages, verification
    from charpente.structure.assemblages import verifier_assemblages
    from charpente.structure.fondations import verifier_fondations
    from charpente.structure.verification import verifier_modele

    m, P, M, r = hall
    for module in (parallele, verification, assemblages):  # dans un autre processus, les lectures ne seraient pas vues
        monkeypatch.setattr(module, "repartir", lambda *a, **k: None)

    from charpente.structure import analytique

    vrai = analytique.construire

    def construire(e, *k):  # la rigidité de l'ossature, relue par maintiens_reels, est celle de l'analyse : tout ce qu'elle lit est déjà dans l'empreinte de l'analyse, qui entre dans chaque clé
        avant = set(LUS)
        a = vrai(e, *k)
        LUS.clear()
        LUS.update(avant)
        return a

    monkeypatch.setattr(analytique, "construire", construire)

    def documents(e):
        d = modele_detail(e, P)
        tableaux(d)
        plans.dossier(d, e, plans.Options("A3", "x", "x", "x", "0", "x", False), ("ensemble", "ancrages", "fondations", "toiture", "montage", "percage", "assemblages", "plats"))

    lus = _lectures(m, {"barres": lambda e: verifier_modele(e, r, P, M), "assemblages": lambda e: verifier_assemblages(e, r, P, M),
                        "fondations": lambda e: verifier_fondations(e, r, P, M), "documents": documents}[resultat])
    if resultat == "barres":
        lus -= {"assemblages", "selection", "equipements"}  # boulons_par_aile, alpha_cr et _galets, qui entrent dans la clé
    assert len(lus) >= 3
    assert lus & dependances.EXCLUS[resultat] == set()


def test_controle_et_ce_qu_il_lit(hall):
    """Le contrôle avant calcul lit aussi les équipements, les vérifications, les phases : rien de cela ne doit manquer à son empreinte."""
    from charpente.structure.analytique import controler
    from charpente.structure.modele import Equipement, MaintienLateral

    m, P, M, _ = hall
    m = m.model_copy(deep=True)
    m.equipements = [Equipement(id="E1", genre="machine", nom="Presse", donnees={"poids": 10.0})]
    lus = _lectures(m, lambda e: controler(e, P, M))
    assert {"equipements", "verifications"} <= lus and lus & dependances.CONTROLE == set()
    avant = dependances.cle_controle(m)
    m.verifications[0].fleche_z = 123.0  # non lu par le contrôle
    assert dependances.cle_controle(m) == avant
    m.verifications[0].maintiens = [MaintienLateral(x=99.0)]  # lu : un maintien au-delà de la barre est signalé
    assert dependances.cle_controle(m) != avant


def test_seul_ce_qui_change_est_refait(hall):
    m = hall[0].model_copy(deep=True)
    avant = {k: dependances.cle(m, k) for k in dependances.EXCLUS}

    def change(faire):
        x = m.model_copy(deep=True)
        faire(x)
        return {k for k in avant if dependances.cle(x, k) != avant[k]}

    gousset = next(a for a in m.assemblages if a.type == "gousset")
    autre = next(a for a in m.assemblages if a.type != "gousset")
    assert change(lambda x: setattr(next(a for a in x.assemblages if a.id == autre.id), "diametre", 27)) == {"assemblages", "fondations", "documents"}
    assert change(lambda x: next(a for a in x.assemblages if a.id == gousset.id).cotes.update(n=1)) == {"barres", "assemblages", "fondations", "documents"}
    assert change(lambda x: setattr(x.charges_barres[0], "q1", 1.0)) == {"barres", "assemblages", "fondations"}
    assert change(lambda x: setattr(x.barres[0], "profil", "HEA300")) == set(avant)
    assert change(lambda x: setattr(x, "approche_sol", "3")) == {"fondations"}
    assert change(lambda x: setattr(x, "conception", {"a": 1})) == set()
    assert change(lambda x: setattr(x, "selection", {"alpha_cr": 4.0})) == {"barres"}
