"""Reconnaissance de texte : textes connus, dessinés par le test. Une lecture juste ici ne garantit rien sur un plan réel abîmé."""

import pytest
from PIL import Image, ImageDraw, ImageFont

from charpente.paths import ressource
from charpente.plans import ocr

pytestmark = pytest.mark.skipif(not ocr.disponible(), reason="modèles de reconnaissance non installés")
TEXTES = {"6000": (200, 100), "IPE 300": (500, 100), "HEA 200": (800, 150), "PL 20x300x450": (300, 300), "4 M20 8.8": (700, 320), "+7,250": (1100, 400), "Coupe A-A": (200, 500), "Échelle 1:50": (900, 600)}


@pytest.fixture(scope="module")
def plan():
    im, police = Image.new("RGB", (1600, 900), "white"), ImageFont.truetype(str(ressource("DejaVuSans.ttf")), 26)
    d = ImageDraw.Draw(im)
    for t, p in TEXTES.items():
        d.text(p, t, font=police, fill="black")
    d.line((100, 140, 1500, 140), fill="black", width=2)
    d.rectangle((280, 280, 620, 360), outline="black")
    v = Image.new("RGB", (200, 60), "white")
    ImageDraw.Draw(v).text((5, 5), "12500", font=police, fill="black")
    im.paste(v.rotate(90, expand=True), (1400, 500))
    return im


def test_textes_droits_et_verticaux(plan):
    r = {t.texte: t for t in ocr.reconnaitre(plan)}
    assert set(r) == {*TEXTES, "12500"}
    assert r["12500"].angle == pytest.approx(90, abs=3) and r["6000"].angle == 0
    x, y = r["IPE 300"].centre
    assert 495 < x < 610 and 95 < y < 135


def test_textes_inclines_et_feuille_vide(plan):
    r = ocr.reconnaitre(plan.rotate(-20, expand=True, fillcolor="white", resample=Image.Resampling.BICUBIC))
    assert {t.texte for t in r} >= {"6000", "IPE 300", "HEA 200"}
    assert all(-26 < t.angle < -14 for t in r if t.texte != "12500")
    assert ocr.reconnaitre(Image.new("RGB", (3000, 2000), "white")) == []


def test_grande_feuille_lue_par_carreaux_sans_doublon():
    im, police = Image.new("RGB", (3600, 1500), "white"), ImageFont.truetype(str(ressource("DejaVuSans.ttf")), 30)
    d = ImageDraw.Draw(im)
    for i in range(12):
        d.text((60 + 290 * i, 700), f"{1000 + 111 * i}", font=police, fill="black")
    assert sorted(t.texte for t in ocr.reconnaitre(im)) == sorted(f"{1000 + 111 * i}" for i in range(12))


def test_conversion_d_une_image_avec_ses_textes(noyau, plan, tmp_path):
    import ezdxf

    p = noyau.projets.creer(reference="P", designation="Plan numérisé")
    plan.save(tmp_path / "scan.png", dpi=(200, 200))
    i = noyau.plans.importer(p.id, tmp_path / "scan.png")
    x = noyau.plans.obtenir(noyau.plans.convertir(i.id, 1, 50, textes=True))
    assert any("reconnu" in t and "comparez" in t for t in x.notes)
    t = {e.dxf.text: e for e in ezdxf.readfile(noyau.plans.chemin(x)).modelspace().query("TEXT")}
    assert set(t) == {*TEXTES, "12500"} and {e.dxf.layer for e in t.values()} == {ocr.CALQUE}
    # 1600 points à 200 ppp, échelle 1:50 : la cote « 6000 » est à sa place en millimètres
    k = 25.4 / 200 * 50
    assert t["6000"].dxf.align_point.x == pytest.approx(232 * k, abs=6 * k) and t["6000"].dxf.align_point.y == pytest.approx((900 - 115) * k, abs=6 * k)
