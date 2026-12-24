"""Reconnaissance des désignations de profilés dans les textes d'un plan. Reconnaître n'est pas valider."""

import re

from ..donnees.catalogues import normaliser

_N = r"\d+(?:[.,]\d+)?"
_MOTIFS = [
    r"\b(?:IPE\s?-?A?A?O?|IPN|HEA|HEB|HEM|UPN|UPE|UAP|UAC|IPEA|HD|HP)\s?-?\s?\d{2,4}(?:\s?[xX×]\s?\d+)?\b",
    r"\bHE\s?\d{2,4}\s?(?:AA|[ABM])\b",
    rf"\b(?:L|CORNI[ÈE]RE)\s?{_N}\s?[xX×*]\s?{_N}(?:\s?[xX×*]\s?{_N})?\b",
    rf"\b(?:TUBE|SHS|RHS|CHS|TCAR|TREC)\s?(?:[Øø]\s?)?{_N}(?:\s?[xX×*]\s?{_N}){{1,2}}\b",
    rf"\bPLAT\s?{_N}\s?[xX×*]\s?{_N}\b",
    r"\b[CZ]\s?\d{2,3}\s?[xX×]\s?\d+(?:[.,]\d+)?\b",
]
_RE = re.compile("|".join(_MOTIFS), re.IGNORECASE)


def designations(texte: str) -> list[str]:
    vus, r = set(), []
    for m in _RE.finditer(texte or ""):
        t = " ".join(m.group().split())
        if normaliser(t) not in vus:
            vus.add(normaliser(t))
            r.append(t)
    return r
