"""Génération, conservation et traçabilité des rapports."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from ..donnees.base import Journal, Rapport, nouvel_id
from . import pdf, tableurs
from .donnees import rassembler


class ServiceRapports:
    def __init__(self, sessions, projets, calculs, registre, structure, parametre):
        self._s, self.projets, self.calculs, self.registre, self._param = sessions, projets, calculs, registre, parametre
        self.structure = structure

    def empreinte(self, pid: str) -> str:
        """Tout ce que la note imprime en dehors du modèle de structure : fiche du projet, normes et leurs alertes, hypothèses, éléments et leurs valeurs de catalogue, résultats des moteurs et leurs validations, plans, société."""
        p = self.projets.obtenir(pid)
        ligne = lambda x, sauf=(): {c.key: str(getattr(x, c.key)) for c in x.__table__.columns if c.key not in sauf}  # noqa: E731
        d = [[p.reference, p.designation, p.client, p.localisation, p.responsable, p.description, p.statique], self.projets.alertes_normes(pid), sorted([x.norme.code, x.norme.intitule, x.norme.edition] for x in p.normes),
             sorted((ligne(h, {"id"}) for h in p.hypotheses), key=lambda h: h["code"]), [[ligne(e), *([x.designation, x.caracteristiques] if x else None for x in (e.profil, e.materiau))] for e in sorted(p.elements, key=lambda e: e.id)],
             [[r.execution.id, r.a_jour, r.validation.par if r.validation else None] for r in self.calculs.resultats(pid, derniers=True)], sorted((ligne(x) for x in p.plans), key=lambda x: x["id"]),
             self._param("societe", "")]
        return hashlib.sha256(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()

    def generer(self, pid: str, genre: str, complet: bool = False) -> Path:
        """genre : « pdf », « xlsx » ou « csv » (un fichier CSV par table). complet : note PDF avec toutes les barres, charges et réactions en annexe."""
        d = rassembler(self.projets, self.calculs, self.structure, pid)
        d.complet = complet
        base = re.sub(r"[^\w-]+", "_", d.projet.reference).strip("_") or "projet"
        date = datetime.now()
        dossier = self.projets.dossier(pid) / "rapports"
        nom = dossier / f"{base}{'_complet' if complet else ''}_{date:%Y%m%d_%H%M%S}_{date.microsecond // 1000:03d}.{genre}"
        if genre == "pdf":
            f = pdf.generer(d, nom, self._param("societe", ""), self._param("utilisateur", ""))
        elif genre == "xlsx":
            f = tableurs.excel(tableurs.tables(d), nom)
        elif genre == "csv":
            tete, lignes = tableurs.tables(d)["Résultats"]
            f = tableurs.fichier_csv(tete, lignes, nom)
        else:
            raise ValueError(genre)
        with self._s.begin() as s:
            s.add(Rapport(id=nouvel_id(), projet_id=pid, type=genre.upper(), fichier=f"rapports/{f.name}",
                          empreinte=hashlib.sha256(f.read_bytes()).hexdigest()))
            s.add(Journal(auteur=self._param("utilisateur", ""), projet_id=pid, categorie="Rapports",
                          action=f"Rapport {genre.upper()} généré"))
        return f

    def lister(self, pid: str) -> list[Rapport]:
        with self._s() as s:
            return list(s.scalars(select(Rapport).where(Rapport.projet_id == pid).order_by(Rapport.date.desc())))

    def chemin(self, r: Rapport) -> Path:
        return self.projets.dossier(r.projet_id) / r.fichier

    @staticmethod
    def exporter_comparaison(c, cible: Path) -> Path:
        t = {"Variantes": (["Profilé", "Famille", "Masse totale (kg)", "Taux de travail maximal", "État", "Détail", "Profilé actuel"],
                           [[v.designation, v.famille, v.masse_totale, v.taux_max, v.etat, v.detail, v.actuel] for v in c.variantes]),
             "Réserves": (["Type", "Contenu"], [["Mode", c.mode.value]] + [["Alerte", a] for a in c.alertes]
                          + [["Non traité", x] for x in c.non_couvert])}
        return tableurs.excel(t, cible)
