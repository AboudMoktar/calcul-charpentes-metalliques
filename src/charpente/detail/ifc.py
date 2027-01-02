"""IFC : export de la maquette (IFC4) et lecture des barres d'un fichier IFC2X3, IFC4 ou IFC4X3."""

from __future__ import annotations

import hashlib
import math
import re
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from .. import NOM_APPLICATION, __version__
from ..domaine.erreurs import DonneesInvalides
from ..sections.geometrie import centre
from ..structure.analytique import axes_locaux
from ..structure.modele import TYPES_ASSEMBLAGE, Barre, ModeleStructure, Point
from .pieces import PROFILES, RHO, SOUDURES, ModeleDetail, Piece
from .step21 import DERIVE, Ecrivain, Enum, Fichier, Ref, Type

_64 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
CLASSES = {"Poteau": ("IfcColumn", "COLUMN"), "Poutre": ("IfcBeam", "BEAM"), "Arbalétrier": ("IfcBeam", "BEAM"), "Traverse": ("IfcBeam", "BEAM"), "Panne": ("IfcMember", "PURLIN"), "Lisse": ("IfcMember", "MEMBER"),
           "Contreventement": ("IfcMember", "BRACE"), "Diagonale": ("IfcMember", "BRACE"), "Montant": ("IfcMember", "POST"), "Membrure": ("IfcMember", "CHORD"),
           "Membrure supérieure": ("IfcMember", "CHORD"), "Membrure inférieure": ("IfcMember", "CHORD"), "Sablière": ("IfcBeam", "BEAM"), "Potelet": ("IfcMember", "POST"), "Jambage": ("IfcMember", "POST"),
           "Linteau": ("IfcBeam", "LINTEL"), "Buton": ("IfcMember", "STRUT"), "Poutre de plancher": ("IfcBeam", "BEAM"), "Solive": ("IfcBeam", "JOIST"), "Poteau de mezzanine": ("IfcColumn", "COLUMN"),
           "Poutre de roulement": ("IfcBeam", "BEAM"), "Corbeau": ("IfcBeam", "BEAM")}


def guid(*cle) -> str:
    """Identifiant IFC (22 caractères) tiré d'une clé : la même pièce garde le même identifiant d'un export à l'autre."""
    n = uuid.UUID(bytes=hashlib.sha256("|".join(map(str, cle)).encode()).digest()[:16], version=4).int
    r = ""
    for _ in range(22):
        n, k = divmod(n, 64)
        r = _64[k] + r
    return r


class _Export:
    def __init__(self, cle):
        self.e, self.cle = Ecrivain(), cle

    def pt(self, *v):
        return self.e("IfcCartesianPoint", [float(x) for x in v], partage=True)

    def dir(self, *v):
        return self.e("IfcDirection", [round(float(x), 12) for x in v], partage=True)

    def repere(self, o, axe=None, ref=None):
        return self.e("IfcAxis2Placement3D", self.pt(*o), self.dir(*axe) if axe is not None else None, self.dir(*ref) if ref is not None else None)

    def courbe(self, boucle):
        pts, seg = [], []
        for s in boucle:
            for q in s[1:-1]:
                pts.append([float(q[0]), float(q[1])])
            n = len(pts)
            seg.append((s[0], n))
        t, i = [], 1
        for g, n in seg:
            ids = [*range(i, n + 1), n + 1]
            i = n + 1
            t.append((g, ids))
        total = len(pts)
        t = [Type(("IFCARCINDEX" if g == "A" else "IFCLINEINDEX", [[1 if k > total else k for k in ids]])) for g, ids in t]
        return self.e("IfcIndexedPolyCurve", self.e("IfcCartesianPointList2D", pts), t, False)

    def profil(self, p: Piece, c, entier: bool = False):
        """Profil normalisé quand IFC sait le décrire exactement, contour libre sinon. Une barre coupée en V est faite de deux moitiés : chacune garde son contour, sauf si le profil entier est demandé."""
        nom, d, f = (p.designation, p.dimensions, p.forme) if p.genre in PROFILES else (None, {}, "")
        if len(p.corps) > 1 and not entier:
            f = ""
        aire = Enum("AREA")
        pos = lambda y=0.0, z=0.0: self.e("IfcAxis2Placement2D", self.pt(y, z), None, partage=True)  # noqa: E731
        v = lambda k: float(d[k]) if d.get(k) else None  # noqa: E731
        ecrire = lambda *a: self.e(*a, partage=True)  # noqa: E731
        if f == "I":
            return ecrire("IfcIShapeProfileDef", aire, nom, pos(), v("b"), v("h"), v("tw"), v("tf"), v("r"), None, None)
        if f in ("U", "L"):
            g = centre(f, d)
            if f == "U":
                return ecrire("IfcUShapeProfileDef", aire, nom, pos(d["b"] / 2 - g[0], 0), v("h"), v("b"), v("tw"), v("tf"), v("r"), None, None)
            return ecrire("IfcLShapeProfileDef", aire, nom, pos(d["b"] / 2 - g[0], d["h"] / 2 - g[1]), v("h"), v("b"), v("t"), v("r"), v("r2"), None)
        if f == "RHS":
            return ecrire("IfcRectangleHollowProfileDef", aire, nom, pos(), v("b"), v("h"), v("t"), v("ri") or max((v("r") or 0) - v("t"), 0) or None, v("r"))
        if f == "CHS":
            return ecrire("IfcCircleHollowProfileDef", aire, nom, pos(), v("d") / 2, v("t"))
        if f == "ROND":
            return ecrire("IfcCircleProfileDef", aire, nom, pos(), v("d") / 2)
        if f == "PLAT":
            return ecrire("IfcRectangleProfileDef", aire, nom, pos(), v("b"), v("h"))
        b = [self.courbe(x) for x in c.boucles]
        return self.e("IfcArbitraryProfileDefWithVoids", aire, nom, b[0], b[1:]) if len(b) > 1 else self.e("IfcArbitraryClosedProfileDef", aire, nom, b[0])

    def corps(self, p: Piece, c):
        """Repère de l'objet : Z le long de la pièce, X = y local, Y = z local."""
        q = np.vstack(c.points())
        un = np.column_stack([np.ones(len(q)), q])
        droit = [max(map(abs, x[1:])) < 1e-9 for x in (c.debut, c.fin)]
        z0 = c.debut[0] if droit[0] else float((un @ c.debut).min()) - 1
        z1 = c.fin[0] if droit[1] else float((un @ c.fin).max()) + 1
        s, genre = self.e("IfcExtrudedAreaSolid", self.profil(p, c), self.repere((0, 0, z0)), self.dir(0, 0, 1), float(z1 - z0)), "SweptSolid"
        for ok, plan, sens in ((droit[0], c.debut, 1), (droit[1], c.fin, -1)):
            if not ok:  # on retire le demi-espace situé hors de la pièce
                n = np.array([-plan[1], -plan[2], 1.0]) * sens
                n /= np.linalg.norm(n)
                ref = np.cross((0, 1, 0), n)
                pl = self.e("IfcPlane", self.repere((0, 0, plan[0]), n, ref / np.linalg.norm(ref)))
                s, genre = self.e("IfcBooleanClippingResult", Enum("DIFFERENCE"), s, self.e("IfcHalfSpaceSolid", pl, True)), "Clipping"
        return s, genre


def exporter(d: ModeleDetail, m: ModeleStructure, cible: Path, reference: str, designation: str, auteur: str = "", cle: str = "", marque: str = "") -> int:
    """marque : révision du modèle dont vient la maquette, écrite dans le nom long du projet."""
    m = d.modele or m
    pieces = [p for p in d.pieces if p.genre not in SOUDURES]
    if not pieces:
        raise DonneesInvalides("Aucune pièce à exporter.")
    x = _Export(cle or reference)
    e = x.e
    unites = e("IfcUnitAssignment", [e("IfcSIUnit", DERIVE, Enum("LENGTHUNIT"), Enum("MILLI"), Enum("METRE")), e("IfcSIUnit", DERIVE, Enum("AREAUNIT"), None, Enum("SQUARE_METRE")), e("IfcSIUnit", DERIVE, Enum("VOLUMEUNIT"), None, Enum("CUBIC_METRE")),
                                     e("IfcSIUnit", DERIVE, Enum("MASSUNIT"), Enum("KILO"), Enum("GRAM")), e("IfcSIUnit", DERIVE, Enum("PLANEANGLEUNIT"), None, Enum("RADIAN"))])
    ctx = e("IfcGeometricRepresentationContext", None, "Model", 3, 1e-5, x.repere((0, 0, 0)), None)
    corps = e("IfcGeometricRepresentationSubContext", "Body", "Model", DERIVE, DERIVE, DERIVE, DERIVE, ctx, None, Enum("MODEL_VIEW"), None)
    axe = e("IfcGeometricRepresentationSubContext", "Axis", "Model", DERIVE, DERIVE, DERIVE, DERIVE, ctx, None, Enum("GRAPH_VIEW"), None)
    g = lambda *k: guid(x.cle, *k)  # noqa: E731
    projet = e("IfcProject", g("projet"), None, reference, designation or None, None, marque or None, None, [ctx], unites)
    lieu = e("IfcLocalPlacement", None, x.repere((0, 0, 0)))
    site = e("IfcSite", g("site"), None, "Site", None, None, lieu, None, None, Enum("ELEMENT"), None, None, None, None, None)
    lb = e("IfcLocalPlacement", lieu, x.repere((0, 0, 0)))
    bat = e("IfcBuilding", g("batiment"), None, designation or reference, None, None, lb, None, None, Enum("ELEMENT"), None, None, None)
    le = e("IfcLocalPlacement", lb, x.repere((0, 0, 0)))
    etage = e("IfcBuildingStorey", g("niveau"), None, "Charpente", None, None, le, None, None, Enum("ELEMENT"), 0.0)
    for a, b in ((projet, site), (site, bat), (bat, etage)):
        e("IfcRelAggregates", g("agrege", int(a)), None, None, None, a, [b])
    refs: dict[str, Ref] = {}
    materiaux: dict[tuple, list] = {}
    reps: dict[tuple, tuple] = {}
    cle_rep = lambda p: (p.genre, p.designation, tuple((c.debut, c.fin, tuple(map(tuple, c.boucles))) for c in p.corps))  # noqa: E731
    fois = Counter(map(cle_rep, pieces))
    for p in pieces:
        pl = e("IfcLocalPlacement", le, x.repere(p.origine, p.R[0], p.R[1]))
        k = cle_rep(p)
        if k not in reps:  # une forme répétée est décrite une fois, puis placée
            s = [x.corps(p, c) for c in p.corps]
            reps[k] = e("IfcShapeRepresentation", corps, "Body", s[0][1], [y[0] for y in s])
            if fois[k] > 1:
                reps[k] = e("IfcRepresentationMap", x.repere((0, 0, 0)), reps[k])
        lr = [reps[k] if fois[k] == 1 else e("IfcShapeRepresentation", corps, "Body", "MappedRepresentation", [
            e("IfcMappedItem", reps[k], e("IfcCartesianTransformationOperator3D", None, None, x.pt(0, 0, 0), None, None, partage=True))])]
        b = next((b for b in m.barres if b.id == p.id), None) if p.genre in PROFILES else None
        if b:
            a, c = (np.array(m.point(i).xyz) * 1000 for i in (b.i, b.j))
            r = [x.pt(*(p.local(q)[[1, 2, 0]])) for q in (a, c)]
            lr.insert(0, e("IfcShapeRepresentation", axe, "Axis", "Curve3D", [e("IfcPolyline", r)]))
        forme = e("IfcProductDefinitionShape", None, None, lr)
        com = (b.guid if b and b.guid else g(p.genre, p.id), None, p.id, None, p.designation, pl, forme, p.repere or None)
        if p.genre in PROFILES:
            cl, pt = CLASSES.get(p.nature, ("IfcMember", "MEMBER"))
            o = e(cl, *com, Enum(pt))
        elif p.genre in ("Boulon", "Tige"):
            o = e("IfcMechanicalFastener", *com, float(p.dimensions["d"]), float(p.dimensions["L"]), Enum("BOLT" if p.genre == "Boulon" else "ANCHORBOLT"))
        else:
            o = e("IfcPlate", *com, Enum("SHEET"))
        refs[p.id] = o
        cm = (p.materiau, p.designation if p.genre in PROFILES else "")
        materiaux.setdefault(cm, [None, []])[1].append(o)
        if p.genre in PROFILES:
            materiaux[cm][0] = p
        lab = lambda v: Type(("IFCLABEL", [str(v)]))  # noqa: E731
        props = {"Repere": lab(p.repere), "Genre": lab(p.genre), "Nuance": lab(p.materiau)}
        if b:
            props |= {"Points": lab(f"{b.i} ; {b.j}"), "Nature": lab(b.nature or "-"), "Groupe": lab(b.groupe or "-"), "Rotation": Type(("IFCREAL", [float(b.angle)])), "Traction seule": Type(("IFCBOOLEAN", [b.traction_seule]))}
        if p.assemblage:
            props["Assemblage"] = lab(p.assemblage)
        ps = e("IfcPropertySet", g("pset", p.id), None, "Charpente", None, [e("IfcPropertySingleValue", n, None, v, None, partage=True) for n, v in props.items()])
        e("IfcRelDefinesByProperties", g("rpset", p.id), None, None, None, [o], ps)
        q = [e("IfcQuantityWeight", "NetWeight", None, None, p.volume * RHO * 1e-9, None)]
        if p.genre in PROFILES:
            q.insert(0, e("IfcQuantityLength", "Length", None, None, p.longueur, None))
        noms = {"IfcColumn": "Qto_ColumnBaseQuantities", "IfcBeam": "Qto_BeamBaseQuantities", "IfcMember": "Qto_MemberBaseQuantities"}
        qs = e("IfcElementQuantity", g("qto", p.id), None, noms[CLASSES.get(p.nature, ("IfcMember", ""))[0]] if p.genre in PROFILES else "Qto_PlateBaseQuantities" if p.genre not in ("Boulon", "Tige") else "Charpente_Quantites", None, None, q)
        e("IfcRelDefinesByProperties", g("rqto", p.id), None, None, None, [o], qs)
        for i, h in enumerate(p.percages):
            c, a = np.array(h.centre)[[1, 2, 0]], np.array(h.axe)[[1, 2, 0]]
            ref = np.cross(a, (0, 0, 1) if abs(a[2]) < 0.9 else (1, 0, 0))
            cyl = e("IfcExtrudedAreaSolid", e("IfcCircleProfileDef", Enum("AREA"), None, None, h.d / 2, partage=True), x.repere(c + a, -a, ref / np.linalg.norm(ref)), x.dir(0, 0, 1), h.t + 2)
            of = e("IfcProductDefinitionShape", None, None, [e("IfcShapeRepresentation", corps, "Body", "SweptSolid", [cyl])])
            ov = e("IfcOpeningElement", g("trou", p.id, i), None, f"Trou {h.d:g}", None, None, e("IfcLocalPlacement", pl, x.repere((0, 0, 0))), of, None, Enum("OPENING"))
            e("IfcRelVoidsElement", g("vide", p.id, i), None, None, None, o, ov)
    for (nom, prof), (p, objets) in materiaux.items():
        mat = e("IfcMaterial", nom or "Non défini", None, "Steel", partage=True)
        if prof:
            st = e("IfcMaterialProfileSet", prof, None, [e("IfcMaterialProfile", prof, None, mat, x.profil(p, p.corps[0], True), None, None)], None)
            mat = e("IfcMaterialProfileSetUsage", st, 10, None)
        e("IfcRelAssociatesMaterial", g("mat", nom, prof), None, None, None, objets, mat)
    ranges = set()
    for a in m.assemblages:
        ids = [p.id for p in pieces if p.assemblage == a.id]  # une platine prolongée reste dans son joint : une pièce n'appartient qu'à un assemblage
        if ids:
            pl = e("IfcLocalPlacement", le, x.repere((0, 0, 0)))
            o = e("IfcElementAssembly", g("assemblage", a.id), None, a.id, None, TYPES_ASSEMBLAGE[a.type], pl, None, None, Enum("SITE"), Enum("NOTDEFINED"))
            e("IfcRelAggregates", g("agrege-a", a.id), None, None, None, o, [refs[i] for i in ids])
            refs["=" + a.id] = o
            ranges |= set(ids)
            for b in {a.barre, a.support} & set(refs):
                e("IfcRelConnectsElements", g("lien", a.id, b), None, a.id, None, None, o, refs[b])
    e("IfcRelContainedInSpatialStructure", g("contient"), None, None, None, [o for i, o in refs.items() if i not in ranges], etage)
    e.enregistrer(Path(cible), "IFC4", Path(cible).name, datetime.now().isoformat(timespec="seconds"), auteur, f"{NOM_APPLICATION} {__version__}", "ViewDefinition [DesignTransferView_V1.0]")
    return len(pieces)


# ------------------------------------------------------------------ lecture

NATURES = {"IFCBEAM": "Poutre", "IFCBEAMSTANDARDCASE": "Poutre", "IFCCOLUMN": "Poteau", "IFCCOLUMNSTANDARDCASE": "Poteau", "IFCMEMBER": "Barre", "IFCMEMBERSTANDARDCASE": "Barre"}
PREDEFINIS = {"PURLIN": "Panne", "BRACE": "Contreventement", "CHORD": "Membrure", "POST": "Montant", "RAFTER": "Arbalétrier"}
PREFIXES = {"MILLI": 1e-3, "CENTI": 1e-2, "DECI": 1e-1, "KILO": 1e3, None: 1.0}
_PROFIL = re.compile(r"(IPE|IPN|HE\s*[ABM]|HEA|HEB|HEM|HL|HD|HP|UPN|UPE|UAP|U|L|RHS|SHS|CHS|TUBE)\s*[-]?\s*\d", re.I)


@dataclass
class BarreLue:
    guid: str
    nom: str
    nature: str
    profil: str
    materiau: str
    a: np.ndarray  # m
    b: np.ndarray
    haut: np.ndarray | None  # direction de l'axe z de la section
    methode: str  # comment l'axe a été obtenu
    dimensions: dict = field(default_factory=dict)
    groupe: str = ""

    @property
    def longueur(self) -> float:
        return float(np.linalg.norm(self.b - self.a))


class _Lecture:
    def __init__(self, chemin: Path):
        self.f = Fichier(Path(chemin))
        self.anomalies: list[str] = []
        self.k = self._unite()
        self.mat = self._materiaux()
        self.psets = self._psets()

    def _unite(self) -> float:
        for u in self.f.tous("IfcUnitAssignment"):
            for r in self.f[u][0]:
                t, g = self.f[r], self.f.genre(r)
                if t[1] != "LENGTHUNIT":
                    continue
                if g == "IFCSIUNIT":
                    return PREFIXES.get(t[2], 1.0)
                if g.startswith("IFCCONVERSIONBASEDUNIT"):
                    v, un = self.f[t[3]][:2]
                    v = v[1][0] if isinstance(v, Type) else v
                    return float(v) * PREFIXES.get(self.f[un][2], 1.0)
        self.anomalies.append("Unité de longueur absente du fichier : le mètre a été supposé. Contrôlez les longueurs.")
        return 1.0

    def _vec(self, r):
        return np.array([float(v) for v in self.f[r][0]] + [0.0] * (3 - len(self.f[r][0])))

    def repere(self, r) -> np.ndarray:
        """Matrice 4 × 4 d'un IfcAxis2Placement."""
        m = np.eye(4)
        if not isinstance(r, Ref):
            return m
        t = self.f[r]
        m[:3, 3] = self._vec(t[0])
        if self.f.genre(r) == "IFCAXIS2PLACEMENT2D":
            x = self._vec(t[1]) if isinstance(t[1], Ref) else np.array([1.0, 0, 0])
            x /= np.linalg.norm(x)
            m[:3, 0], m[:3, 1] = x, (-x[1], x[0], 0)
            return m
        z = self._vec(t[1]) if isinstance(t[1], Ref) else np.array([0, 0, 1.0])
        z /= np.linalg.norm(z)
        x = self._vec(t[2]) if isinstance(t[2], Ref) else np.array([1.0, 0, 0]) if abs(z[0]) < 0.999 else np.array([0, 0, 1.0])
        x = x - (x @ z) * z
        x /= np.linalg.norm(x)
        m[:3, 0], m[:3, 1], m[:3, 2] = x, np.cross(z, x), z
        return m

    def placement(self, r, n=0) -> np.ndarray:
        if not isinstance(r, Ref) or self.f.genre(r) != "IFCLOCALPLACEMENT" or n > 60:
            return np.eye(4)
        t = self.f[r]
        return self.placement(t[0], n + 1) @ self.repere(t[1])

    def _operateur(self, r):
        t = self.f[r]
        o = self._vec(t[2])
        s = float(t[3]) if t[3] else 1.0
        x = self._vec(t[0]) if isinstance(t[0], Ref) else np.array([1.0, 0, 0])
        x /= np.linalg.norm(x)
        y = self._vec(t[1]) if isinstance(t[1], Ref) else np.array([0, 1.0, 0])
        y = y - (y @ x) * x
        y /= np.linalg.norm(y)
        z = self._vec(t[4]) if len(t) > 4 and isinstance(t[4], Ref) else np.cross(x, y)
        m = np.eye(4)
        m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x * s, y * s, z * s, o
        return m

    def solides(self, r, m, n=0):
        """Extrusions contenues dans un élément de représentation, avec leur repère."""
        g, t = self.f.genre(r), self.f[r]
        if n > 40:
            return
        if g.startswith("IFCEXTRUDEDAREASOLID"):
            yield t, m @ self.repere(t[1])
        elif g in ("IFCBOOLEANCLIPPINGRESULT", "IFCBOOLEANRESULT"):
            yield from self.solides(t[1], m, n + 1)
        elif g == "IFCMAPPEDITEM":
            src = self.f[t[0]]
            for i in self.f[src[1]][3]:
                yield from self.solides(i, m @ self._operateur(t[1]) @ self.repere(src[0]), n + 1)
        elif g == "IFCCSGSOLID":
            yield from self.solides(t[0], m, n + 1)

    def _nuage(self, r, m, vus, pts):
        """Tous les points cartésiens atteignables depuis une géométrie par facettes."""
        pile = [r]
        while pile and len(pts) < 20000:
            x = pile.pop()
            if int(x) in vus:
                continue
            vus.add(int(x))
            t, g = self.f[x], self.f.genre(x)
            if g == "IFCCARTESIANPOINT":
                pts.append(self._vec(x))
            elif g == "IFCCARTESIANPOINTLIST3D":
                pts += [np.array(q, float) for q in t[0]]
            elif g == "IFCMAPPEDITEM":
                src = self.f[t[0]]
                loc: list = []
                for i in self.f[src[1]][3]:
                    self._nuage(i, np.eye(4), set(), loc)
                k = self._operateur(t[1]) @ self.repere(src[0])
                pts += [k[:3, :3] @ q + k[:3, 3] for q in loc]
            else:
                pile += [v for a in t for v in (a if isinstance(a, list) else [a]) if isinstance(v, Ref)]
                pile += [v for a in t if isinstance(a, list) for b in a if isinstance(b, list) for v in b if isinstance(v, Ref)]

    def _materiaux(self):
        r = {}
        for a in self.f.tous("IfcRelAssociatesMaterial"):
            t = self.f[a]
            for o in t[4] or []:
                r[int(o)] = t[5]
        return r

    def _psets(self):
        """Propriétés de notre propre export : nom de profilé, groupe, repère."""
        r: dict[int, dict] = {}
        for a in self.f.tous("IfcRelDefinesByProperties"):
            t = self.f[a]
            if self.f.genre(t[5]) != "IFCPROPERTYSET":
                continue
            ps = self.f[t[5]]
            if ps[2] != "Charpente":
                continue
            v = {}
            for q in ps[4]:
                x = self.f[q]
                v[x[0]] = x[2][1][0] if isinstance(x[2], Type) else x[2]
            for o in t[4]:
                r.setdefault(int(o), {}).update(v)
        return r

    def materiau(self, o) -> tuple[str, str]:
        """(nuance, nom de profilé) associés à un objet."""
        r, nom = self.mat.get(int(o)), ""
        for _ in range(6):
            if not isinstance(r, Ref):
                return "", nom
            g, t = self.f.genre(r), self.f[r]
            if g == "IFCMATERIAL":
                return t[0] or "", nom
            if g.startswith("IFCMATERIALPROFILESETUSAGE"):
                r = t[0]
            elif g == "IFCMATERIALPROFILESET":
                r = t[2][0]
            elif g.startswith("IFCMATERIALPROFILE"):
                if isinstance(t[3], Ref):
                    nom = self.f[t[3]][1] or ""
                nom, r = nom or t[0] or "", t[2]
            elif g in ("IFCMATERIALLIST",):
                r = t[0][0]
            else:
                return "", nom
        return "", nom

    def profil(self, r) -> tuple[str, dict, np.ndarray]:
        """Nom, dimensions en mm et position (matrice) d'un profil."""
        g, t, k = self.f.genre(r), self.f[r], self.k * 1000
        v = lambda i: round(float(t[i]) * k, 3) if len(t) > i and isinstance(t[i], (int, float)) else None  # noqa: E731
        d = {}
        if g == "IFCISHAPEPROFILEDEF":
            d = {"forme": "I", "b": v(3), "h": v(4), "tw": v(5), "tf": v(6), "r": v(7)}
        elif g == "IFCUSHAPEPROFILEDEF":
            d = {"forme": "U", "h": v(3), "b": v(4), "tw": v(5), "tf": v(6), "r": v(7)}
        elif g == "IFCLSHAPEPROFILEDEF":
            d = {"forme": "L", "h": v(3), "b": v(4) or v(3), "t": v(5), "r": v(6)}
        elif g == "IFCRECTANGLEHOLLOWPROFILEDEF":
            d = {"forme": "RHS", "b": v(3), "h": v(4), "t": v(5)}
        elif g == "IFCCIRCLEHOLLOWPROFILEDEF":
            d = {"forme": "CHS", "d": round(2 * (v(3) or 0), 3), "t": v(4)}
        elif g == "IFCRECTANGLEPROFILEDEF":
            d = {"forme": "PLAT", "b": v(3), "h": v(4)}
        elif g == "IFCCIRCLEPROFILEDEF":
            d = {"forme": "ROND", "d": round(2 * (v(3) or 0), 3)}
        elif g == "IFCDERIVEDPROFILEDEF" and isinstance(t[2], Ref):
            n, d, m = self.profil(t[2])
            return t[1] or n, d, m
        param = g not in ("IFCARBITRARYCLOSEDPROFILEDEF", "IFCARBITRARYPROFILEDEFWITHVOIDS", "IFCCOMPOSITEPROFILEDEF")
        return t[1] or "", {a: b for a, b in d.items() if b is not None}, self.repere(t[2]) if param and isinstance(t[2], Ref) else np.eye(4)

    def barre(self, o) -> BarreLue | None:
        t, g = self.f[o], self.f.genre(o)
        nature = PREDEFINIS.get(t[8] if len(t) > 8 else None) or NATURES[g]
        P = self.placement(t[5])
        nuance, nom_p = self.materiau(o)
        ligne, solide, haut, dim, nuage = None, None, None, {}, []
        for rep in (self.f[t[6]][2] if isinstance(t[6], Ref) else []):
            q = self.f[rep]
            for it in q[3]:
                if q[1] == "Axis" and self.f.genre(it) == "IFCPOLYLINE" and len(self.f[it][0]) == 2:
                    ligne = [P[:3, :3] @ self._vec(z) + P[:3, 3] for z in self.f[it][0]]
                elif q[1] != "Axis" and solide is None:
                    for ex, m in self.solides(it, P):
                        dr = m[:3, :3] @ self._vec(ex[2])
                        n, d, pos = self.profil(ex[0])
                        lg = float(ex[3])
                        o_ = (m @ pos)[:3, 3]
                        if solide is None or lg > np.linalg.norm(solide[1] - solide[0]):
                            solide = [o_, o_ + dr / np.linalg.norm(dr) * lg * np.linalg.norm(m[:3, 0])]
                            haut, dim, nom_p = (m @ pos)[:3, 1], d, nom_p or n
                    if solide is None:
                        loc: list = []
                        self._nuage(it, np.eye(4), set(), loc)
                        nuage += [P[:3, :3] @ z + P[:3, 3] for z in loc]
        if ligne is not None and (solide is None or np.linalg.norm(ligne[1] - ligne[0]) > 0):
            a, b, meth = *ligne, "axe du fichier"
        elif solide is not None:
            a, b, meth = *solide, "extrusion"
        elif len(nuage) >= 4:
            q = np.array(nuage)
            c = q.mean(0)
            _, s, v = np.linalg.svd(q - c, full_matrices=False)
            z = (q - c) @ v[0]
            if s[0] < 3 * s[1]:
                return None
            y = [((q - c) @ v[i]) for i in (1, 2)]
            c = c + sum(v[i + 1] * (y[i].max() + y[i].min()) / 2 for i in (0, 1))
            a, b, meth = c + v[0] * z.min(), c + v[0] * z.max(), "déduit des facettes"
            haut = v[1]
        else:
            return None
        ps = self.psets.get(int(o), {})
        nom = nom_p or (t[4] if t[4] and _PROFIL.search(str(t[4])) else "") or (t[2] if t[2] and _PROFIL.search(str(t[2])) else "") or (t[4] or "")
        propre = lambda k: "" if ps.get(k) in (None, "-") else str(ps[k])  # noqa: E731
        return BarreLue(t[0], str(t[2] or t[7] or ""), propre("Nature") or nature, str(nom), str(nuance), a * self.k, b * self.k, haut, meth, dim, propre("Groupe"))


def lire(chemin: Path) -> tuple[list[BarreLue], list[str]]:
    x = _Lecture(chemin)
    r, sans = [], 0
    for o in x.f.tous(*NATURES):
        b = x.barre(o)
        if b is None or b.longueur < 0.02:
            sans += 1
        else:
            r.append(b)
    if sans:
        x.anomalies.append(f"{sans} élément(s) sans géométrie exploitable, ignoré(s).")
    n = sum(b.methode == "déduit des facettes" for b in r)
    if n:
        x.anomalies.append(f"{n} axe(s) déduit(s) de facettes : position et orientation à contrôler.")
    if not r:
        x.anomalies.append("Aucune poutre, aucun poteau ni aucune barre dans ce fichier.")
    return r, x.anomalies


def vers_modele(m: ModeleStructure, lues: list[BarreLue], profils: dict[str, str], materiaux: dict[str, str], tolerance: float = 0.0) -> tuple[ModeleStructure, list[str]]:
    """Ajoute les barres lues au modèle. `profils` et `materiaux` : nom lu → clé du catalogue. Les liaisons sont encastrées, sans appui ni charge.

    `tolerance` (m) : un bout est amené sur le point, ou sur l'axe, le plus proche à moins de cette distance. Les axes réels se croisent rarement.
    """
    r = m.model_copy(deep=True)
    pts: list[np.ndarray] = [np.array(p.xyz) for p in r.points]
    noms = [p.id for p in r.points]
    segs = [(x.a, x.b) for x in lues]
    remarques, deplaces = [], 0

    def sur_axe(p, k):
        """Point de l'axe voisin le plus proche, si la barre s'arrête près d'une autre."""
        mieux = None
        for i, (a, b) in enumerate(segs):
            if i == k:
                continue
            L = np.linalg.norm(b - a)
            t = float((p - a) @ (b - a) / L)
            q = a + (b - a) / L * min(max(t, 0), L)
            for z in (a, b):  # un bout tout proche l'emporte sur le milieu de l'axe
                if np.linalg.norm(z - q) < tolerance / 3:
                    q = z
            d = np.linalg.norm(q - p)
            if d <= tolerance and (mieux is None or d < mieux[0]):
                mieux = (d, q)
        return mieux[1] if mieux else p

    def point(p):
        for q, n in zip(pts, noms, strict=True):
            if np.linalg.norm(q - p) <= max(tolerance, 1e-3):
                return n
        n = r.libre("N", "points")
        q = np.round(p, 6) + 0.0
        r.points.append(Point(id=n, x=float(q[0]), y=float(q[1]), z=float(q[2])))
        pts.append(q)
        noms.append(n)
        return n

    ordre = sorted(range(len(lues)), key=lambda k: -lues[k].longueur)
    for k in ordre:
        x = lues[k]
        bouts = []
        for p in (x.a, x.b):
            q = sur_axe(p, k) if tolerance else p
            deplaces += bool(np.linalg.norm(q - p) > 1e-3)
            bouts.append(point(q))
        if bouts[0] == bouts[1]:
            remarques.append(f"{x.nom} : trop courte pour la tolérance choisie, ignorée.")
            continue
        if any({b.i, b.j} == set(bouts) for b in r.barres):
            remarques.append(f"{x.nom} : une barre relie déjà ces deux points, ignorée.")
            continue
        nom = re.sub(r"[\s;,=]+", "_", x.nom)[:36].strip("_")
        if not nom or any(b.id == nom for b in r.barres):
            nom = r.libre((nom.rstrip("0123456789") + "_") if nom else "B", "barres")
        b = Barre(id=nom, i=bouts[0], j=bouts[1], profil=profils.get(x.profil, ""), materiau=materiaux.get(x.materiau, ""), nature=x.nature, groupe=x.groupe, guid=x.guid)
        if x.haut is not None:
            R = axes_locaux(r.point(b.i).xyz, r.point(b.j).xyz, 0.0)
            b.angle = round(math.degrees(math.atan2(-float(x.haut @ R[1]), float(x.haut @ R[2]))) % 360, 3) % 360
        r.barres.append(b)
    if len({round(p.y, 4) for p in r.points}) > 1:
        r.type_analyse = "espace"
    if deplaces:
        remarques.insert(0, f"{deplaces} bout(s) de barre amené(s) sur une barre voisine. Contrôlez la géométrie.")
    return r, remarques
