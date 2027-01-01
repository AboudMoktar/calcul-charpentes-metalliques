"""Assistant « Bâtiment à étages » : saisie des axes, des niveaux, du système, des planchers et des charges."""

import re

from PySide6.QtWidgets import QCheckBox, QFormLayout, QLineEdit, QWidget

from ...domaine.erreurs import DonneesInvalides
from ...normes import ec1_climat as ec1
from ...structure import etages
from ...structure.combinaisons import PSI
from ...structure.modele import APPUIS_USUELS
from ..composants import Formulaire, defilant, ecrire_nombre, information, lire_nombre, liste, zone_texte

VERTICAUX = [k for k in APPUIS_USUELS if "dx" in APPUIS_USUELS[k] and "rz" in APPUIS_USUELS[k]]


def _nombres(t: str, quoi: str) -> list[float]:
    """« 6 ; 6 ; 7,5 » ou « 4 x 6 »."""
    r = []
    for x in filter(None, (y.strip() for y in t.split(";"))):
        k = re.fullmatch(r"(\d+)\s*[x×*]\s*(.+)", x)
        r += [lire_nombre(k.group(2), quoi)] * int(k.group(1)) if k else [lire_nombre(x, quoi)]
    return r


def _niveaux(t: str) -> list[int]:
    r = []
    for x in t.replace(" ", "").split(","):
        a = re.fullmatch(r"(\d+)(?:-(\d+))?", x)
        if not a:
            raise DonneesInvalides(f"Niveaux « {t} » : écrivez par exemple 1, ou 1-3, ou 1,3.")
        r += range(int(a.group(1)), int(a.group(2) or a.group(1)) + 1)
    return r


def _travee(t: str) -> tuple[int, int]:
    """« B1 » : la travée qui part de l'axe B et de l'axe 1."""
    a = re.fullmatch(r"([A-Za-z]+)(\d+)", t.strip())
    if not a:
        raise DonneesInvalides(f"Travée « {t} » : donnez son premier axe dans chaque direction, par exemple B1 pour la travée entre B et C, entre 1 et 2.")
    n = 0
    for c in a.group(1).upper():
        n = 26 * n + ord(c) - 64
    return n, int(a.group(2))


def lire_couches(t: str) -> list[tuple[str, float, str]]:
    r = []
    for x in filter(str.strip, t.splitlines()):
        p = [y.strip() for y in x.split(";")]
        if len(p) < 2:
            raise DonneesInvalides(f"Couche « {x} » : écrivez « désignation ; kN/m² ; origine ».")
        r.append((p[0], lire_nombre(p[1], p[0]) or 0.0, p[2] if len(p) > 2 else ""))
    return r


def lire_tremies(t: str) -> list[etages.Tremie]:
    r = []
    for x in filter(str.strip, t.splitlines()):
        p = [y.strip() for y in x.split(";")]
        if len(p) not in (6, 8):
            raise DonneesInvalides(f"Trémie « {x} » : écrivez « niveaux ; travée ; x de ; x à ; y de ; y à », puis pour un escalier « ; permanente ; exploitation ».")
        i, j = _travee(p[1])
        r.append(etages.Tremie(_niveaux(p[0]), i, j, *(lire_nombre(v, "Trémie") or 0.0 for v in p[2:])))
    return r


def lire_zones(t: str) -> list[etages.Zone]:
    r = []
    for x in filter(str.strip, t.splitlines()):
        p = [y.strip() for y in x.split(";")]
        if len(p) < 5:
            raise DonneesInvalides(f"Zone « {x} » : écrivez « niveaux ; travée, ou travée à travée ; kN/m² ; catégorie A à H ; désignation ; origine ».")
        a, _, b = p[1].partition(" à ")
        (i0, j0), (i1, j1) = _travee(a), _travee(b or a)
        c = next((k for k in PSI if k.split(" ")[0] == p[3].upper()), None)
        if c is None:
            raise DonneesInvalides(f"Zone « {p[4]} » : catégorie {p[3]} inconnue. Catégories de l'EN 1990 : A à H.")
        r.append(etages.Zone(_niveaux(p[0]), (i0, i1), (j0, j1), lire_nombre(p[2], p[4]) or 0.0, c, p[4], p[5] if len(p) > 5 else ""))
    return r


def _ecrire(b: etages.Batiment) -> dict[str, str]:
    f = lambda v: ecrire_nombre(v) or "0"  # noqa: E731
    niv = lambda v: ",".join(map(str, v))  # noqa: E731
    return {"couches": "\n".join(f"{c[0]} ; {f(c[1])} ; {c[2]}" for c in b.couches), "couches_toiture": "\n".join(f"{c[0]} ; {f(c[1])} ; {c[2]}" for c in b.couches_toiture),
            "tremies": "\n".join(" ; ".join([niv(t.niveaux), f"{etages._lettre(t.travee_x - 1)}{t.travee_y}", *map(f, (t.x0, t.x1, t.y0, t.y1)), *(map(f, (t.g_escalier, t.q_escalier)) if t.g_escalier or t.q_escalier else ())]) for t in b.tremies),
            "zones": "\n".join(f"{niv(z.niveaux)} ; {etages._lettre(z.travees_x[0] - 1)}{z.travees_y[0]} à {etages._lettre(z.travees_x[1] - 1)}{z.travees_y[1]} ; {f(z.q)} ; {z.categorie.split(' ')[0]} ; {z.libelle} ; {z.origine}" for z in b.zones)}


def ouvrir(page) -> None:
    """Demande les données, crée le modèle, puis prépare les défauts d'aplomb et les combinaisons."""
    m = page.m
    a = etages.Batiment.lire(m.batiment) if m.batiment else None
    if m.barres and a is None:
        raise DonneesInvalides("Ce projet contient déjà une structure. Le générateur crée un bâtiment entier : ouvrez un nouveau projet.")
    w: dict = {}
    fait = []
    listes = {g: [("À définir", ""), *((f"{p.designation}" + (f"  ({p.famille})" if g == "profil" else ""), p.cle) for p in page.n.catalogues.lister(g))] for g in ("profil", "materiau")}
    catalogue = lambda g: liste(listes[g])  # noqa: E731

    def ok():
        n = lambda k: lire_nombre(w[k].text(), "Valeur") or 0.0  # noqa: E731
        t = lambda k: w[k].text().strip()  # noqa: E731
        d = lambda k: w[k].currentData() or ""  # noqa: E731
        b = etages.Batiment(travees_x=_nombres(t("tx"), "Travées selon X"), travees_y=_nombres(t("ty"), "Travées selon Y"), hauteurs=_nombres(t("h"), "Hauteurs"), materiau=d("materiau"), poteau=d("poteau"), poutre=d("poutre"), solive=d("solive"),
                            longeron=d("longeron"), contreventement=d("contreventement"), systeme=d("systeme"), pied=d("pied"), entraxe_solives=n("entraxe"), palees=d("palees"), position_palees=d("position"), plancher=d("plancher"),
                            membrane_epaisseur=n("me"), membrane_materiau=d("mm"), membrane_justification=t("mj"), couches=lire_couches(w["couches"].toPlainText()), couches_toiture=lire_couches(w["couches_toiture"].toPlainText()),
                            q=n("q"), categorie=d("categorie"), origine_q=t("oq"), q_toiture=n("qt"), origine_q_toiture=t("oqt"), damier=w["damier"].isChecked(), tremies=lire_tremies(w["tremies"].toPlainText()), zones=lire_zones(w["zones"].toPlainText()),
                            maintien=t("maintien"), fleche=n("fleche"), origine_fleche=t("ofl"), sk=n("sk"), altitude_haute=w["alt"].isChecked(), vb=n("vb"), terrain=d("terrain"), origine_climat=t("oc"), c0=n("c0") or 1.0)
        neuf, compte = etages.generer(m, b)
        page.changer(neuf)
        fait.append(compte)

    f = Formulaire(page, "Bâtiment à étages", ok, "Générer", 760, "Axes A, B, C… selon X, axes 1, 2, 3… selon Y. Les solives portent selon Y, sur les poutres dirigées selon X. Le logiciel ne choisit ni profilé ni charge : il pose ceux que vous donnez. "
                   + ("Le bâtiment actuel sera remplacé, avec les modifications faites depuis à la main." if a else ""))
    z = QWidget()
    g = QFormLayout(z)

    def champ(k, nom, x, aide=""):
        w[k] = x
        if aide:
            x.setToolTip(aide)
            if hasattr(x, "setPlaceholderText"):
                x.setPlaceholderText(aide)
        g.addRow(nom, x)
        return x

    s = lambda v: " ; ".join(ecrire_nombre(x) for x in v)  # noqa: E731
    v = lambda k, defaut="": ecrire_nombre(getattr(a, k)) if a and getattr(a, k) else defaut  # noqa: E731
    champ("tx", "Travées selon X (m) *", QLineEdit(s(a.travees_x) if a else ""), "6 ; 6 ; 7,5, ou 4 x 6")
    champ("ty", "Travées selon Y (m) *", QLineEdit(s(a.travees_y) if a else ""), "5 ; 5")
    champ("h", "Hauteurs d'étage (m) *", QLineEdit(s(a.hauteurs) if a else ""), "3,5 ; 3,2 ; 3,2")
    champ("systeme", "Stabilité", liste([(n, k) for k, n in etages.SYSTEMES.items()], a.systeme if a else "contrevente"))
    champ("pied", "Pieds de poteau", liste(VERTICAUX, a.pied if a else "Articulation, torsion bloquée"))
    champ("palees", "Contreventements", liste([(n, k) for k, n in etages.PALEES.items()], a.palees if a else "croix"))
    champ("position", "Palées dans les façades", liste([("Travées de rive", "rives"), ("Travée du milieu", "centre")], a.position_palees if a else "rives"))
    champ("plancher", "Raideur des planchers", liste([(n, k) for k, n in etages.PLANCHERS.items()], a.plancher if a else "treillis"), "Le logiciel ne suppose jamais qu'un plancher est un diaphragme")
    champ("me", "Membrane, épaisseur (mm)", QLineEdit(v("membrane_epaisseur")))
    champ("mm", "Membrane, matière", catalogue("materiau"))
    champ("mj", "Membrane, justification", QLineEdit(a.membrane_justification if a else ""), "Note de calcul, avis technique, fixations…")
    champ("materiau", "Acier *", catalogue("materiau"))
    for k, nom in (("poteau", "Poteaux *"), ("poutre", "Poutres selon X *"), ("solive", "Solives *"), ("longeron", "Poutres selon Y, entre poteaux"), ("contreventement", "Contreventements")):
        champ(k, nom, catalogue("profil"))
    champ("entraxe", "Entraxe des solives, au plus (m)", QLineEdit(v("entraxe_solives", "3")))
    e = _ecrire(a) if a else dict.fromkeys(("couches", "couches_toiture", "tremies", "zones"), "")
    champ("couches", "Couches des planchers", zone_texte(e["couches"], 62, "Une par ligne : désignation ; kN/m² ; origine"))
    champ("couches_toiture", "Couches de la toiture", zone_texte(e["couches_toiture"], 62, "Une par ligne : désignation ; kN/m² ; origine"))
    champ("q", "Exploitation (kN/m²)", QLineEdit(v("q")))
    champ("categorie", "Catégorie EN 1990", liste([(k, k) for k in PSI if k[1:3] == " :"], a.categorie if a else "B : bureaux"))
    champ("oq", "Origine de l'exploitation", QLineEdit(a.origine_q if a else ""), "Programme, norme et annexe nationale")
    champ("qt", "Entretien de la toiture (kN/m²)", QLineEdit(v("q_toiture")))
    champ("oqt", "Origine de l'entretien", QLineEdit(a.origine_q_toiture if a else ""))
    champ("damier", "", QCheckBox("Exploitation en damier : une travée X sur deux, décalée d'un niveau à l'autre")).setChecked(bool(a and a.damier))
    champ("tremies", "Trémies et escaliers", zone_texte(e["tremies"], 62, "1-2 ; B1 ; 1 ; 3,5 ; 1 ; 4 ; 1,5 ; 2,5\nniveaux ; travée ; x de ; à ; y de ; à ; escalier permanente ; exploitation"))
    champ("zones", "Zones d'usage différent", zone_texte(e["zones"], 62, "1 ; C1 à C2 ; 7,5 ; E ; Archives ; programme\nniveaux ; travées ; kN/m² ; catégorie ; désignation ; origine"))
    champ("maintien", "Semelle supérieure tenue par", QLineEdit(a.maintien if a else ""), "Bac fixé à chaque onde… Vide : rien ne la tient")
    champ("fleche", "Flèche limite, L /", QLineEdit(v("fleche")))
    champ("ofl", "Origine de cette limite", QLineEdit(a.origine_fleche if a else ""))
    champ("vb", "Vent, vitesse de référence vb (m/s)", QLineEdit(v("vb")))
    champ("terrain", "Terrain (tableau 4.1)", liste(list(ec1.TERRAINS), a.terrain if a else list(ec1.TERRAINS)[2]))
    champ("sk", "Neige au sol sk (kN/m²)", QLineEdit(v("sk")))
    champ("alt", "", QCheckBox("Altitude supérieure à 1000 m")).setChecked(bool(a and a.altitude_haute))
    champ("c0", "Orographie c0", QLineEdit(v("c0") if a else "1"), "1 en terrain plat ; plus sur une crête ou une falaise (4.3.3)")
    champ("oc", "Origine de vb et sk", QLineEdit(a.origine_climat if a else ""), "Carte, annexe nationale, étude")
    if a:
        for k, x in (("materiau", a.materiau), ("mm", a.membrane_materiau), *((q, getattr(a, q)) for q in ("poteau", "poutre", "solive", "longeron", "contreventement"))):
            w[k].setCurrentIndex(w[k].findData(x) if x else 0)

    def maj(*_):
        for k in ("me", "mm", "mj"):
            g.setRowVisible(w[k], w["plancher"].currentData() == "membrane")
        for k in ("palees", "position"):
            g.setRowVisible(w[k], w["systeme"].currentData() != "portiques")

    for k in ("plancher", "systeme"):
        w[k].currentIndexChanged.connect(maj)
    maj()
    d = defilant(z)
    d.setMinimumHeight(480)
    f.form.addRow(d)
    f.champs = w
    if not (f.exec() and fait):
        return
    compte = fait[0]
    page.quitter()
    page.n.structure.enregistrer(page.pid, page.m)
    n, pid = page.n.structure, page.pid

    def preparer(progres):
        x = n.charger(pid)
        t = etages.preparer(x, *n.catalogues(x))
        n.enregistrer(pid, x, "Bâtiment à étages : défauts d'aplomb et combinaisons")
        return t

    def fini(t):
        page._poser(n.charger(pid))  # l'annulation rend le bâtiment précédent
        page.c_vue.setCurrentIndex(page.c_vue.findData("3D"))
        page.vue.definir_vue("3D")
        information(page, "\n\n".join([f"{sum(compte.barres.values())} barres : " + ", ".join(f"{v} {k.lower()}" for k, v in compte.barres.items()) + ".", t, "Ce que ce modèle suppose :", *("• " + x for x in compte.notes)]), "Bâtiment créé")

    page.f.lancer("Défauts d'aplomb et combinaisons", preparer, fini)
