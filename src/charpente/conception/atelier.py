"""Conception complète : profilés, puis assemblages, puis retour aux profilés quand un assemblage ne peut pas être justifié. Et comparaison de variantes."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from datetime import datetime

from .. import __version__
from ..domaine.erreurs import DonneesInvalides, ErreurCharpente
from ..normes.ec3_assemblages import place_du_plat
from ..structure.verification import section_du_catalogue
from ..structure import rigidites as rg
from . import attaches as att
from .dimensionnement import AVERTISSEMENT, PARTIEL, SATISFAIT, Conception, caracteristique, dimensionner
from .programme import Programme

REPRISES = 9


def _retour(c: Conception, a: att.Attaches, profils) -> dict[str, dict[str, float]]:
    """Caractéristique à dépasser, par rôle, pour les assemblages non satisfaits."""
    B = {b.id: b for b in c.modele.barres}
    r: dict[str, dict[str, float]] = {}
    for x in a.modele.assemblages:
        v = a.verification[x.id]
        if v.etat != "Non satisfait":
            continue
        b, s = B[x.barre], B.get(x.support)
        role, car = b.groupe, "Wely"
        if x.type in ("gousset", "noeud_tube"):
            car = "A"
            if x.type == "gousset" and s is not None and any(z.code.startswith("paroi") and (z.taux or 0) > 1 for z in v.controles):
                role, car = s.groupe, "Avz"
        elif x.type == "plat_ame":
            car = "Avz"
            if s is not None and any(z.code.startswith("paroi") and (z.taux or 0) > 1 for z in v.controles):  # c'est l'âme du support qui cède
                role = s.groupe
            elif s is not None and not v.dominant.code.startswith(("ame", "pression_ame")):  # plat, boulons ou soudure : si c'est le support qui limite la hauteur du plat, alourdir la barre n'y change rien
                Sb, Ss = (section_du_catalogue(q.profil, profils[q.profil]) for q in (b, s))
                place = place_du_plat(Ss, x.face)
                if place is not None and place < Sb.d["h"] - 2 * (Sb.d["tf"] + (Sb.d.get("r") or 0.0)):
                    role, car = s.groupe, "plat"
        elif x.type == "semelle" and s is not None:
            pire = v.dominant.code
            role, car = (s.groupe, "Avz") if pire.startswith("support") else (b.groupe, "Avz")
        elif x.type == "soude" and "tw" not in section_du_catalogue(b.profil, profils[b.profil]).d:
            car = "A"  # tube : paroi trop mince pour son cordon
        elif x.type in ("encastrement", "soude") and s is not None:
            faible = " ".join(z.motif + z.libelle for z in v.controles if z.taux and z.taux > 1)
            if "oteau" in faible or "support" in faible:
                role, car = s.groupe, "Avz"
        elif x.type == "pied":
            car = "A"
        if x.type == "noeud_tube" and s is not None and any(z.code in ("face", "poinconnement", "domaine") and (z.taux or 0) > 1 for z in v.controles):
            role = s.groupe
        depasse = max(1.0, 0.95 * min(v.taux or 1.0, 4.0))
        if role != b.groupe and v.dominant.code in ("face", "paroi_normale"):  # paroi du support en flexion : sa résistance croît comme le carré de l'épaisseur, pas comme l'aire
            car, depasse = "t", math.sqrt(depasse)
        if car == "plat":
            depasse = min(depasse, 1.2)
        sec = section_du_catalogue(c.programme.profils[role], profils[c.programme.profils[role]])
        # besoin estimé en proportion du dépassement, un peu en dessous pour ne pas surdimensionner
        r.setdefault(role, {})[car] = max(r.get(role, {}).get(car, 0), caracteristique(sec, car) * depasse)
    return r


def _raideurs(c: Conception, profils: dict, materiaux: dict, reduits: set[str]) -> tuple[dict[tuple[str, str], float], set[str]]:
    """Raideurs des assemblages semi-rigides de la solution. reduits : ceux qui ont déjà pris Sj,ini/η et le gardent."""
    rig, _ = rg.calculer(c.modele, c.resultat, profils, materiaux)
    reduits = reduits | {i for i, x in rig.items() if x.classe != "rigide" and abs(x.M) > 2 / 3 * x.courbe.MRd}
    return {(x.barre, x.bout): float(f"{(x.courbe.Sini / x.courbe.eta if i in reduits else x.courbe.Sini) / 1e6:.4g}") for i, x in rig.items() if x.classe != "rigide"}, reduits


def concevoir(p: Programme, profils, materiaux, familles_catalogue, avance=None, imposes: set[str] = frozenset(), assemblages: bool = True) -> Conception:
    """Tout le chemin. Le résultat est toujours cohérent : modèle, efforts, barres et assemblages sortent du même calcul."""
    c = _concevoir(p, profils, materiaux, familles_catalogue, avance, imposes, assemblages)
    for role in _raidis(c) if assemblages and c.abouti else ():
        if role in imposes:
            continue
        essai = _cran_dessous(c, role, profils, familles_catalogue)
        if not essai:
            continue
        q = c.programme.model_copy(update={"profils": {**c.programme.profils, role: essai}})
        try:
            neuf = _concevoir(q, profils, materiaux, familles_catalogue, avance, set(q.profils), True)
        except DonneesInvalides:
            continue
        texte = f"{role} : {essai} essayé à la place de {c.programme.profils[role]}, calcul complet avec la rigidité de ses assemblages"
        if neuf.abouti and neuf.masse < c.masse:
            neuf.etapes = [*c.etapes, *neuf.etapes]
            for i, e in enumerate(neuf.etapes, 1):
                e.numero = i
            neuf.duree += c.duree
            neuf.notes.append(texte + " ; retenu.")
            c = neuf
        else:
            c.duree += neuf.duree
            c.notes.append(texte + " ; il ne suffit pas.")
    return c


def _raidis(c: Conception) -> list[str]:
    """Rôles alourdis pour la raideur latérale après la prise en compte des assemblages semi-rigides.

    Le renfort est estimé avec la rigidité des assemblages du profilé précédent. Or un profilé plus haut a des assemblages plus raides : le renfort peut dépasser le besoin d'un cran."""
    semi = [i for i, e in enumerate(c.etapes) if "semi-rigide" in e.note]
    if not semi:
        return []
    r = [e.profils for e in c.etapes[semi[0]:] if "raideur latérale" in e.note]
    return [k for k in ("Arbalétriers", "Poteaux") if r and k in c.programme.profils and r[0].get(k) != c.programme.profils[k]]


def _cran_dessous(c: Conception, role: str, profils: dict, familles: dict) -> str | None:
    """Profilé de la même famille juste plus léger."""
    a = c.programme.profils[role]
    xs = sorted((k for k in profils if familles[k] == familles[a] and profils[k]["masse"]["valeur"] < profils[a]["masse"]["valeur"]), key=lambda k: profils[k]["masse"]["valeur"])
    return xs[-1] if xs else None


def _concevoir(p: Programme, profils, materiaux, familles_catalogue, avance=None, imposes: set[str] = frozenset(), assemblages: bool = True) -> Conception:
    t0, minimums, historique = time.monotonic(), {}, []
    q, c, arret = p, None, ""
    raideurs: dict[tuple[str, str], float] = {}
    reduits: set[str] = set()
    accord = True
    final = not assemblages  # les assemblages peuvent encore changer les profilés : le contrôle de toutes les barres sous toutes les combinaisons attend la solution retenue
    for tour in range(REPRISES):
        try:
            neuf = dimensionner(q, profils, materiaux, familles_catalogue, avance, imposes, minimums, reprise=tour > 0, stabilisation=c.stabilisation if c else None, raideurs=raideurs, final=final)
        except DonneesInvalides as e:
            if c is None:
                raise
            arret = f"reprise impossible : {str(e)[:1].lower()}{str(e)[1:].rstrip('.')}"
            break
        c = neuf
        historique += c.etapes
        if not assemblages:
            break
        a = c.attaches = att.concevoir(c.modele, c.resultat, c.programme, profils, materiaux, avance)
        c.modele.assemblages = a.modele.assemblages
        if not c.abouti:
            break
        besoin = {r: m for r, m in _retour(c, a, profils).items() if r not in imposes}
        if not besoin:
            if not p.rigidites:
                if c.finir():
                    break
                final, q = True, p.model_copy(update={"profils": c.programme.profils})
                continue
            neuves, reduits = _raideurs(c, profils, materiaux, reduits)
            accord = neuves.keys() == raideurs.keys() and all(abs(neuves[k] / raideurs[k] - 1) <= rg.ECART for k in neuves)
            if accord and c.finir() or tour + 1 == REPRISES:
                break
            final = final or accord
            raideurs = neuves
            historique[-1].note += f" ; repris avec la rigidité calculée de {len(neuves)} assemblage(s) semi-rigide(s)"
            q = p.model_copy(update={"profils": c.programme.profils})
            continue
        for r, m in besoin.items():
            for k, v in m.items():
                minimums.setdefault(r, {})[k] = max(v, minimums.get(r, {}).get(k, 0))
        if tour + 1 < REPRISES:
            historique[-1].note += " ; repris, assemblages à justifier : " + ", ".join(sorted(besoin))
            q = p.model_copy(update={"profils": c.programme.profils})
    if c.abouti and not c.finir():
        c.abouti = False
        c.notes.insert(0, "Contrôle final non satisfait : une barre dépasse la limite sous une combinaison que les tours de recherche n'avaient pas retenue pour elle.")
    c.finir = None
    c.etapes = historique
    for i, e in enumerate(historique, 1):
        e.numero = i
    if c.attaches:
        c.notes += c.attaches.notes
        if raideurs and accord:
            c.notes.append(f"Rigidité des assemblages calculée par la méthode des composants (EN 1993-1-8, 6.3) : {len(raideurs)} bouts de barre semi-rigides, pris comme tels dans l'analyse finale.")
        elif not accord:
            c.notes.insert(0, "La rigidité des assemblages et l'analyse ne s'accordent pas après plusieurs reprises : reprenez-les depuis l'écran « Assemblages ».")
        ko = [g for g in c.attaches.groupes if g[3].startswith(("Non satisfait", "Impossible"))]
        if ko:
            c.notes.insert(0, "Assemblages non justifiés : " + " ; ".join(g[0] for g in ko) + (f" ({arret})" if arret else "") + ". Prévoyez un jarret, un renfort, une autre famille ou une autre trame.")
            c.abouti = False
    c.notes.insert(0, AVERTISSEMENT)
    c.duree = time.monotonic() - t0
    return c


def bilan_interferences(m, profils) -> dict | None:
    """Pièces d'acier de la solution qui s'interpénètrent, comptées sur les solides exacts et groupées par nature. None : contrôle impossible sur ce poste."""
    try:
        from ..detail.pieces import modele_detail
        from ..detail.solides import interferences

        d = modele_detail(m, profils, soudures=False)
        r = interferences(d)
    except (ImportError, ErreurCharpente, RuntimeError):
        return None
    role = {b.id: b.groupe or b.nature or "Barre" for b in d.modele.barres}
    nom = {p.id: role.get(p.barre, "Barre") if p.genre == "Profilé" else f"{p.genre} ({role.get(p.barre, 'sans barre').lower()})" for p in d.pieces}
    g: dict[tuple, list] = {}
    for x in r:
        g.setdefault(tuple(sorted((nom[x.a], nom[x.b]))), []).append(x)
    return {"nombre": len(r), "groupes": [[" / ".join(k), len(v), round(v[0].volume / 1000, 2), v[0].a, v[0].b] for k, v in sorted(g.items(), key=lambda z: -len(z[1]))]}


def note_interferences(r: dict | None) -> str:
    if r is None:
        return "Interférences entre pièces : non contrôlées. Lancez « Maquette 3D > Chercher les interférences »."
    if not r["nombre"]:
        return "Interférences entre pièces, solides exacts, boulons compris, au-delà de 1 mm³ : aucune."
    return (f"{r['nombre']} couples de pièces s'interpénètrent (solides exacts, boulons compris, en cm³ au plus) : " + " ; ".join(f"{n} × {k} ({v:.1f})".replace(".", ",") for k, n, v, *_ in r["groupes"][:8])
            + (f" ; et {len(r['groupes']) - 8} autres natures" if len(r["groupes"]) > 8 else "") + ". Le calcul place les axes au même point : décalages, découpes et goussets sont à étudier avant tout plan de fabrication.")


def bilan_montage(m, profils) -> dict | None:
    """Défauts de montage de la solution (detail.montage), groupés par nature. None : contrôle impossible sur ce poste."""
    try:
        from ..detail.montage import controler
        from ..detail.pieces import modele_detail

        d = modele_detail(m, profils)
        r = controler(d)
    except (ImportError, ErreurCharpente, RuntimeError):
        return None
    g: dict[str, list] = {}
    for x in r:
        g.setdefault(x.genre, []).append(x)
    return {"boulons": sum(p.genre == "Boulon" for p in d.pieces), "nombre": len(r), "groupes": [[k, len(v), v[0].piece, v[0].voisine, v[0].detail] for k, v in sorted(g.items(), key=lambda z: -len(z[1]))]}


def note_montage(r: dict | None) -> str:
    if r is None:
        return "Jeux de montage : non contrôlés."
    if not r["nombre"]:
        return f"Jeux de montage, {r['boulons']} boulons : rondelles à plat, passage d'une douille de 1,5 fois le surplat, mise en place des vis, 5 mm au moins entre pièces sans lien. Aucun défaut ; l'outillage réel reste à confirmer."
    return f"{r['nombre']} défauts de montage : " + " ; ".join(f"{n} × {k} ({a}, près de {b} : {t})" for k, n, a, b, t in r["groupes"]) + ". À étudier avant tout plan de fabrication."


def compte_rendu(c: Conception, profils: dict | None = None) -> dict:
    """Ce qui accompagne la solution dans le projet et la note de calcul. `empreinte` dit si le modèle a changé depuis. profils : catalogue, pour compter les interférences."""
    r = bilan_interferences(c.modele, profils) if profils and c.modele.assemblages else None
    j = bilan_montage(c.modele, profils) if profils and c.modele.assemblages else None
    return _compte_rendu(c) | {"interferences": r, "montage": j, "notes": [*c.notes, note_interferences(r), note_montage(j)]} | ({"etat": "Incomplet"} if c.etat in (SATISFAIT, PARTIEL) and any(x is None or x["nombre"] for x in (r, j)) else {})


def _compte_rendu(c: Conception) -> dict:
    return {"version": __version__, "date": f"{datetime.now():%d/%m/%Y %H:%M}", "abouti": c.abouti, "etat": c.etat, "barres_incompletes": c.barres_incompletes, "combinaisons": c.combinaisons_etudiees, "masse": round(c.masse, 1),
            "criteres": [[x.nom, None if x.taux is None else round(float(x.taux), 4), x.detail] for x in c.criteres],
            "profils": [[r, c.programme.profils[r], round(c.masses[r], 1), None if t is None else round(float(t), 4), b, d] for r, (t, b, d) in c.taux.items()],
            "etapes": [[e.numero, round(e.masse), e.note] for e in c.etapes], "notes": list(c.notes), "empreinte": c.modele.empreinte_analyse()}


# ------------------------------------------------------------------------------------------ variantes


@dataclass
class Variante:
    nom: str
    programme: Programme
    conception: Conception | None = None
    erreur: str = ""
    mesures: dict[str, float | None] = field(default_factory=dict)
    avantages: list[str] = field(default_factory=list)
    inconvenients: list[str] = field(default_factory=list)


# code : (libellé, unité, décimales, sens : -1 le plus petit est préférable, 1 le plus grand)
MESURES = {
    "masse": ("Masse des profilés", "kg", 0, -1), "masse_m2": ("Masse par m² au sol", "kg/m²", 1, -1), "pieces": ("Barres", "", 0, -1), "profils": ("Profilés différents", "", 0, -1),
    "assemblages": ("Assemblages définis", "", 0, -1), "types": ("Dispositions d'assemblage", "", 0, -1), "boulons": ("Boulons", "", 0, -1), "encastres": ("Encastrements et continuités", "", 0, -1),
    "longue": ("Barre la plus longue", "m", 1, -1), "lourde": ("Barre la plus lourde", "kg", 0, -1), "taux": ("Taux de travail le plus élevé des barres", "", 2, -1),
    "deplacement": ("Déplacement en tête, part de la limite", "", 2, -1), "alpha": ("αcr le plus faible", "", 1, 1), "deversement": ("Taux de stabilité le plus élevé", "", 2, -1), "cout": ("Coût, avec vos prix", "", 0, -1),
}


def variantes_proposees(p: Programme) -> list[Variante]:
    """Programme de base et modifications courantes : trame, pied, famille de poteaux, ossature, nuance. À compléter ou à retirer librement."""
    r = [Variante("Projet de base", p)]

    def ajouter(nom, **k):
        q = p.model_copy(update={"profils": {}, **k})
        try:
            q.controler()
        except ErreurCharpente:
            return
        r.append(Variante(nom, q))

    ajouter(f"{p.portiques + 1} portiques", portiques=p.portiques + 1)
    if p.portiques > 3:
        ajouter(f"{p.portiques - 1} portiques", portiques=p.portiques - 1)
    ajouter("Pieds encastrés" if p.pied == "Articulation" else "Pieds articulés", pied="Encastrement" if p.pied == "Articulation" else "Articulation")
    ajouter("Fermes en treillis" if p.ossature == "portique" else "Portiques en profilés", ossature="treillis" if p.ossature == "portique" else "portique")
    ajouter("Acier S355" if p.acier != "S355" else "Acier S235", acier="S355" if p.acier != "S355" else "S235")
    ajouter("Poteaux en IPE", familles={**p.familles, "Poteaux": ["IPE"]})
    return r


def mesurer(v: Variante) -> None:
    c = v.conception
    p, m = c.programme, c.modele
    ass = m.assemblages
    boulons = 0
    for a in ass:
        k = a.cotes
        boulons += {"plat_ame": k.get("n1", 0) * k.get("n2", 1), "semelle": 2, "gousset": k.get("n", 0), "pied": k.get("tiges", 0), "platine_articulee": 2 * k.get("n1", 0)}.get(
            a.type, 2 * sum(k.get(f"r{i}", 0) > 0 for i in range(1, 7)) if a.type in ("encastrement", "continuite") else 0)
    L = {b.id: m.longueur(b) for b in m.barres}
    role = {b.id: b.groupe for b in m.barres}
    lin = {r: c.masses[r] / sum(L[i] for i in L if role[i] == r) for r in c.masses}
    stab = [z.taux for x in c.verification.values() for z in x.controles if z.taux is not None and (z.code.startswith("flambement") or z.code in ("deversement", "interaction_stabilite"))]
    v.mesures = {
        "masse": c.masse, "masse_m2": c.masse / (p.largeur * p.longueur), "pieces": len(m.barres), "profils": len({b.profil for b in m.barres}), "assemblages": len(ass) or None,
        "types": len(c.attaches.groupes) if c.attaches else None, "boulons": boulons or None, "encastres": sum(a.type in ("encastrement", "continuite") for a in ass) if ass else None,
        "longue": max(L.values()), "lourde": max(L[i] * lin[role[i]] for i in L), "taux": max((t[0] for t in c.taux.values() if t[0] is not None), default=None),
        "deplacement": max(x.taux for x in c.criteres if x.code.startswith("tete")), "alpha": min((_alpha(x) for x in c.criteres if x.code.startswith("alpha")), default=None),
        "deversement": max(stab, default=None),
        "cout": (c.masse * (p.prix.get("acier", 0) + p.prix.get("montage", 0)) + len(ass) * p.prix.get("assemblage", 0)) if p.prix.get("acier") else None}


def _alpha(x) -> float | None:
    seuil = float(x.detail.split("au moins ")[1].split(" ")[0])
    return seuil / x.taux if x.taux else float("inf")


def comparer(vs: list[Variante], profils, materiaux, familles_catalogue, avance=None, assemblages: bool = True) -> list[Variante]:
    """Conçoit chaque variante, puis dit en quoi chacune est meilleure ou moins bonne. Aucune n'est désignée : le choix revient à l'ingénieur."""
    for i, v in enumerate(vs, 1):
        suivre = (lambda n, t, x, v=v, i=i: avance(n, t, f"Variante {i} sur {len(vs)}, {v.nom} : {x}")) if avance else None
        try:
            v.conception = concevoir(v.programme, profils, materiaux, familles_catalogue, suivre, assemblages=assemblages)
            mesurer(v)
        except ErreurCharpente as e:
            v.erreur = str(e)
    commenter(vs)
    return vs


def commenter(vs: list[Variante]) -> None:
    bons = [v for v in vs if v.conception and v.conception.abouti]
    for v in vs:
        v.avantages, v.inconvenients = [], []
        if v.erreur:
            v.inconvenients.append("Conception impossible : " + v.erreur)
        elif not v.conception.abouti:
            v.inconvenients.append("Contrôles non satisfaits : à écarter en l'état.")
        if v.conception:  # ce que les chiffres ne disent pas
            p = v.conception.programme
            if p.pied == "Encastrement":
                v.inconvenients.append("Pieds encastrés : fondations chargées en moment, plus lourdes, non comptées ici")
            if p.ossature == "treillis":
                v.inconvenients.append("Fermes : beaucoup de soudures d'atelier, joint de membrure au faîtage et transport à étudier")
            if v.conception.attaches and v.conception.attaches.non_definis:
                v.inconvenients.append(f"{sum(map(len, v.conception.attaches.non_definis.values()))} bout(s) de barre sans assemblage calculé")
    if len(bons) < 2:
        return
    for k, (nom, unite, dec, sens) in MESURES.items():
        if k in ("masse_m2",):
            continue
        x = {id(v): v.mesures.get(k) for v in bons}
        if any(t is None for t in x.values()):
            continue
        vals = list(x.values())
        if max(vals) - min(vals) <= 0.03 * max(abs(max(vals)), 1e-9):
            continue
        for v in bons:
            t = x[id(v)]
            txt = f"{nom} : {'∞' if t == float('inf') else f'{t:.{dec}f}'.replace('.', ',')} {unite}".strip()
            if t == (max(vals) if sens > 0 else min(vals)):
                v.avantages.append(txt)
            elif t == (min(vals) if sens > 0 else max(vals)):
                v.inconvenients.append(txt)


__all__ = ["MESURES", "SATISFAIT", "Variante", "commenter", "comparer", "concevoir", "variantes_proposees"]
