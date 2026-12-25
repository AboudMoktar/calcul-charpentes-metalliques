"""PDF et images convertis en dessins : géométrie retrouvée, calage, fonds, et aucun fichier extérieur lu."""

import math
from pathlib import Path

import ezdxf
import pytest

from charpente.cao.commandes import Session
from charpente.cao.document import Dessin
from charpente.cao.trace import Traceur, en_pdf
from charpente.domaine.erreurs import DonneesInvalides
from charpente.plans import dxf, fond

MM = 72 / 25.4


def _pdf(cible):
    from reportlab.pdfgen.canvas import Canvas

    c = Canvas(str(cible), pagesize=(200 * MM, 100 * MM))
    c.setLineWidth(0.5 * MM)
    c.line(10 * MM, 10 * MM, 110 * MM, 10 * MM)
    c.line(10 * MM, 10 * MM, 110 * MM, 10 * MM)  # trait doublé
    c.circle(50 * MM, 50 * MM, 20 * MM)
    c.setStrokeColorRGB(1, 0, 0)
    c.rect(100 * MM, 40 * MM, 60 * MM, 30 * MM)
    c.arc(150 * MM, 5 * MM, 170 * MM, 25 * MM, 0, 90)
    c.setFont("Helvetica", 12)
    c.drawString(20 * MM, 85 * MM, "IPE 300")
    c.beginForm("bloc")
    c.line(0, 0, 10 * MM, 0)
    c.endForm()
    c.saveState()
    c.translate(120 * MM, 80 * MM)
    c.rotate(90)
    c.scale(1.5, 1.5)
    c.doForm("bloc")
    c.restoreState()
    for k in range(6):
        c.line(180 * MM, (10 + k) * MM, 190 * MM, (10 + k) * MM)
    c.save()


def test_pdf_vectoriel(tmp_path):
    _pdf(tmp_path / "p.pdf")
    doc, notes = fond.depuis_pdf(tmp_path / "p.pdf", 1, 50, tmp_path / "x.png")
    m = doc.modelspace()
    li = [e for e in m.query("LINE") if e.dxf.layer == "PDF-TRAITS"]
    longues = [e for e in li if math.dist(e.dxf.start, e.dxf.end) == pytest.approx(5000, abs=0.5)]
    assert len(longues) == 1 and longues[0].dxf.start.x == pytest.approx(500, abs=0.1) and longues[0].dxf.lineweight == 50
    c, = m.query("CIRCLE")
    assert c.dxf.radius == pytest.approx(1000, rel=1e-3) and (c.dxf.center.x, c.dxf.center.y) == pytest.approx((2500, 2500), abs=1)
    a, = m.query("ARC")
    assert a.dxf.radius == pytest.approx(500, rel=1e-3) and (a.dxf.end_angle - a.dxf.start_angle) % 360 == pytest.approx(90, abs=0.1)
    r, = m.query("LWPOLYLINE")
    assert r.closed and len(r) == 4 and r.dxf.true_color == 0xFF0000
    t = [e for e in m.query("TEXT") if "IPE" in e.dxf.text][0]
    assert t.dxf.text == "IPE 300" and t.dxf.insert.x == pytest.approx(1000, abs=60)
    # objet imbriqué, tourné et agrandi : 15 mm verticaux à partir de (120 ; 80)
    v = [e for e in li if abs(e.dxf.start.x - e.dxf.end.x) < 1e-3]
    assert len(v) == 1 and math.dist(v[0].dxf.start, v[0].dxf.end) == pytest.approx(750, abs=0.1) and v[0].dxf.start.x == pytest.approx(6000, abs=0.1)
    assert "1:50" in notes[0] and not (tmp_path / "x.png").exists()
    doc.saveas(tmp_path / "d.dxf")
    assert any(b.longueur == pytest.approx(5000, abs=0.5) for b in dxf.lire(tmp_path / "d.dxf").barres)


@pytest.mark.parametrize("r", [90, 180, 270])
def test_pdf_page_tournee(tmp_path, r):
    """La géométrie extraite occupe la même place que sur l'aperçu de la page."""
    import numpy as np
    import pypdfium2 as pdfium

    _pdf(tmp_path / "droit.pdf")
    q = pdfium.PdfDocument(str(tmp_path / "droit.pdf"))
    q[0].set_rotation(r)
    q.save(str(tmp_path / "p.pdf"))
    doc, _ = fond.depuis_pdf(tmp_path / "p.pdf", 1, 1, tmp_path / "x.png")
    p = pdfium.PdfDocument(str(tmp_path / "p.pdf"))[0]
    im = np.array(p.render(scale=2).to_pil().convert("L"))
    k = 2 * MM
    for e in doc.modelspace().query("LINE CIRCLE"):
        x, y = ((e.dxf.start + e.dxf.end).x / 2, (e.dxf.start + e.dxf.end).y / 2) if e.dxftype() == "LINE" else (e.dxf.center.x + e.dxf.radius, e.dxf.center.y)
        i, j = int(im.shape[0] - y * k), int(x * k)
        assert im[max(i - 3, 0): i + 4, max(j - 3, 0): j + 4].min() < 140, (e.dxftype(), x, y)


def test_nos_propres_plans_relus(tmp_path):
    """Un plan produit par le logiciel, imprimé en PDF puis reconverti, garde ses longueurs."""
    d = Dessin(ezdxf.new(units=4))
    for k in range(12):
        d.msp.add_line((0, 100 * k), (1000 + 137 * k, 100 * k))
    en_pdf([(d.doc, 420, 297, 10, (-100, -100))], tmp_path / "p.pdf")
    doc, _ = fond.depuis_pdf(tmp_path / "p.pdf", 1, 10, tmp_path / "x.png")
    L = sorted(math.dist(e.dxf.start, e.dxf.end) for e in doc.modelspace().query("LINE"))
    assert L == pytest.approx([1000 + 137 * k for k in range(12)], abs=0.05)


def _image(cible, dpi=(100, 100)):
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (1000, 500), "white")
    q = ImageDraw.Draw(im)
    q.rectangle((100, 90, 900, 110), fill="black")  # trait haut, 800 points de long
    q.rectangle((100, 400, 140, 440), fill="red")
    im.save(cible, dpi=dpi)


@pytest.fixture
def dessin_image(tmp_path):
    _image(tmp_path / "scan.png")
    doc, notes = fond.depuis_image(tmp_path / "scan.png", 10, tmp_path / "f.png")
    doc.saveas(tmp_path / "d.dxf")
    assert "Caler" in notes[0]
    return Dessin.ouvrir(tmp_path / "d.dxf")


def test_image_calee(dessin_image, tmp_path):
    d = dessin_image
    im, = d.msp.query("IMAGE")
    assert im.dxf.image_size.x * im.dxf.u_pixel.magnitude == pytest.approx(2540, rel=1e-5)  # 1000 points à 100 par pouce, au 1:10
    s = Session(d, dict)
    s.lancer("Caler sur une cote")
    k = 2.54
    s.envoyer((100 * k, 400 * k))
    s.envoyer((900 * k, 400 * k))
    s.envoyer(6000.0)
    im, = d.msp.query("IMAGE")
    assert im.dxf.u_pixel.magnitude * 800 == pytest.approx(6000, rel=1e-5)
    p, = Traceur(d.doc).tracer([im])
    a, b, c, e, x0, y0 = p.image[1]
    pt = lambda i, j: (a * i + c * j + x0, b * i + e * j + y0)  # noqa: E731
    assert pt(100, 100) == pytest.approx((100 * k, 400 * k), abs=0.02) and math.dist(pt(100, 100), pt(900, 100)) == pytest.approx(6000, rel=1e-5)
    d.annuler()
    assert d.msp.query("IMAGE")[0].dxf.u_pixel.magnitude == pytest.approx(k, rel=1e-5)


def test_image_affichee_et_imprimee(dessin_image, tmp_path):
    import numpy as np
    import pypdfium2 as pdfium
    from PySide6.QtWidgets import QApplication

    from charpente.interface.vue_cao import VueCAO

    app = QApplication.instance() or QApplication([])
    d = dessin_image
    v = VueCAO(Session(d, dict))
    v.resize(800, 500)
    v.show()
    app.processEvents()
    v.ajuster()
    g = v.grab().toImage()
    q = v.ecran((500 * 2.54, 400 * 2.54)).toPoint()
    assert g.pixelColor(q).lightness() < 150 and g.pixelColor(v.ecran((500 * 2.54, 200 * 2.54)).toPoint()).lightness() > 240
    v.s.sel = list(d.msp)
    v.repaint()
    en_pdf([(d.doc, 297, 210, 10, (0, 0))], tmp_path / "s.pdf")
    im = np.array(pdfium.PdfDocument(str(tmp_path / "s.pdf"))[0].render(scale=2).to_pil())
    px = lambda i, j: im[int(im.shape[0] - (500 - j) * 0.254 * MM * 2), int(i * 0.254 * MM * 2)]  # noqa: E731
    assert px(500, 100).max() < 60 and px(120, 420)[0] > 200 > 60 > px(120, 420)[1] and px(500, 250).min() > 240
    v.close()
    (tmp_path / "ailleurs").mkdir()
    d.exporter(tmp_path / "ailleurs" / "copie.dxf")
    assert (tmp_path / "ailleurs" / "f.png").exists() and Path(d.doc.filename).name == "d.dxf"


@pytest.mark.parametrize("nom", ["\\\\serveur\\partage\\espion.png", "../secret.png", "C:\\Users\\x\\y.png", "//serveur/partage/x.png"])
def test_image_exterieure_jamais_lue(tmp_path, nom, monkeypatch):
    """Un dessin reçu ne doit faire ouvrir ni fichier voisin, ni chemin réseau."""
    import PIL.Image

    _image(tmp_path / "secret.png")
    (tmp_path / "p").mkdir()
    doc = ezdxf.new(units=4)
    doc.modelspace().add_image(doc.add_image_def(nom, (10, 10)), (0, 0), (10, 10))
    b = doc.blocks.new("B")
    b.add_image(doc.add_image_def(nom, (10, 10)), (0, 0), (10, 10))
    doc.modelspace().add_blockref("B", (0, 0))
    doc.saveas(tmp_path / "p" / "d.dxf")

    def interdit(*a, **k):
        raise AssertionError("fichier extérieur ouvert")

    monkeypatch.setattr(PIL.Image, "open", interdit)
    d = Dessin.ouvrir(tmp_path / "p" / "d.dxf")
    assert all(p.image is None for p in Traceur(d.doc).tracer(list(d.msp)))


def test_conversion_dans_un_projet(noyau, tmp_path):
    p = noyau.projets.creer(reference="F", designation="x")
    _pdf(tmp_path / "p.pdf")
    _image(tmp_path / "s.jpg")
    a, b = noyau.plans.importer(p.id, tmp_path / "p.pdf"), noyau.plans.importer(p.id, tmp_path / "s.jpg")
    assert (a.format, b.format) == ("PDF", "Image")
    i, j = noyau.plans.convertir(a.id, 1, 50), noyau.plans.convertir(b.id, 1, 20)
    assert noyau.plans.obtenir(i).statut == "À valider"
    dossier = noyau.projets.dossier(p.id) / "plans"
    assert len(list(dossier.glob("*.png"))) == 1
    noyau.plans.supprimer(j)
    assert not list(dossier.glob("*.png")) and noyau.plans.chemin(b).exists()
    with pytest.raises(DonneesInvalides):
        noyau.plans.convertir(a.id, 7, 50)
    with pytest.raises(DonneesInvalides):
        noyau.plans.convertir(a.id, 1, 0)
    (tmp_path / "faux.png").write_bytes(b"rien")
    with pytest.raises(DonneesInvalides):
        noyau.plans.importer(p.id, tmp_path / "faux.png")


def test_pdf_numerise(tmp_path):
    from reportlab.pdfgen.canvas import Canvas

    _image(tmp_path / "s.png")
    c = Canvas(str(tmp_path / "n.pdf"), pagesize=(254 * MM, 127 * MM))
    c.drawImage(str(tmp_path / "s.png"), 0, 0, 254 * MM, 127 * MM)
    c.save()
    doc, notes = fond.depuis_pdf(tmp_path / "n.pdf", 1, 20, tmp_path / "f.png")
    im, = doc.modelspace().query("IMAGE")
    assert im.dxf.image_size.x * im.dxf.u_pixel.magnitude == pytest.approx(254 * 20, rel=1e-3) and "numérisée" in notes[0]
