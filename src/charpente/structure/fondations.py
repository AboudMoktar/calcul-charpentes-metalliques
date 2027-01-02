"""Fondations d'un modèle : réactions d'appui ramenées à la base, vérification sous chaque combinaison, proposition de dimensions."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..domaine.erreurs import DonneesInvalides, ErreurCharpente
from ..domaine.qualification import Controle, Qualification, etat_global, garder_le_pire, ordonner, qualifier
from ..normes import ec7_fondations as e7
from .maintiens_reels import controle_second_ordre, premier_ordre_insuffisant
from .modele import Fondation, ModeleStructure, Sol
from .resultats import ResultatAnalyse
from .verification import section_du_catalogue

RESERVES = (
    "Sol homogène sous la base et terrain horizontal. Butée du sol négligée. Le rapport géotechnique doit confirmer les valeurs saisies et la nature du sol sur au moins 1,5 fois la largeur.",
    "Répartition des pressions linéaire, base supposée rigide. Les fondations voisines sont supposées assez éloignées pour ne pas s'influencer.",
)


@dataclass
class VerificationFondation:
    id: str
    etat: str = "Impossible"
    taux: float | None = None
    controles: list[Controle] = field(default_factory=list)
    reserves: list[str] = field(default_factory=lambda: list(RESERVES))
    motif: str = ""
    beton: float = 0.0  # m³ par fondation
    acier: float = 0.0  # kg par fondation

    @property
    def qualification(self) -> Qualification:
        return qualifier(self.controles, "fondation", self.motif if self.etat == "Impossible" else "")

    @property
    def dominant(self) -> Controle | None:
        t = [c for c in self.controles if c.taux is not None]
        return max(t, key=lambda c: c.taux) if t else None


def terrain(x: Sol) -> e7.Terrain:
    return e7.Terrain(x.gamma, x.gamma_sat, x.phi, x.c, x.cu, x.delta, x.nappe, x.resistance, x.E, x.nu)


def _poteau(m: ModeleStructure, point: str):
    b = next((b for b in m.barres if point in (b.i, b.j)), None)
    if b is None:
        raise DonneesInvalides(f"{point} : aucune barre n'arrive à cet appui.")
    return b


def emprise(m: ModeleStructure, r: ResultatAnalyse | None, profils: dict, point: str) -> tuple[float, float]:
    """Encombrement du profilé du poteau selon X et Y globaux, en m."""
    from .analytique import axes_locaux

    b = _poteau(m, point)
    s = section_du_catalogue(b.profil, profils[b.profil])
    R = axes_locaux(m.point(b.i).xyz, m.point(b.j).xyz, b.angle)
    h, l = s.d.get("h", s.d.get("d", 0.0)), s.d.get("b", s.d.get("d", 0.0))  # noqa: E741
    return tuple(max(abs(R[2][k]) * h, abs(R[1][k]) * l) / 1e3 for k in (0, 1))


def platine(m: ModeleStructure, point: str) -> tuple[float, float] | None:
    """Platine du pied de poteau défini à cet appui, selon X et Y, en m."""
    from .analytique import axes_locaux

    for a in m.assemblages:
        if a.type != "pied":
            continue
        b = m.barre(a.barre)
        if (b.i if a.bout == "i" else b.j) == point and a.cotes.get("hp") and a.cotes.get("bp"):
            R = axes_locaux(m.point(b.i).xyz, m.point(b.j).xyz, b.angle)
            return tuple(max(abs(R[2][k]) * a.cotes["hp"], abs(R[1][k]) * a.cotes["bp"]) / 1e3 for k in (0, 1))
    return None


def _bords(m: ModeleStructure, f: Fondation, a) -> dict[str, float] | None:
    """Béton autour des tiges d'un pied posé sur f : distances aux bords et épaisseur, en mm, telles que l'ancrage les emploie."""
    from .analytique import axes_locaux

    b, c = m.barre(a.barre), a.cotes
    R = axes_locaux(m.point(b.i).xyz, m.point(b.j).xyz, b.angle)
    lx, ly = ((f.ax, f.ay) if f.hf else (f.Bx - 2 * abs(f.dx), f.By - 2 * abs(f.dy)))
    if min(abs(R[2][0]), abs(R[2][1])) > 0.02 or not c.get("tiges"):  # poteau tourné d'un angle quelconque
        return None
    dans, travers = (lx, ly) if abs(R[2][0]) > 0.5 else (ly, lx)
    ny = max(1, int(c["tiges"]) // 2) if c.get("entraxe") else int(c["tiges"])
    return {"cx": round((dans * 1e3 - c.get("entraxe", 0.0)) / 2, 1), "cy": round((travers * 1e3 - c.get("ecart", 0.0) * (ny - 1)) / 2, 1), "hb": round((f.h + f.hf) * 1e3, 1), "fck": f.fck}


def _pieds(m: ModeleStructure, f: Fondation):
    for a in m.assemblages:
        if a.type == "pied":
            b = m.barre(a.barre)
            if (b.i if a.bout == "i" else b.j) in f.points:
                yield a


def reporter_beton(m: ModeleStructure) -> int:
    """Donne aux ancrages des pieds de poteau le béton de leur fondation. Profondeur et tête des tiges restent celles de l'utilisateur. Rend le nombre de pieds modifiés."""
    n = 0
    for f in m.fondations:
        for a in _pieds(m, f):
            d = _bords(m, f, a)
            if d and min(d.values()) > 0 and any(abs(a.cotes.get(k, 0.0) - v) > 0.5 for k, v in d.items()):
                a.cotes = {**a.cotes, **d}
                n += 1
    return n


def charges(m: ModeleStructure, r: ResultatAnalyse, point: str, type_: str) -> list[e7.Charge]:
    """Action du poteau sur sa fondation : l'opposé de la réaction, sous chaque combinaison."""
    k = r.points.index(point)
    perm = sum((float(r.reactions[r.cas.index(c.id), k, 2]) for c in m.cas if c.nature == "Permanente" and c.id in r.cas), 0.0)
    sortie = []
    for s in r.sources(type_):
        R = r.reactions_noeuds(s)[k]
        v = np.where(np.abs(R) < 1e-6, 0.0, R)
        sortie.append(e7.Charge(f"{point}, {s}", float(v[2]), float(-v[0]), float(-v[1]), float(-v[3]), float(-v[4]), perm))
    return sortie


def semelle(f: Fondation, nu: tuple[float, float]) -> e7.Semelle:
    """Section de flexion : nu du fût, ou du profilé quand la platine pose sur la semelle."""
    nux, nuy = (f.ax, f.ay) if f.hf else (min(nu[0], f.ax), min(nu[1], f.ay))
    return e7.Semelle(f.Bx, f.By, f.h, f.D, f.ax, f.ay, nux, nuy, f.hf, f.dx, f.dy, f.fck, phix=f.phix, sx=f.sx, phiy=f.phiy, sy=f.sy, phixs=f.phixs, sxs=f.sxs, phiys=f.phiys, sys=f.sys, fyk=f.fyk, enrobage=f.enrobage, crochets=f.crochets, fut_n=f.fut_n, fut_phi=f.fut_phi, fut_cadre=f.fut_cadre, fut_esp=f.fut_esp)


def quantites(f: Fondation) -> tuple[float, float]:
    """(béton en m³, acier en kg), barres droites de rive à rive, sans recouvrement."""
    kg = 0.0
    for ph, esp, long, larg in ((f.phix, f.sx, f.Bx, f.By), (f.phiy, f.sy, f.By, f.Bx), (f.phixs, f.sxs, f.Bx, f.By), (f.phiys, f.sys, f.By, f.Bx)):
        if ph and esp:
            n = math.ceil((larg * 1e3 - 2 * f.enrobage) / esp) + 1
            kg += n * (long - 2 * f.enrobage / 1e3 + (2 * 15 * ph / 1e3 if f.crochets else 0)) * math.pi / 4 * ph**2 * 7.85e-3
    if f.hf and f.fut_n and f.fut_cadre and f.fut_esp:
        e = f.enrobage / 1e3
        kg += f.fut_n * (f.hf + f.h - e + 0.3) * math.pi / 4 * f.fut_phi**2 * 7.85e-3  # retour de 30 cm sur la nappe inférieure
        kg += (math.ceil(f.hf * 1e3 / f.fut_esp) + 1) * (2 * (f.ax + f.ay - 4 * e) + 0.2) * math.pi / 4 * f.fut_cadre**2 * 7.85e-3
    return f.Bx * f.By * f.h + f.ax * f.ay * f.hf, kg


def _sol(m: ModeleStructure, f: Fondation) -> Sol:
    x = next((s for s in m.sols if s.id == f.sol), None)
    if x is None:
        raise DonneesInvalides(f"{f.id} : choisissez le sol, décrit d'après le rapport géotechnique.")
    return x


def verifier_fondations(m: ModeleStructure, r: ResultatAnalyse, profils: dict, materiaux: dict) -> dict[str, VerificationFondation]:
    if not r.sources("ELU"):
        raise DonneesInvalides("Aucune combinaison ELU : la vérification des fondations a besoin de combinaisons.")
    sortie, appuis = {}, {a.point for a in m.appuis}
    souples = premier_ordre_insuffisant(m, r, profils, materiaux) if m.fondations else {}
    for f in m.fondations:
        x = sortie[f.id] = VerificationFondation(f.id)
        x.beton, x.acier = quantites(f)
        try:
            t, pires = terrain(_sol(m, f)), {}
            for a in _pieds(m, f):
                d = _bords(m, f, a)
                if d is None or any(abs(a.cotes.get(k, 0.0) - v) > 10 for k, v in d.items() if k != "fck") or abs(a.cotes.get("fck", 0.0) - f.fck) > 0.1:
                    garder_le_pire(pires, Controle("ancrage_beton", "Béton pris par l'ancrage du pied", "—", None, a.id, motif="le béton saisi dans l'assemblage de pied n'est pas celui de cette fondation"))
                hp, bp = a.cotes.get("hp", 0.0) / 1e3, a.cotes.get("bp", 0.0) / 1e3
                if hp > 0 and bp > 0:  # diffusion possible dans le béton réel (EN 1992-1-1, 6.7(3)) : √(Ac1/Ac0), côtés au plus triplés, hauteur au moins égale à l'élargissement
                    lx, ly, ha = (f.ax, f.ay, f.hf) if f.hf else (f.Bx - 2 * abs(f.dx), f.By - 2 * abs(f.dy), f.h)
                    grand, petit = max(hp, bp), min(hp, bp)
                    possible = math.sqrt(max(min(3 * grand, grand + ha, max(lx, ly)), grand) * max(min(3 * petit, petit + ha, min(lx, ly)), petit) / (grand * petit))
                    kj = min(3.0, max(1.0, a.cotes.get("kj", 1.0)))
                    if kj > possible + 0.01:
                        garder_le_pire(pires, Controle("diffusion", "Concentration du béton sous la platine du pied", "EN 1992-1-1, 6.7", None, a.id, motif=f"le pied compte kj = {kj:.2f}, et cette fondation n'en permet que {possible:.2f}. Reprenez kj dans l'assemblage de pied".replace(".", ",", 2)))
            for p in f.points:
                if p not in appuis:
                    raise DonneesInvalides(f"{p} n'est pas un appui.")
                pl = None if f.hf else platine(m, p)
                if pl and (pl[0] > f.ax + 1e-6 or pl[1] > f.ay + 1e-6 or pl[0] < f.ax - 0.01 or pl[1] < f.ay - 0.01):
                    garder_le_pire(pires, Controle("platine", "Platine du pied et aire chargée", "—", None, p, motif=f"la platine du pied mesure {pl[0] * 1e3:.0f} × {pl[1] * 1e3:.0f} mm, l'aire chargée {f.ax * 1e3:.0f} × {f.ay * 1e3:.0f} mm"))
                for c in e7.verifier(semelle(f, emprise(m, r, profils, p)), t, m.approche_sol, charges(m, r, p, "ELU"), charges(m, r, p, "ELS"), f.tassement, charges(m, r, p, "GEO") if m.approche_sol == "1" else None):
                    c.taux = None if c.taux is None else float(c.taux)
                    garder_le_pire(pires, c)
                Mz = max((abs(float(r.reactions_noeuds(q)[r.points.index(p)][5])) for q in r.sources("ELU")), default=0.0)
                seuil = max(1.0, 0.01 * max((abs(float(r.reactions_noeuds(q)[r.points.index(p)][2])) for q in r.sources("ELU")), default=0.0) * min(f.Bx, f.By))  # kN.m
                if Mz > 0.1:
                    garder_le_pire(pires, Controle("torsion", "Moment autour de l'axe vertical", "—", None, p, motif=f"l'appui reprend un moment de torsion de {Mz:.1f} kN.m, que ni le glissement ni le béton de la semelle ne comptent".replace(".", ",", 1)) if Mz > seuil else
                                   Controle("torsion", "Moment autour de l'axe vertical", "—", None, p, sans_objet="moment de torsion inférieur à 1 kN.m, ou à 1 % de N·B : négligé"))
            if vus := [souples[b.id] for b in m.barres if b.id in souples and {b.i, b.j} & set(f.points)]:
                garder_le_pire(pires, controle_second_ordre(*min(vus)))
            x.controles = ordonner(pires.values())
            x.taux = max((c.taux for c in x.controles if c.taux is not None), default=None)
            x.etat = etat_global(x.controles)
            x.reserves = [e7.APPROCHES[m.approche_sol].nom + ", valeurs recommandées de l'annexe A : à confirmer avec l'annexe nationale.", *RESERVES]
        except KeyError as e:
            x.motif = f"Donnée absente : {e.args[0]}."
        except ErreurCharpente as e:
            x.motif = str(e)
    return sortie


NAPPES = [(d, s) for s in (200, 150, 125, 100) for d in (10, 12, 14, 16, 20, 25)]


def proposer(m: ModeleStructure, r: ResultatAnalyse, profils: dict, f: Fondation, carree: bool = False, pas: float = 0.1, maximum: float = 6.0) -> Fondation:
    """Plus petite semelle admise pour tous les appuis de f, avec son sol, sa profondeur, ses matériaux et son fût. Seuls les contrôles que le sol saisi permet sont exigés.

    La largeur croît jusqu'à ce que le sol suffise ; l'épaisseur, jusqu'à ce que le béton suffise ; puis vient la plus légère nappe."""
    t = terrain(_sol(m, f))
    lots = [(emprise(m, r, profils, p), charges(m, r, p, "ELU"), charges(m, r, p, "ELS")) for p in f.points]
    ap = e7.APPROCHES[m.approche_sol]
    if m.approche_sol == "1" and not r.sources("GEO"):
        raise DonneesInvalides("L'approche 1 demande aussi les combinaisons du jeu C (type GEO) : régénérez les combinaisons EN 1990.")
    seconds = [c for p in f.points for c in charges(m, r, p, "GEO")] if m.approche_sol == "1" else []

    def sol_ok(g: Fondation) -> bool:
        for point, (nu, elu, els) in zip(f.points, lots, strict=True):
            s = semelle(g, nu)
            W, U = s.poids_beton() + (s.poids_terre(t) or 0.0), s.poussee_eau(t)
            for c, jeu in [*((c, ap) for c in elu), *((c, e7.A1C2) for c in seconds if c.nom.split(",")[0] == point)]:
                for z in e7._sol(s, t, jeu, c, W, U):
                    if z.code.startswith("portance") and z.etat == "non_traite":
                        raise DonneesInvalides(f"{f.sol} : {z.motif}.")
                    if (z.taux or 0) > 1 or z.code == "excentricite" and z.taux is None:
                        return False
            if any((e7.tassement(s, t, c, W, U, g.tassement).taux or 0) > 1 for c in els):
                return False
        return True

    def beton(g: Fondation) -> set[str]:
        """Codes des contrôles du béton non satisfaits."""
        ko = set()
        for nu, elu, _ in lots:
            s = semelle(g, nu)
            terre = s.poids_terre(t) or 0.0
            for c in elu:
                ko |= {z.code for z in e7._beton(s, c, s.poids_beton() + terre, s.poussee_eau(t), terre) if (z.taux or 0) > 1}
            ko |= {z.code for z in e7._dispositions(s) if (z.taux or 0) > 1}
        return ko

    # direction la plus sollicitée : la semelle s'allonge dans ce sens
    H = max(1e-9, max(abs(c.Hx) * (f.h + f.hf) + abs(c.My) for _, elu, _ in lots for c in elu)), max(1e-9, max(abs(c.Hy) * (f.h + f.hf) + abs(c.Mx) for _, elu, _ in lots for c in elu))
    rapport = 1.0 if carree or max(H) < 3 * min(H) else 1.4
    mini = max(0.3, math.ceil((max(f.ax, f.ay) + 0.1) / 0.1 - 1e-9) * 0.1)
    B = mini
    while B <= maximum + 1e-9:
        L = min(maximum, math.ceil(B * rapport / 0.1 - 1e-9) * 0.1)
        Bx, By = (L, B) if H[0] >= H[1] else (B, L)
        deb = max((Bx - f.ax) / 2, (By - f.ay) / 2)
        h = min(max(0.30, math.ceil(deb / 2 / 0.05 - 1e-9) * 0.05), 2.0)
        g = f.model_copy(update={"Bx": round(Bx, 3), "By": round(By, 3), "h": round(h, 3), "D": max(f.D, round(h, 3))})
        if sol_ok(g):
            break
        B = round(B + pas, 3)
    else:
        raise DonneesInvalides(f"{f.id} : aucune semelle de {maximum:g} m au plus ne convient à ce sol et à ces efforts. Approfondissez, ajoutez du poids, reprenez les poussées par une longrine ou changez de type de fondation.")
    g = _ferrer_fut(g, lots) if g.hf else g
    for _ in range(40):
        for i, (d, s) in enumerate(sorted(NAPPES, key=lambda x: x[0] ** 2 / x[1])):
            g = g.model_copy(update={"phix": d, "sx": float(s), "phiy": d, "sy": float(s), "crochets": False})
            ko = beton(g)
            if ko and all(k.startswith("ancrage_barres") for k in ko):
                g = g.model_copy(update={"crochets": True})
                ko = beton(g)
            haut = {k for k in ko if k.startswith("flexion_sup")}
            if haut:
                for d2, s2 in sorted(NAPPES, key=lambda x: x[0] ** 2 / x[1]):
                    g = g.model_copy(update={"phixs": d2, "sxs": float(s2), "phiys": d2, "sys": float(s2)})
                    if not {k for k in beton(g) if k.startswith("flexion_sup")}:
                        break
                ko -= haut
            if not ko:
                return g
            if any(k.startswith(("tranchant", "poinconnement")) for k in ko) and i > 6:
                break  # plus d'épaisseur plutôt que plus d'acier
        g = g.model_copy(update={"h": round(g.h + 0.05, 3), "D": max(f.D, round(g.h + 0.05, 3)), "phixs": 0, "phiys": 0, "sxs": 0.0, "sys": 0.0})
        if g.h > 3:
            break
    raise DonneesInvalides(f"{f.id} : le béton de la semelle ne peut pas être justifié jusqu'à 3 m d'épaisseur.")


def _ferrer_fut(g: Fondation, lots) -> Fondation:
    """Plus légère armature du fût admise, à dimensions données."""
    cas = sorted(((n, d) for n in (4, 8, 12, 16) for d in (12, 14, 16, 20, 25)), key=lambda x: x[0] * x[1] ** 2)
    for n, d in cas:
        if (min(g.ax, g.ay) * 1e3 - 2 * g.enrobage) / (n // 4) < max(50, 2.5 * d) or n * math.pi / 4 * d**2 > 0.04 * g.ax * g.ay * 1e6:
            continue  # barres trop serrées, ou plus de 4 % d'acier (9.5.2(3))
        for cadre, e in ((8, 200), (8, 150), (10, 150), (10, 100), (12, 100)):
            if e > min(20 * d, min(g.ax, g.ay) * 1e3, 400):
                continue
            x = g.model_copy(update={"fut_n": n, "fut_phi": d, "fut_cadre": cadre, "fut_esp": float(e)})
            if all((z.taux or 0) <= 1 for nu, elu, _ in lots for c in elu for z in e7._fut(semelle(x, nu), c)):
                return x
    raise DonneesInvalides(f"{g.id} : le fût de {g.ax * 1e3:.0f} × {g.ay * 1e3:.0f} mm est trop petit pour ces efforts.")


def regrouper(m: ModeleStructure, modele: Fondation, profils: dict, marge: float = 0.10) -> list[Fondation]:
    """Un type de fondation par famille d'appuis : même rôle et même profilé de poteau. Le fût, ou l'aire chargée, enveloppe la platine définie à ces appuis."""
    from .modele import Barre

    groupes: dict[tuple, list[str]] = {}
    for a in m.appuis:
        b: Barre = _poteau(m, a.point)
        groupes.setdefault((b.groupe or b.nature, b.profil, b.angle % 180), []).append(a.point)
    sortie = []
    for i, pts in enumerate(groupes.values(), 1):
        pl = [platine(m, p) for p in pts]
        if any(x is None for x in pl):
            pl = [emprise(m, None, profils, p) for p in pts]
            marge_ = marge + 0.05
        else:
            marge_ = marge if modele.hf else 0.0
        cote = [max(x[k] for x in pl) + 2 * marge_ for k in (0, 1)]
        if modele.hf:
            cote = [max(0.30, math.ceil(c / 0.05 - 1e-9) * 0.05) for c in cote]
        ax, ay = (round(c, 3) for c in cote)
        sortie.append(modele.model_copy(update={"id": f"F{i}", "points": pts, "ax": ax, "ay": ay, "Bx": max(modele.Bx, ax), "By": max(modele.By, ay)}, deep=True))
    return sortie


def bilan(v: dict[str, VerificationFondation], m: ModeleStructure) -> list[str]:
    n = {f.id: len(f.points) for f in m.fondations}
    r = [f"{sum(n.get(i, 0) for i, x in v.items() if x.etat == e)} appui(s) : {t}" for e, t in (("Non satisfait", "fondation NON SATISFAITE"), ("Impossible", "vérification impossible"), ("Incomplet", "fondation incomplètement vérifiée"), ("Contrôles satisfaits", "contrôles programmés satisfaits")) if any(x.etat == e for x in v.values())]
    sans = {a.point for a in m.appuis} - set(m.appuis_fondes)
    if sans:
        r.append(f"{len(sans)} appui(s) sans fondation définie")
    b, a = sum(x.beton * n.get(i, 0) for i, x in v.items()), sum(x.acier * n.get(i, 0) for i, x in v.items())
    r.append(f"Béton {b:.1f} m³, acier {a:.0f} kg, sans perte ni recouvrement".replace(".", ",", 1))
    return r


def elargir_fut(m: ModeleStructure, r: ResultatAnalyse, profils: dict, materiaux: dict, f: Fondation, pas: float = 0.10, maximum: float = 1.60) -> tuple[Fondation, str]:
    """Plus petit fût autour duquel l'ancrage des pieds portés est justifié, à partir des cotes de f. Sans fût, ou si la profondeur et la tête des tiges sont inconnues, f est rendu tel quel.

    Rend aussi un message si aucun fût ne suffit : l'ancrage demande alors une armature, que le logiciel ne calcule pas."""
    from .assemblages import verifier_assemblages

    if not f.hf or not any(a.cotes.get("hef") and a.cotes.get("dh") for a in _pieds(m, f)):
        return f, ""
    g = f
    while True:
        n = m.model_copy(update={"fondations": [g], "assemblages": [a.model_copy(deep=True) for a in _pieds(m, f)]})
        reporter_beton(n)
        ko = {c.libelle for x in verifier_assemblages(n, r, profils, materiaux).values() for c in x.controles if c.taux is not None and c.taux > 1 and c.code.startswith("ancrage_") and c.code != "ancrage_acier"}
        if not ko:
            return g, ""
        if max(g.ax, g.ay) + pas > maximum + 1e-9:
            return f, f"{f.id} : aucun fût de {maximum:g} m au plus ne justifie l'ancrage des tiges ({', '.join(sorted(ko))}). Approfondissez-les, ajoutez-en, supprimez le fût, ou prévoyez une armature d'ancrage, que le logiciel ne calcule pas."
        g = g.model_copy(update={"ax": round(g.ax + pas, 3), "ay": round(g.ay + pas, 3), "Bx": max(g.Bx, round(g.ax + pas, 3)), "By": max(g.By, round(g.ay + pas, 3))})
