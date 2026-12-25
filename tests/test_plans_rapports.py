from collections import Counter
from pathlib import Path

import ezdxf
import openpyxl
import pypdfium2 as pdfium
import pytest
from conftest import SOURCES, integrer
from reportlab.pdfgen import canvas

from charpente.domaine.erreurs import DonneesInvalides
from charpente.plans import dwg, dxf, ifc, pdf
from charpente.plans.reconnaissance import designations
from charpente.rapports.donnees import nombre_fr
from charpente.repartition.dispatcher import Regle

DWG = Path(__file__).parent / "donnees_dwg"


def _dxf(chemin, unite=4):
    d = ezdxf.new(units=unite)
    m = d.modelspace()
    m.add_line((0, 0), (6000, 0), dxfattribs={"layer": "POUTRES"})
    m.add_line((0, 0), (0, 4000), dxfattribs={"layer": "POTEAUX"})
    m.add_line((0, 4000), (0, 0), dxfattribs={"layer": "POTEAUX"})
    m.add_text("IPE 200", height=150).set_placement((3000, 100))
    m.add_text("Vue en plan", height=150).set_placement((3000, -900))
    m.add_circle((100, 100), 50)
    b = d.blocks.new("B")
    b.add_line((0, 0), (1000, 0))
    m.add_blockref("B", (0, 9000), dxfattribs={"xscale": 2})
    d.saveas(chemin)
    return chemin


def test_reconnaissance():
    assert designations("2 x IPE 200, HEA140 et L 50x50x5 + HE 200 B") == ["IPE 200", "HEA140", "L 50x50x5", "HE 200 B"]
    assert designations("Ech 1/50 - Niveau 200") == []


def test_dxf(tmp_path):
    d = dxf.lire(_dxf(tmp_path / "a.dxf"))
    assert d.unite == "mm" and len(d.barres) == 4
    assert d.barres[0].profil_lu == "IPE 200" and d.barres[1].profil_lu == ""
    assert d.barres[3].longueur == pytest.approx(2000)
    assert dxf.longueur_en(d.barres[0], "mm") == pytest.approx(6)
    assert any("double" in a for a in d.anomalies)
    with pytest.raises(DonneesInvalides):
        (tmp_path / "b.dxf").write_text("non")
        dxf.lire(tmp_path / "b.dxf")


def test_import_plan_et_validation_obligatoire(noyau, projet, tmp_path):
    p, _ = projet
    plan = noyau.plans.importer(p.id, _dxf(tmp_path / "a.dxf", unite=0))
    assert plan.unite == "" and any("non déclarée" in n for n in plan.notes)
    with pytest.raises(DonneesInvalides, match="unité"):
        noyau.plans.valider(plan.id, "T")
    noyau.plans.definir_unite(plan.id, "mm")
    plan = noyau.plans.obtenir(plan.id)
    noyau.catalogues.enregistrer("profil", "IPE200", {}, "Fictif", "IPE")
    ids = noyau.plans.creer_elements(plan, [("D1", "Poutre", 6.0, "IPE 200"), ("D2", "Poteau", 4.0, "HEA 999")])
    e = {x.id: x for x in noyau.projets.obtenir(p.id).elements}
    assert e[ids[0]].profil.designation == "IPE200" and not e[ids[0]].valide
    assert e[ids[1]].profil is None and "absent du catalogue" in e[ids[1]].source
    noyau.projets.enregistrer_element(p.id, ids[0], materiau_id=e[ids[0]].materiau_id or noyau.catalogues.lister("materiau")[0].id)
    with pytest.raises(DonneesInvalides, match="plan d'origine"):
        noyau.projets.valider_element(ids[0], "T")
    noyau.plans.valider(plan.id, "T")
    noyau.projets.valider_element(ids[0], "T")
    with pytest.raises(DonneesInvalides):
        noyau.plans.supprimer(plan.id)
    noyau.plans.definir_unite(plan.id, "cm")
    assert noyau.plans.obtenir(plan.id).statut == "À valider"


def test_pdf_lecture(noyau, projet, tmp_path):
    c = canvas.Canvas(str(tmp_path / "p.pdf"))
    c.drawString(100, 700, "Portique HEA 200")
    for i in range(20):
        c.line(10, i * 10, 200, i * 10)
    c.save()
    g = pdf.lire(tmp_path / "p.pdf")
    assert g[0].genre == "vectoriel" and g[0].profils_lus == ["HEA 200"]
    data, w, h = pdf.image(tmp_path / "p.pdf", 1, 400)
    assert len(data) == w * h * 3
    assert noyau.plans.importer(projet[0].id, tmp_path / "p.pdf").format == "PDF"


def test_dwg_lu_sans_outil_exterieur(noyau, projet, tmp_path, monkeypatch):
    """Dessin enregistré par AutoCAD (échantillon d'ACadSharp, licence MIT)."""
    monkeypatch.setattr(dwg, "trouver", lambda *_: None)
    p = noyau.plans.importer(projet[0].id, DWG / "dessin_2018.dwg")
    assert p.format == "DWG" and p.unite == "mm" and "445 objets" in p.notes[0]
    genres = Counter(e.dxftype() for e in ezdxf.readfile(noyau.plans.chemin(p)).modelspace())
    assert genres["LINE"] == 178 and genres["CIRCLE"] == 49


def test_dwg_refuse_proprement(noyau, projet, tmp_path, monkeypatch):
    monkeypatch.setattr(dwg, "trouver", lambda *_: None)
    bon = (DWG / "dessin_2018.dwg").read_bytes()
    for i, (contenu, motif) in enumerate(((b"AC1032", "endommagé"), (b"AC1006" + b"0" * 500, "Version"), (b"%PDF-1.4", "pas un dessin DWG"), (bon[: len(bon) // 3], "endommagé|Aucun trait"))):
        f = tmp_path / f"{i}.dwg"
        f.write_bytes(contenu)
        with pytest.raises(DonneesInvalides, match=motif):
            noyau.plans.importer(projet[0].id, f)
    assert noyau.projets.obtenir(projet[0].id).plans == []
    assert not list(noyau.projets.dossier(projet[0].id).glob("plans/*"))


def test_ifc(tmp_path):
    from test_detail import portique

    from charpente.detail import ifc as di
    from charpente.detail.pieces import modele_detail

    m, P = portique()
    di.exporter(modele_detail(m, P), m, tmp_path / "a.ifc", "R", "D")
    b = {x.nom: x for x in ifc.lire(tmp_path / "a.ifc")}
    assert set(b) == {x.id for x in m.barres} and b["PO1"].longueur == pytest.approx(5) and b["PO1"].profil_lu == "HEA 200" and b["PO1"].nature == "Poteau"
    (tmp_path / "b.ifc").write_text("rien")
    with pytest.raises(DonneesInvalides):
        ifc.lire(tmp_path / "b.ifc")


def test_nombre_fr():
    assert nombre_fr(1234567.0, 7) == "1\u202f234\u202f567" and nombre_fr(0.5) == "0,5" and nombre_fr(-1234.5) == "-1\u202f234,5"
    assert nombre_fr(1.5e-9) == "1,5·10^-9" and nombre_fr(None) == "—" and nombre_fr(True) == "Oui"


def _texte(f):
    d = pdfium.PdfDocument(str(f))
    t = "\n".join(d[i].get_textpage().get_text_bounded() for i in range(len(d)))
    d.close()
    return " ".join(t.split())


def test_rapports(noyau, projet, classeurs):
    p, eid = projet
    integrer(noyau, classeurs, sources=SOURCES)
    noyau.calculs.enregistrer_regle(Regle("M05"))
    noyau.projets.enregistrer_element(p.id, repere="P2", source="=1+1")
    noyau.calculs.calculer(p.id, eid)
    t = _texte(noyau.rapports.generer(p.id, "pdf"))
    for attendu in ("T-001", "Client é", "Flambement (fictif)", "SANS résultat exploitable : P2", "revue indépendante", "Satisfait",
                    "Catalogue fictif", "NON VALIDÉES"):
        assert attendu in t, attendu
    assert "VLOOKUP" not in t and "est conforme" not in t.lower()
    wb = openpyxl.load_workbook(noyau.rapports.generer(p.id, "xlsx"))
    assert {"Synthèse", "Hypothèses", "Éléments", "Données d'entrée", "Résultats", "Vérifications", "Métré"} == set(wb.sheetnames)
    assert not [c for ws in wb for li in ws.iter_rows() for c in li if c.data_type == "f"]
    csv = noyau.rapports.generer(p.id, "csv").read_text("utf-8-sig")
    assert csv.startswith("Repère;Moteur") and ";22,0;mm" in csv
    assert len(noyau.rapports.lister(p.id)) == 3


def test_rapport_projet_vide(noyau):
    p = noyau.projets.creer(reference="VIDE", designation="Rien")
    t = _texte(noyau.rapports.generer(p.id, "pdf"))
    assert "Aucun calcul n'a été réalisé" in t
