"""Registre central des moteurs, sans limite de nombre : états, versions, cycle de validation.

Ajouter ou mettre à jour un moteur ne touche qu'au dossier local `moteurs/` et à sa ligne d'état.
"""

from __future__ import annotations

import json
import os
import zipfile
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from ..domaine.erreurs import DonneesInvalides, ErreurCharpente, IntegriteCompromise, MoteurIndisponible
from ..domaine.statuts import TRANSITIONS_MOTEUR, StatutMoteur
from ..donnees.base import EtatMoteur, Execution, Journal, RegleRoutage
from . import paquet as pq
from .concordance import RapportConcordance, controler
from .contrat import Moteur, MoteurEnAttente, identifiant_valide


class CodeNonAutorise(DonneesInvalides):
    """La sauvegarde contient des programmes : l'utilisateur doit les autoriser en connaissance de cause."""

    def __init__(self, programmes: list[str]):
        super().__init__("Cette sauvegarde contient des programmes qui s'exécuteront avec vos droits : " + " ; ".join(programmes) + ".")
        self.programmes = programmes


class Registre:
    def __init__(self, sessions: sessionmaker, dossier: Path, auteur=lambda: ""):
        self._sessions, self.dossier, self._auteur = sessions, dossier, auteur
        self._cache: dict[str, Moteur] = {}
        self.incidents: list[str] = []
        self.recharger()

    # -- emplacements

    def _numero_suivant(self, s) -> int:
        """Un numéro n'est jamais réutilisé, même si son moteur a été supprimé : les anciens résultats y renvoient."""
        vus = [*s.scalars(select(EtatMoteur.identifiant)), *s.scalars(select(Execution.moteur_id).distinct()),
               *(d.name for d in (self.dossier.iterdir() if self.dossier.is_dir() else [])),
               *(a.split(" ", 1)[0] for a in s.scalars(select(Journal.action).where(Journal.categorie == "Moteurs", Journal.action.like("% — emplacement supprimé"))))]
        return max((int(i[1:]) for i in vus if identifiant_valide(i)), default=0) + 1

    def creer(self, nom: str, categorie: str = "", description: str = "", identifiant: str | None = None) -> str:
        """Nouvel emplacement « En attente d'intégration ». L'identifiant est attribué automatiquement."""
        if not nom.strip():
            raise DonneesInvalides("Le nom du moteur est obligatoire.")
        with self._sessions.begin() as s:
            i = identifiant or f"M{self._numero_suivant(s):04d}"
            if not identifiant_valide(i) or s.get(EtatMoteur, i) is not None:
                raise DonneesInvalides(f"Identifiant de moteur non disponible : {i}.")
            s.add(EtatMoteur(identifiant=i, statut=StatutMoteur.EN_ATTENTE.value, nom=nom.strip(), categorie=categorie.strip(),
                             description=description.strip()))
            s.add(Journal(auteur=self._auteur(), categorie="Moteurs", action=f"{i} — emplacement créé", detail={"nom": nom.strip()}))
        self._cache[i] = self._charger(self.etat(i))
        return i

    def decrire(self, ident: str, nom: str, categorie: str, description: str) -> None:
        """Avant intégration seulement : ensuite, l'identité fait partie de la définition contrôlée par empreinte."""
        if self.etat(ident).version:
            raise DonneesInvalides("Ce moteur est intégré : modifiez son identité par une nouvelle version.")
        if not nom.strip():
            raise DonneesInvalides("Le nom du moteur est obligatoire.")
        self._ecrire(ident, "description modifiée", nom=nom.strip(), categorie=categorie.strip(), description=description.strip())
        self._cache[ident] = self._charger(self.etat(ident))

    def supprimer(self, ident: str) -> None:
        """Seulement un emplacement qui n'a jamais servi."""
        e = self.etat(ident)
        with self._sessions.begin() as s:
            servi = e.version or pq.versions(self.dossier, ident) or s.scalar(
                select(Execution.id).where(Execution.moteur_id == ident).limit(1))
            regles = [r for r in s.scalars(select(RegleRoutage)) if ident == r.moteur_id or ident in (r.depend_de or [])]
            if servi:
                raise DonneesInvalides(f"{ident} a déjà servi : retirez-le ou déclarez-le obsolète, il reste nécessaire à la traçabilité.")
            if regles:
                raise DonneesInvalides(f"{ident} est cité dans la matrice de routage : supprimez d'abord ses règles.")
            s.delete(s.get(EtatMoteur, ident))
            s.add(Journal(auteur=self._auteur(), categorie="Moteurs", action=f"{ident} — emplacement supprimé"))
        self._brouillon(ident).unlink(missing_ok=True)
        self._cache.pop(ident, None)

    # -- lecture

    def recharger(self) -> None:
        """Recharge chaque moteur et vérifie qu'il est bien celui qui a été validé."""
        self._cache, self.incidents = {}, []
        for e in self.etats():
            self._cache[e.identifiant] = self._charger(e)

    def _charger(self, e: EtatMoteur) -> Moteur:
        statut = StatutMoteur(e.statut)
        if not e.version:
            m = MoteurEnAttente(e.identifiant, e.nom, e.categorie, e.description)
            m.statut = statut
            return m
        try:
            p = pq.charger(self.dossier, e.identifiant, e.version)
            if p.empreinte() != e.empreinte:
                raise IntegriteCompromise(
                    f"Moteur {e.identifiant} : la définition enregistrée sur le disque a été modifiée depuis son intégration.")
            m = pq.instancier(p, pq.dossier(self.dossier, e.identifiant, e.version))
        except Exception as exc:  # noqa: BLE001 — un moteur défaillant n'empêche pas les autres de fonctionner
            msg = str(exc) if isinstance(exc, ErreurCharpente) else f"Moteur {e.identifiant} : chargement impossible."
            self.incidents.append(msg)
            if statut != StatutMoteur.ERREUR:
                self._ecrire(e.identifiant, "Moteur placé en erreur", statut=StatutMoteur.ERREUR.value, commentaire=msg)
            m = MoteurEnAttente(e.identifiant, e.nom, e.categorie, e.description)
            m.statut = StatutMoteur.ERREUR
            return m
        m.statut = statut
        return m

    def etats(self) -> list[EtatMoteur]:
        with self._sessions() as s:
            return sorted(s.scalars(select(EtatMoteur)), key=lambda e: (int(e.identifiant[1:]), e.identifiant))

    def etat(self, ident: str) -> EtatMoteur:
        with self._sessions() as s:
            e = s.get(EtatMoteur, ident)
            if e is None:
                raise MoteurIndisponible(f"Moteur inconnu : {ident}.")
            return e

    def moteur(self, ident: str) -> Moteur:
        if ident not in self._cache:
            raise MoteurIndisponible(f"Moteur inconnu : {ident}.")
        return self._cache[ident]

    def tous(self) -> list[Moteur]:
        return [self._cache[e.identifiant] for e in self.etats()]

    def identifiants(self) -> list[str]:
        return [e.identifiant for e in self.etats()]

    def paquet(self, ident: str) -> pq.Paquet:
        e = self.etat(ident)
        if not e.version:
            raise MoteurIndisponible(f"Moteur {ident} : {StatutMoteur.EN_ATTENTE.value}.")
        return pq.charger(self.dossier, ident, e.version)

    def cas(self, ident: str) -> list[pq.CasReference]:
        e = self.etat(ident)
        return pq.charger_cas(self.dossier, ident, e.version) if e.version else []

    # -- écriture

    def _ecrire(self, ident: str, action: str, **champs) -> None:
        with self._sessions.begin() as s:
            e = s.get(EtatMoteur, ident)
            avant = e.statut
            for k, v in champs.items():
                setattr(e, k, v)
            s.add(Journal(auteur=self._auteur(), categorie="Moteurs", action=f"{ident} — {action}",
                          detail={"statut_avant": avant, "statut_apres": e.statut, "version": e.version}))

    def _passer(self, ident: str, vers: StatutMoteur, action: str, **champs) -> None:
        de = StatutMoteur(self.etat(ident).statut)
        if vers not in TRANSITIONS_MOTEUR[de]:
            raise DonneesInvalides(f"Moteur {ident} : passage de « {de.value} » à « {vers.value} » non autorisé.")
        self._ecrire(ident, action, statut=vers.value, **champs)
        self._cache[ident] = self._charger(self.etat(ident))

    def prochaine_version(self, ident: str) -> str:
        v = [int(x) for x in pq.versions(self.dossier, ident) if x.isdigit()]
        return str(max(v, default=0) + 1)

    def integrer(self, p: pq.Paquet, cas: list[pq.CasReference], module: Path | None = None) -> None:
        """Nouvelle version : repart toujours de « Intégré », jamais de « Validé »."""
        ident = p.metadonnees.identifiant
        if StatutMoteur.INTEGRE not in TRANSITIONS_MOTEUR[StatutMoteur(self.etat(ident).statut)]:
            raise DonneesInvalides(f"Moteur {ident} : intégration impossible dans son statut actuel.")
        if module is None:
            pq.instancier(p)  # échoue avant d'écrire quoi que ce soit
        pq.enregistrer(self.dossier, p, cas, module)
        self._passer(ident, StatutMoteur.INTEGRE, f"version {p.metadonnees.version} intégrée localement",
                     version=p.metadonnees.version, empreinte=p.empreinte(), concordance={}, valide_par="",
                     valide_le=None, commentaire="", nom=p.metadonnees.nom or self.etat(ident).nom,
                     categorie=p.metadonnees.categorie, description=p.metadonnees.description)
        self._brouillon(ident).unlink(missing_ok=True)

    def ajouter_cas(self, ident: str, nouveaux: list[pq.CasReference]) -> int:
        e, cas = self.etat(ident), self.cas(ident)
        noms = {c.nom for c in cas}
        for c in nouveaux:
            base, n = c.nom, 2
            while c.nom in noms:
                c.nom, n = f"{base} ({n})", n + 1
            noms.add(c.nom)
            cas.append(c)
        pq.enregistrer_cas(self.dossier, ident, e.version, cas)
        self._ecrire(ident, f"{len(nouveaux)} cas de référence ajouté(s)")
        return len(cas)

    def comparer(self, ident: str) -> RapportConcordance:
        """Concordance, sans effet sur le statut."""
        return controler(self.paquet(ident), self.cas(ident), pq.dossier(self.dossier, ident, self.etat(ident).version))

    def controler(self, ident: str) -> RapportConcordance:
        """Relance la concordance. Un moteur validé qui n'y satisfait plus perd immédiatement sa validation."""
        r = self.comparer(ident)
        bilan = {"date": datetime.now().isoformat(timespec="seconds"), "cas": r.nb_cas, "distincts": r.nb_cas_distincts,
                 "comparaisons": r.nb_comparaisons, "refus": len(r.refus), "ecart_max": r.ecart_max,
                 "suffisant": r.suffisant, "empreinte": self.etat(ident).empreinte}
        statut = StatutMoteur(self.etat(ident).statut)
        if statut == StatutMoteur.VALIDE and r.suffisant:
            self._ecrire(ident, "concordance recontrôlée : conforme", concordance=bilan)
        elif statut == StatutMoteur.SUSPENDU:
            self._ecrire(ident, "concordance recontrôlée (moteur suspendu)", concordance=bilan)
        else:
            self._passer(ident, StatutMoteur.EN_VALIDATION, "contrôle de concordance", concordance=bilan,
                         valide_par="", valide_le=None)
        return r

    def valider(self, ident: str, par: str, commentaire: str) -> None:
        """Acte humain, nominatif, impossible sans concordance suffisante sur la définition actuelle."""
        if not par.strip():
            raise DonneesInvalides("Le nom de la personne qui valide est obligatoire.")
        if not commentaire.strip():
            raise DonneesInvalides("Indiquez sur quoi repose la validation (contrôles réalisés, limites).")
        r, e = self.comparer(ident), self.etat(ident)
        if not r.suffisant:
            raise DonneesInvalides(["Validation impossible :", *r.manques()])
        if e.concordance.get("empreinte") != e.empreinte:
            raise DonneesInvalides("Lancez d'abord le contrôle de concordance sur cette version.")
        self._passer(ident, StatutMoteur.VALIDE, "moteur validé", valide_par=par.strip(), valide_le=datetime.now(),
                     commentaire=commentaire.strip())

    def suspendre(self, ident: str, motif: str) -> None:
        if not motif.strip():
            raise DonneesInvalides("Indiquez le motif de la suspension.")
        self._passer(ident, StatutMoteur.SUSPENDU, "moteur suspendu", commentaire=motif.strip())

    def reprendre(self, ident: str) -> None:
        self._passer(ident, StatutMoteur.EN_VALIDATION, "suspension levée, à revalider", valide_par="", valide_le=None,
                     commentaire="")

    def declarer_obsolete(self, ident: str, motif: str) -> None:
        if not motif.strip():
            raise DonneesInvalides("Indiquez pourquoi le moteur est obsolète et, s'il existe, celui qui le remplace.")
        self._passer(ident, StatutMoteur.OBSOLETE, "moteur déclaré obsolète", commentaire=motif.strip())

    def activer_version(self, ident: str, version: str) -> None:
        p = pq.charger(self.dossier, ident, version)
        self._passer(ident, StatutMoteur.INTEGRE, f"retour à la version {version}, à revalider", version=version,
                     empreinte=p.empreinte(), concordance={}, valide_par="", valide_le=None, commentaire="")

    def retirer(self, ident: str) -> None:
        """Remet l'emplacement en attente. Les versions restent sur le disque pour la traçabilité des résultats passés."""
        self._passer(ident, StatutMoteur.EN_ATTENTE, "moteur retiré, emplacement de nouveau en attente", version="",
                     empreinte="", concordance={}, valide_par="", valide_le=None, commentaire="")

    # -- brouillon d'intégration (reste dans le dossier confidentiel)

    def _brouillon(self, ident: str) -> Path:
        return self.dossier / ident / "brouillon.json"

    def enregistrer_brouillon(self, ident: str, contenu: dict) -> None:
        pq.ecrire_atomique(self._brouillon(ident), json.dumps(contenu, ensure_ascii=False, indent=1))
        if self.etat(ident).statut == StatutMoteur.EN_ATTENTE.value:
            self._passer(ident, StatutMoteur.EN_PREPARATION, "intégration commencée")

    def brouillon(self, ident: str) -> dict | None:
        try:
            return json.loads(self._brouillon(ident).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def abandonner_brouillon(self, ident: str) -> None:
        self._brouillon(ident).unlink(missing_ok=True)
        if self.etat(ident).statut == StatutMoteur.EN_PREPARATION.value:
            self._passer(ident, StatutMoteur.EN_ATTENTE, "intégration abandonnée")

    # -- sauvegarde confidentielle séparée

    def exporter_confidentiel(self, cible: Path) -> Path:
        cible = Path(cible)
        partiel = cible.with_name(cible.name + ".partiel")
        with zipfile.ZipFile(partiel, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("etats.json", json.dumps(
                {e.identifiant: {"version": e.version, "empreinte": e.empreinte, "statut": e.statut}
                 for e in self.etats()}, ensure_ascii=False, indent=1))
            for f in sorted(x for x in self.dossier.rglob("*") if x.is_file() and x.suffix not in (".html", ".tmp")):
                z.write(f, "moteurs/" + f.relative_to(self.dossier).as_posix())
        os.replace(partiel, cible)
        self._journal("Sauvegarde confidentielle des moteurs créée")
        return cible

    def importer_confidentiel(self, source: Path, code_autorise: bool = False) -> list[str]:
        """Réintègre des moteurs sauvegardés. Ils reviennent « Intégré » : la validation se refait sur ce poste.

        Un moteur Python, C++, programme ou classeur à macros s'exécute avec les droits de l'utilisateur : CodeNonAutorise tant que `code_autorise` n'est pas donné, avant d'en lancer une ligne."""
        faits = []
        with zipfile.ZipFile(source) as z:
            try:
                etats = json.loads(z.read("etats.json"))
            except (KeyError, ValueError) as e:
                raise DonneesInvalides("Ce fichier n'est pas une sauvegarde de moteurs.") from e
            connus, lus = {x.identifiant: x for x in self.etats()}, []
            for ident, e in etats.items():  # tout est contrôlé avant d'écrire quoi que ce soit
                if not identifiant_valide(ident) or not e.get("version"):
                    continue
                base = f"moteurs/{ident}/{e['version']}/"
                p = pq.Paquet.model_validate_json(z.read(base + "moteur.json"))
                cas = ([pq.CasReference.model_validate(c) for c in json.loads(z.read(base + "cas.json"))]
                       if base + "cas.json" in z.namelist() else [])
                if p.empreinte() != e["empreinte"] or p.metadonnees.identifiant != ident:
                    raise IntegriteCompromise(f"Moteur {ident} : contenu de la sauvegarde altéré.")
                if ident in connus and connus[ident].version and connus[ident].nom != p.metadonnees.nom:
                    raise DonneesInvalides(f"{ident} désigne déjà un autre moteur sur ce poste (« {connus[ident].nom} »). "
                                           "Aucun moteur n'a été remplacé.")
                lus.append((ident, base, p, cas))
            code = [(ident, p) for ident, _, p, _ in lus if p.genre in ("python", "cpp", "externe") or p.macros]
            if code and not code_autorise:
                raise CodeNonAutorise([f"{ident}, {p.metadonnees.nom or 'sans nom'} : {pq.GENRES_CODE.get(p.genre, 'classeur à macros')}, empreinte {(p.module_empreinte or p.empreinte())[:16]}" for ident, p in code])
            for ident, base, p, cas in lus:
                if ident not in connus:
                    self.creer(p.metadonnees.nom or ident, p.metadonnees.categorie, p.metadonnees.description, ident)
                if self.etat(ident).empreinte == p.empreinte():
                    continue
                p = p.model_copy(update={"metadonnees": p.metadonnees.model_copy(
                    update={"version": self.prochaine_version(ident)})})
                module = None
                if p.module_fichier:
                    module = self.dossier / ("." + p.module_fichier)
                    self.dossier.mkdir(parents=True, exist_ok=True)
                    module.write_bytes(z.read(base + p.module_fichier))
                try:
                    self.integrer(p, cas, module)
                finally:
                    if module:
                        module.unlink(missing_ok=True)
                faits.append(ident)
        return faits

    def _journal(self, action):
        with self._sessions.begin() as s:
            s.add(Journal(auteur=self._auteur(), categorie="Moteurs", action=action))


