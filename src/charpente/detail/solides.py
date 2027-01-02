"""Solides exacts (OpenCASCADE) : volumes, interférences, projections de plan et export STEP. Chargé seulement à la demande."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..domaine.erreurs import DonneesInvalides
from .pieces import BOULONS, SOUDURES, ModeleDetail, Piece, signature


def _pt(p):
    from OCP.gp import gp_Pnt

    return gp_Pnt(*(float(x) for x in p))


def _fil(boucle, x: float):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCP.GC import GC_MakeArcOfCircle

    w = BRepBuilderAPI_MakeWire()
    for s in boucle:
        q = [_pt((x, *p)) for p in s[1:]]
        w.Add(BRepBuilderAPI_MakeEdge(*q).Edge() if s[0] == "L" else BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(*q).Value()).Edge())
    return w.Wire()


def _corps(c):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeHalfSpace, BRepPrimAPI_MakePrism
    from OCP.gp import gp_Dir, gp_Pln, gp_Vec

    q = np.vstack(c.points())
    un = np.column_stack([np.ones(len(q)), q])
    droit0, droit1 = max(map(abs, c.debut[1:])) < 1e-9, max(map(abs, c.fin[1:])) < 1e-9
    x0 = c.debut[0] if droit0 else float((un @ c.debut).min()) - 5
    x1 = c.fin[0] if droit1 else float((un @ c.fin).max()) + 5
    f = BRepBuilderAPI_MakeFace(_fil(c.boucles[0], x0), True)
    for b in c.boucles[1:]:
        f.Add(_fil(b, x0))
    s = BRepPrimAPI_MakePrism(f.Face(), gp_Vec(x1 - x0, 0, 0)).Shape()
    for droit, plan, sens in ((droit0, c.debut, 1), (droit1, c.fin, -1)):
        if not droit:
            n = gp_Dir(1, -plan[1], -plan[2])
            face = BRepBuilderAPI_MakeFace(gp_Pln(_pt((plan[0], 0, 0)), n)).Face()
            demi = BRepPrimAPI_MakeHalfSpace(face, _pt((plan[0] + sens * 1e5, 0, 0))).Solid()
            s = BRepAlgoAPI_Common(s, demi).Shape()
    return s


def solide(p: Piece, percer=True):
    """Forme de la pièce dans son propre repère."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir

    s = _corps(p.corps[0])
    for c in p.corps[1:]:
        s = BRepAlgoAPI_Fuse(s, _corps(c)).Shape()
    if percer:
        for h in p.percages:
            a = np.array(h.axe)
            depart = np.array(h.centre) + a
            s = BRepAlgoAPI_Cut(s, BRepPrimAPI_MakeCylinder(gp_Ax2(_pt(depart), gp_Dir(*map(float, -a))), h.d / 2, h.t + 2).Shape()).Shape()
    return s


def dans_le_modele(p: Piece, forme=None):
    """Forme placée dans le repère global."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform

    return BRepBuilderAPI_Transform(forme if forme is not None else solide(p), _trsf(p), True).Shape()


def _trsf(p: Piece):
    from OCP.gp import gp_Trsf

    t = gp_Trsf()
    R, o = p.R.T, p.origine
    t.SetValues(*(float(x) for i in range(3) for x in (*R[i], o[i])))
    return t


def volume(forme) -> float:
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(forme, g)
    return g.Mass()


def compose(formes):
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound

    b, c = BRep_Builder(), TopoDS_Compound()
    b.MakeCompound(c)
    for f in formes:
        b.Add(c, f)
    return c


# ------------------------------------------------------------------ interférences


@dataclass
class Interference:
    a: str
    b: str
    volume: float  # mm³


def interferences(d: ModeleDetail, seuil: float = 1.0, avance=None, boulons: bool = True) -> list[Interference]:
    """Pièces d'acier qui s'interpénètrent, sur les solides exacts et percés. seuil : volume commun en mm³ au-dessous duquel deux pièces ne font que se toucher.

    Soudures exclues : elles touchent par construction. boulons : compter aussi les tiges, têtes et écrous ; un boulon dans son trou ne coupe rien, un boulon qui heurte une pièce voisine, si."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common

    ps = [p for p in d.pieces if p.genre not in SOUDURES and (boulons or p.genre not in BOULONS)]
    bornes = []
    for p in ps:
        q = np.concatenate([np.concatenate([np.column_stack([np.column_stack([np.ones(len(b)), b]) @ f, b]) for f in (c.debut, c.fin)]) for c in p.corps for b in c.points()])
        g = q @ p.R + p.origine
        bornes.append((g.min(0), g.max(0)))
    lo, hi = np.array([b[0] for b in bornes]).reshape(-1, 3), np.array([b[1] for b in bornes]).reshape(-1, 3)
    paires = [(i, int(j)) for i in range(len(ps)) for j in np.nonzero(((lo[i] < hi - 0.5) & (hi[i] > lo + 0.5)).all(1))[0] if j > i]
    formes, r = {}, []
    for k, (i, j) in enumerate(paires):
        for x in (i, j):
            if x not in formes:
                formes[x] = dans_le_modele(ps[x])
        v = volume(BRepAlgoAPI_Common(formes[i], formes[j]).Shape())
        if v > seuil:
            r.append(Interference(ps[i].id, ps[j].id, v))
        if avance:
            avance(k + 1, len(paires))
    return sorted(r, key=lambda x: -x.volume)


# ------------------------------------------------------------------ projections


@dataclass
class Trait:
    """Trait projeté, dans le plan de la vue (droite, haut), en mm."""

    genre: str  # "ligne", "arc", "poly"
    points: list[tuple[float, float]]
    cache: bool = False
    centre: tuple[float, float] | None = None
    rayon: float = 0.0
    angles: tuple[float, float] | None = None  # degrés, sens direct


def projeter(forme, droite, haut, caches=True, lisse=False) -> list[Trait]:
    """Vue orthogonale à lignes cachées. L'observateur regarde du côté droite × haut."""
    from OCP.BRepLib import BRepLib
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape

    n = np.cross(droite, haut)
    algo = HLRBRep_Algo()
    algo.Add(forme)
    algo.Projector(HLRAlgo_Projector(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*map(float, n)), gp_Dir(*map(float, droite)))))
    algo.Update()
    algo.Hide()
    v = HLRBRep_HLRToShape(algo)
    r = []
    for f, cache in ((v.VCompound, False), (v.OutLineVCompound, False), *(((v.Rg1LineVCompound, False),) if lisse else ()), *(((v.HCompound, True), (v.OutLineHCompound, True)) if caches else ())):
        c = f()
        if c is None or c.IsNull():
            continue
        BRepLib.BuildCurves3d_s(c)
        r += _traits(c, cache)
    return _nettoyer(r)


def _traits(forme, cache) -> list[Trait]:
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Line
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    r, ex = [], TopExp_Explorer(forme, TopAbs_EDGE)
    while ex.More():
        e = ex.Current()
        c = BRepAdaptor_Curve(TopoDS.Edge(e))
        ex.Next()
        a, b = c.FirstParameter(), c.LastParameter()
        xy = lambda t, c=c: (lambda q: (q.X(), q.Y()))(c.Value(t))  # noqa: E731
        g = c.GetType()
        if g == GeomAbs_Line:
            r.append(Trait("ligne", [xy(a), xy(b)], cache))
        elif g == GeomAbs_Circle and abs(abs(c.Circle().Axis().Direction().Z()) - 1) < 1e-6:
            o, ray = c.Circle().Location(), c.Circle().Radius()
            t = [math.degrees(math.atan2(q[1] - o.Y(), q[0] - o.X())) for q in (xy(a), xy((a + b) / 2), xy(b))]
            if abs(b - a) > 2 * math.pi - 1e-6:
                ang = (0.0, 360.0)
            else:
                ang = (t[0], t[2]) if (t[1] - t[0]) % 360 < (t[2] - t[0]) % 360 else (t[2], t[0])
            r.append(Trait("arc", [xy(a), xy(b)], cache, (o.X(), o.Y()), ray, ang))
        else:
            r.append(Trait("poly", [xy(a + (b - a) * i / 12) for i in range(13)], cache))
    return r


def _nettoyer(r: list[Trait]) -> list[Trait]:
    """Retire les traits nuls, les doublons, et les traits cachés confondus avec un trait vu."""
    vus, s = set(), []
    for t in sorted(r, key=lambda x: x.cache):
        p = t.points
        if t.genre != "arc" and max(math.dist(p[0], q) for q in p[1:]) < 0.05:
            continue
        a, b = sorted(((round(p[0][0], 1) + 0.0, round(p[0][1], 1) + 0.0), (round(p[-1][0], 1) + 0.0, round(p[-1][1], 1) + 0.0)))
        m = p[len(p) // 2]  # deux demi-cercles ont les mêmes extrémités : le point du milieu les distingue
        k = (a, b, (round(m[0], 1) + 0.0, round(m[1], 1) + 0.0) if t.genre == "poly" else None, round(t.rayon, 1), *((round(t.centre[0], 1), round(t.centre[1], 1), round(t.angles[0])) if t.centre else ()))
        if k not in vus:
            vus.add(k)
            s.append(t)
    return s


# ------------------------------------------------------------------ STEP


def exporter_step(d: ModeleDetail, cible: Path, soudures=False, avance=None, marque: str = "") -> int:
    """STEP AP214 : un solide nommé par pièce, dans le repère global, en mm."""
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopLoc import TopLoc_Location
    from OCP.XCAFDoc import XCAFDoc_DocumentTool

    doc = TDocStd_Document(TCollection_ExtendedString("charpente"))
    outil = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    ps = [p for p in d.pieces if soudures or p.genre not in SOUDURES]
    if not ps:
        raise DonneesInvalides("Aucune pièce à exporter.")
    nommer = lambda e, t: TDataStd_Name.Set_s(e, TCollection_ExtendedString(t))  # noqa: E731
    ensemble, vus = outil.NewShape(), {}
    nommer(ensemble, f"Charpente, {marque}" if marque else "Charpente")
    for k, p in enumerate(ps):  # une forme par pièce différente, placée autant de fois qu'il le faut
        # signature() confond des pièces à 0,5 mm près, comme l'atelier ; le modèle STEP garde la géométrie de chacune, au centième
        cle = (signature(p), p.genre, tuple(round(float(x), 2) for c in p.corps for x in (*c.debut, *c.fin, *(v for b in c.boucles for t in b for q in t[1:] for v in q))),
               tuple(round(float(x), 2) for h in p.percages for x in (*h.centre, *h.axe, h.d, h.t)))
        if cle not in vus:
            vus[cle] = outil.AddShape(solide(p), False)
            nommer(vus[cle], f"{p.repere} {p.designation}".strip())
        nommer(outil.AddComponent(ensemble, vus[cle], TopLoc_Location(_trsf(p))), f"{p.id} {p.repere}".strip())
        if avance:
            avance(k + 1, len(ps))
    outil.UpdateAssemblies()
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    w = STEPCAFControl_Writer()
    w.SetNameMode(True)
    w.Transfer(doc)
    # le noyau C++ ouvre mal certains chemins accentués sous Windows : on écrit dans un nom simple, puis on déplace
    import shutil
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "modele.step"
        if w.Write(str(f)) != IFSelect_RetDone:
            raise DonneesInvalides("L'écriture du fichier STEP a échoué.")
        shutil.move(str(f), str(cible))
    return len(ps)
