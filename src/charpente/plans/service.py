"""Service plans : import (copie locale), lecture, extraction proposée, validation explicite."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from sqlalchemy.orm import sessionmaker

from ..domaine.erreurs import DonneesInvalides
from ..donnees.base import Element, Journal, Plan, maintenant, nouvel_id
from . import dwg, dxf, fond, ifc, ocr, pdf

FORMATS = {".dxf": "DXF", ".dwg": "DWG", ".pdf": "PDF", ".ifc": "IFC"} | dict.fromkeys(fond.IMAGES, "Image")


class ServicePlans:
    def __init__(self, sessions: sessionmaker, projets, catalogues, parametre, auteur=lambda: ""):
        self._s, self.projets, self.catalogues, self._param, self._auteur = sessions, projets, catalogues, parametre, auteur

    def chemin(self, p: Plan) -> Path:
        return self.projets.dossier(p.projet_id) / p.fichier

    def importer(self, pid: str, source: Path) -> Plan:
        source = Path(source)
        fmt = FORMATS.get(source.suffix.lower())
        if fmt is None:
            raise DonneesInvalides("Formats de plan acceptés : DXF, DWG, IFC, PDF, PNG, JPEG, TIFF et BMP.")
        ident = nouvel_id()
        rel = f"plans/{ident}{source.suffix.lower()}"
        cible = self.projets.dossier(pid) / rel
        cible.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, cible)
        converti = None
        try:
            unite, notes = "", []
            if fmt == "DWG":
                converti = cible.with_suffix(".dxf")
                rel, notes = f"plans/{ident}.dxf", dwg.convertir_en_dxf(cible, converti, self._param("oda", ""))
            if fmt in ("DXF", "DWG"):
                d = dxf.lire(converti or cible)
                unite, notes = d.unite, notes + d.anomalies
            elif fmt == "PDF":
                pages = pdf.lire(cible)
                num = [str(x.numero) for x in pages if x.genre == "numérisé"]
                notes = ["Aperçu et textes seulement. « Convertir en dessin » donne un dessin modifiable, à caler sur une cote connue."]
                if num:
                    notes.append(f"Page(s) numérisée(s) : {', '.join(num)}. Leurs textes peuvent être reconnus pendant la conversion en dessin, à vérifier ensuite.")
            elif fmt == "Image":
                im, _ = fond.ouvrir_image(cible)
                notes = [f"Image de {im.width} × {im.height} points. « Convertir en dessin » la pose en fond, à caler puis à redessiner."]
            else:
                ifc.lire(cible)
                unite, notes = "m", ["Données IFC : contrôlez profilés et longueurs."]
        except Exception:
            cible.unlink(missing_ok=True)
            if converti:
                converti.unlink(missing_ok=True)
            raise
        with self._s.begin() as s:
            p = Plan(id=ident, projet_id=pid, nom=source.name, format=fmt, fichier=rel, unite=unite, notes=notes,
                     empreinte=hashlib.sha256((self.projets.dossier(pid) / rel).read_bytes()).hexdigest())
            s.add(p)
            s.add(Journal(auteur=self._auteur(), projet_id=pid, categorie="Plans", action=f"Plan {source.name} importé"))
        return self.obtenir(ident)

    # -- dessins produits ou modifiés dans le logiciel

    def nouveau_dessin(self, pid: str, nom: str, doc, notes=()) -> str:
        """Enregistre un document DXF comme dessin du projet."""
        ident = nouvel_id()
        rel = f"plans/{ident}.dxf"
        cible = self.projets.dossier(pid) / rel
        cible.parent.mkdir(parents=True, exist_ok=True)
        doc.saveas(cible)
        with self._s.begin() as s:
            s.add(Plan(id=ident, projet_id=pid, nom=nom, format="DXF", fichier=rel, unite="mm", notes=list(notes), empreinte=hashlib.sha256(cible.read_bytes()).hexdigest()))
            s.add(Journal(auteur=self._auteur(), projet_id=pid, categorie="Plans", action=f"Dessin {nom} créé"))
        return ident

    def convertir(self, plan_id: str, page: int, echelle: float, textes: bool = False, avance=None) -> str:
        """PDF ou image → nouveau dessin du projet, à caler et à contrôler. L'original est conservé. textes : lit aussi les textes d'une image (OCR)."""
        p = self.obtenir(plan_id)
        if p.format not in ("PDF", "Image"):
            raise DonneesInvalides("Seuls un PDF et une image se convertissent.")
        if not echelle or echelle <= 0:
            raise DonneesInvalides("L'échelle doit être positive.")
        image = self.projets.dossier(p.projet_id) / f"plans/{nouvel_id()}.png"
        try:
            doc, notes = fond.depuis_pdf(self.chemin(p), page, echelle, image) if p.format == "PDF" else fond.depuis_image(self.chemin(p), echelle, image)
            if textes and image.exists():
                from PIL import Image

                pose = next(iter(doc.modelspace().query("IMAGE")))
                with Image.open(image) as im:
                    im.load()
                    lus = ocr.reconnaitre(im, avance)
                    ocr.ecrire(doc, lus, im.width, im.height, pose.dxf.u_pixel.magnitude * im.width)
                notes = [*notes, f"{len(lus)} texte(s) reconnu(s), sur le calque « {ocr.CALQUE} ». Ce sont des lectures automatiques : comparez chacun à l'image avant de vous en servir." if lus
                         else "Aucun texte reconnu dans l'image."]
            return self.nouveau_dessin(p.projet_id, f"{Path(p.nom).stem}{f', page {page}' if page > 1 else ''}", doc, notes)
        except Exception:
            image.unlink(missing_ok=True)
            raise

    def enregistrer_dessin(self, plan_id: str, dessin) -> None:
        """Écrit le dessin modifié. Une validation antérieure tombe : le contenu a changé."""
        p = self.obtenir(plan_id)
        if p is None:
            return
        f = self.chemin(p)
        dessin.enregistrer(f)
        with self._s.begin() as s:
            x = s.get(Plan, plan_id)
            x.empreinte, x.statut, x.valide_par, x.valide_le = hashlib.sha256(f.read_bytes()).hexdigest(), "À valider", "", None
            s.add(Journal(auteur=self._auteur(), projet_id=x.projet_id, categorie="Plans", action=f"Dessin {x.nom} modifié"))

    def renommer(self, plan_id: str, nom: str) -> None:
        with self._s.begin() as s:
            x = s.get(Plan, plan_id)
            s.add(Journal(auteur=self._auteur(), projet_id=x.projet_id, categorie="Plans", action=f"Dessin {x.nom} renommé {nom}"))
            x.nom = nom

    def obtenir(self, plan_id: str) -> Plan:
        with self._s() as s:
            return s.get(Plan, plan_id)

    def dessin(self, p: Plan) -> dxf.Dessin:
        return dxf.lire(self.chemin(p))

    def definir_unite(self, plan_id: str, unite: str) -> None:
        if unite not in ("mm", "cm", "m", "inch", "ft"):
            raise DonneesInvalides("Unité de dessin inconnue.")
        with self._s.begin() as s:
            p = s.get(Plan, plan_id)
            if p.unite != unite:
                s.add(Journal(auteur=self._auteur(), projet_id=p.projet_id, categorie="Plans",
                              action=f"Unité du plan {p.nom} : {p.unite or 'non déclarée'} → {unite}"))
                p.unite, p.statut, p.valide_par, p.valide_le = unite, "À valider", "", None

    def valider(self, plan_id: str, par: str) -> None:
        if not par.strip():
            raise DonneesInvalides("Indiquez votre nom dans les Paramètres avant de valider un plan.")
        with self._s.begin() as s:
            p = s.get(Plan, plan_id)
            if not p.unite and p.format not in ("PDF", "Image"):
                raise DonneesInvalides("Définissez l'unité du dessin avant de le valider.")
            f = self.chemin(p)
            if not f.exists() or hashlib.sha256(f.read_bytes()).hexdigest() != p.empreinte:
                raise DonneesInvalides("Le fichier du plan a été modifié ou supprimé depuis son import : réimportez-le.")
            p.statut, p.valide_par, p.valide_le = "Validé", par.strip(), maintenant()
            s.add(Journal(auteur=self._auteur(), projet_id=p.projet_id, categorie="Plans", action=f"Plan {p.nom} validé"))

    def supprimer(self, plan_id: str) -> None:
        with self._s.begin() as s:
            p = s.get(Plan, plan_id)
            n = s.query(Element).filter(Element.plan_id == plan_id).count()
            if n:
                raise DonneesInvalides(f"{n} élément(s) proviennent de ce plan : supprimez-les ou détachez-les d'abord.")
            f = self.chemin(p)
            s.add(Journal(auteur=self._auteur(), projet_id=p.projet_id, categorie="Plans", action=f"Plan {p.nom} supprimé"))
            s.delete(p)
        if p.format in ("DXF", "DWG") and f.exists():  # image de fond qui n'appartient qu'à ce dessin
            try:
                noms = {e.image_def.dxf.filename for e in dxf.ezdxf.readfile(f).modelspace().query("IMAGE") if e.image_def}
            except (OSError, ValueError, dxf.ezdxf.DXFError):
                noms = set()
            for n in noms:
                if n == Path(n).name and n.endswith(".png"):
                    (f.parent / n).unlink(missing_ok=True)
        f.unlink(missing_ok=True)

    def creer_elements(self, plan: Plan, choix: list[tuple[str, str, float, str]]) -> list[str]:
        """choix : (repère, nature, longueur en m, profilé lu). Les éléments créés restent « à valider »."""
        ids = []
        for repere, nature, longueur, lu in choix:
            prof = self.catalogues.trouver("profil", lu) if lu else None
            ids.append(self.projets.enregistrer_element(
                plan.projet_id, repere=repere, nature=nature, longueur=longueur, longueur_unite="m", plan_id=plan.id,
                profil_id=prof.id if prof else None,
                source=f"Plan {plan.nom}" + (f" — profilé lu : {lu}" + ("" if prof else " (absent du catalogue)") if lu else "")))
        return ids
