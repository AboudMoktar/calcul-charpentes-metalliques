"""Plans d'exécution et nomenclatures : cotes, masses et quantités recomptées depuis le modèle."""

import math
from collections import Counter

import numpy as np
import pytest
from test_detail import portique

from charpente.cao.document import courbe
from charpente.detail import nomenclature as no
from charpente.detail.pieces import Percage, forme_libre, modele_detail

pytest.importorskip("OCP")
from charpente.detail import plans as pn  # noqa: E402


@pytest.fixture(scope="module")
def cas():
    m, P = portique()
    return m, modele_detail(m, P)


def cotes(doc):
    return [e.plain_text().replace(",", ".") for d in doc.modelspace().query("DIMENSION") for e in d.virtual_entities() if e.dxftype() == "MTEXT"]


def textes(doc):
    return [e.dxf.text for e in doc.modelspace().query("TEXT")]


def test_piece_retournee_identique_miroir_different(cas):
    _, d = cas
    import copy

    p = next(p for p in d.pieces if p.nature == "Poteau")
    p = copy.deepcopy(p)
    p.percages = [Percage((500, 30, 95), (0, 0, 1), 22, 10), Percage((800, 30, 95), (0, 0, 1), 22, 10)]
    L = p.corps[0].debut[0] + p.corps[0].fin[0]

    def avec(f, g):
        q = copy.deepcopy(p)
        q.percages = [Percage(f(*h.centre), g(*h.axe), h.d, h.t) for h in p.percages]
        return forme_libre(q)

    ref = forme_libre(p)
    assert avec(lambda x, y, z: (x, -y, -z), lambda x, y, z: (x, -y, -z)) == ref  # demi-tour autour de l'axe
    assert avec(lambda x, y, z: (L - x, -y, z), lambda x, y, z: (-x, -y, z)) == ref  # bout pour bout
    assert avec(lambda x, y, z: (x, -y, z), lambda x, y, z: (x, -y, z)) != ref  # image miroir : une autre pièce
    assert avec(lambda x, y, z: (x + 3, y, z), lambda x, y, z: (x, y, z)) != ref


def test_nomenclature_complete(cas):
    m, d = cas
    t = no.tableaux(d)
    acier = sum(p.masse for p in d.pieces if p.genre in ("Profilé", "Platine", "Plat", "Gousset", "Raidisseur"))
    for nom, k in (("Ensembles", 8), ("Métré", 4)):
        c, l = t[nom]
        v = l[-1][k] if nom == "Métré" else sum(x[k] for x in l)
        assert v == pytest.approx(acier, rel=2e-3), nom
    assert sum(x[1] for x in t["Ensembles"][1]) == len(m.barres)
    assert sorted(b for x in t["Ensembles"][1] for b in x[9].split(", ")) == sorted(b.id for b in m.barres)
    assert sum(x[2] for x in t["Boulonnerie"][1]) == sum(p.genre in ("Boulon", "Tige") for p in d.pieces)
    # deux poteaux face à face, percés sur la semelle intérieure : même ensemble
    pot = [x for x in t["Ensembles"][1] if x[4] == "Poteau"]
    assert sum(x[1] for x in pot) == 6 and len(pot) < 6


def test_debit():
    class P:
        def __init__(self, L, r):
            self.longueur, self.repere, self.designation, self.materiau = L, r, "IPE 200", "S235"

    ps = [P(6000, "A"), P(6000, "A"), P(5900, "B"), P(5900, "B"), P(13000, "C"), P(100, "D")]
    c, l = no.debit(ps)
    assert sum(x[2] for x in l) == 4  # 6000 + 6000 et le trait de scie ne tiennent pas dans 12 m
    assert "Plus longue" in next(x[7] for x in l if "C" in x[4])
    vus = Counter()
    for x in l:
        for morceau in x[4].split(" + "):
            k, r = morceau.split(" × ") if " × " in morceau else ("1", morceau)
            vus[r.split()[0]] += int(k) * x[2]
    assert vus == Counter("AABBCD")


def test_dossier(cas, tmp_path):
    m, d = cas
    ps = pn.dossier(d, m, pn.Options("A3", "Essai", "R-1", "X"))
    assert len({p.numero for p in ps}) == len(ps)
    titres = " ".join(p.titre for p in ps)
    for x in ("Vue en plan", "Élévation", "Implantation", "Encastrement", "Pied", "Ensemble", "Plats"):
        assert x in titres
    for p in ps:
        a = p.doc.audit()
        assert not a.errors, p.titre
        # rien ne sort du cadre
        l, h = pn.metal.FORMATS[p.format]
        from ezdxf import bbox

        b = bbox.extents(p.doc.modelspace(), fast=True)
        assert b.extmin.x >= -1 and b.extmin.y >= -1 and b.extmax.x <= l * p.echelle + 1 and b.extmax.y <= h * p.echelle + 1, p.titre
    f = pn.enregistrer(ps, tmp_path)
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(f[0])
    assert len(pdf) == len(ps) and len(f) == len(ps) + 1
    pdf.close()


def test_cotes_des_ensembles(cas):
    _, d = cas
    for e in no.ensembles(d):
        p = e.principale
        doc = pn.plan_ensemble_soude(e, d, pn.Options(), "1").doc
        t = cotes(doc)
        c = p.corps[0]
        if not any((*c.debut[1:], *c.fin[1:])):
            assert pn.nombre(p.longueur).replace(",", ".") in t, e.repere
        xs = sorted({round(h.centre[0] - c.debut[0], 1) for h in p.percages if abs(h.axe[1]) > 0.9})
        if xs:
            assert pn.nombre(xs[0]).replace(",", ".") in t, (e.repere, xs, t)
        if p.forme == "L" and p.percages:  # trusquinage réel, depuis les bords de l'aile et non depuis l'axe
            z = p.percages[0].centre[2] - c.points()[0][:, 1].min()
            assert pn.nombre(z).replace(",", ".") in t


def test_cotes_des_plats(cas):
    _, d = cas
    vus = {p.repere: p for p in d.pieces if p.genre == "Platine"}
    tout = [x for f in pn.plans_plats(d, pn.Options(), 901) for x in cotes(f.doc)]
    for p in vus.values():
        c = np.array([s[1] for s in p.corps[0].boucles[0]])
        for v in np.ptp(c, axis=0):
            assert pn.nombre(v).replace(",", ".") in tout


def test_elevation_a_l_echelle(cas):
    """Dans l'espace objet, tout est à l'échelle 1 : on retrouve la vraie longueur d'un poteau."""
    m, d = cas
    p = next(p for p in d.pieces if p.nature == "Poteau")
    v = pn.vue_ensemble(d, m, pn.Options(), "1", "t", {p.id}, (1, 0, 0), (0, 0, 1))
    lg = [x.longueur for e in v.doc.modelspace().query("LINE") if e.dxf.layer == "PROFILES" for x in courbe(e).elements]
    assert max(lg) == pytest.approx(p.longueur, abs=0.1)
    assert v.echelle in pn.metal.ECHELLES and any(math.isclose(v.echelle, float(t[2:].replace(",", "."))) for t in textes(v.doc) if t.startswith("1:"))


def test_coupe(cas):
    m, d = cas
    c = pn.coupe(d, m, pn.Options(), "C1", "z", 2.4, 0.4)
    assert "Coupe Z" in c.titre
    with pytest.raises(Exception, match="Aucune barre"):
        pn.coupe(d, m, pn.Options(), "C1", "x", 500, 1)
