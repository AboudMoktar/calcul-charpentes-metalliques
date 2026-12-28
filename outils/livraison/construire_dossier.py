"""Assemble le dossier remis au bureau d'études.

    python construire_dossier.py <dossier de sortie> [--installateur fichier.exe] [--controles dossier]

--controles : dossiers contenant controle_installateur.json (un par poste d'essai) et leurs captures.
Sans --installateur, le dossier est complet, sauf la pièce 01, et le dit."""

import argparse
import csv
import hashlib
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

import classeurs
import pdf_depuis_md as pdf

RACINE = Path(__file__).parents[2]
DOCS, EVAL = RACINE / "docs", RACINE / "docs" / "evaluation"
VERSION, COMMIT, ESSAI = "0.17.1", "06d4e58f70f82ed7330eed407e915ec57c28188a", "52261156664"
SHA, OCTETS = "b1f3be8b25255551d33c9e959d2a0dfeaccaca5d5272fde2bd6edc1bc30c04b6", 141_240_162
PIED = f"Calcul Charpentes Métalliques {VERSION}, candidate, NON VALIDÉE. Interdite pour un ouvrage réel et pour la fabrication."
PIECES = [("LISEZ_MOI", "00_Lisez-moi"), ("GUIDE_INSTALLATION", "03_Guide_installation"), ("PRISE_EN_MAIN", "04_Prise_en_main"), ("PRESENTATION", "05_Presentation_du_logiciel"), ("LIMITES", "06_Limites_techniques_et_normatives"), ("PROTOCOLE", "07_Protocole_evaluation")]
ANNEXES = [("GUIDE_UTILISATEUR", "A1_Guide_utilisateur"), ("ETAT", "A2_Etat_des_fonctions"), ("MATRICE_NORMATIVE", "A3_Matrice_normative"), ("ETAT_DEFAUTS", "A4_Etat_des_defauts"), ("REGISTRE_CORRECTIONS", "A5_Registre_des_corrections"), ("REGISTRE_RISQUES", "A6_Registre_des_risques"),
           ("BIBLIOTHEQUE_REFERENCES", "A7_Bibliotheque_de_references"), ("VALIDATION_SOLVEUR", "A8_Comparaisons_du_solveur"), ("VALIDATION_ASSEMBLAGES", "A9_Comparaisons_des_assemblages"), ("VALIDATION_D23", "A10_Deux_moments_D23"), ("VALIDATION_PAROIS", "A11_Ame_du_support_D22_D32"), ("PERFORMANCES", "A12_Performances")]


def sha(f: Path) -> str:
    return hashlib.sha256(f.read_bytes()).hexdigest()


def titre(md: str) -> str:
    return re.search(r"^# (.*)", md, re.M)[1].replace("`", "")


def convertir(source: Path, cible: Path, *remplacer: tuple[str, str]) -> None:
    md = source.read_text("utf-8")
    for a, b in remplacer:
        assert a in md, a
        md = md.replace(a, b)
    pdf.ecrire(cible, md, titre(md), PIED)


def matrice_pdf(cible: Path) -> None:
    L = list(csv.reader((EVAL / "matrice_maturite.csv").open(encoding="utf-8"), delimiter=";"))
    r = [f"# Matrice de maturité des fonctions, {VERSION}", "", "Cinq niveaux de preuve, à ne pas confondre : **implémenté** ; **testé automatiquement** ; **vérifié manuellement par l'auteur** ; **comparé à une référence externe**, par l'auteur ; **validé indépendamment**. **Aucune fonction n'est au dernier niveau.**", ""]
    for d in dict.fromkeys(x[0] for x in L[1:]):
        r += [f"## {d}", "", "| " + " | ".join(L[0][1:]) + " |", "|" + "---|" * (len(L[0]) - 1), *("| " + " | ".join(x[1:]) + " |" for x in L[1:] if x[0] == d), ""]
    pdf.ecrire(cible, "\n".join(r), "Matrice de maturité", PIED, "A3", 0.95)


def construire(sortie: Path, installateur: Path | None, controles: Path | None) -> None:
    if sortie.exists():
        shutil.rmtree(sortie)
    A, Z = sortie / "A_Annexes_techniques", sortie / "Z_Sous_pli_a_ouvrir_en_dernier"
    for d in (sortie, A / "Protocole_D23", Z):
        d.mkdir(parents=True)
    lots = json.loads((EVAL / "reponses_du_logiciel.json").read_text("utf-8"))
    assert lots["version"] == VERSION
    postes = [json.loads(f.read_text("utf-8")) for f in sorted(controles.rglob("controle_installateur.json"))] if controles else []
    if installateur:
        assert installateur.name == f"CalculCharpentes-{VERSION}-installation.exe" and sha(installateur) == SHA and installateur.stat().st_size == OCTETS, "l'installateur n'est pas celui de la 0.17.1"
        shutil.copy2(installateur, sortie / installateur.name)
    else:
        (sortie / "01_INSTALLATEUR_ABSENT.txt").write_text("Cette copie du dossier ne contient pas l'installateur. La copie complète est l'artefact « Dossier-evaluation-0.17.1 » de GitHub.\n", "utf-8")
    (sortie / "02_SHA256.txt").write_text(f"{SHA}  CalculCharpentes-{VERSION}-installation.exe\n\nTaille : {OCTETS} octets\nVersion : {VERSION}\nCommit : {COMMIT}\nConstruction : essai GitHub n° {ESSAI}\n"
                                          f"Commande : certutil -hashfile CalculCharpentes-{VERSION}-installation.exe SHA256\n\nCette empreinte est celle du fichier .exe, non celle de l'archive ZIP de GitHub.\n", "utf-8")
    for a, b in PIECES:
        convertir(EVAL / f"{a}.md", sortie / f"{b}.pdf")
    classeurs.fiches(sortie / "08_Fiches_de_comparaison.xlsx", lots["cas"])
    classeurs.anomalies(sortie / "09_Registre_des_anomalies.xlsx", list(csv.reader((EVAL / "anomalies_connues.csv").open(encoding="utf-8"), delimiter=";")))
    convertir(DOCS / "RAPPORT_QUALIFICATION.md", sortie / "10_Rapport_de_qualification.pdf")
    classeurs.maturite(sortie / "11_Matrice_de_maturite.xlsx", EVAL / "matrice_maturite.csv")
    matrice_pdf(sortie / "11_Matrice_de_maturite.pdf")
    classeurs.poste(sortie / "12_Fiche_de_poste_physique.xlsx", postes)
    for a, b in ANNEXES:
        convertir(DOCS / f"{a}.md", A / f"{b}.pdf")
    convertir(DOCS / "protocole_d23" / "README.md", A / "Protocole_D23" / "Protocole_D23.pdf", ("[logiciel.json](logiciel.json)", "D23_reponses_du_logiciel.json, dossier Z"))
    for f in ("geometries.json", "chargements.csv"):
        shutil.copy2(DOCS / "protocole_d23" / f, A / "Protocole_D23" / f)
    if controles:
        for f in sorted(controles.rglob("*")):
            if f.is_file():
                c = A / "Controle_de_l_installateur" / f.relative_to(controles)
                c.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, c)
    classeurs.sous_pli(Z / "Reponses_du_logiciel.xlsx", lots["cas"])
    shutil.copy2(DOCS / "protocole_d23" / "logiciel.json", Z / "D23_reponses_du_logiciel.json")
    (Z / "A_LIRE_AVANT.txt").write_text("N'ouvrez ces fichiers qu'après avoir figé et daté vos propres résultats.\nIls disent si votre installation répond comme celle de l'auteur, NON si la réponse est juste.\n", "utf-8")
    fichiers = [f for f in sorted(sortie.rglob("*")) if f.is_file()]
    (sortie / "SOMMAIRE_ET_EMPREINTES.txt").write_text(f"Dossier d'évaluation {VERSION}, assemblé le {datetime.now(UTC):%d/%m/%Y %H:%M} UTC\nVERSION CANDIDATE, NON VALIDÉE\n\n"
                                                       + "\n".join(f"{sha(f)}  {f.stat().st_size:>11}  {f.relative_to(sortie).as_posix()}" for f in fichiers) + "\n", "utf-8")
    print(f"{len(fichiers) + 1} fichiers, {sum(f.stat().st_size for f in fichiers) / 1e6:.1f} Mo, installateur {'présent' if installateur else 'ABSENT'}, {len(postes)} poste(s) contrôlé(s)")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("sortie", type=Path)
    a.add_argument("--installateur", type=Path)
    a.add_argument("--controles", type=Path)
    o = a.parse_args()
    construire(o.sortie, o.installateur, o.controles)
