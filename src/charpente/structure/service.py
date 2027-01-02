"""Service structure : révisions du modèle, analyses figées, lien avec les éléments du projet."""

from __future__ import annotations

import hashlib
import json
import shutil

from sqlalchemy import func, literal_column, select
from sqlalchemy.orm import sessionmaker

from .. import __version__
from ..domaine.erreurs import DonneesInvalides, ErreurCharpente, IntegriteCompromise
from ..domaine.unites import convertir
from ..donnees.base import AnalyseEnregistree, Journal, Materiau, ModeleEnregistre, Profil, nouvel_id
from . import dependances, selection
from .analytique import Constat, controler
from .assemblages import verifier_assemblages
from .bilan import Bilan, bilan_projet
from .equipements import perimes as equipements_perimes
from .fondations import elargir_fut, proposer, regrouper, reporter_beton, verifier_fondations
from .modele import ModeleStructure
from .resultats import INEXPLOITABLE, ResultatAnalyse, analyser
from .solveur import SIGNATURE
from .verification import verifier_modele

ORDRE = literal_column("analyses.rowid")  # ordre d'enregistrement : l'horloge du poste peut reculer, ou un projet venir d'un poste en avance

NATURE_ELEMENT = "Barre"


class ServiceStructure:
    def __init__(self, sessions: sessionmaker, projets, auteur=lambda: ""):
        self._s, self.projets, self._auteur = sessions, projets, auteur
        self._cache: tuple[str, ResultatAnalyse] | None = None
        self._etat_connu: tuple = (None, "absente")
        self._verif: tuple | None = None
        self._assem: tuple | None = None
        self._fond: tuple | None = None

    # -- modèle

    def revision(self, pid: str) -> int:
        with self._s() as s:
            return s.scalar(select(func.max(ModeleEnregistre.revision)).where(ModeleEnregistre.projet_id == pid)) or 0

    def marque(self, pid: str) -> tuple | None:
        """Ce qui identifie la révision courante : deux bases restaurées l'une après l'autre peuvent porter le même numéro."""
        with self._s() as s:
            x = s.execute(select(ModeleEnregistre.id, ModeleEnregistre.revision, ModeleEnregistre.empreinte, ModeleEnregistre.date).where(ModeleEnregistre.projet_id == pid).order_by(ModeleEnregistre.revision.desc()).limit(1)).first()
        return tuple(x) if x else None

    def marque_export(self, pid: str, m: ModeleStructure) -> str:
        """Ce qu'un fichier sorti du logiciel dit de son origine : sans cela, rien ne distingue un fichier de fabrication périmé d'un bon."""
        x = self.marque(pid)
        juste = x is not None and x[2] == m.empreinte()
        return f"{f'révision {x[1]}' if juste else 'modèle non enregistré'} du modèle, empreinte {m.empreinte()[:10]}, logiciel {__version__}"

    def charger(self, pid: str, revision: int | None = None) -> ModeleStructure:
        with self._s() as s:
            q = select(ModeleEnregistre).where(ModeleEnregistre.projet_id == pid)
            q = q.where(ModeleEnregistre.revision == revision) if revision else q.order_by(ModeleEnregistre.revision.desc()).limit(1)
            x = s.scalar(q)
        return ModeleStructure.model_validate(x.contenu) if x else ModeleStructure()

    def enregistrer(self, pid: str, m: ModeleStructure, action: str = "Modèle de structure enregistré") -> int:
        """Nouvelle révision, seulement si le modèle a changé. Les précédentes restent consultables."""
        emp = m.empreinte()
        with self._s.begin() as s:
            d = s.scalar(select(ModeleEnregistre).where(ModeleEnregistre.projet_id == pid).order_by(ModeleEnregistre.revision.desc()).limit(1))
            if d is not None and d.empreinte == emp:
                return d.revision
            n = (d.revision if d else 0) + 1
            s.add(ModeleEnregistre(projet_id=pid, revision=n, contenu=m.model_dump(mode="json"), empreinte=emp, auteur=self._auteur()))
            s.add(Journal(auteur=self._auteur(), projet_id=pid, categorie="Structure", action=f"{action} (révision {n})",
                          detail={"points": len(m.points), "barres": len(m.barres)}))
            return n

    def revisions(self, pid: str) -> list[ModeleEnregistre]:
        with self._s() as s:
            return list(s.scalars(select(ModeleEnregistre).where(ModeleEnregistre.projet_id == pid).order_by(ModeleEnregistre.revision.desc())))

    # -- catalogues utiles au modèle

    def catalogues(self, m: ModeleStructure, bracons: bool = True) -> tuple[dict[str, dict], dict[str, dict]]:
        pieces = [*m.barres, *(m.bracons if bracons else [])]
        with self._s() as s:
            p = {x.cle: x.caracteristiques for x in s.scalars(select(Profil).where(Profil.cle.in_({b.profil for b in pieces})))}
            t = {x.cle: x.caracteristiques for x in s.scalars(select(Materiau).where(Materiau.cle.in_({b.materiau for b in pieces} | {x.materiau for x in m.panneaux})))}
        return p, t

    def controler(self, m: ModeleStructure) -> list[Constat]:
        return controler(m, *self.catalogues(m))

    # -- analyse

    def _empreinte(self, m: ModeleStructure) -> str:
        """Modèle et valeurs de catalogue : si l'un change, l'analyse est périmée."""
        return hashlib.sha256((m.empreinte_analyse() + json.dumps(self.catalogues(m, bracons=False), sort_keys=True)).encode()).hexdigest()

    def analyser(self, pid: str, progres=None) -> ResultatAnalyse:
        """Un modèle modifié depuis la génération de ses combinaisons les voit refaites d'abord, dans une nouvelle révision. Une analyse interrompue n'enregistre aucun résultat."""
        m = self.charger(pid)
        if selection.perimee(m, *self.catalogues(m)):
            bilan = selection.regenerer(m, *self.catalogues(m))
            self.enregistrer(pid, m, f"Combinaisons refaites après modification du modèle ou mise à jour du logiciel : {bilan}")
        ident = nouvel_id()
        try:
            r = analyser(m, *self.catalogues(m), progres=progres, dossier=self._dossier(pid) / ident)
        except MemoryError:
            raise DonneesInvalides("Mémoire insuffisante pour analyser cette structure sur ce poste : aucun résultat n'est rendu. Fermez d'autres logiciels, calculez au premier ordre, ou partagez la structure.") from None
        rev = self.revision(pid)
        with self._s.begin() as s:
            s.add(AnalyseEnregistree(id=ident, projet_id=pid, revision=rev, empreinte=self._empreinte(m), solveur=r.solveur,
                                     resultat=r.en_json(), auteur=self._auteur()))
            s.add(Journal(auteur=self._auteur(), projet_id=pid, categorie="Structure", action=f"Analyse de la révision {rev}",
                          detail={"solveur": r.solveur, **r.qualite}))
        self._cache = (ident, r)
        for d in self._dossier(pid).glob("*"):  # états d'une analyse remplacée : la base en garde la révision, les combinaisons et l'empreinte
            if d.name != ident:
                shutil.rmtree(d, ignore_errors=True)  # un fichier encore ouvert sous Windows sera repris à l'analyse suivante
        return r

    def purger(self) -> None:
        """À l'ouverture : efface les états complets qui ne servent plus à aucune analyse en cours, laissés par un projet supprimé, une analyse remplacée ou un arrêt brutal."""
        racine = self.projets.emp.resultats
        if not racine.is_dir():
            return
        with self._s() as s:
            for p in racine.iterdir():
                garde = s.scalar(select(AnalyseEnregistree.id).where(AnalyseEnregistree.projet_id == p.name).order_by(ORDRE.desc()).limit(1))
                for d in [p] if garde is None else [d for d in p.iterdir() if d.name != garde]:
                    shutil.rmtree(d, ignore_errors=True)

    def _dossier(self, pid: str):
        return self.projets.emp.resultats / pid

    def derniere(self, pid: str) -> tuple[AnalyseEnregistree, ResultatAnalyse] | None:
        with self._s() as s:
            x = s.scalar(select(AnalyseEnregistree).where(AnalyseEnregistree.projet_id == pid).order_by(ORDRE.desc()).limit(1))
        if x is None:
            return None
        if self._cache is None or self._cache[0] != x.id:
            try:
                self._cache = (x.id, ResultatAnalyse.depuis_json(x.resultat, self._dossier(pid) / x.id))
            except IntegriteCompromise:  # gros résultats absents (autre poste, sauvegarde restaurée) ou altérés : l'analyse est à relancer
                return None
        return x, self._cache[1]

    def etat(self, pid: str) -> str:
        """« absente », « à jour », « périmée » ou « inexploitable ». Seule une analyse « à jour » alimente calculs et rapports.

        Toute modification de modèle ou de catalogue écrit une ligne au journal : son dernier numéro sert de clé de cache.
        """
        with self._s() as s:
            cle = (pid, s.scalar(select(func.max(Journal.id))))
        if self._etat_connu[0] != cle:
            d = self.derniere(pid)
            m = None if d is None else self.charger(pid)
            e = "absente" if m is None else "à jour" if d[0].solveur == SIGNATURE and d[0].empreinte == self._empreinte(m) and not equipements_perimes(m) else "périmée"
            if e == "à jour" and any(a.startswith(INEXPLOITABLE) for a in d[1].avertissements):
                e = "inexploitable"
            self._etat_connu = (cle, e)
        return self._etat_connu[1]

    def extraire_partie(self, pid: str, barres: list[str], reference: str, designation: str = "", combinaisons: list[str] | None = None) -> tuple[str, float]:
        """Nouveau projet avec ces seules barres, tenues comme dans la structure complète. Rend son identifiant et l'écart constaté avec elle ; rien n'est créé si les efforts ne se retrouvent pas."""
        from . import parties

        self.verifier_pret(pid)
        m, r = self.charger(pid), self.derniere(pid)[1]
        x = parties.extraire(m, r, barres, combinaisons)
        e = parties.ecart(r, analyser(x, *self.catalogues(x)), [c.id for c in x.combinaisons])
        if e > parties.TOLERANCE:
            raise DonneesInvalides(f"La partie ne redonne pas les efforts de la structure complète (écart de {100 * e:.2g} %) : elle n'est pas créée. Vérifiez que la partie se tient sur ses points de coupure.".replace(".", ",", 1))
        source = self.projets.obtenir(pid)
        neuf = self.projets.creer(reference=reference, designation=designation or f"Partie de {source.reference}").id
        self.enregistrer(neuf, x, f"Partie extraite de {source.reference} : {len(x.barres)} barres")
        return neuf, e

    # -- lien avec les éléments du projet

    def synchroniser_elements(self, pid: str) -> dict[str, list[str]]:
        """Crée ou met à jour un élément par barre. Un élément modifié est à valider de nouveau ; aucun n'est supprimé."""
        m = self.charger(pid)
        p = self.projets.obtenir(pid)
        with self._s() as s:
            prof = {x.cle: x.id for x in s.scalars(select(Profil))}
            mat = {x.cle: x.id for x in s.scalars(select(Materiau))}
        existants = {e.repere: e for e in p.elements}
        bilan: dict[str, list[str]] = {"crees": [], "modifies": [], "orphelins": [], "conflits": []}
        for b in m.barres:
            e = existants.get(b.id)
            if e is not None and (e.geometrie or {}).get("barre") != b.id:
                bilan["conflits"].append(b.id)  # même repère saisi à la main : on n'y touche pas
                continue
            d = {"repere": b.id, "longueur": round(m.longueur(b), 9), "longueur_unite": "m", "geometrie": {"barre": b.id},
                 "profil_id": prof.get(b.profil), "materiau_id": mat.get(b.materiau)}
            if e is None:
                self.projets.enregistrer_element(pid, nature=b.nature or NATURE_ELEMENT, source="Modèle de structure", **d)
                bilan["crees"].append(b.id)
            elif any(getattr(e, k) != v for k, v in d.items()):
                self.projets.enregistrer_element(pid, e.id, **d)
                bilan["modifies"].append(b.id)
        barres = {b.id for b in m.barres}
        bilan["orphelins"] = [e.repere for e in p.elements if (e.geometrie or {}).get("barre") not in (None, *barres)]
        return bilan

    def ecart_element(self, m: ModeleStructure, e) -> str:
        """Un élément tiré d'une barre doit lui rester identique, sinon les efforts et la section calculée ne correspondent plus."""
        barre = (e.geometrie or {}).get("barre")
        if not isinstance(barre, str):
            return ""
        b = next((x for x in m.barres if x.id == barre), None)
        if b is None:
            return f"la barre {barre} n'existe plus dans le modèle de structure"
        d = []
        if (e.profil.cle if e.profil else "") != b.profil:
            d.append("profilé")
        if (e.materiau.cle if e.materiau else "") != b.materiau:
            d.append("matériau")
        if e.longueur is None or abs(convertir(e.longueur, e.longueur_unite, "m") - m.longueur(b)) > 1e-6:
            d.append("longueur")
        return f"{', '.join(d)} différent(s) du modèle de structure" if d else ""

    def _cle(self, d, m: ModeleStructure, resultat: str) -> tuple[str, str]:
        """Ce dont dépend une vérification : l'analyse, la part du modèle qu'elle lit, et les valeurs de catalogue, y compris celles que l'analyse n'emploie pas (bracons, acier des platines)."""
        return d[0].id, self.cle(m, resultat)

    def cle(self, m: ModeleStructure, resultat: str) -> str:
        """Empreinte de tout ce dont dépend ce résultat, analyse et catalogues compris : tant qu'elle ne change pas, il reste à jour."""
        cat = self._catalogues_assemblages(m) if resultat == "assemblages" else self.catalogues(m)
        return f"{__version__}:" + dependances.cle(m, resultat, "" if resultat == "documents" else self._empreinte(m), hashlib.sha256(json.dumps(cat, sort_keys=True).encode()).hexdigest())

    def verifications(self, pid: str, progres=None) -> dict:
        """Contrôles Eurocode 3 de toutes les barres. Refusé si l'analyse n'est pas à jour ; gardé en mémoire tant que rien ne change."""
        self.verifier_pret(pid)
        m = self.charger(pid)
        d = self.derniere(pid)
        cle = self._cle(d, m, "barres")
        if self._verif is None or self._verif[0] != cle:
            self._verif = (cle, verifier_modele(m, d[1], *self.catalogues(m), progres=progres))
        return self._verif[1]

    def verifications_connues(self, pid: str) -> dict | None:
        """Derniers contrôles des barres, seulement s'ils correspondent au modèle et à l'analyse actuels."""
        d = self.derniere(pid)
        if d and self._verif and self.etat(pid) == "à jour" and self._verif[0] == self._cle(d, self.charger(pid), "barres"):
            return self._verif[1]
        return None

    def creer_bracons(self, pid: str) -> str:
        """Un bracon à chaque maintien de semelle inférieure déclaré, dans la plus légère cornière du catalogue qui convienne. Remplace les bracons existants."""
        from . import bracons
        from .verification import acier_du_catalogue, section_du_catalogue

        self.verifier_pret(pid)
        m = self.charger(pid)
        m.bracons = bracons.generer(m)
        if not m.bracons:
            raise DonneesInvalides("Aucun bracon à créer : déclarez d'abord, dans les paramètres des arbalétriers, des maintiens de la section entière ou de la semelle inférieure au droit de pannes du modèle.")
        profils, materiaux = self.catalogues(m)
        with self._s() as s:
            corn = {x.cle: x.caracteristiques for x in s.scalars(select(Profil).where(Profil.cle.in_(bracons.CORNIERES)))}
        profils = {**corn, **profils}

        def section_de(b):
            x = section_du_catalogue(b.profil, profils[b.profil])
            return x, acier_du_catalogue(b.materiau, materiaux[b.materiau], x.t_max)

        t = bracons.dimensionner(m, self.derniere(pid)[1], section_de, corn)
        self.enregistrer(pid, m, "Bracons créés")
        return t

    def _catalogues_assemblages(self, m: ModeleStructure) -> tuple[dict, dict]:
        """Avec les aciers propres aux platines."""
        profils, materiaux = self.catalogues(m)
        with self._s() as s:
            materiaux |= {x.cle: x.caracteristiques for x in s.scalars(select(Materiau).where(Materiau.cle.in_({a.acier for a in m.assemblages if a.acier})))}
        return profils, materiaux

    def assemblages(self, pid: str) -> dict:
        """Contrôles EN 1993-1-8 des assemblages définis."""
        self.verifier_pret(pid)
        m, d = self.charger(pid), self.derniere(pid)
        cle = self._cle(d, m, "assemblages")
        if self._assem is None or self._assem[0] != cle:
            self._assem = (cle, verifier_assemblages(m, d[1], *self._catalogues_assemblages(m)))
        return self._assem[1]

    def assemblages_connus(self, pid: str) -> dict | None:
        """Derniers contrôles, seulement s'ils correspondent au modèle et à l'analyse actuels."""
        d = self.derniere(pid)
        if d and self._assem and self.etat(pid) == "à jour" and self._assem[0] == self._cle(d, self.charger(pid), "assemblages"):
            return self._assem[1]
        return None

    def fondations(self, pid: str) -> dict:
        """Contrôles EN 1997-1 et EN 1992-1-1 des fondations définies."""
        self.verifier_pret(pid)
        m, d = self.charger(pid), self.derniere(pid)
        cle = self._cle(d, m, "fondations")
        if self._fond is None or self._fond[0] != cle:
            self._fond = (cle, verifier_fondations(m, d[1], self.catalogues(m)[0]))
        return self._fond[1]

    def fondations_connues(self, pid: str) -> dict | None:
        """Derniers contrôles, seulement s'ils correspondent au modèle et à l'analyse actuels."""
        d = self.derniere(pid)
        if d and self._fond and self.etat(pid) == "à jour" and self._fond[0] == self._cle(d, self.charger(pid), "fondations"):
            return self._fond[1]
        return None

    def dimensionner_fondations(self, pid: str, modele=None, ids: list[str] | None = None) -> list[str]:
        """modele : fondation type dont on reprend le sol, la profondeur, les matériaux et le fût, pour tous les appuis. Sinon, redimensionne celles de `ids`.

        Les combinaisons déterminantes sont recherchées de nouveau, réactions d'appui comprises, puis l'analyse refaite. Rend ce qui n'a pas pu être dimensionné."""
        m = self.charger(pid)
        profils, materiaux = self._catalogues_assemblages(m)
        if modele is not None:
            m.fondations = regrouper(m, modele, profils)
        if not m.fondations:
            raise DonneesInvalides("Aucune fondation à dimensionner.")
        self.enregistrer(pid, m, "Fondations à dimensionner")
        r = self.analyser(pid) if self.etat(pid) != "à jour" else self.derniere(pid)[1]
        m, refus = self.charger(pid), []
        for i, f in enumerate(m.fondations):
            if ids is None or f.id in ids:
                try:
                    if modele is not None:  # un fût choisi par l'utilisateur n'est pas changé
                        f, alerte = elargir_fut(m, r, profils, materiaux, f)
                        refus += [alerte] if alerte else []
                    m.fondations[i] = proposer(m, r, profils, f)
                except DonneesInvalides as e:
                    refus.append(str(e))
        reporter_beton(m)
        self.enregistrer(pid, m, "Fondations dimensionnées")
        return refus

    def reprendre_rigidites(self, pid: str) -> dict:
        """Rigidité calculée de chaque assemblage, inscrite dans le modèle, jusqu'à accord avec l'analyse. Enregistre une nouvelle révision et son analyse."""
        from . import rigidites as rg

        self.verifier_pret(pid)
        m = self.charger(pid)
        profils, materiaux = self.catalogues(m)

        def calcul(x):
            if selection.perimee(x, profils, materiaux):
                selection.regenerer(x, profils, materiaux)
            return analyser(x, profils, materiaux)

        _, rig, refus = rg.reprendre(m, profils, materiaux, calcul)
        n = sum(x.classe != "rigide" for x in rig.values())
        self.enregistrer(pid, m, f"Rigidités des assemblages reprises dans l'analyse : {n} semi-rigide(s) sur {len(rig)}")
        self.analyser(pid)
        return {"rigidites": rig, "refus": refus}

    # -- variantes

    def evaluer_variantes(self, pid: str, ids: list[str] | None = None, prix: dict | None = None, progres=None) -> dict[str, dict]:
        """Recalcule en entier le modèle actuel et les variantes demandées (toutes par défaut), et garde leurs résultats avec leur empreinte. Ceux qui sont encore à jour ne sont pas refaits."""
        from . import variantes as va

        m = self.charger(pid)
        sortie, faits = {}, []
        liste = [None, *(d for d in m.variantes if d["id"] != va.BASE and (ids is None or d["id"] in ids))]
        anciens = {d["id"]: d.get("resultat") for d in m.variantes}
        for n, d in enumerate(liste):
            ident = d["id"] if d else va.BASE
            try:
                x, P, M = self.modele_variante(m, d)
                k = va.cle(x, P, M) + json.dumps(prix or {}, sort_keys=True)
                r = anciens.get(ident)
                if not r or r.get("cle") != k:
                    r = {**va.evaluer(x, P, M, prix, (lambda i, _, n=n: progres(4 * n + i, 4 * len(liste))) if progres else None), "cle": k}
                    r["reserves"] = [*va.reserves(m, d), *r["reserves"]]
                    faits.append(ident)
            except ErreurCharpente as e:
                r = {"valeurs": {}, "ou": {}, "reserves": [str(e)], "etat": "Impossible", "dominant": "", "cle": ""}
            sortie[ident] = r
        m = self.charger(pid)
        m.variantes = [*({**d, "resultat": sortie.get(d["id"], d.get("resultat"))} for d in m.variantes if d["id"] != va.BASE), {"id": va.BASE, "nom": "Modèle actuel", "hypotheses": "", "change": {}, "resultat": sortie[va.BASE]}]
        self.enregistrer(pid, m, f"Variantes calculées : {', '.join(faits) or 'toutes étaient à jour'}")
        return sortie

    def modele_variante(self, m: ModeleStructure, d: dict | None) -> tuple[ModeleStructure, dict, dict]:
        """Modèle d'une variante et catalogues dont il a besoin."""
        from . import variantes as va

        P, M = self.catalogues(m)
        c = (d or {}).get("change", {})
        cles = {*c.get("profils", {}).values(), *((b or {}).get(k) or "" for b in (m.batiment, c.get("batiment")) for k in va.ROLES)} - set(P)
        aciers = {c.get("batiment", {}).get(k) or "" for k in ("materiau", "membrane_materiau")} - set(M)
        with self._s() as s:
            P |= {x.cle: x.caracteristiques for x in s.scalars(select(Profil).where(Profil.cle.in_(cles)))}
            M |= {x.cle: x.caracteristiques for x in s.scalars(select(Materiau).where(Materiau.cle.in_(aciers)))}
        if r := c.get("revision"):
            P, M = self.catalogues(self.charger(r["projet"], r["revision"]))
        return va.appliquer(m, d, P, M, self.charger), P, M

    def etat_variante(self, m: ModeleStructure, d: dict, prix: dict | None = None) -> str:
        """« à calculer », « à jour », « périmée » ou « impossible »."""
        from . import variantes as va

        r = d.get("resultat")
        if not r:
            return "à calculer"
        try:
            k = va.cle(*self.modele_variante(m, d if d["id"] != va.BASE else None))
        except ErreurCharpente:
            return "impossible"
        return "à jour" if r.get("cle") == k + json.dumps(prix or {}, sort_keys=True) else "périmée"

    def retenir_variante(self, pid: str, ident: str) -> int:
        """Le modèle de la variante devient celui du projet, dans une nouvelle révision. Les autres variantes restent, à recalculer par rapport à lui."""
        m = self.charger(pid)
        d = next((d for d in m.variantes if d["id"] == ident), None)
        if d is None:
            raise DonneesInvalides(f"Variante introuvable : {ident}.")
        x, _, _ = self.modele_variante(m, d)
        x.variantes = [y for y in m.variantes if y["id"] != ident]
        return self.enregistrer(pid, x, f"Variante {ident} retenue par {self._auteur() or 'l’utilisateur'} : {d['nom']}")

    def descente(self, pid: str):
        """Descente de charges de l'analyse à jour."""
        from .descente import etablir

        self.verifier_pret(pid)
        m = self.charger(pid)
        return etablir(m, self.derniere(pid)[1], self.catalogues(m)[1])

    def bilan(self, pid: str) -> Bilan:
        """Qualification du projet, d'après les seuls résultats à jour."""
        d = self.derniere(pid)
        return bilan_projet(self.charger(pid), self.etat(pid), d[1] if d else None, self.verifications_connues(pid), self.assemblages_connus(pid), self.fondations_connues(pid))

    def verifier_pret(self, pid: str) -> None:
        if self.etat(pid) != "à jour":
            a_refaire = equipements_perimes(self.charger(pid))
            raise DonneesInvalides(f"L'analyse de structure est {self.etat(pid)}." + (f" Les données de {', '.join(a_refaire)} ont changé : générez ses charges dans l'écran Équipements, puis relancez l'analyse." if a_refaire else ""))
