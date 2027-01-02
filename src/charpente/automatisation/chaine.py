"""Les étapes d'un projet, de la donnée au dossier, et leur enchaînement.

Chaque étape a une empreinte : celle de tout ce dont elle dépend (structure.dependances). Tant qu'elle ne change pas, l'étape reste à jour et n'est pas refaite. Chaque passage est inscrit dans la base, jamais modifié.

Trois niveaux :
- A, automatique : opération déterministe, faite sans demander ;
- B, proposé : le logiciel cherche une solution, l'utilisateur l'accepte ou non ; rien ne change sans cela ;
- C, visa : une personne nommée relit et signe. Le visa tombe dès que ce qu'il couvre change. Un visa dit qu'une personne a relu ; ce n'est pas le logiciel qui valide.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from .. import __version__
from ..domaine.erreurs import DonneesInvalides, ErreurCharpente, Interrompu
from ..donnees.base import EtapeFaite, Journal
from ..structure import dependances, doublons, selection
from ..structure.combinaisons import categorie_probable, reglages
from ..structure.generees import anciennes
from ..structure.modele import ModeleStructure

A_JOUR, A_REFAIRE, A_FAIRE, EN_ERREUR, EN_ATTENTE, A_COMPLETER = "À jour", "À refaire", "À faire", "En erreur", "En attente", "À compléter"
A_VISER, VISE, A_DECIDER, REFUSEE, SANS_OBJET = "À viser", "Visé", "À décider", "Écartée", "Sans objet"
FINIS = {A_JOUR, VISE, SANS_OBJET, A_DECIDER, REFUSEE}
SATISFAIT = "Contrôles satisfaits"


@dataclass(frozen=True)
class Etape:
    code: str
    nom: str
    niveau: str  # A, B ou C
    apres: tuple[str, ...]  # étapes qui doivent être à jour avant celle-ci
    but: str


ETAPES = (
    Etape("hypotheses", "Hypothèses et charges", "C", (), "Charges, coefficients, sol et réglages : ce que le calcul ne peut pas deviner."),
    Etape("combinaisons", "Combinaisons", "A", (), "EN 1990, refaites dès que la structure ou ses charges changent."),
    Etape("controle", "Contrôle du modèle", "A", ("combinaisons",), "Géométrie, liaisons, appuis, charges et données manquantes."),
    Etape("analyse", "Analyse de structure", "A", ("controle", "combinaisons"), "Efforts, déplacements et réactions."),
    Etape("descente", "Descente de charges", "A", ("analyse",), "Charges appliquées contre réactions, poteaux et appuis."),
    Etape("barres", "Vérification des barres", "A", ("analyse",), "Eurocode 3, toutes les barres."),
    Etape("proposition", "Profilés à renforcer", "B", ("barres",), "Cherche des profilés qui conviennent quand des barres ne passent pas."),
    Etape("assemblages", "Vérification des assemblages", "A", ("analyse",), "EN 1993-1-8, assemblages définis."),
    Etape("fondations", "Vérification des fondations", "A", ("analyse",), "EN 1997-1 et EN 1992-1-1, fondations définies."),
    Etape("plans", "Plans et nomenclatures", "A", ("controle", "assemblages"), "PDF, DXF et tableur, tirés de la maquette."),
    Etape("rapport", "Note de calcul", "A", ("descente", "barres", "assemblages", "fondations"), "PDF et tableur, d'après les seuls résultats à jour."),
    Etape("visa", "Relecture de l'ingénieur", "C", ("hypotheses", "rapport", "plans"), "Une personne nommée a relu le dossier entier."),
)
PAR_CODE = {e.code: e for e in ETAPES}


@dataclass
class Etat:
    etape: Etape
    statut: str
    resume: str = ""
    alerte: bool = False  # l'étape est faite, mais son résultat demande une action
    details: list[str] = field(default_factory=list)
    manques: list[str] = field(default_factory=list)
    fichiers: list[str] = field(default_factory=list)
    date: datetime | None = None
    duree: float = 0.0
    auteur: str = ""


@dataclass
class Sortie:
    resume: str
    alerte: bool = False
    details: list[str] = field(default_factory=list)
    fichiers: list[str] = field(default_factory=list)
    donnees: dict = field(default_factory=dict)
    statut: str = "fait"


@dataclass
class CompteRendu:
    faites: list[tuple[str, float]]
    gardees: list[str]  # déjà à jour : non refaites
    arret: str = ""


def _fr(x: float, k: int = 2) -> str:
    return f"{x:.{k}f}".replace(".", ",")


def _h(*x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()


class ServiceAutomatisation:
    def __init__(self, sessions: sessionmaker, projets, structure, rapports, catalogues, auteur=lambda: ""):
        self._s, self.projets, self.structure, self.rapports, self.catalogues, self._auteur = sessions, projets, structure, rapports, catalogues, auteur
        self._vus: tuple[str, list[str]] = ("", [])

    # ------------------------------------------------------------------ mémoire

    def _derniers(self, pid: str) -> dict[str, EtapeFaite]:
        with self._s() as s:
            r: dict[str, EtapeFaite] = {}
            for x in s.scalars(select(EtapeFaite).where(EtapeFaite.projet_id == pid).order_by(EtapeFaite.id)):
                r[x.etape] = x
        return r

    def historique(self, pid: str, code: str) -> list[EtapeFaite]:
        with self._s() as s:
            return list(s.scalars(select(EtapeFaite).where(EtapeFaite.projet_id == pid, EtapeFaite.etape == code).order_by(EtapeFaite.id.desc())))

    def _inscrire(self, pid: str, code: str, empreinte: str, x: Sortie, duree: float) -> None:
        with self._s.begin() as s:
            s.add(EtapeFaite(projet_id=pid, etape=code, empreinte=empreinte, statut=x.statut, resume=x.resume, detail={"alerte": x.alerte, "details": x.details, "fichiers": x.fichiers, **x.donnees},
                             duree=duree, auteur=self._auteur(), version=__version__))
            s.add(Journal(auteur=self._auteur(), projet_id=pid, categorie="Automatisation", action=f"{PAR_CODE[code].nom} : {x.resume}"[:250]))

    # ------------------------------------------------------------------ empreintes

    def _cles(self, pid: str, m: ModeleStructure) -> dict[str, str]:
        st = self.structure
        cat = _h(st.catalogues(m))
        p = self.projets.obtenir(pid)
        fiche = [p.reference, p.designation, p.client, p.localisation, p.responsable, p.description, p.statique, sorted((x.norme.code, x.norme.intitule, x.norme.edition) for x in p.normes)]
        analyse = st._empreinte(m)
        hyp = _h(m.model_dump(mode="json", include={"gravite", "cas", "charges_points", "charges_barres", "charges_panneaux", "deplacements_imposes", "surfaces", "options", "reglages", "sols", "approche_sol", "annexe", "seisme", "phases", "groupes_charges", "incompatibles", "independances"}))
        projet = sorted([h.code, h.categorie, h.libelle, h.valeur, h.unite, h.norme_code, h.origine] for h in p.hypotheses)
        declare = _h(hyp, projet, m.model_dump(mode="json", include={"verifications"}), [e.model_dump(mode="json", exclude={"rapport", "empreinte"}) for e in m.equipements])  # maintiens, positions de charge, données des constructeurs : ce que le calcul ne peut pas deviner
        k = {"controle": _h(m.empreinte_analyse(), cat, hyp, dependances.cle_controle(m)), "hypotheses": declare, "combinaisons": _h(selection.empreinte(m), cat, [c.model_dump() for c in m.combinaisons]), "analyse": analyse, "descente": _h(analyse, m.annexe.valeurs, m.annexe.psi, [f.model_dump() for f in m.fondations], hyp),  # l'équilibre EQU lit l'annexe
             **{x: st.cle(m, x) for x in ("barres", "assemblages", "fondations")}}
        k["proposition"] = k["barres"]
        k["plans"] = _h(st.cle(m, "documents"), k["assemblages"] if m.assemblages else "", fiche)  # l'état de chaque assemblage est écrit sur son plan, la fiche du projet dans son cartouche
        k["rapport"] = _h(k["descente"], k["barres"], k["assemblages"], k["fondations"], declare, fiche, m.model_dump(mode="json", exclude={"variantes"}), self.rapports.empreinte(pid))
        k["visa"] = _h(k["hypotheses"], k["rapport"], k["plans"])
        return {c: _h(__version__, v) for c, v in k.items()}  # une mise à jour du logiciel peut changer un résultat sans que rien d'autre ne change

    # ------------------------------------------------------------------ état

    def etat(self, pid: str) -> list[Etat]:
        m = self.structure.charger(pid)
        cles, vus, r = self._cles(pid, m), self._derniers(pid), []
        etats: dict[str, Etat] = {}
        for e in ETAPES:
            x = Etat(e, A_FAIRE)
            d = vus.get(e.code)
            objet, x.manques = self._objet(e.code, m, vus)
            if e.code == "controle" and not objet and not x.manques:
                x.manques = self._doubles(m, cles["controle"])
            attend = [PAR_CODE[c].nom for c in e.apres if etats[c].statut not in FINIS]
            if d is not None:
                x.date, x.duree, x.auteur = d.date, d.duree, d.auteur
            if objet:
                x.statut, x.resume, x.date, x.auteur, x.duree = SANS_OBJET, objet, None, "", 0.0
            elif d is not None and d.empreinte == cles[e.code] and not (attend and d.statut != "erreur"):
                x.resume, x.alerte, x.details, x.fichiers = d.resume, d.detail.get("alerte", False), d.detail.get("details", []), d.detail.get("fichiers", [])
                x.statut = {"erreur": EN_ERREUR, "vise": VISE, "propose": A_DECIDER, "ecarte": REFUSEE}.get(d.statut, A_JOUR)
                if x.fichiers and not all((self.projets.dossier(pid) / f).exists() for f in x.fichiers):
                    x.statut, x.resume = A_REFAIRE, "Un fichier produit a disparu du dossier du projet."
            elif e.code == "analyse" and self.structure.etat(pid) in ("à jour", "inexploitable") and not attend:
                x.statut = A_FAIRE if self.structure.etat(pid) != "à jour" else A_JOUR
                x.resume = "Faite depuis l'écran Structure."
            elif x.manques and e.niveau != "C":
                x.statut = A_COMPLETER
            elif attend:
                x.statut, x.resume = EN_ATTENTE, "Attend : " + ", ".join(attend).lower() + "."
            elif e.niveau == "C":
                x.statut, x.resume = A_VISER, ("Ce qui était visé a changé depuis." if d.version == __version__ else f"Visé avec la version {d.version} du logiciel : les résultats sont à refaire et à relire.") if d is not None and d.statut == "vise" else "Attend votre relecture."
            elif d is not None:
                x.statut, x.resume = A_REFAIRE, "Ses données ont changé depuis le dernier passage." if d.version == __version__ else f"Faite avec la version {d.version} du logiciel : ses calculs ont pu changer depuis."
            if x.manques and e.niveau == "C" and x.statut == A_VISER:
                x.statut = A_COMPLETER
            etats[e.code] = x
            r.append(x)
        return r

    def _objet(self, code: str, m: ModeleStructure, vus: dict) -> tuple[str, list[str]]:
        """(pourquoi l'étape n'a pas d'objet, ce qui manque pour la faire)."""
        if not m.barres:
            return ("", ["Dessinez la structure, ou lancez une conception automatique."]) if code == "controle" else ("La structure est vide.", [])
        if code == "combinaisons" and not m.selection:
            if m.combinaisons:
                return f"{len(m.combinaisons)} combinaison(s) saisies à la main : le logiciel ne les change pas.", []
            sans = [c.id for c in m.cas if c.nature not in ("Permanente", "Accidentelle") and categorie_probable(c) not in reglages(m).psi]
            return "", ([f"Choisissez la catégorie EN 1990 des cas : {', '.join(sans)}."] if sans else []) + ([] if any(c.nature == "Permanente" for c in m.cas) else ["Créez au moins un cas permanent."])
        if code == "assemblages" and not m.assemblages:
            return "Aucun assemblage défini.", []
        if code == "fondations" and not m.fondations:
            return "Aucune fondation définie.", []
        if code == "proposition" and (d := vus.get("barres")) is not None and not d.detail.get("faibles"):
            return "Aucune barre à renforcer.", []
        if code == "hypotheses":
            return "", self._manques(m)
        return "", []

    def _doubles(self, m: ModeleStructure, cle: str) -> list[str]:
        """Doubles comptages probables sans réponse. Ils ne sont pas prouvés : seul l'utilisateur sait si les deux charges sont distinctes."""
        if self._vus[0] != cle:
            self._vus = (cle, [f"{d.texte} Répondez dans l'écran Chargements, onglet Doubles comptages." for d in doublons.chercher(m, *self.structure.catalogues(m)) if d.ouvert and d.niveau == doublons.PROBABLE][:20])
        return self._vus[1]

    @staticmethod
    def _manques(m: ModeleStructure) -> list[str]:
        r = anciennes(m)
        if not m.annexe.confirmee:
            r.append("Annexe nationale : confirmez les valeurs employées (écran Hypothèses).")
        if sans := [c.id for c in m.cas if not c.origine.strip() and not any(x.cas == c.id for s in m.surfaces for x in s.charges) and not (c.poids_propre and not any(x.cas == c.id for x in m.charges_barres))]:
            r.append("Origine non renseignée pour les cas : " + ", ".join(sans[:10]) + ("…" if len(sans) > 10 else "") + ".")
        r += [f"Surface {s.id} : origine non renseignée pour « {c.libelle or c.cas} »." for s in m.surfaces for c in s.charges if not c.origine.strip()]
        r += [f"Sol {s.id} : origine des caractéristiques non renseignée (rapport géotechnique)." for s in m.sols if not s.origine.strip()]
        if sans_f := sum(bool(v.fleche_z or v.fleche_y) and not v.origine_fleche for v in m.verifications):
            r.append(f"Origine de la limite de flèche non renseignée pour {sans_f} barre(s).")
        return r

    # ------------------------------------------------------------------ exécution

    def executer(self, pid: str, jusqu_a: str = "", progres: Callable[[int, int], None] | None = None, dire: Callable[[str], None] | None = None) -> CompteRendu:
        """Fait, dans l'ordre, les étapes automatiques et les propositions qui ne sont pas à jour. S'arrête à la première erreur : la suite dépendrait d'un résultat faux.

        jusqu_a : seulement cette étape et celles dont elle dépend."""
        voulues = set(PAR_CODE)
        if jusqu_a:
            voulues, pile = set(), [jusqu_a]
            while pile:
                voulues.add(c := pile.pop())
                pile += PAR_CODE[c].apres
        cr, tentees = CompteRendu([], []), set()
        for rang, e in enumerate(ETAPES):
            if progres:
                progres(rang, len(ETAPES))
            if e.code not in voulues or e.niveau == "C":
                continue
            x = next(x for x in self.etat(pid) if x.etape is e)
            if x.statut in (A_JOUR, A_DECIDER, REFUSEE):
                cr.gardees.append(e.code)
                continue
            if x.statut in (SANS_OBJET, EN_ATTENTE, A_COMPLETER) or e.code in tentees:
                continue
            tentees.add(e.code)
            if dire:
                dire(e.nom)
            debut = time.perf_counter()
            avance = (lambda i, n, rang=rang: progres(rang, len(ETAPES))) if progres else None  # garde l'arrêt demandé possible pendant l'étape
            try:
                sortie = getattr(self, f"_{e.code}")(pid, avance)
            except Interrompu:
                raise
            except (ErreurCharpente, MemoryError) as err:
                sortie = Sortie(str(err).splitlines()[0][:400] if str(err) else "Mémoire insuffisante.", True, str(err).splitlines()[1:30], statut="erreur")
            duree = time.perf_counter() - debut
            self._inscrire(pid, e.code, self._cles(pid, self.structure.charger(pid))[e.code], sortie, duree)
            if sortie.statut == "erreur":
                cr.arret = f"{e.nom} : {sortie.resume}"
                break
            cr.faites.append((e.code, duree))
        if progres:
            progres(len(ETAPES), len(ETAPES))
        return cr

    def _controle(self, pid, avance) -> Sortie:
        c = self.structure.controler(self.structure.charger(pid))
        b, a = [x.texte for x in c if x.gravite == "bloquant"], [x.texte for x in c if x.gravite != "bloquant"]
        if b:
            return Sortie(f"{len(b)} défaut(s) empêchent le calcul.", True, b[:60], statut="erreur")
        return Sortie(f"Aucun défaut bloquant, {len(a)} point(s) à relire." if a else "Aucun défaut.", bool(a), a[:60])

    def _combinaisons(self, pid, avance) -> Sortie:
        m = self.structure.charger(pid)
        if m.selection:
            if not selection.perimee(m, *self.structure.catalogues(m)):
                return Sortie(f"{len(m.combinaisons)} combinaisons, à jour.", details=self._damiers(m))
            t = selection.regenerer(m, *self.structure.catalogues(m))
        else:
            r = reglages(m)
            t = f"{selection.creer(m, *self.structure.catalogues(m), r)}. {r.origine}"
        self.structure.enregistrer(pid, m, "Combinaisons générées par l'enchaînement automatique")
        return Sortie(t + ".", details=self._damiers(m))

    @staticmethod
    def _damiers(m: ModeleStructure) -> list[str]:
        q = [c.id for c in m.cas if c.nature == "Exploitation" and not c.groupe and not c.avec]
        if len(q) < 2 or (m.selection.get("reglages") or {}).get("damiers"):
            return []
        return [f"Exploitation : les cas {', '.join(q[:6])}{'…' if len(q) > 6 else ''} sont toujours pris ensemble : ce n'est pas toujours le plus défavorable. Si des zones peuvent être chargées séparément, réunissez leurs cas dans un groupe « travées alternées » (écran Chargements, Groupes de charges)."]

    def _analyse(self, pid, avance) -> Sortie:
        r = self.structure.analyser(pid, avance)
        if self.structure.etat(pid) == "inexploitable":
            return Sortie(r.avertissements[0], True, r.avertissements[1:], statut="erreur")
        return Sortie(f"{len(r.combinaisons)} combinaisons, {r.qualite['noeuds']} nœuds. Écart d'équilibre {r.qualite['equilibre']:.0e}.", bool(r.avertissements), r.avertissements)

    def _descente(self, pid, avance) -> Sortie:
        from ..rapports.tableurs import excel
        from ..structure.descente import tableaux

        d = self.structure.descente(pid)
        f = self._dossier(pid) / "descente_de_charges.xlsx"
        excel(tableaux(d), f)
        pire = max(d.cas, key=lambda c: c.ecart)
        faux = [a for a in d.avis if "s'écartent" in a]
        if faux:
            return Sortie("Les réactions ne redonnent pas les charges appliquées.", True, d.avis, statut="erreur")
        fort = max(((p, x["ELU"][2], x["ELU"][3]) for p, x in d.extremes.items() if "ELU" in x), key=lambda x: x[1], default=None)
        return Sortie(f"{len(d.cas)} cas équilibrés, écart {pire.ecart:.0e} kN au plus." + (f" Appui le plus chargé : {fort[0]}, {_fr(fort[1], 1)} kN sous {fort[2]}." if fort else ""), bool(d.avis), d.avis, [self._relatif(pid, f)])

    def _barres(self, pid, avance) -> Sortie:
        v = self.structure.verifications(pid, avance)
        ko = [x for x in v.values() if x.etat == "Non satisfait"]
        inc = [x for x in v.values() if x.etat not in (SATISFAIT, "Non satisfait", "Exclue")]
        t = lambda x: f"{x.barre} ({x.profil}) : {_fr(x.taux) if x.taux is not None else 'instable'}, {x.dominant.libelle.lower() if x.dominant else x.motif}" + (f" sous {x.dominant.source}" if x.dominant and x.dominant.source else "")  # noqa: E731
        ko.sort(key=lambda x: -(x.taux if x.taux is not None else 1e9))
        haut = max((x.taux for x in v.values() if x.taux is not None), default=0.0)
        return Sortie(f"{sum(x.etat == SATISFAIT for x in v.values())} barres sur {len(v)} satisfont les contrôles programmés, taux maximal {_fr(haut)}." + (f" {len(ko)} non satisfaite(s)." if ko else "") + (f" {len(inc)} incomplète(s)." if inc else ""),
                      bool(ko or inc), [t(x) for x in ko[:30]] + [f"{x.barre} : {x.etat.lower()}. {x.motif}".strip() for x in inc[:30]], donnees={"faibles": [x.barre for x in ko]})

    def _proposition(self, pid, avance) -> Sortie:
        """Même famille de profilés, à partir de l'actuel et plus lourd : renforce les groupes insuffisants, sans toucher aux autres."""
        from ..structure.optimisation import Groupe, Optimiseur, _masse, groupes_possibles
        from ..structure.equipements import FIGE, rails_tordus
        from ..structure.verification import CALCULES

        m = self.structure.charger(pid)
        faibles = set(self._derniers(pid)["barres"].detail.get("faibles", []))
        cat = {x.cle: x for x in self.catalogues.lister("profil")}
        groupes, figes, tordus = [], [], rails_tordus(m)
        for nom, ids in groupes_possibles(m).items():
            p = m.barre(ids[0]).profil
            if set(ids) & faibles & tordus:
                figes.append(f"{nom} : {FIGE}.")
            elif set(ids) & faibles and p in cat:
                kg = _masse(cat[p].caracteristiques)
                groupes.append(Groupe(nom, ids, p, [k for k, x in cat.items() if x.famille == cat[p].famille and _masse(x.caracteristiques) >= kg]))
        if not groupes:
            return Sortie("Aucun profilé n'est proposé pour ces barres.", True, figes, statut="ecarte")
        utiles = {b.profil for b in m.barres} | {c for g in groupes for c in g.candidats}
        r = Optimiseur(m, groupes, {k: cat[k].caracteristiques for k in utiles if k in cat}, self.structure.catalogues(m)[1], 1.0, avance).optimiser()
        if not r.abouti or r.modele is None:
            return Sortie("Aucun profilé plus lourd de la même famille ne suffit : revoyez la conception de ces barres.", True, [*figes, *r.remarques], statut="ecarte")
        change = {g.nom: (g.actuel, r.final.profils[g.nom], len(g.barres)) for g in r.groupes if r.final.profils[g.nom] != g.actuel}
        d = lambda k: cat[k].designation  # noqa: E731
        return Sortie(f"{len(change)} groupe(s) à renforcer, {_fr(r.final.masse - r.initial.masse, 0)} kg de plus. " + ("Les contrôles CALCULÉS passent après une nouvelle analyse, mais des barres restent incomplètes : voir le détail." if CALCULES in r.final.etats.values() else "Toutes les barres passent après une nouvelle analyse."), True,
                      [f"{n} : {d(a)} → {d(b)}, {k} barre(s), taux {_fr(r.final.taux[n] or 0)}" for n, (a, b, k) in change.items()] + figes + r.remarques,
                      donnees={"profils": {b.id: b.profil for b in r.modele.barres if b.profil != m.barre(b.id).profil}}, statut="propose")

    def _assemblages(self, pid, avance) -> Sortie:
        return self._pieces(self.structure.assemblages(pid), "assemblages")

    def _fondations(self, pid, avance) -> Sortie:
        return self._pieces(self.structure.fondations(pid), "fondations")

    @staticmethod
    def _pieces(v: dict, quoi: str) -> Sortie:
        ko = {i: x for i, x in v.items() if x.etat == "Non satisfait"}
        autres = {i: x for i, x in v.items() if x.etat not in (SATISFAIT, "Non satisfait")}
        taux = [x.taux for x in v.values() if getattr(x, "taux", None) is not None]
        return Sortie(f"{len(v) - len(ko) - len(autres)} {quoi} sur {len(v)} satisfont les contrôles programmés" + (f", taux maximal {_fr(max(taux))}." if taux else ".") + (f" {len(ko)} non satisfait(s)." if ko else "") + (f" {len(autres)} partiel(s) ou incomplet(s)." if autres else ""),
                      bool(ko or autres), [f"{i} : {x.etat.lower()}" + (f", taux {_fr(x.taux)}" if getattr(x, "taux", None) is not None else "") for i, x in [*ko.items(), *autres.items()][:40]])

    def _dossier(self, pid: str) -> Path:
        d = self.projets.dossier(pid) / "documents"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _relatif(self, pid: str, f: Path) -> str:
        return f.relative_to(self.projets.dossier(pid)).as_posix()

    def _plans(self, pid, avance) -> Sortie:
        from ..detail import plans
        from ..detail.nomenclature import tableaux
        from ..detail.pieces import modele_detail
        from ..rapports.tableurs import excel

        m, p = self.structure.charger(pid), self.projets.obtenir(pid)
        d = modele_detail(m, self.structure.catalogues(m)[0])
        etats = {i: v.etat for i, v in (self.structure.assemblages(pid) if m.assemblages else {}).items()}
        rev = sum(x.statut == "fait" for x in self.historique(pid, "plans"))
        ps = plans.dossier(d, m, plans.Options("A3", p.designation, p.reference, self._auteur(), str(rev), "À vérifier", True), etats=etats, avance=avance)
        ref = re.sub(r"[^\w-]+", "_", p.reference).strip("_") or "projet"
        cible = self._dossier(pid) / f"plans_{ref}_rev{rev}"
        fs = plans.enregistrer(ps, cible)
        excel(tableaux(d), cible / "nomenclatures.xlsx")
        bouts = 2 * len(m.barres) - len({(a.barre, a.bout) for a in m.assemblages})
        avis = ([f"{bouts} bout(s) de barre sans assemblage défini : leur longueur n'est pas une longueur de fabrication."] if bouts > 0 else []) + d.anomalies[:20]
        return Sortie(f"{len(ps)} plans et les nomenclatures, révision {rev}. À relire avant tout envoi en atelier.", bool(avis), avis, [self._relatif(pid, fs[0]), self._relatif(pid, cible / "nomenclatures.xlsx")])

    def _rapport(self, pid, avance) -> Sortie:
        m = self.structure.charger(pid)
        self.structure.verifications(pid)  # la note ne reprend que des résultats présents en mémoire et à jour
        if m.assemblages:
            self.structure.assemblages(pid)
        if m.fondations:
            self.structure.fondations(pid)
        fs = [self.rapports.generer(pid, g) for g in ("pdf", "xlsx")]
        b = self.structure.bilan(pid)
        return Sortie(f"Note produite. Projet : {b.qualification.statut.value.lower()}. {len(b.manques)} point(s) restent à justifier.", bool(b.manques), b.manques, [self._relatif(pid, f) for f in fs])

    # ------------------------------------------------------------------ décisions

    def viser(self, pid: str, code: str, commentaire: str = "") -> None:
        """Visa d'une personne nommée. Refusé s'il manque une donnée, ou si un contrôle du dossier n'est pas satisfait."""
        qui = self._auteur().strip()
        if not qui:
            raise DonneesInvalides("Votre nom est nécessaire pour viser : renseignez-le dans l'écran Paramètres.")
        etats = {x.etape.code: x for x in self.etat(pid)}
        x = etats[code]
        if x.etape.niveau != "C":
            raise DonneesInvalides(f"« {x.etape.nom} » ne se vise pas : c'est le logiciel qui la fait.")
        if x.manques:
            raise DonneesInvalides(["Des données manquent :", *x.manques])
        if x.statut != A_VISER:
            raise DonneesInvalides(f"« {x.etape.nom} » n'est pas à viser : {x.statut.lower()}. {x.resume}")
        if code == "visa":
            m = self.structure.charger(pid)
            for faire, objet in ((self.structure.verifications, True), (self.structure.assemblages, m.assemblages), (self.structure.fondations, m.fondations)):
                if objet and (ko := [i for i, v in faire(pid).items() if v.etat == "Non satisfait"]):
                    raise DonneesInvalides(f"Des contrôles ne sont pas satisfaits : {', '.join(ko[:10])}. Corrigez-les avant de viser le dossier.")
            if (reste := etats["rapport"].details) and not commentaire.strip():
                raise DonneesInvalides(["Le logiciel laisse des points à justifier. Dites dans le commentaire comment vous les avez traités :", *reste])
        self._inscrire(pid, code, self._cles(pid, self.structure.charger(pid))[code], Sortie(f"Relu par {qui}." + (f" {commentaire.strip()}" if commentaire.strip() else ""), statut="vise"), 0.0)

    def decider(self, pid: str, accepter: bool) -> None:
        """Applique la proposition de profilés, ou l'écarte. Accepter crée une nouvelle révision du modèle : tout ce qui en dépend est à refaire."""
        x = next(x for x in self.etat(pid) if x.etape.code == "proposition")
        if x.statut != A_DECIDER:
            raise DonneesInvalides("Aucune proposition à jour n'attend de décision.")
        d, m = self._derniers(pid)["proposition"], self.structure.charger(pid)
        if not accepter:
            self._inscrire(pid, "proposition", d.empreinte, Sortie("Proposition écartée. " + d.resume, True, d.detail["details"], statut="ecarte"), 0.0)
            return
        for i, p in d.detail["profils"].items():
            m.barre(i).profil = p
        self.structure.enregistrer(pid, m, f"Proposition acceptée : {len(d.detail['profils'])} barre(s) renforcée(s)")
