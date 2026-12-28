"""Campagne de performances : ossatures industrielles à plusieurs niveaux, de 1 000 à 50 000 barres, chaque phase chronométrée à part, dans un processus neuf pour chaque taille.

    python outils/validation/performances.py 1000 5000 10000 25000 50000 [--sortie resultats.json] [--phases resolution,second,...]

L'ossature est régulière : nefs dans les deux directions, poteaux par niveau, poutres encastrées selon X, articulées selon Y, solives articulées, palées de stabilité en façade.
C'est une charge de travail, non un projet : ses profils ne sont pas optimisés. Une taille n'est annoncée « tenue » que si toutes ses phases aboutissent et si l'équilibre est vérifié."""

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RACINE = Path(__file__).parents[2]
sys.path.insert(0, str(RACINE / "src"))


def catalogues():
    from charpente.sections import bibliotheque as bib

    return {x["cle"]: x["caracteristiques"] for x in bib.lignes()}, {(x.get("cle") or x["designation"].replace(" ", "")): x["caracteristiques"] for x in bib.lignes_aciers()}


def ossature(cible: int, combinaisons: int = 12):
    """Bâtiment industriel d'environ `cible` barres."""
    from charpente.structure.modele import Appui, Barre, CasCharge, ChargeBarre, Combinaison, ModeleStructure, Point

    def compte(nx, ny, nz):
        return nz * ((nx + 1) * (ny + 1) + nx * (ny + 1) + ny * (nx + 1) + nx * ny + 2 * ((nx + 3) // 4) + (nx + 1) * ((ny + 3) // 4))

    nz = max(3, round((cible / 40) ** (1 / 3)))
    nx = ny = 3
    while compte(nx, ny, nz) < cible:
        if nx <= 1.5 * ny:
            nx += 1
        else:
            ny += 1
    A, B, H = 6.0, 7.5, 4.0
    n = lambda i, j, k: f"N{i}.{j}.{k}"  # noqa: E731
    pts = {n(i, j, k): Point(id=n(i, j, k), x=i * A, y=j * B, z=k * H) for i in range(nx + 1) for j in range(ny + 1) for k in range(nz + 1)}
    barres, charges, art = [], [], ["My", "Mz"]

    def barre(ident, i, j, profil, nature, groupe, ri=(), rj=(), **k):
        barres.append(Barre(id=ident, i=i, j=j, profil=profil, materiau="S355", nature=nature, groupe=groupe, relache_i=list(ri), relache_j=list(rj), **k))

    for k in range(nz):
        poteau = "HEB300" if k < nz / 3 else "HEB260" if k < 2 * nz / 3 else "HEB220"
        for i in range(nx + 1):
            for j in range(ny + 1):
                barre(f"PO{i}.{j}.{k + 1}", n(i, j, k), n(i, j, k + 1), poteau, "Poteau", f"Niveau{k + 1}")
        for j in range(ny + 1):
            for i in range(nx):
                ident = f"PX{i}.{j}.{k + 1}"
                barre(ident, n(i, j, k + 1), n(i + 1, j, k + 1), "IPE400", "Poutre", f"Niveau{k + 1}")
                l = B / 4 if j in (0, ny) else B / 2  # noqa: E741
                charges += [ChargeBarre(cas="G", barre=ident, direction="z", q1=-3.0 * l), ChargeBarre(cas="Q", barre=ident, direction="z", q1=-4.0 * l)]
        for i in range(nx + 1):
            for j in range(ny):
                ident = f"PY{i}.{j}.{k + 1}"
                barre(ident, n(i, j, k + 1), n(i, j + 1, k + 1), "IPE300", "Poutre", f"Niveau{k + 1}", art, art)
                charges += [ChargeBarre(cas="G", barre=ident, direction="z", q1=-1.5), ChargeBarre(cas="Q", barre=ident, direction="z", q1=-2.0)]
                if i in (0, nx):
                    charges.append(ChargeBarre(cas="WX", barre=ident, direction="x", q1=0.8 * H if i == 0 else 0.5 * H))
        for i in range(nx):  # solives de milieu de travée, posées sur les poutres X : elles y créent un point intermédiaire
            for j in range(ny + 1):
                pts[f"M{i}.{j}.{k + 1}"] = Point(id=f"M{i}.{j}.{k + 1}", x=(i + 0.5) * A, y=j * B, z=(k + 1) * H)
            for j in range(ny):
                barre(f"SO{i}.{j}.{k + 1}", f"M{i}.{j}.{k + 1}", f"M{i}.{j + 1}.{k + 1}", "IPE240", "Solive", f"Niveau{k + 1}", art, art)
        for j in (0, ny):
            for i in range(0, nx, 4):
                barre(f"CX{i}.{j}.{k + 1}", n(i, j, k), n(i + 1, j, k + 1), "SHS120X120X5H", "Contreventement", f"Niveau{k + 1}", art, art)
        for i in range(nx + 1):  # chaque file est tenue selon Y : les poutres Y sont articulées
            for j in range(0, ny, 4):
                barre(f"CY{i}.{j}.{k + 1}", n(i, j, k), n(i, j + 1, k + 1), "SHS120X120X5H", "Contreventement", f"Niveau{k + 1}", art, art)
        for i in range(nx):
            charges.append(ChargeBarre(cas="WY", barre=f"PX{i}.0.{k + 1}", direction="y", q1=0.8 * H))
            charges.append(ChargeBarre(cas="WY", barre=f"PX{i}.{ny}.{k + 1}", direction="y", q1=0.5 * H))
    combis = []
    for x, (g, q, wx, wy) in enumerate([(1.35, 1.5, 0, 0), (1.35, 1.5, 0.9, 0), (1.35, 1.5, -0.9, 0), (1.35, 1.5, 0, 0.9), (1.35, 1.5, 0, -0.9), (1.35, 1.05, 1.5, 0), (1.35, 1.05, 0, 1.5), (1, 0, 1.5, 0), (1, 0, -1.5, 0), (1, 0, 0, 1.5)][:max(1, combinaisons - 2)]):
        combis.append(Combinaison(id=f"ELU{x + 1}", type="ELU", facteurs={k: v for k, v in (("G", g), ("Q", q), ("WX", wx), ("WY", wy)) if v}, origine="Campagne de performances"))
    combis += [Combinaison(id="ELS1", type="ELS", facteurs={"G": 1, "Q": 1}, origine="Campagne de performances"), Combinaison(id="ELS2", type="ELS", facteurs={"G": 1, "WX": 1}, origine="Campagne de performances")]
    return ModeleStructure(type_analyse="espace", points=list(pts.values()), barres=barres,
                           appuis=[Appui(point=n(i, j, 0), bloques=["dx", "dy", "dz", "rx", "ry", "rz"]) for i in range(nx + 1) for j in range(ny + 1)],
                           cas=[CasCharge(id="G", nature="Permanente", poids_propre=True), CasCharge(id="Q", nature="Exploitation"), CasCharge(id="WX", nature="Vent"), CasCharge(id="WY", nature="Vent")],
                           charges_barres=charges, combinaisons=combis)


PHASES = ("modele", "controle", "construction", "resolution", "critique", "enveloppes", "fleches", "barres")
SECOND = ("second",)
ASSEMBLAGES = ("assemblages",)
PROJET = ("enregistrement", "analyse_projet", "relecture", "ecran", "resultats_ecran", "image_mouvement", "image_moment", "image_enveloppe", "tri_tableau", "recherche", "maquette", "ifc", "relecture_ifc")


def memoire_maximale() -> float:
    """Mémoire maximale du processus depuis son départ, en Mo."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Compteurs(ctypes.Structure):
            _fields_ = [("taille", wintypes.DWORD), ("defauts", wintypes.DWORD), *((n, ctypes.c_size_t) for n in ("maximum", "actuelle", "a", "b", "c", "d", "page", "page_max"))]

        c = Compteurs(taille=ctypes.sizeof(Compteurs))
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Compteurs), wintypes.DWORD]
        if not k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(c), c.taille):
            raise ctypes.WinError(ctypes.get_last_error())
        return c.maximum / 2**20
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def _chronometre(cible: int, phases, r: dict):
    memoire = memoire_maximale

    def mesure(nom, f):
        if nom not in phases:
            return None
        t = time.perf_counter()
        try:
            x = f()
        except Exception as e:  # noqa: BLE001 — un échec est un résultat de la campagne
            r["phases"][nom] = {"s": round(time.perf_counter() - t, 2), "echec": f"{type(e).__name__} : {str(e)[:300]}", "Mo": round(memoire())}
            print(cible, nom, r["phases"][nom], flush=True)
            return None
        r["phases"][nom] = {"s": round(time.perf_counter() - t, 2), "Mo": round(memoire())}
        print(cible, nom, r["phases"][nom], flush=True)
        return x

    return mesure, memoire


def second_ordre(cible: int, phases: list[str]) -> dict:
    """Une combinaison au second ordre, dans son propre processus : la phase la plus gourmande. Elle n'est pas lancée si la mémoire libre ne suffit pas, et le résultat le dit."""
    import numpy as np

    r: dict = {"cible": cible, "phases": {}}
    mesure, memoire = _chronometre(cible, phases, r)
    from charpente import parallele
    from charpente.structure import analytique, nonlineaire, resultats

    P, M = catalogues()
    m = ossature(cible)
    f = np.array([m.combinaisons[1].facteurs.get(c.id, 0.0) for c in m.cas])
    a = analytique.construire(m, P, M, nonlineaire.DIVISIONS)
    r["ddl_second"] = int((~a.bloque).sum())
    besoin, libre = resultats._memoire_second(r["ddl_second"]), parallele.memoire_disponible()
    if libre is not None and besoin > libre:
        r["non_mesure"] = f"second ordre : environ {besoin / 1000:.0f} Go nécessaires, {libre / 1000:.1f} Go libres"
        return r
    e = mesure("second", lambda: nonlineaire.combinaison(a, f, True, set()))
    if e is not None:
        r |= {"iterations_second": e.iterations, "equilibre_second": e.equilibre}
    r["Mo_max"] = round(memoire())
    return r


def assemblages(cible: int, phases: list[str]) -> dict:
    """Trois familles : plats d'âme des solives, encastrements des poutres X, pieds. Cotes de départ, non dimensionnées : la durée compte, non les taux."""
    r: dict = {"cible": cible, "phases": {}}
    mesure, memoire = _chronometre(cible, phases, r)
    from charpente.structure import assemblages as sa
    from charpente.structure import resultats
    from charpente.structure.modele import Assemblage
    from charpente.structure.verification import section_du_catalogue

    P, M = catalogues()
    m = ossature(cible)
    sec = {b.profil: section_du_catalogue(b.profil, P[b.profil]) for b in m.barres}
    poutre = {c: b.id for b in m.barres if b.id.startswith("PX") for c in [b.id[2:]]}
    poteau = {b.j: b for b in m.barres if b.nature == "Poteau"}
    liste = []
    for b in m.barres:
        for bout, p in (("i", b.i), ("j", b.j)):
            if b.nature == "Solive":
                sup, genre, d = poutre[p[1:]], "plat_ame", 16
            elif b.id.startswith("PX"):
                sup, genre, d = poteau[p].id, "encastrement", 20
            elif b.nature == "Poteau" and bout == "i" and p.endswith(".0"):
                sup, genre, d = "", "pied", 20
            else:
                continue
            s = sec[m.barre(sup).profil] if sup else None
            liste.append(Assemblage(id=f"{genre}-{b.id}-{bout}", type=genre, barre=b.id, bout=bout, support=sup, diametre=d, cotes=sa.proposer(genre, sec[b.profil], s, d)))
    m.assemblages = liste
    res = resultats.analyser(m, P, M)
    v = mesure("assemblages", lambda: sa.verifier_assemblages(m, res, P, M))
    r["assemblages"] = {g: sum(x.type == g for x in liste) for g in ("plat_ame", "encastrement", "pied")}
    if v:
        r["etats"] = {e: sum(x.etat == e for x in v.values()) for e in {x.etat for x in v.values()}}
    r["Mo_max"] = round(memoire())
    return r


def une_taille(cible: int, phases: list[str]) -> dict:
    """Calcul seul."""
    import numpy as np

    r: dict = {"cible": cible, "phases": {}}
    mesure, memoire = _chronometre(cible, phases, r)
    from charpente.structure import analytique, nonlineaire, resultats, solveur

    P, M = catalogues()
    m = mesure("modele", lambda: ossature(cible)) or ossature(cible)
    r |= {"barres": len(m.barres), "points": len(m.points), "appuis": len(m.appuis), "charges": len(m.charges_barres), "cas": len(m.cas), "combinaisons": len(m.combinaisons)}
    mesure("controle", lambda: analytique.controler(m, P, M))
    a = mesure("construction", lambda: analytique.construire(m, P, M))
    if a is not None:
        r["ddl"] = int((~a.bloque).sum())
    s = mesure("resolution", lambda: solveur.resoudre(a))
    if s is not None:
        r |= {"residu": s.residu, "equilibre": s.equilibre, "rcond": s.rcond}
    if "critique" in phases and s is not None:
        f = np.array([m.combinaisons[0].facteurs.get(c.id, 0.0) for c in m.cas])
        e = np.tensordot(f, s.extremites, 1)
        c = mesure("critique", lambda: nonlineaire.charge_critique(a, (e[:, 6] - e[:, 0]) / 2))
        r["alpha_cr"] = float(c[0][0]) if c else None
    a = s = None  # la mémoire de la première résolution est rendue avant la suite
    res = resultats.analyser(m, P, M)
    mesure("enveloppes", lambda: res.enveloppes(res.sources("ELU")))
    mesure("fleches", lambda: res.fleches_groupees(list(res._t), res.sources("ELS")))
    v = mesure("barres", lambda: __import__("charpente.structure.verification", fromlist=["x"]).verifier_modele(m, res, P, M))
    if v:
        r["etats"] = {e: sum(x.etat == e for x in v.values()) for e in {x.etat for x in v.values()}}
    r["Mo_max"] = round(memoire())
    return r


def un_projet(cible: int, phases: list[str]) -> dict:
    """Le même modèle dans un projet : base de données, écran Structure (dessiné hors écran par Qt), maquette et IFC."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    r: dict = {"cible": cible, "phases": {}}
    mesure, memoire = _chronometre(cible, phases, r)
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from charpente.donnees.catalogues import ApercuImport
    from charpente.interface import composants
    from charpente.interface.fenetre import Fenetre
    from charpente.noyau import Noyau
    from charpente.paths import Emplacements
    from charpente.sections import bibliotheque as bib

    app = QApplication([])
    composants.boite = lambda parent, icone, titre, texte: print("MESSAGE", titre, texte[:300], flush=True)
    m = ossature(cible)
    with tempfile.TemporaryDirectory() as td:
        k = Noyau(Emplacements(Path(td) / "d"), sauvegarde_auto=False)
        k.catalogues.importer("profil", ApercuImport(bib.lignes()), bib.SOURCE)
        k.catalogues.importer("materiau", ApercuImport(bib.lignes_aciers()), bib.SOURCE_ACIERS)
        p = k.projets.creer(reference="PERF", designation="Campagne de performances")
        pid = p if isinstance(p, str) else p.id
        mesure("enregistrement", lambda: k.structure.enregistrer(pid, m))
        x = mesure("analyse_projet", lambda: k.structure.analyser(pid))
        if x is None:
            return r
        r["base_Mo"] = round(sum(f.stat().st_size for f in Path(td).rglob("*") if f.is_file()) / 1e6, 1)
        avant = x.enveloppes(x.sources("ELU")[:1])
        k.structure._cache = None

        def relire():
            y = k.structure.derniere(pid)[1]
            assert y.enveloppes(y.sources("ELU")[:1]) == avant and k.structure.charger(pid).empreinte() == m.empreinte()

        mesure("relecture", relire)
        f = Fenetre(k)
        f.resize(1600, 950)
        f.show()

        def attendre():
            while composants.Tache._vivantes:
                app.processEvents()
                time.sleep(0.005)
            app.processEvents()

        s = f.page("Structure")
        mesure("ecran", lambda: (f.ouvrir_projet(pid), attendre()))
        mesure("resultats_ecran", lambda: (s.onglets.setCurrentIndex(5), attendre(), s.t["resultats"].modele.rowCount() == len(m.barres) or 1 / 0))
        v = s.vue
        v.grab()
        v._mouvement = True
        mesure("image_mouvement", v.grab)
        v._mouvement = False
        c = x.sources("ELU")[0]
        mesure("image_moment", lambda: (v.montrer_resultat(s.resultat, c, "My"), v.grab()))
        mesure("image_enveloppe", lambda: (v.montrer_resultat(s.resultat, "≡ELU", "My"), v.grab()))
        mesure("tri_tableau", lambda: (s.t["resultats"].sortByColumn(6, Qt.SortOrder.DescendingOrder), app.processEvents()))
        mesure("recherche", lambda: (s.t["resultats"].filtre.definir("po1."), app.processEvents()))
        f.close()
        if {"maquette", "ifc"} & set(phases):
            from charpente.detail import ifc
            from charpente.detail.pieces import modele_detail

            P, _ = catalogues()
            d = mesure("maquette", lambda: modele_detail(m, P))
            if d is not None:
                r["pieces"] = len(d.pieces)
                if mesure("ifc", lambda: ifc.exporter(d, m, Path(td) / "a.ifc", "PERF", "PERF") or True):
                    r["ifc_Mo"] = round((Path(td) / "a.ifc").stat().st_size / 1e6, 1)
                    mesure("relecture_ifc", lambda: len(ifc.lire(Path(td) / "a.ifc")[0]) == len(m.barres) or 1 / 0)
    r["Mo_max"] = round(memoire())
    return r


def machine() -> dict:
    import numpy
    import scipy

    cpu = next((x.split(":")[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines() if x.startswith("model name")), platform.processor()) if Path("/proc/cpuinfo").exists() else platform.processor()
    mem = next((round(int(x.split()[1]) / 1048576, 1) for x in Path("/proc/meminfo").read_text().splitlines() if x.startswith("MemTotal")), None) if Path("/proc/meminfo").exists() else None
    from charpente import parallele

    libre = parallele.memoire_disponible()
    return {"processeur": cpu, "coeurs": os.cpu_count(), "memoire_Go": mem, "memoire_libre_Go": round(libre / 1024, 1) if libre else None, "systeme": platform.platform(), "python": platform.python_version(), "numpy": numpy.__version__, "scipy": scipy.__version__, "virtuelle": True if " hypervisor" in (Path("/proc/cpuinfo").read_text() if Path("/proc/cpuinfo").exists() else "") else "à préciser"}


if __name__ == "__main__":
    q = argparse.ArgumentParser()
    q.add_argument("tailles", nargs="+", type=int)
    q.add_argument("--sortie", type=Path)
    q.add_argument("--phases", default=",".join([*PHASES, *SECOND, *ASSEMBLAGES, *PROJET]))
    q.add_argument("--fils", choices=["calcul", "second", "assemblages", "projet"])
    o = q.parse_args()
    if o.fils:
        print("RESULTAT " + json.dumps({"calcul": une_taille, "second": second_ordre, "assemblages": assemblages, "projet": un_projet}[o.fils](o.tailles[0], o.phases.split(","))))
        sys.exit()
    tout = {"machine": machine(), "resultats": []}
    for n in o.tailles:
        for partie, noms in (("calcul", PHASES), ("second", SECOND), ("assemblages", ASSEMBLAGES), ("projet", PROJET)):
            if not set(noms) & set(o.phases.split(",")):
                continue
            p = subprocess.run([sys.executable, __file__, str(n), "--phases", o.phases, "--fils", partie], capture_output=True, encoding="utf-8", errors="replace", check=False, env={**os.environ, "PYTHONUTF8": "1"})
            ligne = next((x for x in p.stdout.splitlines() if x.startswith("RESULTAT ")), None)
            tout["resultats"].append({"partie": partie, **(json.loads(ligne[9:]) if ligne else {"cible": n, "echec": f"processus arrêté, code {p.returncode}", "journal": p.stdout[-1500:] + p.stderr[-800:]})})
            print(json.dumps(tout["resultats"][-1], ensure_ascii=False), flush=True)
            if o.sortie:
                o.sortie.write_text(json.dumps(tout, ensure_ascii=False, indent=1), encoding="utf-8")
