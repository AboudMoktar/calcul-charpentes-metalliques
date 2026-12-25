"""Exécution locale d'un classeur par le tableur installé sur ce poste : Excel, ou LibreOffice.

Le classeur est copié dans le dossier local des moteurs à l'intégration, puis dans un dossier temporaire à chaque calcul.
L'original n'est jamais ouvert en écriture. Rien ne quitte le poste.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import escape

import openpyxl

from ..domaine.erreurs import DonneesInvalides
from . import formules as fx
from .classeur import Cle, Contenu, adresse, cle_depuis_adresse

HOTES = {"excel": "Microsoft Excel", "libreoffice": "LibreOffice"}
DELAI = 180
ERREURS_COM = {-2146826288: "#NULL!", -2146826281: "#DIV/0!", -2146826273: "#VALUE!", -2146826265: "#REF!", -2146826259: "#NAME?", -2146826252: "#NUM!", -2146826246: "#N/A"}

# Instance d'Excel distincte de celle de l'utilisateur, invisible, fermée sans enregistrer.
SCRIPT_EXCEL = r"""
param([string]$Demande, [string]$Reponse)
$ErrorActionPreference = 'Stop'
$d = [IO.File]::ReadAllText($Demande, [Text.Encoding]::UTF8) | ConvertFrom-Json
$x = $null; $wb = $null
try {
  $x = New-Object -ComObject Excel.Application
  $x.Visible = $false; $x.DisplayAlerts = $false; $x.AskToUpdateLinks = $false; $x.ScreenUpdating = $false
  if ($d.macros) { $x.AutomationSecurity = 1 } else { $x.AutomationSecurity = 3 }
  $wb = $x.Workbooks.Open($d.classeur, 0, $false)
  foreach ($e in $d.entrees) {
    $c = $wb.Worksheets.Item($e.feuille).Cells.Item([int]$e.ligne, [int]$e.colonne)
    if ($e.type -eq 'texte') { $c.Value2 = "'" + [string]$e.valeur }
    elseif ($e.type -eq 'booleen') { $c.Value2 = [bool]$e.valeur }
    else { $c.Value2 = [double]$e.valeur }
  }
  $x.CalculateFullRebuild()
  $r = @()
  foreach ($s in $d.sorties) {
    $v = $wb.Worksheets.Item($s.feuille).Cells.Item([int]$s.ligne, [int]$s.colonne).Value2
    $t = 'vide'
    if ($v -is [string]) { $t = 'texte' } elseif ($v -is [bool]) { $t = 'booleen' } elseif ($v -is [int]) { $t = 'erreur' } elseif ($null -ne $v) { $t = 'nombre'; $v = ([double]$v).ToString('R', [Globalization.CultureInfo]::InvariantCulture) }
    $r += @{ type = $t; valeur = $v }
  }
  $o = @{ sorties = @($r); version = [string]$x.Version } | ConvertTo-Json -Depth 4 -Compress
} catch {
  $o = @{ erreur = $_.Exception.Message } | ConvertTo-Json -Compress
} finally {
  if ($wb) { $wb.Close($false) }
  if ($x) { $x.Quit(); [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($x) }
  [GC]::Collect(); [GC]::WaitForPendingFinalizers()
}
[IO.File]::WriteAllText($Reponse, $o, (New-Object Text.UTF8Encoding($false)))
"""


def _options() -> dict:
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def chercher(hote: str) -> str | None:
    """Chemin du programme, ou None. Pour Excel : sa présence au registre."""
    if hote == "libreoffice":
        c = [os.environ.get("SOFFICE")]
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
            if base:
                c.append(str(Path(base) / "LibreOffice" / "program" / "soffice.com"))
        c.append(shutil.which("soffice"))
        return next((x for x in c if x and Path(x).is_file()), None)
    if hote == "excel" and os.name == "nt":
        import winreg

        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "Excel.Application\\CLSID"))
            return "Excel.Application"
        except OSError:
            return None
    return None


def disponibles() -> list[str]:
    return [h for h in HOTES if chercher(h)]


def empreinte_contenu(ct: Contenu, entrees: set[Cle]) -> str:
    """Formules, constantes et noms, hors cellules d'entrée : une copie du classeur doit la redonner à l'identique."""
    x = [[adresse(k), v] for k, v in sorted(ct.cellules.items()) if k not in entrees]
    return hashlib.sha256(json.dumps([x, sorted(ct.noms.items())], ensure_ascii=False).encode()).hexdigest()


# ------------------------------------------------------------------ calcul


def calculer(classeur: Path, hote: str, entrees: dict[Cle, object], sorties: list[Cle], macros=False) -> list:
    """Valeurs des cellules de sortie après recalcul complet par le tableur."""
    if hote not in HOTES:
        raise DonneesInvalides("Tableur inconnu.")
    if chercher(hote) is None:
        raise DonneesInvalides(f"{HOTES[hote]} est introuvable sur ce poste : ce moteur a été intégré pour lui et ne peut pas calculer sans lui.")
    with tempfile.TemporaryDirectory(prefix="charpente_", ignore_cleanup_errors=True) as td:
        td = Path(td)
        copie = td / f"calcul{classeur.suffix.lower()}"
        return (_excel if hote == "excel" else _libreoffice)(classeur, copie, td, entrees, sorties, macros)


def _type(v) -> str:
    return "booleen" if isinstance(v, bool) else "nombre" if isinstance(v, (int, float)) else "texte"


def demande_excel(copie: Path, entrees, sorties, macros) -> dict:
    return {"classeur": str(copie), "macros": macros, "entrees": [{"feuille": k[0], "ligne": k[1], "colonne": k[2], "type": _type(v), "valeur": v} for k, v in entrees.items()],
            "sorties": [{"feuille": k[0], "ligne": k[1], "colonne": k[2]} for k in sorties]}


def lire_reponse(r: dict) -> list:
    if r.get("erreur"):
        raise DonneesInvalides("Excel n'a pas pu calculer ce classeur : " + str(r["erreur"])[:300])
    s = []
    for x in r["sorties"]:
        t, v = x["type"], x["valeur"]
        s.append(None if t == "vide" else float(v) if t == "nombre" else bool(v) if t == "booleen" else fx.ErreurExcel(ERREURS_COM.get(int(v), "#VALUE!")) if t == "erreur" else str(v))
    return s


def _excel(classeur, copie, td, entrees, sorties, macros):
    shutil.copyfile(classeur, copie)
    (td / "demande.json").write_text(json.dumps(demande_excel(copie, entrees, sorties, macros)), "utf-8")
    (td / "calcul.ps1").write_text(SCRIPT_EXCEL, "utf-8-sig")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(td / "calcul.ps1"), str(td / "demande.json"), str(td / "reponse.json")],
                       capture_output=True, timeout=DELAI, check=False, **_options())
    except subprocess.TimeoutExpired:
        raise DonneesInvalides(f"Excel n'a pas répondu en {DELAI} secondes. Il attend peut-être une réponse : ouvrez le classeur à la main pour voir le message.") from None
    except OSError as e:
        raise DonneesInvalides("Excel ne peut pas être piloté sur ce poste.") from e
    try:
        r = json.loads((td / "reponse.json").read_text("utf-8"))
    except (OSError, ValueError):
        raise DonneesInvalides("Excel n'a rendu aucun résultat.") from None
    return lire_reponse(r)


def _libreoffice(classeur, copie, td, entrees, sorties, _macros):
    renseigner(classeur, copie, entrees)
    exe, sortie = chercher("libreoffice"), td / "sortie"
    profil = Path(tempfile.gettempdir()) / f"charpente_libreoffice_{os.getpid()}"
    try:
        subprocess.run([exe, "--headless", "--norestore", f"-env:UserInstallation={profil.as_uri()}", "--convert-to", "xlsx", "--outdir", str(sortie), str(copie)], capture_output=True, timeout=DELAI, check=False, **_options())
    except subprocess.TimeoutExpired:
        raise DonneesInvalides(f"LibreOffice n'a pas répondu en {DELAI} secondes.") from None
    except OSError as e:
        raise DonneesInvalides("LibreOffice ne peut pas être lancé sur ce poste.") from e
    f = sortie / "calcul.xlsx"
    if not f.is_file():
        raise DonneesInvalides("LibreOffice n'a rendu aucun résultat. S'il est ouvert, fermez-le puis recommencez.")
    wb = openpyxl.load_workbook(f, data_only=True, keep_links=False)
    from .classeur import _brut

    r = []
    for k in sorties:
        c = wb[k[0]].cell(k[1], k[2])
        r.append(fx.ErreurExcel(c.value) if c.data_type == "e" else _brut(c.value))
    wb.close()
    return r


# ------------------------------------------------------------------ écriture des entrées dans la copie

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main", "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
       "p": "http://schemas.openxmlformats.org/package/2006/relationships"}
_CELLULE = re.compile(r"<((?:\w+:)?)c\b((?:\s+[\w:]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*)\s*(?:/>|>(.*?)</\1c>)", re.S)
_ATTR = lambda n: re.compile(rf"\s+{n}\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")  # noqa: E731
_R, _T = _ATTR("r"), _ATTR("t")


def _parties(z: zipfile.ZipFile) -> dict[str, str]:
    """Nom de feuille → fichier XML."""
    wb = ElementTree.fromstring(z.read("xl/workbook.xml"))
    rel = {x.get("Id"): x.get("Target") for x in ElementTree.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    r = {}
    for s in wb.findall(".//m:sheets/m:sheet", _NS):
        c = rel[s.get(f"{{{_NS['r']}}}id")]
        r[s.get("name")] = c.lstrip("/") if c.startswith("/") else "xl/" + c
    return r


def renseigner(source: Path, cible: Path, entrees: dict[Cle, object]) -> None:
    """Copie le classeur en y plaçant les entrées et en retirant les résultats enregistrés : tout sera recalculé.

    Seules ces cellules changent. Une réécriture par une bibliothèque Excel perdrait ce qu'elle ne connaît pas.
    """
    with zipfile.ZipFile(source) as z:
        parties = _parties(z)
        inverse = {v: k for k, v in parties.items()}
        par_feuille: dict[str, dict[str, object]] = {}
        for (f, l, c), v in entrees.items():
            if f not in parties:
                raise DonneesInvalides(f"Feuille absente du classeur : {f}.")
            par_feuille.setdefault(f, {})[f"{fx.col_lettres(c)}{l}"] = v
        with zipfile.ZipFile(cible, "w", zipfile.ZIP_DEFLATED) as o:
            for i in z.infolist():
                d = z.read(i.filename)
                if i.filename in inverse:
                    d = _feuille(d.decode("utf-8"), par_feuille.get(inverse[i.filename], {}), inverse[i.filename]).encode("utf-8")
                o.writestr(i, d)


def _feuille(xml: str, valeurs: dict[str, object], nom: str) -> str:
    faites = set()

    def une(m):
        pre, attrs, corps = m[1], m[2] or "", m[3] or ""
        r = _R.search(attrs)
        a = (r[1] or r[2]) if r else ""
        if a in valeurs:
            faites.add(a)
            v, attrs = valeurs[a], _T.sub("", attrs)
            if isinstance(v, bool):
                return f'<{pre}c{attrs} t="b"><{pre}v>{int(v)}</{pre}v></{pre}c>'
            if isinstance(v, (int, float)):
                return f"<{pre}c{attrs}><{pre}v>{float(v)!r}</{pre}v></{pre}c>"
            return f'<{pre}c{attrs} t="inlineStr"><{pre}is><{pre}t xml:space="preserve">{escape(str(v))}</{pre}t></{pre}is></{pre}c>'
        if f"<{pre}f" in corps:
            return f"<{pre}c{_T.sub('', attrs)}>" + re.sub(rf"<{pre}v>.*?</{pre}v>|<{pre}v/>", "", corps, flags=re.S) + f"</{pre}c>"
        return m[0]

    r = _CELLULE.sub(une, xml)
    if manque := set(valeurs) - faites:
        raise DonneesInvalides(f"{nom} : la cellule d'entrée {sorted(manque)[0]} est vide dans le classeur intégré. Mettez-y une valeur dans Excel, enregistrez, puis intégrez à nouveau.")
    return r


__all__ = ["HOTES", "calculer", "chercher", "cle_depuis_adresse", "disponibles", "empreinte_contenu", "renseigner"]
