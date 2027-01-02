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
        v = fo.verifier_fondations(m, r, P, M)
        assert all((c.taux or 0) <= 1 for y in v.values() for c in y.controles), {k: y.etat for k, y in v.items()}
        n = len(enregistrer(plans_fondations(m, Options()), td / "fondations"))
        f = m.fondations[0]
        return f"séisme {z.Fb['X']:.0f} kN, semelle {f.Bx:g} × {f.By:g} × {f.h:g} m, {n} fichiers de plans".replace(".", ",")

    def pied():
        """Pied sous deux moments : l'équilibre plastique passe par un module de SciPy que l'installateur a longtemps écarté (D67)."""
        import numpy as np

        from .normes import ec3_assemblages as ea
        from .normes.ec3_barres import Coefficients
        from .sections import bibliotheque as bib
        from .structure.verification import acier_du_catalogue, section_du_catalogue

        P = {l["cle"]: l["caracteristiques"] for l in bib.lignes()}
        S = {(l.get("cle") or l["designation"].replace(" ", "")): l["caracteristiques"] for l in bib.lignes_aciers()}
        s, a, k = section_du_catalogue("HEA200", P["HEA200"]), acier_du_catalogue("S235", S["S235"], 10), Coefficients()
        p = ea.PiedPoteau(400, 300, 25, a, 25, tiges=4, d_tige=24, entraxe=300, pince=50, ecart=150, a=5)
        MR = ea.moment_pied(p, s, k, 50e3)[0]
        t = [next(c.taux for c in ea.pied_poteau(p, s, a, k, -50e3, My, 0.0, Mz) if c.code == "moment_biaxial") for My, Mz in ((MR, 2e3), (MR / 2, 5e6))]
        assert abs(t[0] - 1) < 0.01 and np.isfinite(t[1]) and t[1] > 0.5, t
        return f"{MR / 1e6:.1f} kN.m retrouvés par l'équilibre plastique".replace(".", ",", 1)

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

    for nom, fn in (("Verrou réseau", reseau), ("Base de données", base), ("Lecture de classeur et concordance", moteur),
                    ("Calcul", calcul), ("Analyse de structure", structure), ("Rapports", rapports), ("Plans", plans), ("Solides, STEP et IFC", maquette), ("Neige, vent, Eurocode 3, assemblages", verifications), ("Plans d'exécution et dessin 2D", dessins), ("Lecture DWG et reconnaissance de texte", plans_etrangers), ("Fichiers de fabrication NC1", fabrication), ("Calcul réparti", reparti), ("Conception automatique", conception), ("Pied de poteau sous deux moments", pied), ("Séisme et fondations", fondations), ("Isolement des programmes externes", isolement_), ("Plaques", elements_finis), ("Rendu 3D", rendu), ("Sauvegarde et restauration", sauvegarde), ("Écrans", ecrans)):
        etape(nom, fn)
    assert est_verrouille()
    if "n" in x:
        x["n"].fermer()
