"""Contrôle automatique d'une installation : « CalculCharpentes.exe --essai rapport.txt ».

Vérifie sur le poste, dans un dossier temporaire et avec des données fictives, que l'application installée
fonctionne : base, bibliothèque de moteurs, analyse de structure, lecture d'un classeur, calcul, rapports, plans, écrans, verrou réseau.
Aucune donnée de l'utilisateur n'est lue ni modifiée.
"""

from __future__ import annotations

import sys
import tempfile
import time
import traceback
from pathlib import Path


def _racines(v: list[int]) -> list[float]:
    import math

    return [math.sqrt(k) for k in v]


def executer(argv: list[str]) -> int:
    i = argv.index("--essai")
    cible = Path(argv[i + 1]) if len(argv) > i + 1 else None
    lignes, ok = [], True

    def etape(nom, fn):
        nonlocal ok
        t = time.perf_counter()
        try:
            r = fn()
            lignes.append(f"OK     {nom}{' : ' + str(r) if r else ''} ({time.perf_counter() - t:.1f} s)")
        except Exception as e:  # noqa: BLE001
            ok = False
            lignes.append(f"ECHEC  {nom} : {type(e).__name__} {e}\n{traceback.format_exc()}")
        if cible:
            cible.write_text("\n".join(lignes), "utf-8")

    from .securite.reseau import est_verrouille, verrouiller

    verrouiller()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        _controles(Path(td), etape, est_verrouille)
    lignes.append("RESULTAT : " + ("installation fonctionnelle" if ok else "installation défaillante"))
    texte = "\n".join(lignes)
    if cible:
        cible.write_text(texte, "utf-8")
    elif sys.stdout:
        print(texte)
    return 0 if ok else 1


def _controles(td: Path, etape, est_verrouille):
    from .paths import Emplacements

    x = {}

    def livraison():
        """Chaque module et chaque ressource que le code emploie se trouve dans l'exécutable, y compris ceux qui ne servent qu'à une vérification rare (D67)."""
        import hashlib
        import importlib
        import json

        if not getattr(sys, "frozen", False):
            return "sans objet hors de l'exécutable"
        racine = Path(sys._MEIPASS)
        attendu = json.loads((racine / "controle" / "manifeste.json").read_text("utf-8"))
        absents = {}
        for nom in attendu["modules"]:
            try:
                importlib.import_module(nom)
            except Exception as e:  # noqa: BLE001 — tout ce qui empêche un module de se charger compte
                absents[nom] = f"{type(e).__name__} {e}"
        assert not absents, f"modules absents ou défectueux : {absents}"
        faux = [f for f, h in attendu["ressources"].items() if not (p := racine / "charpente" / "ressources" / f).is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != h]
        assert not faux, f"ressources absentes ou modifiées : {faux}"
        return f"{len(attendu['modules'])} modules chargés, {len(attendu['ressources'])} ressources intactes"

    def reseau():
        import socket

        try:
            socket.create_connection(("127.0.0.1", 9))
        except OSError as e:
            assert "uniquement en local" in str(e)
            return "bloqué"
        raise AssertionError("connexion possible")

    def base():
        from .noyau import Noyau

        n = x["n"] = Noyau(Emplacements(td / "donnees é"), sauvegarde_auto=False)
        n.definir_parametre("utilisateur", "Essai")
        assert n.registre.tous() == [] and n.registre.creer("Fictif") == "M0001"
        assert n.registre.moteur("M0001").statut.value == "En attente d'intégration"
        return "bibliothèque vide, M0001 créé en attente d'intégration"

    def structure():
        from .structure.modele import APPUIS_USUELS, Appui, Barre, CasCharge, ChargeBarre, Combinaison, ModeleStructure, Point

        n = x["n"]
        v = lambda a, u: {"valeur": a, "unite": u}  # noqa: E731
        n.catalogues.enregistrer("profil", "ESSAI S", {"A": v(50, "cm²"), "Iy": v(4000, "cm⁴")}, "Fictif", "F")
        n.catalogues.enregistrer("materiau", "ESSAI M", {"E": v(210000, "MPa")}, "Fictif")
        m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=6)], barres=[Barre(id="P", i="A", j="B", profil="ESSAIS", materiau="ESSAIM")],
                            appuis=[Appui(point="A", bloques=APPUIS_USUELS["Articulation"]), Appui(point="B", bloques=["dz"])], cas=[CasCharge(id="G")],
                            charges_barres=[ChargeBarre(cas="G", barre="P", q1=-10)], combinaisons=[Combinaison(id="C", facteurs={"G": 1}, origine="Essai")])
        n.structure.enregistrer(x["p"], m)
        r = n.structure.analyser(x["p"])
        assert abs(r.grandeur("My_max", "P")[0] - 45) < 1e-9 and n.structure.etat(x["p"]) == "à jour"
        return "moment de 45 kN.m retrouvé (q L² / 8)"

    def moteur():
        import openpyxl

        from .moteurs import classeur, concordance, paquet
        from .moteurs.contrat import Metadonnees, SpecEntree, SpecSortie

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "F"
        ws["A1"], ws["B1"], ws["B2"] = "Valeur fictive", 2, "=ROUND(B1*3,2)"
        wb.save(td / "fictif.xlsx")
        ct = classeur.lire(td / "fictif.xlsx")
        p = paquet.construire(ct, Metadonnees(identifiant="M0001", nom="Fictif", version="1"),
                              [paquet.LiaisonEntree(spec=SpecEntree(code="a", libelle="A", unite="mm", source="element.longueur"), cellule="F!B1")],
                              [paquet.LiaisonSortie(spec=SpecSortie(code="b", libelle="B", unite="mm"), cellule="F!B2")])
        n = x["n"]
        n.registre.integrer(p, [paquet.CasReference(nom=str(k), entrees={"a": float(k)}, sorties={"b": 3.0 * k}) for k in range(1, 4)])
        assert n.registre.controler("M0001").suffisant
        n.registre.valider("M0001", "Essai", "Données fictives")
        assert concordance.TOLERANCE_RELATIVE == 1e-4

    def calcul():
        from .repartition.dispatcher import Regle

        n = x["n"]
        prof = n.catalogues.enregistrer("profil", "FICTIF 1", {"masse": {"valeur": 1, "unite": "kg/m"}}, "Fictif", "F")
        mat = n.catalogues.enregistrer("materiau", "FICTIF", {}, "Fictif")
        p = n.projets.creer(reference="ESSAI", designation="Essai d'installation")
        e = n.projets.enregistrer_element(p.id, repere="E1", nature="Poutre", longueur=2.0, profil_id=prof, materiau_id=mat)
        n.projets.valider_element(e, "Essai")
        n.calculs.enregistrer_regle(Regle("M0001"))
        _, r = n.calculs.calculer(p.id, e)
        assert abs(r[0].sorties["b"].valeur - 6000) < 1e-9, r[0].messages
        x["p"] = p.id
        return "2 m convertis, 6000 mm obtenus"

    def rapports():
        n = x["n"]
        return ", ".join(f"{g} {n.rapports.generer(x['p'], g).stat().st_size} octets" for g in ("pdf", "xlsx", "csv"))

    def plans():
        import ezdxf

        from .plans import pdf

        d = ezdxf.new(units=4)
        d.modelspace().add_line((0, 0), (1000, 0))
        d.saveas(td / "p.dxf")
        n = x["n"]
        assert len(n.plans.dessin(n.plans.importer(x["p"], td / "p.dxf")).barres) == 1
        f = n.rapports.chemin(next(r for r in n.rapports.lister(x["p"]) if r.type == "PDF"))
        data, w, h = pdf.image(f, 1, 300)
        assert len(data) == w * h * 3

    def maquette():
        from .detail import ifc, solides
        from .detail.pieces import modele_detail
        from .sections import bibliotheque as bib
        from .structure.assemblages import proposer
        from .structure.modele import Assemblage, Barre, ModeleStructure, Point
        from .structure.verification import section_du_catalogue

        P = {p["cle"]: p["caracteristiques"] for p in bib.lignes(["IPE", "HEA"]) if p["cle"] in ("IPE300", "HEA200")}
        m = ModeleStructure(points=[Point(id="A", x=0), Point(id="B", x=0, z=4), Point(id="C", x=6, z=4.5)],
                            barres=[Barre(id="P", i="A", j="B", profil="HEA200", materiau="S235", nature="Poteau"), Barre(id="T", i="B", j="C", profil="IPE300", materiau="S235", nature="Poutre")])
        s = {k: section_du_catalogue(k, v) for k, v in P.items()}
        m.assemblages = [Assemblage(id="E", type="encastrement", barre="T", support="P", cotes=proposer("encastrement", s["IPE300"], s["HEA200"]))]
        d = modele_detail(m, P)
        assert not d.anomalies
        v = solides.volume(solides.solide(d.pieces[0], percer=False))
        assert abs(v / d.pieces[0].volume - 1) < 1e-3
        n = solides.exporter_step(d, td / "essai.step")
        ifc.exporter(d, m, td / "essai.ifc", "ESSAI", "Essai")
        assert len(ifc.lire(td / "essai.ifc")[0]) == 2 and solides.interferences(d) == []
        return f"{n} pièces, STEP et IFC écrits et relus"

    def verifications():
        """Hall fictif : neige et vent, combinaisons, charges critiques, Eurocode 3 et assemblages."""
        from .sections import bibliotheque as bib
        from .structure import climat, combinaisons, generateurs
        from .structure.assemblages import proposer, verifier_assemblages
        from .structure.modele import Assemblage, CasCharge, ModeleStructure
        from .structure.resultats import analyser
        from .structure.verification import section_du_catalogue, verifier_modele

        P = {p["cle"]: p["caracteristiques"] for p in bib.lignes(["IPE", "HEA"]) if p["cle"] in ("IPE300", "HEA200", "IPE160")}
        M = {p["cle"]: p["caracteristiques"] for p in bib.lignes_aciers()}
        m = generateurs.portiques(ModeleStructure(), 12, 5, 6.2, "HEA200", "IPE300", "S235", "Encastrement", 3, 5, "IPE160", 3)
        m.cas = [CasCharge(id="G", poids_propre=True)]
        m = climat.generer(m, climat.Reglages(vb=24, sk=0.5, origine="Fictif", directions=("+X", "+Y"))).modele
        m.combinaisons = combinaisons.generer(m)
        m.options.charge_critique = True
        ar, po = next(b for b in m.barres if b.nature == "Arbalétrier"), next(b for b in m.barres if b.nature == "Poteau")
        s = {k: section_du_catalogue(k, v) for k, v in P.items()}
        m.assemblages = [Assemblage(id="E", type="encastrement", barre=ar.id, support=po.id, cotes=proposer("encastrement", s["IPE300"], s["HEA200"]))]
        r = analyser(m, P, M)
        v, a = verifier_modele(m, r, P, M), verifier_assemblages(m, r, P, M)
        assert len(v) == len(m.barres) and a["E"].taux
        x["hall"] = (m, P)
        return f"{len(m.barres)} barres, {len(m.combinaisons)} combinaisons, charges critiques, taux maximal {max(q.taux or 0 for q in v.values()):.2f}".replace(".", ",")

    def dessins():
        """Plans d'exécution, dessin 2D, PDF relu en dessin, nomenclature."""
        from .cao.document import Dessin
        from .detail import plans as pe
        from .detail.nomenclature import tableaux
        from .detail.pieces import modele_detail
        from .plans import fond

        m, P = x["hall"]
        d = modele_detail(m, P)
        r = pe.dossier(d, m, pe.Options())
        (td / "plans").mkdir()
        f = pe.enregistrer(r, td / "plans")
        g = Dessin.ouvrir(next(q for q in f if q.suffix == ".dxf"))
        pdf_ = next(q for q in f if q.suffix == ".pdf")
        doc, _ = fond.depuis_pdf(pdf_, 1, 1, td / "f.png")
        assert len(g.msp) > 20 and len(doc.modelspace()) > 20 and tableaux(d)["Profilés"][1]
        return f"{len(r)} plans"

    def plans_etrangers():
        """DWG lu directement, texte d'une image reconnu, sans réseau."""
        import ezdxf
        from PIL import Image, ImageDraw, ImageFont

        from .paths import ressource
        from .plans import dwg, ocr

        dwg.lire(ressource("essai.dwg"), td / "essai.dxf")
        n = len(ezdxf.readfile(td / "essai.dxf").modelspace())
        assert n == 65, n
        im = Image.new("RGB", (700, 160), "white")
        ImageDraw.Draw(im).text((60, 50), "IPE 300   L = 6250", font=ImageFont.truetype(str(ressource("DejaVuSans.ttf")), 34), fill="black")
        lus = " ".join(t.texte for t in ocr.reconnaitre(im))
        assert "300" in lus and "6250" in lus, lus
        return f"DWG de {n} objets, texte reconnu « {lus} »"

    def conception():
        """Petit bâtiment dimensionné, assemblages compris."""
        from .conception.atelier import concevoir
        from .conception.programme import Programme
        from .sections import bibliotheque as bib

        L = bib.lignes()
        c = concevoir(Programme(longueur=10, nefs=[8], portiques=3, hauteur=4, vb=24, sk=0.6, origine_site="Valeurs d'essai", origine_charges="Valeurs d'essai"),
                      {p["cle"]: p["caracteristiques"] for p in L}, {p["cle"]: p["caracteristiques"] for p in bib.lignes_aciers()}, {p["cle"]: p["famille"] for p in L})
        assert c.abouti and not c.attaches.non_definis and c.modele.bracons, c.notes[:2]
        x["bati"] = c.modele, {p["cle"]: p["caracteristiques"] for p in L}, {p["cle"]: p["caracteristiques"] for p in bib.lignes_aciers()}
        return f"{len(c.modele.bracons)} bracons {c.modele.bracons[0].profil}, {round(c.masse)} kg, {len(c.modele.assemblages)} assemblages, {c.combinaisons_etudiees} combinaisons"

    def fondations():
        """Séisme et semelles sous le bâtiment conçu : combinaisons refaites, dimensions proposées, vérifiées et dessinées."""
        from .detail.plans import Options, enregistrer
        from .detail.plans_fondations import plans_fondations
        from .structure import fondations as fo
        from .structure import seisme as si
        from .structure import selection as sel
        from .structure.modele import Fondation, Sol
        from .structure.resultats import analyser

        m, P, M = x["bati"]
        z = si.generer(m, P, M, si.Spectre(1.5, *si.SOLS[1]["B"]), "Valeurs d'essai", True)
        m = z.modele
        m.sols = [Sol(id="S1", gamma=18, phi=32, c=0, delta=30, E=25, nu=0.3, origine="Valeurs d'essai")]
        m.fondations = fo.regrouper(m, Fondation(id="F0", points=["-"], sol="S1", Bx=0.5, By=0.5, h=0.3, D=1.0, ax=0.3, ay=0.3, hf=0.5, tassement=25), P)
        sel.regenerer(m, P, M)
        assert sum(c.id.startswith("SIS") for c in m.combinaisons), "aucune combinaison sismique gardée"
        r = analyser(m, P, M)
        m.fondations = [fo.proposer(m, r, P, f) for f in m.fondations]
        v = fo.verifier_fondations(m, r, P)
        assert all((c.taux or 0) <= 1 for y in v.values() for c in y.controles), {k: y.etat for k, y in v.items()}
        n = len(enregistrer(plans_fondations(m, Options()), td / "fondations"))
        f = m.fondations[0]
        return f"séisme {z.Fb['X']:.0f} kN, semelle {f.Bx:g} × {f.By:g} × {f.h:g} m, {n} fichiers de plans".replace(".", ",")

    def scipy_():
        """Les deux parties de SciPy qui manquaient, par le calcul et non par le seul chargement."""
        from scipy.optimize import linprog
        from scipy.spatial import cKDTree

        r = linprog([-1, -2], A_ub=[[1, 1], [1, 0]], b_ub=[4, 3], method="highs")  # maximum de x + 2y sous x + y ≤ 4, x ≤ 3 : 8 en (0, 4)
        assert r.status == 0 and abs(r.fun + 8) < 1e-9, r
        d, i = cKDTree([[0, 0, 0], [3, 4, 0]]).query([3, 4, 12])
        assert i == 1 and abs(d - 12) < 1e-12
        return "optimisation linéaire et recherche dans l'espace"

    def projet():
        """Un projet enregistré, fermé, rouvert, analysé, vérifié : barres, assemblages, et pieds sous deux moments avec Mz de plus de 1 kN.m."""
        from .noyau import Noyau
        from .sections import bibliotheque as bib
        from .structure import assemblages as sa
        from .structure.modele import Appui, Assemblage, Barre, CasCharge, ChargeBarre, ChargePoint, Combinaison, ModeleStructure, Point
        from .structure.verification import section_du_catalogue

        P = {p["cle"]: p["caracteristiques"] for p in bib.lignes()}
        lieu = Emplacements(td / "projet complet")
        n = Noyau(lieu, sauvegarde_auto=False)
        for p in bib.lignes():
            if p["cle"] in ("HEA200", "IPE270"):
                n.catalogues.enregistrer("profil", p["designation"], p["caracteristiques"], "Bibliothèque", p["famille"])
        for p in bib.lignes_aciers():
            n.catalogues.enregistrer("materiau", p["designation"], p["caracteristiques"], "Bibliothèque")
        s = {k: section_du_catalogue(k, P[k]) for k in ("HEA200", "IPE270")}
        tous = ["dx", "dy", "dz", "rx", "ry", "rz"]
        m = ModeleStructure(
            points=[Point(id="A", x=0), Point(id="B", x=0, z=4), Point(id="C", x=5, z=4), Point(id="D", x=5)],
            barres=[Barre(id="P1", i="A", j="B", profil="HEA200", materiau="S235", nature="Poteau"), Barre(id="P2", i="D", j="C", profil="HEA200", materiau="S235", nature="Poteau"),
                    Barre(id="T", i="B", j="C", profil="IPE270", materiau="S235", nature="Poutre", relache_i=["My"], relache_j=["My"])],
            appuis=[Appui(point="A", bloques=tous), Appui(point="D", bloques=tous)], cas=[CasCharge(id="G"), CasCharge(id="H")],
            charges_barres=[ChargeBarre(cas="G", barre="T", q1=-10)], charges_points=[ChargePoint(cas="H", point="B", fx=5, fy=1.5)],
            type_analyse="espace", combinaisons=[Combinaison(id="ELU1", facteurs={"G": 1.35, "H": 1.5}, origine="Essai")])
        m.assemblages = [Assemblage(id=f"PIED-{b}", type="pied", barre=b, bout="i", diametre=24, cotes=sa.proposer("pied", s["HEA200"], None, 24)) for b in ("P1", "P2")]
        m.assemblages += [Assemblage(id=f"T-{e}", type="platine_articulee", barre="T", bout=e, support=b, diametre=16, cotes=sa.proposer("platine_articulee", s["IPE270"], s["HEA200"], 16)) for e, b in (("i", "P1"), ("j", "P2"))]
        pid = n.projets.creer(reference="COMPLET", designation="Enregistré puis rouvert").id
        n.structure.enregistrer(pid, m)
        n.fermer()
        n = Noyau(lieu, sauvegarde_auto=False)
        try:
            assert [p.id for p in n.projets.lister()] == [pid] and n.structure.charger(pid).empreinte() == m.empreinte(), "projet changé par l'enregistrement"
            r = n.structure.analyser(pid)
            mz = abs(float(r.efforts("ELU1", "P1", 3)["Mz"][0]))
            barres, attaches = n.structure.verifications(pid), n.structure.assemblages(pid)
            assert set(barres) == {"P1", "P2", "T"} and all(v.taux and v.etat != "Impossible" for v in barres.values()), {k: (v.etat, v.motif) for k, v in barres.items()}
            assert len(attaches) == 4 and all(v.taux and v.etat != "Impossible" for v in attaches.values()), {k: (v.etat, v.motif) for k, v in attaches.items()}
            c = next(c for c in attaches["PIED-P1"].controles if c.code == "moment_biaxial")
            assert mz > 1 and c.taux is not None and c.taux > 0, (mz, c)
            assert n.rapports.generer(pid, "pdf").stat().st_size > 10000
            return f"rouvert à l'identique, 3 barres, 4 assemblages, pied sous deux moments (Mz = {round(mz, 1)} kN·m) : {round(c.taux, 2)}".replace(".", ",")
        finally:
            n.fermer()

    def isolement_():
        """Un programme de Windows, recopié, tourne dans le conteneur : il répond, donc l'isolement se crée sur ce poste."""
        import os

        from .securite import isolement

        if os.name != "nt":
            return "sans objet hors de Windows"
        from pathlib import Path

        code, texte = isolement.executer(Path(os.environ["SystemRoot"]) / "System32" / "sort.exe", "b\na\n", 60)
        assert code == 0 and texte.split() == ["a", "b"], (code, texte[:200])
        return "conteneur d'application et limites actifs"

    def fabrication():
        from .detail import dstv

        m, P = x["hall"]
        from .detail.pieces import modele_detail

        fs = dstv.fichiers(modele_detail(m, P), "Essai")
        n = dstv.enregistrer(fs, td / "nc1")
        assert n and n == len(list((td / "nc1").glob("*.nc1"))), (n, len(fs))
        return f"{n} repères écrits et relus sur {len(fs)}"

    def reparti():
        """Le calcul sur plusieurs processus démarre dans l'application installée, et rend la même chose que sur place."""
        import math

        from . import parallele

        if parallele.ouvriers() < 2:
            return "un seul processeur : calcul sur place"
        v = list(range(200))
        r = parallele.repartir(_racines, v)
        assert r == [math.sqrt(k) for k in v], "les processus de calcul n'ont pas démarré"
        parallele.fermer()
        return f"{parallele.ouvriers()} processus"

    def elements_finis():
        from .structure.plaques import ChargePlaque, Plaque, calculer

        a, t, q, E, nu = 1000.0, 8.0, 0.01, 210000.0, 0.3
        r = calculer(Plaque(a, a, t, E, nu, charges=[ChargePlaque("surface", q)], maille=a / 20))
        w = max(v for li in r.w for v in li if v == v)
        ref = 0.00406 * q * a**4 / (E * t**3 / 12 / (1 - nu**2))  # Timoshenko, plaque carrée appuyée
        assert abs(w / ref - 1) < 0.02
        return "plaque carrée de Timoshenko retrouvée à moins de 2 %"

    def rendu():
        from PySide6.QtWidgets import QApplication

        from .interface.rendu_gl import RenduGL, RenduIndisponible

        x["app"] = QApplication.instance() or QApplication(sys.argv[:1])
        try:
            return RenduGL().version
        except RenduIndisponible as e:  # poste sans pilote : la vue filaire reste, ce n'est pas un défaut d'installation
            return f"indisponible sur ce poste ({e})"

    def sauvegarde():
        n = x["n"]
        c = n.sauvegarder()
        n.projets.creer(reference="APRES", designation="x")
        n.restaurer(c)
        assert [p.reference for p in n.projets.lister()] == ["ESSAI"]
        return n.verifier_integrite()

    def ecrans():
        from PySide6.QtWidgets import QApplication

        from .interface.fenetre import Fenetre
        from .interface.style import feuille
        from .paths import ressource

        app = QApplication.instance() or QApplication(sys.argv[:1])
        app.setStyle("Fusion")
        app.setStyleSheet(feuille(ressource("")))
        f = Fenetre(x["n"])
        f.ouvrir_projet(x["p"], aller=False)
        f.show()
        for nom in f.boutons:
            f.aller(nom)
            app.processEvents()
            assert not app.activeModalWidget(), nom
        if (dossier := sys.argv[-1]) and dossier.startswith("captures="):
            f.aller("Structure")
            app.processEvents()
            f.grab().save(dossier.removeprefix("captures="))
        f.close()
        return f"{len(f.boutons)} écrans"

    for nom, fn in (("Contenu de l'exécutable", livraison), ("Modules de calcul SciPy", scipy_), ("Verrou réseau", reseau), ("Base de données", base), ("Lecture de classeur et concordance", moteur),
                    ("Calcul", calcul), ("Analyse de structure", structure), ("Rapports", rapports), ("Plans", plans), ("Solides, STEP et IFC", maquette), ("Neige, vent, Eurocode 3, assemblages", verifications), ("Plans d'exécution et dessin 2D", dessins), ("Lecture DWG et reconnaissance de texte", plans_etrangers), ("Fichiers de fabrication NC1", fabrication), ("Calcul réparti", reparti), ("Conception automatique", conception), ("Séisme et fondations", fondations), ("Projet rouvert, pied sous deux moments", projet), ("Isolement des programmes externes", isolement_), ("Plaques", elements_finis), ("Rendu 3D", rendu), ("Sauvegarde et restauration", sauvegarde), ("Écrans", ecrans)):
        etape(nom, fn)
    assert est_verrouille()
    if "n" in x:
        x["n"].fermer()
