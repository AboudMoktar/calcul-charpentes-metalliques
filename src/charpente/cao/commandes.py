"""Commandes de dessin : chaque outil demande ses points, objets et valeurs un par un. Souris et clavier répondent aux mêmes demandes.

Aucune dépendance à l'interface : une commande se teste en lui envoyant ses réponses.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Generator
from dataclasses import dataclass, field

from ..domaine.erreurs import DonneesInvalides
from . import metal
from .document import HACHURES, Dessin, boite, courbe
from .geometrie import Courbe, Seg, arc_par_trois_points


@dataclass
class Demande:
    genre: str  # point, objet, selection, nombre, texte, choix
    invite: str
    depuis: tuple | None = None  # point de départ : trait élastique, orthogonal, coordonnées relatives
    apercu: Callable | None = None  # point sous le curseur → liste d'éléments (Seg, Arc) à montrer
    defaut: object = None
    options: list = field(default_factory=list)
    facultatif: bool = True  # Entrée sans valeur : None ou la valeur par défaut


def _point(t, depuis=None, apercu=None, **k):
    return Demande("point", t, depuis, apercu or ((lambda p: [Seg(depuis, p)] if math.dist(depuis, p) > 1e-9 else []) if depuis else None), **k)


def _nombre(t, d=None, **k):
    return Demande("nombre", t, defaut=d, **k)


Outil = Generator[Demande, object, None]
OUTILS: dict[str, tuple[str, str, Callable]] = {}  # nom : (alias, groupe, générateur)


def outil(nom, alias, groupe):
    def poser(f):
        OUTILS[nom] = (alias, groupe, f)
        return f

    return poser


class Session:
    """Un dessin ouvert, sa sélection et la commande en cours."""

    def __init__(self, dessin: Dessin, catalogue: Callable | None = None):
        self.d = dessin
        self.sel: list = []
        self.demande: Demande | None = None
        self.nom = ""
        self.message = ""
        self._g: Outil | None = None
        self.derniere = ""
        self.catalogue = catalogue or (lambda: {})  # désignation → (forme, dimensions en mm)
        self.memoire: dict = {}  # dernières valeurs saisies
        self.apres: list[Callable] = []

    # -- déroulement

    def lancer(self, nom: str) -> None:
        self.abandonner()
        if nom not in OUTILS:
            raise DonneesInvalides(f"Commande inconnue : {nom}.")
        self.nom = self.derniere = nom
        self._g = OUTILS[nom][2](self)
        self._avancer(None, premier=True)

    def abandonner(self) -> None:
        if self._g:
            self._g.close()
        self._g, self.demande, self.nom = None, None, ""
        self._prevenir()

    def envoyer(self, v) -> None:
        if self._g is None:
            return
        d = self.demande
        if v is None and d.defaut is not None:
            v = d.defaut
        if v is None and not d.facultatif:
            raise DonneesInvalides("Une réponse est attendue : " + d.invite)
        self._avancer(v)

    def _avancer(self, v, premier=False):
        self.message = ""
        try:
            self.demande = next(self._g) if premier else self._g.send(v)
        except StopIteration:
            self._g, self.demande, self.nom = None, None, ""
        except Exception:
            self._g, self.demande, self.nom = None, None, ""
            self._prevenir()
            raise
        self._prevenir()

    def _prevenir(self):
        ids = {id(e) for e in self.d.msp}
        self.sel = [e for e in self.sel if id(e) in ids]
        for f in self.apres:
            f()

    # -- clavier

    def ecrire(self, texte: str, curseur=None) -> None:
        """Texte de la ligne de commande : nom ou raccourci de commande, coordonnées, distance, valeur."""
        t = texte.strip()
        if self.demande is None:
            if not t:
                if self.derniere:
                    self.lancer(self.derniere)
                return
            for n, (alias, _, _) in OUTILS.items():
                if t.casefold() in (n.casefold(), *(a.casefold() for a in alias.split("/"))):
                    self.lancer(n)
                    return
            raise DonneesInvalides(f"Commande inconnue : {t}. Tapez par exemple L pour une ligne, C pour un cercle.")
        d = self.demande
        if d.genre == "texte":
            self.envoyer(texte if texte else None)
        elif not t:
            self.envoyer(None if d.genre != "selection" else self.sel)
        elif d.genre == "nombre":
            self.envoyer(lire(t))
        elif d.genre == "point":
            self.envoyer(coordonnees(t, d.depuis, curseur))
        elif d.genre == "choix":
            r = [o for o in d.options if o.casefold().startswith(t.casefold())]
            if len(r) != 1 and t not in d.options:
                raise DonneesInvalides("Répondez par : " + ", ".join(d.options[:12]))
            self.envoyer(t if t in d.options else r[0])
        else:
            raise DonneesInvalides("Choisissez des objets dans le dessin, puis Entrée.")

    # -- aides aux outils

    def choisir(self, invite="Choisissez des objets, puis Entrée"):
        """Sélection déjà faite, ou demandée."""
        if not self.sel:
            r = yield Demande("selection", invite)
            self.sel = list(r or [])
        if not self.sel:
            raise DonneesInvalides("Aucun objet choisi.")
        r = list(self.sel)
        return r

    def objet(self, invite, accepte=None):
        r = yield Demande("objet", invite)
        if r is None:
            return None, None
        e, p = r
        if accepte and not accepte(e):
            raise DonneesInvalides("Cet objet ne convient pas à cette commande.")
        return e, p

    def valeur(self, cle, invite, defaut):
        r = yield _nombre(invite, self.memoire.get(cle, defaut))
        self.memoire[cle] = r
        return r


def lire(t: str) -> float:
    try:
        v = float(t.replace(" ", "").replace("\u202f", "").replace(",", "."))
    except ValueError:
        raise DonneesInvalides(f"« {t} » n'est pas un nombre.") from None
    if not math.isfinite(v):
        raise DonneesInvalides("Nombre non valide.")
    return v


def coordonnees(t: str, depuis=None, curseur=None) -> tuple[float, float]:
    """« 100;50 » absolu, « @100;50 » relatif, « @100<45 » polaire, « 100 » : distance vers le curseur. La virgule est décimale."""
    rel = t.startswith("@")
    t = t[1:] if rel else t
    if rel and depuis is None:
        raise DonneesInvalides("Pas de point précédent : donnez des coordonnées absolues, par exemple 100;50.")
    o = depuis if rel else (0.0, 0.0)
    if "<" in t:
        r, a = (lire(x) for x in t.split("<", 1))
        return o[0] + r * math.cos(math.radians(a)), o[1] + r * math.sin(math.radians(a))
    parts = [x for x in re.split(r"[;\s]+", t) if x]
    if len(parts) == 2:
        return o[0] + lire(parts[0]), o[1] + lire(parts[1])
    if len(parts) == 1 and depuis is not None and curseur is not None and math.dist(depuis, curseur) > 1e-9:
        k = lire(parts[0]) / math.dist(depuis, curseur)
        return depuis[0] + (curseur[0] - depuis[0]) * k, depuis[1] + (curseur[1] - depuis[1]) * k
    raise DonneesInvalides("Donnez un point : 100;50, @100;50, @100<45, ou une distance.")


# ------------------------------------------------------------------ dessin


@outil("Ligne", "L", "Dessiner")
def _ligne(s: Session) -> Outil:
    a = yield _point("Premier point")
    while a:
        b = yield _point("Point suivant, Entrée pour finir", a)
        if b is None:
            return
        s.d.ligne(a, b)
        a = b


@outil("Polyligne", "PL", "Dessiner")
def _polyligne(s: Session) -> Outil:
    p = yield _point("Premier point")
    pts = [p] if p else []
    while pts:
        q = yield _point("Point suivant, Entrée pour finir, clic sur le départ pour fermer", pts[-1], lambda c, l=list(pts): [Seg(x, y) for x, y in zip([*l], [*l[1:], c], strict=True) if math.dist(x, y) > 1e-9])
        if q is None:
            if len(pts) > 1:
                s.d.polyligne(pts)
            return
        if len(pts) > 2 and math.dist(q, pts[0]) < 1e-6:
            s.d.polyligne(pts, True)
            return
        pts.append(q)


@outil("Rectangle", "R/REC", "Dessiner")
def _rectangle(s: Session) -> Outil:
    a = yield _point("Premier coin")
    if a:
        b = yield _point("Coin opposé", a, lambda p: _cadre(a, p))
        if b:
            s.d.rectangle(a, b)


def _cadre(a, b):
    q = [a, (b[0], a[1]), b, (a[0], b[1])]
    return [Seg(x, y) for x, y in zip(q, q[1:] + q[:1], strict=True) if math.dist(x, y) > 1e-9]


@outil("Cercle", "C", "Dessiner")
def _cercle(s: Session) -> Outil:
    from .geometrie import TAU, Arc

    c = yield _point("Centre")
    if c:
        p = yield _point("Point du cercle, ou rayon au clavier", c, lambda p: [Arc(c, math.dist(c, p), 0, TAU)] if math.dist(c, p) > 1e-9 else [])
        if p:
            s.d.cercle(c, math.dist(c, p))


@outil("Arc", "A", "Dessiner")
def _arc(s: Session) -> Outil:
    a = yield _point("Départ de l'arc")
    m = (yield _point("Point de passage", a)) if a else None
    if m:
        b = yield _point("Fin de l'arc", m, lambda p: [x] if (x := arc_par_trois_points(a, m, p)) else [])
        if b:
            s.d.arc(a, m, b)


@outil("Polygone", "PG", "Dessiner")
def _polygone(s: Session) -> Outil:
    n = int((yield from s.valeur("cotes", "Nombre de côtés", 6)))
    c = yield _point("Centre")
    if c:
        p = yield _point("Un sommet", c)
        if p:
            s.d.polygone(c, p, n)


@outil("Ellipse", "EL", "Dessiner")
def _ellipse(s: Session) -> Outil:
    c = yield _point("Centre")
    a = (yield _point("Bout du grand axe", c)) if c else None
    if a:
        b = yield _point("Bout du petit axe", c)
        if b:
            r = math.dist(c, b) / math.dist(c, a)
            s.d.ellipse(c, a if r <= 1 else b, r if r <= 1 else 1 / r)


@outil("Point", "PO", "Dessiner")
def _pt(s: Session) -> Outil:
    while p := (yield _point("Point")):
        s.d.point(p)


@outil("Hachures", "H", "Dessiner")
def _hachures(s: Session) -> Outil:
    es = yield from s.choisir("Choisissez les contours fermés, puis Entrée")
    m = yield Demande("choix", "Motif", options=list(HACHURES), defaut=s.memoire.get("hachure", "Acier 45°"))
    s.memoire["hachure"] = m
    s.d.hachure(es, *HACHURES[m][:1], angle=HACHURES[m][1])
    s.sel = []


# ------------------------------------------------------------------ annoter


@outil("Texte", "T", "Annoter")
def _texte(s: Session) -> Outil:
    p = yield _point("Position")
    if p:
        h = yield from s.valeur("hauteur", "Hauteur sur le papier (mm)", 2.5)
        t = yield Demande("texte", "Texte")
        if t:
            s.d.texte(p, t, h)


def _cote(genre):
    def f(s: Session) -> Outil:
        a = yield _point("Premier point à coter")
        b = (yield _point("Second point à coter", a)) if a else None
        while b:
            p = yield _point("Position de la ligne de cote", None, lambda q, a=a, b=b: _fantome(genre, a, b, q))
            if p is None:
                return
            s.d.cote(genre, a, b, p)
            a, b = b, (yield _point("Point suivant de la chaîne, Entrée pour finir", b))

    return f


def _fantome(genre, a, b, q):
    if genre == "horizontale":
        r = [(a, (a[0], q[1])), ((a[0], q[1]), (b[0], q[1])), ((b[0], q[1]), b)]
    elif genre == "verticale":
        r = [(a, (q[0], a[1])), ((q[0], a[1]), (q[0], b[1])), ((q[0], b[1]), b)]
    else:
        L = math.dist(a, b) or 1
        n = (-(b[1] - a[1]) / L, (b[0] - a[0]) / L)
        h = (q[0] - a[0]) * n[0] + (q[1] - a[1]) * n[1]
        c, d = (a[0] + n[0] * h, a[1] + n[1] * h), (b[0] + n[0] * h, b[1] + n[1] * h)
        r = [(a, c), (c, d), (d, b)]
    return [Seg(x, y) for x, y in r if math.dist(x, y) > 1e-9]


for _n, _a, _g in (("Cote horizontale", "CH", "horizontale"), ("Cote verticale", "CV", "verticale"), ("Cote alignée", "CO", "alignee")):
    OUTILS[_n] = (_a, "Annoter", _cote(_g))


def _cote_ronde(genre):
    def f(s: Session) -> Outil:
        e, p = yield from s.objet("Cercle ou arc", lambda e: e.dxftype() in ("CIRCLE", "ARC"))
        if e is not None:
            c = courbe(e).elements[0].c
            s.d.cote(genre, c, courbe(e).proche(p)[1])

    return f


OUTILS["Cote de rayon"] = ("CR", "Annoter", _cote_ronde("rayon"))
OUTILS["Cote de diamètre"] = ("CD", "Annoter", _cote_ronde("diametre"))


@outil("Cote d'angle", "CA", "Annoter")
def _cote_angle(s: Session) -> Outil:
    o = yield _point("Sommet de l'angle")
    a = (yield _point("Premier côté", o)) if o else None
    b = (yield _point("Second côté", o)) if a else None
    if b:
        p = yield _point("Position de l'arc de cote")
        if p:
            s.d.cote("angulaire", o, a, b, p)


@outil("Mesurer", "DI", "Annoter")
def _mesurer(s: Session) -> Outil:
    a = yield _point("Premier point")
    b = (yield _point("Second point", a)) if a else None
    if b:
        f = lambda v: f"{v:.3f}".rstrip("0").rstrip(".").replace(".", ",")  # noqa: E731
        s.message = f"Distance {f(math.dist(a, b))} ; ΔX {f(b[0] - a[0])} ; ΔY {f(b[1] - a[1])} ; angle {f(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360)}°"


@outil("Aire", "AI", "Annoter")
def _aire(s: Session) -> Outil:
    from .document import _boucles
    from .geometrie import Arc

    es = yield from s.choisir("Choisissez un contour fermé, puis Entrée")
    b = _boucles([c for e in es if (c := courbe(e))])
    if not b:
        raise DonneesInvalides("Ce contour n'est pas fermé.")

    def aire(c: Courbe):
        p = [x.point(0) for x in c.elements]
        v = sum(u[0] * w[1] - w[0] * u[1] for u, w in zip(p, p[1:] + p[:1], strict=True)) / 2
        return abs(v + sum(x.r**2 * (x.da - math.sin(x.da)) / 2 for x in c.elements if isinstance(x, Arc)))

    v, L = sorted((aire(c) for c in b), reverse=True), sum(x.longueur for c in b for x in c.elements)
    s.message = f"Aire {(v[0] - sum(v[1:])) / 100:.2f} cm²".replace(".", ",") + (" (contours intérieurs déduits)" if len(v) > 1 else "") + f" ; périmètre {L:.1f} mm".replace(".", ",")
    s.sel = []


# ------------------------------------------------------------------ modifier


@outil("Effacer", "E", "Modifier")
def _effacer(s: Session) -> Outil:
    es = yield from s.choisir()
    s.d.supprimer(es)


def _elements(es, maxi=400):
    from .document import elements

    r = []
    for e in es:
        r += elements(e)
        if len(r) > maxi:
            break
    return r[:maxi]


def _glisse(es):
    el = _elements(es)
    return lambda a: lambda p: [metal._glisser(e, p[0] - a[0], p[1] - a[1]) for e in el]


def _deplacement(copier):
    def f(s: Session) -> Outil:
        es = yield from s.choisir()
        a = yield _point("Point de base")
        while a:
            b = yield _point("Destination" + (", Entrée pour finir" if copier else ""), a, _glisse(es)(a))
            if b is None:
                return
            r = s.d.deplacer(es, a, b, copier)
            if not copier:
                s.sel = r
                return

    return f


OUTILS["Déplacer"] = ("D/DP", "Modifier", _deplacement(False))
OUTILS["Copier"] = ("CP", "Modifier", _deplacement(True))


@outil("Tourner", "RO", "Modifier")
def _tourner(s: Session) -> Outil:
    es = yield from s.choisir()
    c = yield _point("Centre de rotation")
    if c:
        a = yield from s.valeur("angle", "Angle (°)", 90)
        s.sel = s.d.tourner(es, c, a)


@outil("Mettre à l'échelle", "EC", "Modifier")
def _echelle(s: Session) -> Outil:
    es = yield from s.choisir()
    c = yield _point("Point fixe")
    if c:
        k = yield from s.valeur("facteur", "Facteur", 2)
        s.sel = s.d.mettre_echelle(es, c, k)


@outil("Caler sur une cote", "CAL", "Modifier")
def _caler(s: Session) -> Outil:
    """Met tout le dessin à l'échelle d'après une longueur connue : pour un PDF ou une image."""
    a = yield _point("Premier bout d'une cote connue")
    b = (yield _point("Second bout", a)) if a else None
    if b:
        d = math.dist(a, b)
        if d < 1e-6:
            raise DonneesInvalides("Les deux points sont confondus.")
        v = yield from s.valeur("cale", f"Longueur réelle (mm), mesurée {d:.1f}".replace(".", ","), round(d, 1))
        if v <= 0:
            raise DonneesInvalides("La longueur doit être positive.")
        s.d.mettre_echelle(list(s.d.msp), a, v / d)
        s.sel = []


@outil("Symétrie", "MI", "Modifier")
def _symetrie(s: Session) -> Outil:
    es = yield from s.choisir()
    a = yield _point("Premier point de l'axe")
    b = (yield _point("Second point de l'axe", a)) if a else None
    if b:
        r = yield Demande("choix", "Garder l'original", options=["Oui", "Non"], defaut="Oui")
        s.d.symetrie(es, a, b, r == "Oui")


@outil("Décaler", "DE", "Modifier")
def _decaler(s: Session) -> Outil:
    d = yield from s.valeur("decalage", "Distance", 10)
    while True:
        e, _ = yield from s.objet("Objet à décaler, Entrée pour finir", courbe)
        if e is None:
            return
        p = yield _point("De quel côté")
        if p is None:
            return
        s.d.decaler(e, d, p)


def _boucle_objet(invite, methode):
    def f(s: Session) -> Outil:
        while True:
            e, p = yield from s.objet(invite + ", Entrée pour finir", courbe)
            if e is None:
                return
            try:
                getattr(s.d, methode)(e, p)
            except DonneesInvalides as x:
                s.message = str(x)

    return f


OUTILS["Ajuster"] = ("AJ", "Modifier", _boucle_objet("Partie à enlever", "ajuster"))
OUTILS["Prolonger"] = ("PR", "Modifier", _boucle_objet("Bout à prolonger", "prolonger"))


@outil("Raccorder", "RA", "Modifier")
def _raccorder(s: Session) -> Outil:
    r = yield from s.valeur("rayon", "Rayon, 0 pour un angle vif", 10)
    e, p = yield from s.objet("Premier côté", courbe)
    if e is not None:
        f, q = yield from s.objet("Second côté", courbe)
        if f is not None:
            s.d.raccorder(e, f, r, p, q)


@outil("Chanfreiner", "CF", "Modifier")
def _chanfreiner(s: Session) -> Outil:
    a = yield from s.valeur("ch1", "Première distance", 10)
    b = yield from s.valeur("ch2", "Seconde distance", a)
    e, p = yield from s.objet("Première ligne", courbe)
    if e is not None:
        f, q = yield from s.objet("Seconde ligne", courbe)
        if f is not None:
            s.d.chanfreiner(e, f, a, b, p, q)


@outil("Couper", "CU", "Modifier")
def _couper(s: Session) -> Outil:
    e, _ = yield from s.objet("Objet à couper", courbe)
    if e is not None:
        a = yield _point("Point de coupe")
        if a:
            b = yield _point("Second point, Entrée pour couper sans rien enlever")
            s.d.couper(e, a, b)


@outil("Joindre", "J", "Modifier")
def _joindre(s: Session) -> Outil:
    es = yield from s.choisir()
    s.sel = [s.d.joindre(es)]


@outil("Décomposer", "X", "Modifier")
def _decomposer(s: Session) -> Outil:
    es = yield from s.choisir()
    s.sel = s.d.exploser(es)


@outil("Étirer", "ET", "Modifier")
def _etirer(s: Session) -> Outil:
    a = yield _point("Premier coin de la fenêtre qui contient les sommets à déplacer")
    b = (yield _point("Coin opposé", a, lambda p: _cadre(a, p))) if a else None
    if not b:
        return
    x0, x1, y0, y1 = min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1])
    es = [e for e in s.d.visibles() if s.d.modifiable(e) and any(x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for p, r in s.d.poignees(e) if r != "milieu")]
    if not es:
        raise DonneesInvalides("Aucun sommet dans la fenêtre.")
    p = yield _point("Point de base")
    q = (yield _point("Destination", p)) if p else None
    if q:
        s.d.etirer(es, (x0, y0, x1, y1), p, q)


@outil("Réseau", "RE", "Modifier")
def _reseau(s: Session) -> Outil:
    es = yield from s.choisir()
    nx = yield from s.valeur("nx", "Nombre en X", 3)
    dx = (yield from s.valeur("dx", "Écart en X", 100)) if nx > 1 else 0
    ny = yield from s.valeur("ny", "Nombre en Y", 1)
    dy = (yield from s.valeur("dy", "Écart en Y", 100)) if ny > 1 else 0
    s.d.reseau(es, int(nx), int(ny), dx, dy)


@outil("Réseau polaire", "RP", "Modifier")
def _reseau_polaire(s: Session) -> Outil:
    es = yield from s.choisir()
    c = yield _point("Centre")
    if c:
        n = yield from s.valeur("np", "Nombre de positions", 4)
        a = yield from s.valeur("ap", "Angle total (°)", 360)
        s.d.reseau_polaire(es, c, int(n), a)


@outil("Créer un bloc", "B", "Modifier")
def _bloc(s: Session) -> Outil:
    es = yield from s.choisir()
    n = yield Demande("texte", "Nom du bloc")
    p = (yield _point("Point d'insertion")) if n else None
    if p:
        s.sel = [s.d.creer_bloc(n, es, p)]


@outil("Insérer un bloc", "I", "Dessiner")
def _inserer(s: Session) -> Outil:
    b = s.d.blocs()
    if not b:
        raise DonneesInvalides("Ce dessin ne contient aucun bloc. Créez-en un à partir d'objets choisis.")
    n = yield Demande("choix", "Bloc", options=b, defaut=b[0])
    k = yield from s.valeur("kb", "Échelle", 1)
    a = yield from s.valeur("ab", "Angle (°)", 0)
    while p := (yield _point("Position, Entrée pour finir")):
        s.d.inserer(n, p, k, a)


# ------------------------------------------------------------------ charpente


def _profile(s: Session):
    cat = s.catalogue()
    if not cat:
        raise DonneesInvalides("Aucun profilé au catalogue avec sa forme et ses dimensions. Chargez la bibliothèque européenne dans « Matériaux et profilés ».")
    n = yield Demande("choix", "Profilé", options=list(cat), defaut=s.memoire.get("profile") if s.memoire.get("profile") in cat else next(iter(cat)))
    s.memoire["profile"] = n
    return n, *cat[n]


@outil("Section de profilé", "SEC", "Charpente")
def _section(s: Session) -> Outil:
    n, f, d = yield from _profile(s)
    a = yield from s.valeur("as", "Angle (°)", 0)
    while p := (yield _point("Position du centre de gravité, Entrée pour finir")):
        s.d.ajouter_courbes("Section", metal.section(f, d), "SECTION_" + re.sub(r"[^\w.-]", "_", n), p, a)


@outil("Élévation de profilé", "ELE", "Charpente")
def _elev(s: Session) -> Outil:
    n, f, d = yield from _profile(s)
    face = yield Demande("choix", "Face vue", options=["Âme", "Aile"], defaut="Âme")
    a = yield _point("Départ de l'axe")
    b = (yield _point("Fin de l'axe", a)) if a else None
    if b:
        s.d.ajouter_courbes("Élévation", metal.elevation(f, d, math.dist(a, b), "ame" if face == "Âme" else "aile"), None, a, math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))


@outil("Perçage", "PER", "Charpente")
def _percage(s: Session) -> Outil:
    d = yield from s.valeur("d0", "Diamètre des trous (mm)", 22)
    nx = yield from s.valeur("pnx", "Nombre en X", 2)
    px = (yield from s.valeur("ppx", "Entraxe en X (mm)", 70)) if nx > 1 else 0
    ny = yield from s.valeur("pny", "Nombre en Y", 2)
    py = (yield from s.valeur("ppy", "Entraxe en Y (mm)", 70)) if ny > 1 else 0
    c = metal.percage(d, int(nx), int(ny), px, py)
    while p := (yield _point("Premier trou, Entrée pour finir")):
        s.d.ajouter_courbes("Perçage", c, None, p)


def _annotation(s, nom, r):
    s.d._noter(nom, [], [e for e in r if e is not None])


@outil("Repère", "REP", "Charpente")
def _repere(s: Session) -> Outil:
    t = yield Demande("texte", "Repère")
    a = (yield _point("Pièce désignée")) if t else None
    b = (yield _point("Position du texte", a)) if a else None
    if b:
        _annotation(s, "Repère", metal.repere(s.d.msp, a, b, t, s.d.echelle))


@outil("Cote de niveau", "NIV", "Charpente")
def _niveau(s: Session) -> Outil:
    p = yield _point("Point au niveau à coter")
    if p:
        z = yield _nombre("Niveau (m), Entrée : ordonnée du point", p[1] / 1000)
        _annotation(s, "Niveau", metal.niveau(s.d.msp, p, z * 1000, s.d.echelle))


@outil("Soudure", "SOU", "Charpente")
def _soudure(s: Session) -> Outil:
    a = yield from s.valeur("gorge", "Gorge a (mm)", 5)
    c = yield _point("Cordon désigné")
    p = (yield _point("Position du symbole", c)) if c else None
    if p:
        r = yield Demande("choix", "Pourtour", options=["Non", "Oui"], defaut="Non")
        _annotation(s, "Soudure", metal.soudure(s.d.msp, c, p, f"a{a:g}".replace(".", ","), s.d.echelle, r == "Oui"))


@outil("Axe de file", "FIL", "Charpente")
def _file(s: Session) -> Outil:
    n = yield Demande("texte", "Nom de la file")
    a = (yield _point("Bout avec la bulle")) if n else None
    b = (yield _point("Autre bout", a)) if a else None
    if b:
        _annotation(s, "File", metal.file(s.d.msp, a, b, n, s.d.echelle))


@outil("Cadre et cartouche", "CAR", "Charpente")
def _cartouche(s: Session) -> Outil:
    f = yield Demande("choix", "Format", options=list(metal.FORMATS), defaut="A3")
    t = yield Demande("texte", "Titre du plan")
    p = yield _point("Coin bas gauche de la feuille")
    if p:
        n = len(s.d.entites())
        metal.feuille(s.d.msp, f, s.d.echelle, {"titre": t or "", **s.memoire.get("projet", {})}, p)
        _annotation(s, "Cartouche", s.d.entites()[n:])


def apercu(d: Demande, p) -> list:
    """Éléments à montrer sous le curseur ; jamais d'erreur pendant un mouvement de souris."""
    if d is None or d.apercu is None or p is None:
        return []
    try:
        return d.apercu(p)
    except Exception:  # noqa: BLE001
        return []


__all__ = ["OUTILS", "Demande", "Session", "apercu", "boite", "coordonnees"]
