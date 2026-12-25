"""Contrôle de concordance : le logiciel doit retrouver les valeurs calculées par Excel lui-même.

Les valeurs de référence sont lues dans le classeur (dernier calcul enregistré par Excel), jamais saisies
par le logiciel. Critère : écart relatif < 0,01 %, écart absolu près de zéro ; textes, logiques et statuts
strictement identiques. Réussir ce contrôle ne prouve PAS la conformité réglementaire.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..domaine.erreurs import DonneesInvalides
from . import formules as fx
from .classeur import Contenu, adresse, cle_depuis_adresse, fermeture
from .paquet import CasReference, MoteurClasseur, Paquet, _depuis_cellule, instancier

TOLERANCE_RELATIVE = 1e-4
ABSOLU_PAR_DEFAUT = 1e-9
CAS_MINIMUM = 3


@dataclass
class Ecart:
    cas: str
    libelle: str
    excel: object
    logiciel: object
    ecart_relatif: float | None
    accepte: bool
    intermediaire: bool = False


@dataclass
class RapportConcordance:
    ecarts: list[Ecart] = field(default_factory=list)
    nb_cas: int = 0
    nb_cas_distincts: int = 0

    @property
    def nb_comparaisons(self):
        return len(self.ecarts)

    @property
    def refus(self) -> list[Ecart]:
        return [e for e in self.ecarts if not e.accepte]

    @property
    def concordant(self) -> bool:
        return bool(self.ecarts) and not self.refus

    @property
    def ecart_max(self) -> float:
        return max((e.ecart_relatif for e in self.ecarts if e.ecart_relatif is not None), default=0.0)

    def manques(self) -> list[str]:
        m = []
        if not self.ecarts:
            m.append("Aucune comparaison réalisée.")
        if self.refus:
            m.append(f"{len(self.refus)} écart(s) hors tolérance à expliquer.")
        if self.nb_cas_distincts < CAS_MINIMUM:
            m.append(f"{self.nb_cas_distincts} cas distinct(s) sur {CAS_MINIMUM} au minimum : enregistrez dans Excel "
                     "des copies du classeur avec d'autres données d'entrée, puis ajoutez-les.")
        return m

    @property
    def suffisant(self) -> bool:
        return not self.manques()


def comparer_valeurs(excel, logiciel, absolu: float = ABSOLU_PAR_DEFAUT) -> tuple[bool, float | None]:
    if isinstance(logiciel, fx.ErreurExcel):
        logiciel = logiciel.code
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    if num(excel) and num(logiciel):
        d = abs(excel - logiciel)
        if d <= absolu:
            return True, 0.0 if excel == 0 else d / abs(excel)
        if excel == 0:
            return False, None
        r = d / abs(excel)
        return r < TOLERANCE_RELATIVE, r
    vide = (None, "")
    if excel in vide and logiciel in vide:
        return True, None
    if type(excel) is not type(logiciel):
        return False, None
    return excel == logiciel, None


def cas_depuis_contenu(p: Paquet, contenu: Contenu, nom: str) -> CasReference:
    """Extrait un cas de référence d'une copie du classeur, après avoir vérifié que ses formules sont identiques."""
    if p.genre not in ("classeur", "tableur"):
        raise DonneesInvalides("Pour un module local, les cas de référence se saisissent à la main.")
    if p.genre == "tableur":
        from .tableur import empreinte_contenu

        if empreinte_contenu(contenu, {cle_depuis_adresse(e.cellule) for e in p.entrees}) != p.contenu_empreinte:
            raise DonneesInvalides("Cette copie diffère du classeur intégré ailleurs que dans les entrées déclarées. Soit une entrée a été oubliée lors de l'intégration, soit le classeur a été modifié : "
                                   "le cas n'est pas utilisable.")
    differentes = []
    for a, v in p.cellules.items():
        k = cle_depuis_adresse(a)
        if contenu.cellules.get(k) != v:
            differentes.append(a)
    if differentes:
        raise DonneesInvalides(
            f"Cette copie diffère du moteur intégré sur {len(differentes)} cellule(s) qui ne sont pas des entrées "
            f"déclarées (première : {differentes[0]}). Soit une entrée a été oubliée lors de l'intégration, soit le "
            "classeur a été modifié : le cas n'est pas utilisable.")
    entrees = {e.spec.code: _depuis_cellule(contenu.valeurs_excel.get(cle_depuis_adresse(e.cellule)), e.spec)
               for e in p.entrees}
    sorties, manquantes = {}, []
    for s in p.sorties:
        k = cle_depuis_adresse(s.cellule)
        if k not in contenu.valeurs_excel:
            manquantes.append(s.spec.libelle)
        sorties[s.spec.code] = contenu.valeurs_excel.get(k)
    if len(manquantes) == len(p.sorties):
        raise DonneesInvalides("Aucune valeur calculée dans ce fichier : ouvrez-le dans Excel, laissez-le calculer, "
                               "enregistrez-le, puis recommencez.")
    if p.genre == "tableur":  # le tableur ne rend que les sorties demandées
        return CasReference(nom=nom, entrees=entrees, sorties=sorties, origine=f"Valeurs enregistrées dans le classeur (empreinte {contenu.empreinte[:12]})")
    utiles = fermeture(contenu, [cle_depuis_adresse(s.cellule) for s in p.sorties],
                       {cle_depuis_adresse(e.cellule) for e in p.entrees})
    inter = {adresse(k): contenu.valeurs_excel[k] for k in sorted(utiles)
             if contenu.est_formule(k) and k in contenu.valeurs_excel}
    return CasReference(nom=nom, entrees=entrees, sorties=sorties, intermediaires=inter,
                        origine=f"Valeurs calculées par Excel (empreinte {contenu.empreinte[:12]})")


def controler(p: Paquet, cas: list[CasReference], dossier: Path | None = None) -> RapportConcordance:
    m = instancier(p, dossier)
    r = RapportConcordance(nb_cas=len(cas),
                           nb_cas_distincts=len({repr(sorted(c.entrees.items())) for c in cas}))
    for c in cas:
        entrees = {k: v for k, v in c.entrees.items() if v is not None}
        try:
            if isinstance(m, MoteurClasseur):
                ev = m.evaluateur(entrees)
                obtenu = {code: ev.valeur(*k) for code, k in m._sorties.items()}
            else:
                ev, obtenu = None, m._executer(entrees)
        except Exception as e:  # noqa: BLE001 — tout échec est un écart, pas un plantage
            r.ecarts.append(Ecart(c.nom, f"Exécution interrompue ({type(e).__name__})", None, None, None, False))
            continue
        for s in p.sorties:
            code = s.spec.code
            ok, rel = comparer_valeurs(c.sorties.get(code), obtenu.get(code), s.spec.tolerance_absolue)
            r.ecarts.append(Ecart(c.nom, s.spec.libelle, c.sorties.get(code), obtenu.get(code), rel, ok))
        if ev is not None:
            sorties = {cle_depuis_adresse(s.cellule) for s in p.sorties}
            for a, attendu in c.intermediaires.items():
                k = cle_depuis_adresse(a)
                if k in sorties:
                    continue
                v = ev.valeur(*k)
                ok, rel = comparer_valeurs(attendu, v)
                r.ecarts.append(Ecart(c.nom, a, attendu, v, rel, ok, True))
    return r
