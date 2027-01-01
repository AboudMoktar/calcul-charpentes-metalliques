"""Catalogues de profilés et de matériaux : importés par l'utilisateur, jamais complétés par le logiciel."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from ..domaine.erreurs import DonneesInvalides
from ..domaine.unites import compatibles, unite_valide
from .base import Element, Journal, Materiau, Profil

# code -> (libellé, unité de contrôle de la grandeur)
CARACTERISTIQUES_PROFIL = {
    "h": ("Hauteur", "mm"), "b": ("Largeur", "mm"), "tw": ("Épaisseur d'âme", "mm"), "tf": ("Épaisseur d'aile", "mm"),
    "r": ("Rayon de raccordement", "mm"), "t": ("Épaisseur", "mm"), "d": ("Diamètre", "mm"),
    "A": ("Aire", "cm²"), "masse": ("Masse linéique", "kg/m"),
    "Iy": ("Moment d'inertie fort", "cm⁴"), "Iz": ("Moment d'inertie faible", "cm⁴"),
    "It": ("Inertie de torsion", "cm⁴"), "Iw": ("Inertie de gauchissement", "cm⁶"),
    "Wely": ("Module élastique fort", "cm³"), "Welz": ("Module élastique faible", "cm³"),
    "Wply": ("Module plastique fort", "cm³"), "Wplz": ("Module plastique faible", "cm³"),
    "iy": ("Rayon de giration fort", "cm"), "iz": ("Rayon de giration faible", "cm"),
    "Avy": ("Aire de cisaillement y", "cm²"), "Avz": ("Aire de cisaillement z", "cm²"),
    "u": ("Surface à peindre", "m²/m"),
    "r2": ("Second rayon", "mm"), "ri": ("Rayon intérieur (tube)", "mm"), "b2": ("Largeur de l'aile inférieure", "mm"), "tf2": ("Épaisseur de l'aile inférieure", "mm"),
    "iv": ("Rayon de giration minimal", "cm"),
}
CARACTERISTIQUES_MATERIAU = {
    "fy": ("Limite d'élasticité", "MPa"), "fu": ("Résistance à la traction", "MPa"),
    "E": ("Module d'élasticité", "MPa"), "G": ("Module de cisaillement", "MPa"),
    "nu": ("Coefficient de Poisson", "-"), "rho": ("Masse volumique", "kg/m³"),
    "alpha": ("Dilatation thermique", "1/K"), "ep_max": ("Épaisseur maximale couverte", "mm"),
    "fy_80": ("Limite d'élasticité, 40 < t ≤ 80 mm", "MPa"), "fu_80": ("Résistance à la traction, 40 < t ≤ 80 mm", "MPa"),
}


def normaliser(designation: str) -> str:
    """« IPE 200 », « ipe200 » et « IPE-200 » sont le même profilé ; « HEA 200 » et « HE 200 A » aussi."""
    t = designation.upper().replace(",", ".").replace("×", "X").replace("*", "X")
    t = re.sub(r"[\s_-]+", "", t)
    m = re.fullmatch(r"HE(\d+)([ABM])", t)
    return f"HE{m.group(2)}{m.group(1)}" if m else t


@dataclass
class ApercuImport:
    lignes: list[dict] = field(default_factory=list)
    erreurs: list[str] = field(default_factory=list)
    doublons: list[str] = field(default_factory=list)


def _tableau(chemin: Path) -> list[list]:
    if chemin.suffix.lower() == ".csv":
        brut = chemin.read_bytes()
        try:
            t = brut.decode("utf-8-sig")
        except UnicodeDecodeError:
            t = brut.decode("cp1252")
        sep = max(";,\t", key=lambda c: t.split("\n", 1)[0].count(c))
        return [li for li in csv.reader(io.StringIO(t), delimiter=sep) if any(c.strip() for c in li)]
    if chemin.suffix.lower() in (".xlsx", ".xlsm"):
        wb = openpyxl.load_workbook(chemin, data_only=True, read_only=True)
        try:
            return [list(li) for li in wb.worksheets[0].iter_rows(values_only=True) if any(c is not None for c in li)]
        finally:
            wb.close()
    raise DonneesInvalides("Formats acceptés : .xlsx ou .csv.")


def lire_catalogue(chemin: Path, genre: str) -> ApercuImport:
    """En-têtes attendus : famille ; designation ; puis « code [unité] », par exemple « Iy [cm4] »."""
    ref = CARACTERISTIQUES_PROFIL if genre == "profil" else CARACTERISTIQUES_MATERIAU
    t, a = _tableau(Path(chemin)), ApercuImport()
    if len(t) < 2:
        raise DonneesInvalides("Le fichier ne contient aucune ligne de données.")
    cols, vues = {}, set()
    for j, brut in enumerate(t[0]):
        titre = str(brut or "").strip()
        if not titre:
            continue
        bas = titre.casefold().replace("é", "e")
        if bas in ("famille", "designation"):
            cols[j] = (bas, None)
            continue
        m = re.fullmatch(r"([A-Za-z_]+)\s*[\[(](.+)[\])]", titre)
        if not m or m.group(1) not in ref:
            a.erreurs.append(f"Colonne « {titre} » ignorée : en-tête attendu « code [unité] », codes : {', '.join(ref)}.")
            continue
        code, unite = m.group(1), m.group(2).strip()
        if not unite_valide(unite) or not compatibles(unite, ref[code][1]):
            a.erreurs.append(f"Colonne « {titre} » ignorée : unité incompatible avec {ref[code][0].lower()}.")
            continue
        if code in vues:
            a.erreurs.append(f"Colonne « {titre} » en double, ignorée.")
            continue
        vues.add(code)
        cols[j] = (code, unite)
    if "designation" not in [c for c, _ in cols.values()]:
        raise DonneesInvalides("La colonne « designation » est obligatoire.")
    cles = set()
    for i, li in enumerate(t[1:], 2):
        d, car = {"famille": "", "designation": ""}, {}
        for j, (code, unite) in cols.items():
            v = li[j] if j < len(li) else None
            if v is None or str(v).strip() == "":
                continue
            if unite is None:
                d[code] = str(v).strip()
                continue
            try:
                x = float(str(v).replace(",", ".").replace("\u00a0", "").replace(" ", ""))
            except ValueError:
                a.erreurs.append(f"Ligne {i} : « {code} » n'est pas un nombre, valeur ignorée.")
                continue
            if not (0 < x < float("inf")) and not (code in ("r", "nu") and x == 0):
                a.erreurs.append(f"Ligne {i} : « {code} » doit être positif, valeur ignorée.")
                continue
            car[code] = {"valeur": x, "unite": unite}
        if not d["designation"]:
            a.erreurs.append(f"Ligne {i} : désignation absente, ligne ignorée.")
            continue
        cle = normaliser(d["designation"])
        if cle in cles:
            a.doublons.append(f"Ligne {i} : « {d['designation']} » apparaît plusieurs fois dans le fichier.")
            continue
        cles.add(cle)
        a.lignes.append({**d, "cle": cle, "caracteristiques": car})
    return a


class Catalogues:
    def __init__(self, sessions: sessionmaker, auteur=lambda: ""):
        self._s, self._auteur = sessions, auteur

    @staticmethod
    def _classe(genre):
        return Profil if genre == "profil" else Materiau

    def lister(self, genre: str, recherche: str = "", famille: str = "") -> list:
        c = self._classe(genre)
        with self._s() as s:
            q = select(c)
            if famille and genre == "profil":
                q = q.where(Profil.famille == famille)
            r = list(s.scalars(q))
        if recherche:
            n = normaliser(recherche)
            r = [x for x in r if n in x.cle or recherche.casefold() in x.designation.casefold()]
        naturel = lambda x: [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", x.cle)]  # noqa: E731
        return sorted(r, key=lambda x: (getattr(x, "famille", ""), [str(type(p)) + (f"{p:09d}" if isinstance(p, int) else p)
                                                                 for p in naturel(x)]))

    def familles(self) -> list[str]:
        with self._s() as s:
            return sorted(x for x in s.scalars(select(Profil.famille).distinct()) if x)

    def trouver(self, genre: str, designation: str):
        c = self._classe(genre)
        with self._s() as s:
            return s.scalar(select(c).where(c.cle == normaliser(designation)))

    def importer(self, genre: str, apercu: ApercuImport, source: str, remplacer: bool = False) -> tuple[int, int]:
        """-> (ajoutés, ignorés ou mis à jour). La source du catalogue est obligatoire."""
        if not source.strip():
            raise DonneesInvalides("Indiquez la source du catalogue (éditeur, norme produit, édition).")
        c, ajoutes, existants = self._classe(genre), 0, 0
        with self._s.begin() as s:
            for li in apercu.lignes:
                x = s.scalar(select(c).where(c.cle == li["cle"]))
                if x is not None:
                    existants += 1
                    if remplacer and x.caracteristiques != li["caracteristiques"]:
                        x.caracteristiques, x.source = li["caracteristiques"], source.strip()
                    continue
                d = {k: li[k] for k in ("designation", "cle", "caracteristiques")}
                if genre == "profil":
                    d["famille"] = li["famille"] or "Non classé"
                s.add(c(**d, source=source.strip()))
                ajoutes += 1
            s.add(Journal(auteur=self._auteur(), categorie="Catalogues",
                          action=f"Import {genre} : {ajoutes} ajouté(s), {existants} déjà présent(s)",
                          detail={"source": source, "remplacer": remplacer}))
        return ajoutes, existants

    def enregistrer(self, genre: str, designation: str, caracteristiques: dict, source: str, famille: str = "") -> int:
        a = ApercuImport([{"designation": designation.strip(), "cle": normaliser(designation), "famille": famille,
                           "caracteristiques": caracteristiques}])
        if not designation.strip():
            raise DonneesInvalides("La désignation est obligatoire.")
        ref = CARACTERISTIQUES_PROFIL if genre == "profil" else CARACTERISTIQUES_MATERIAU
        for k, v in caracteristiques.items():
            if k in ("forme", "fabrication"):
                continue
            if k not in ref or not compatibles(v["unite"], ref[k][1]):
                raise DonneesInvalides(f"Unité « {v['unite']} » incompatible pour {k}.")
        self.importer(genre, a, source, remplacer=True)
        return self.trouver(genre, designation).id

    def supprimer(self, genre: str, ident: int) -> None:
        c = self._classe(genre)
        colonne = Element.profil_id if genre == "profil" else Element.materiau_id
        with self._s.begin() as s:
            n = s.scalar(select(func.count()).select_from(Element).where(colonne == ident))
            if n:
                raise DonneesInvalides(f"Utilisé par {n} élément(s) : suppression refusée.")
            x = s.get(c, ident)
            s.add(Journal(auteur=self._auteur(), categorie="Catalogues", action=f"{x.designation} supprimé du catalogue"))
            s.delete(x)


def ecrire_modele(chemin: Path, genre: str) -> Path:
    """Modèle vide à compléter par l'utilisateur."""
    ref = CARACTERISTIQUES_PROFIL if genre == "profil" else CARACTERISTIQUES_MATERIAU
    ascii_ = str.maketrans("²³⁴⁶", "2346")
    tete = (["famille"] if genre == "profil" else []) + ["designation"] + [f"{k} [{u.translate(ascii_)}]" for k, (_, u) in ref.items()]
    with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f, delimiter=";").writerow(tete)
    return Path(chemin)
