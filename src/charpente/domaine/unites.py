"""Unités : écriture usuelle des bureaux d'études -> Pint, conversions contrôlées."""

import re
from functools import lru_cache

import pint

from .erreurs import ErreurUnite

ureg = pint.UnitRegistry(autoconvert_offset_to_baseunit=False)

SANS_UNITE = "-"
# Seules les unités du métier sont admises : sinon « A » serait lu comme des ampères et « B » comme des bels.
_ADMISES = {"mm", "cm", "dm", "m", "ml", "km", "inch", "ft", "g", "kg", "t", "T", "N", "daN", "kN", "MN", "Nm", "daNm", "kNm", "MNm",
            "Pa", "kPa", "MPa", "GPa", "bar", "rad", "mrad", "deg", "K", "s", "h"}
_EXPOSANTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")

UNITES_COURANTES = [
    "-", "%", "mm", "cm", "m", "mm²", "cm²", "m²", "mm³", "cm³", "m³", "mm⁴", "cm⁴", "m⁴", "cm⁶",
    "kg", "t", "kg/m", "kg/m²", "kg/m³", "N", "daN", "kN", "N/m", "daN/m", "kN/m",
    "daN/m²", "kN/m²", "kN/m³", "N.m", "daN.m", "kN.m", "Pa", "MPa", "GPa", "N/mm²", "daN/mm²",
    "daN/cm²", "bar", "°", "rad", "m/s", "km/h", "°C", "1/K",
]


@lru_cache(maxsize=512)
def _analyser(unite: str) -> pint.Unit:
    texte = (unite or "").strip()
    if texte in ("", "-", "—", "sans", "sans unité", "adim"):
        return ureg.dimensionless
    if texte == "%":
        return ureg.percent
    if texte in ("°", "deg", "degré", "degrés"):
        return ureg.degree
    if texte in ("°C", "degC"):
        return ureg.degC
    if set(re.findall(r"[A-Za-zÀ-ÿ']+", texte)) - _ADMISES or not re.search(r"[A-Za-z]", texte):
        raise ErreurUnite(f"Unité non reconnue : « {unite} ».")
    texte = re.sub(r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+)", lambda m: "**" + m.group(1).translate(_EXPOSANTS), texte)
    texte = texte.replace("^", "**").replace("·", "*").replace("×", "*").replace("⋅", "*")
    texte = re.sub(r"(?<=[A-Za-zµ])\.(?=[A-Za-zµ])", "*", texte)
    # « ml » en charpente = mètre linéaire, jamais millilitre.
    texte = re.sub(r"\bml\b", "m", texte)
    texte = re.sub(r"\b(da|k|M)?Nm\b", lambda m: f"{m.group(1) or ''}N*m", texte)
    # cm4 -> cm**4
    texte = re.sub(r"\b([A-Za-zµ]+?)(\d)\b", r"\1**\2", texte)
    texte = re.sub(r"\bT\b", "t", texte)
    try:
        return ureg.parse_units(texte) if "1/" not in texte else (1 * ureg.parse_expression(texte)).units
    except Exception as exc:
        raise ErreurUnite(f"Unité non reconnue : « {unite} ».") from exc


def unite_valide(unite: str) -> bool:
    try:
        _analyser(unite)
        return True
    except ErreurUnite:
        return False


def compatibles(a: str, b: str) -> bool:
    ua, ub = _analyser(a), _analyser(b)
    return ua.dimensionality == ub.dimensionality


def meme_unite(a: str, b: str) -> bool:
    return _analyser(a) == _analyser(b)


def convertir(valeur: float, de: str, vers: str) -> float:
    """Convertit sans arrondi. Refuse toute conversion entre grandeurs différentes."""
    ua, ub = _analyser(de), _analyser(vers)
    if ua == ub:
        return valeur
    if ua.dimensionality != ub.dimensionality:
        raise ErreurUnite(f"Conversion impossible de « {de} » vers « {vers} » : grandeurs différentes.")
    # Un nombre pur et un angle ont la même dimension pour Pint : on refuse ce mélange silencieux.
    angle = {ureg.degree, ureg.radian}
    if (ua in angle) != (ub in angle):
        raise ErreurUnite(f"Conversion refusée entre « {de} » et « {vers} » : angle et nombre sans unité.")
    return float(ureg.Quantity(valeur, ua).to(ub).magnitude)
