"""Résultats d'analyse : superposition des cas, efforts et flèches le long des barres, enveloppes.

Conventions : N > 0 en traction. My > 0 tend la face inférieure (z local négatif) ; dMy/dx = Vz. Mz > 0 tend la face y local négatif ;
dMz/dx = Vy. Efforts en kN et kN.m, déplacements en m dans les tableaux internes, en mm à l'affichage.
"""

from __future__ import annotations

import base64
import hashlib
import os
import tempfile
import weakref
import zlib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from ..domaine.erreurs import DonneesInvalides, IntegriteCompromise
from . import gros_resultats
from .analytique import Analytique
from .modele import ModeleStructure
from ..parallele import memoire_disponible, repartir
from .solveur import HYPOTHESES, NOM, NON_TRAITE, SIGNATURE, VERSION, Solution, resoudre

EFFORTS = ("N", "Vy", "Vz", "Mt", "My", "Mz")
UNITE_EFFORT = {"N": "kN", "Vy": "kN", "Vz": "kN", "Mt": "kN.m", "My": "kN.m", "Mz": "kN.m"}
# Valeurs offertes aux moteurs métier par la liaison « analyse.CODE » : (libellé, unité, type de combinaison)
GRANDEURS_ANALYSE = {
    "N_max": ("Effort normal maximal (traction positive)", "kN", "ELU"), "N_min": ("Effort normal minimal (compression négative)", "kN", "ELU"),
    "Vy_abs": ("Effort tranchant Vy, valeur absolue maximale", "kN", "ELU"), "Vz_abs": ("Effort tranchant Vz, valeur absolue maximale", "kN", "ELU"),
    "Mt_abs": ("Moment de torsion, valeur absolue maximale", "kN.m", "ELU"),
    "My_max": ("Moment My maximal", "kN.m", "ELU"), "My_min": ("Moment My minimal", "kN.m", "ELU"),
    "My_abs": ("Moment My, valeur absolue maximale", "kN.m", "ELU"), "Mz_abs": ("Moment Mz, valeur absolue maximale", "kN.m", "ELU"),
    "fleche_z": ("Flèche locale z par rapport à la corde, valeur absolue maximale", "mm", "ELS"),
    "fleche_y": ("Flèche locale y par rapport à la corde, valeur absolue maximale", "mm", "ELS"),
    "deplacement": ("Déplacement total maximal", "mm", "ELS"),
}


@dataclass
class Extremum:
    valeur: float
    source: str  # cas ou combinaison
    x: float  # abscisse sur la barre, m


def _coder(t: np.ndarray) -> dict:
    t = np.asarray(t, dtype="<f8" if t.dtype.kind == "f" else "<i8")
    return {"forme": list(t.shape), "type": t.dtype.str, "zip": base64.b64encode(zlib.compress(t.tobytes(), 6)).decode()}


def _decoder(d: dict) -> np.ndarray:
    return np.frombuffer(zlib.decompress(base64.b64decode(d["zip"])), dtype=d["type"]).reshape(d["forme"]).copy()


_TABLEAUX = ("noeuds", "connexion", "debut", "longueur", "rotation", "proprietes", "q", "deplacements", "reactions", "extremites", "excentre")
_MAILLES = ("mailles", "mailles_prop", "mailles_axes")  # seulement si la structure a des panneaux


@dataclass
class ResultatAnalyse:
    cas: list[str]
    combinaisons: dict[str, dict]  # id -> {"type", "facteurs", "nom", "origine"}
    points: list[str]
    barres: list[str]  # barre de chaque tronçon
    noeuds: np.ndarray
    connexion: np.ndarray
    debut: np.ndarray
    longueur: np.ndarray
    rotation: np.ndarray
    proprietes: np.ndarray
    q: np.ndarray
    deplacements: np.ndarray
    reactions: np.ndarray
    extremites: np.ndarray
    qualite: dict
    avertissements: list[str]
    hypotheses: list[str]
    non_traite: list[str]
    solveur: str = SIGNATURE
    date: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    complements: dict = field(default_factory=dict)  # alpha_cr, modes, barres détendues
    excentre: np.ndarray | None = None  # (t, 3), du nœud à l'axe de la barre
    formes: dict = field(default_factory=dict)  # nom -> (n, 6), déformées sans échelle
    panneaux: list[str] = field(default_factory=list)  # panneau de chaque maille
    mailles: np.ndarray | None = None  # (q, 4) nœuds
    mailles_prop: np.ndarray | None = None  # (q, 3) épaisseur (m), E (kN/m²), ν
    mailles_axes: np.ndarray | None = None  # (q, 3, 3) axes du panneau, en lignes
    fichiers: dict | None = None  # états gardés sur le disque : {grandeur: forme, empreinte} (structure.gros_resultats)
    _dossier: str = ""

    def __post_init__(self):
        if self.excentre is None:  # analyses enregistrées avant le solveur 1.3
            self.excentre = np.zeros((len(self.longueur), 3))
        self._t: dict[str, np.ndarray] = {}
        for k, b in enumerate(self.barres):
            self._t.setdefault(b, []).append(k)
        self._t = {b: np.array(v) for b, v in self._t.items()}
        self.oublier()

    # -- mémoires : ce qui a été tiré de ces tableaux ne doit jamais leur survivre

    def __setattr__(self, nom: str, valeur) -> None:
        """Un tableau de résultats est posé en lecture seule, et tout ce qui avait été calculé avec l'ancien est oublié. Le modifier en place lève une erreur au lieu de laisser des valeurs périmées ; pour le changer, posez-en un autre."""
        if nom in _TABLEAUX and isinstance(valeur, np.ndarray):
            if valeur.flags.writeable:
                if valeur.base is not None:  # vue d'un tableau que l'appelant pourrait encore modifier
                    valeur = valeur.copy()
                valeur.flags.writeable = False
            self.oublier()
        object.__setattr__(self, nom, valeur)

    def oublier(self) -> None:
        self.__dict__.pop("_memoires", None)
        self.__dict__.pop("_empreinte", None)

    def memoire(self, nom: str) -> dict:
        """Grandeurs déjà tirées de cette analyse, par famille."""
        if self.extremites.flags.writeable or self.q.flags.writeable or self.deplacements.flags.writeable:  # verrou levé de force : rien n'est gardé
            self.oublier()
        return self.__dict__.setdefault("_memoires", {}).setdefault(nom, {})

    def signature(self, source: str) -> tuple:
        """Coefficients d'une combinaison : ils entrent dans la clé de tout ce qui est gardé pour elle."""
        c = self.combinaisons.get(source)
        return tuple(c["facteurs"].items()) if c else ()

    def controler_memoires(self) -> None:
        """Avant une vérification : si les tableaux ne sont plus ceux d'où viennent les grandeurs gardées, tout est oublié. Dernier filet, au cas où le verrou aurait été levé puis remis."""
        h = hashlib.blake2b(digest_size=16)
        if self.fichiers:  # fichiers ouverts en lecture seule, contrôlés à l'ouverture
            h.update(repr(self.fichiers).encode())
        else:
            for t in (self.extremites, self.q, self.deplacements):
                h.update(np.ascontiguousarray(t).data)
        h.update(repr((self.cas, [(k, v["facteurs"]) for k, v in self.combinaisons.items()])).encode())
        e = h.hexdigest()
        if self.__dict__.get("_empreinte") != e:
            self.oublier()
            self.__dict__["_empreinte"] = e

    def __getstate__(self) -> dict:
        """Envoi à un processus de calcul : sans les grandeurs gardées en mémoire, longues à transmettre et refaites là-bas."""
        dehors = ("_memoires", "_empreinte", *(self.fichiers or ()))  # les états sur le disque y sont relus, non transmis
        return {k: v for k, v in self.__dict__.items() if k not in dehors}

    def __setstate__(self, d: dict) -> None:
        self.__dict__.update(d)
        if self.fichiers:
            self.__dict__.update(gros_resultats.lire(self._dossier, self.fichiers, controler=False))
        self.oublier()
        for nom in _TABLEAUX:  # le verrou ne traverse pas la transmission
            t = self.__dict__.get(nom)
            if isinstance(t, np.ndarray) and t.flags.writeable:
                t.flags.writeable = False

    # -- stockage exact (aucun arrondi)

    def en_json(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k not in (*_TABLEAUX, *_MAILLES) and k != "formes" and not k.startswith("_") and not (k == "fichiers" and v is None)}
        d["formes"] = {k: _coder(v) for k, v in self.formes.items()}
        return {**d, "format": 1, "tableaux": {k: _coder(getattr(self, k)) for k in (*(x for x in _TABLEAUX if x not in (self.fichiers or ())), *(_MAILLES if self.mailles is not None else ()))}}

    @classmethod
    def depuis_json(cls, d: dict, dossier: Path | None = None) -> ResultatAnalyse:
        """dossier : celui des états gardés sur le disque, s'il y en a. Erreur s'ils manquent ou ont changé."""
        d = dict(d)
        if d.get("fichiers"):
            if dossier is None:
                raise IntegriteCompromise("Les résultats complets de cette analyse ne sont plus sur ce poste : relancez l'analyse.")
            d |= {"_dossier": str(dossier), **gros_resultats.lire(dossier, d["fichiers"])}
        d.pop("format")
        d["formes"] = {k: _decoder(v) for k, v in d.get("formes", {}).items()}
        return cls(**{k: _decoder(v) for k, v in d.pop("tableaux").items()}, **d)

    def memoire_par_copie(self) -> float:
        """Mo que demande chaque processus à qui ces résultats sont remis : leur copie, sa forme transmise, et ses propres calculs."""
        if self.fichiers:  # lus sur le disque par tous, sans copie
            return 350.0
        return 150 + 2.2 * sum(getattr(self, k).nbytes for k in ("q", "deplacements", "reactions", "extremites")) / 2**20

    # -- superposition

    def sources(self, type_: str | None = None) -> list[str]:
        """Combinaisons (d'un type donné) ou, sans type, cas puis combinaisons. Les cas internes « =X » ne sont pas montrés."""
        if type_:
            return [c for c, d in self.combinaisons.items() if d["type"] == type_]
        return [*(c for c in self.cas if not c.startswith("=")), *self.combinaisons]

    @property
    def cas_reels(self) -> list[str]:
        return [c for c in self.cas if not c.startswith("=")]

    def facteurs(self, source: str) -> np.ndarray:
        if source in self.combinaisons:
            f = self.combinaisons[source]["facteurs"]
            return np.array([f.get(c, 0.0) for c in self.cas])
        if source in self.cas:
            return np.array([float(c == source) for c in self.cas])
        raise DonneesInvalides(f"Cas ou combinaison inconnu : {source}.")

    def _combiner(self, source: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(déplacements, extrémités, charges) d'une source. Une combinaison calculée à part est lue directement, les autres sont superposées une fois."""
        s = self.signature(source)
        combines = self.memoire("combinaisons")
        k = combines.get(source)
        if k is None or k[0] != s:
            f = self.facteurs(source)
            i = np.nonzero(f)[0]
            seul = len(i) == 1 and f[i[0]] == 1.0
            k = (s, *((t[i[0]] if seul else np.tensordot(f, t, 1)) for t in (self.deplacements, self.extremites, self.q)))
            if len(combines) >= 600:
                combines.clear()
            combines[source] = k
        return k[1:]

    def deplacement_noeuds(self, source: str) -> np.ndarray:
        return self._combiner(source)[0].copy()

    def deplacement_bouts(self, source: str, t) -> tuple[np.ndarray, np.ndarray]:
        """Translations des deux bouts des tronçons `t`, sur l'axe de la barre, bras rigides compris (m, repère global)."""
        u = self.deplacement_noeuds(source)
        return tuple(u[self.connexion[t, k], :3] + np.cross(u[self.connexion[t, k], 3:], self.excentre[t]) for k in (0, 1))

    def reactions_noeuds(self, source: str) -> np.ndarray:
        f = self.facteurs(source)
        i = np.nonzero(f)[0]
        return self.reactions[i[0]].copy() if len(i) == 1 and f[i[0]] == 1.0 else np.tensordot(f, self.reactions, 1)

    # -- panneaux

    @property
    def noms_panneaux(self) -> list[str]:
        return list(dict.fromkeys(self.panneaux))

    def efforts_panneaux(self, source: str) -> np.ndarray:
        """(mailles, 8) efforts au centre de chaque maille : nx, ny, nxy (kN/m), mx, my, mxy (kN.m/m), qx, qy (kN/m), dans les axes du panneau."""
        from .panneaux import Coques

        garde = self.memoire("panneaux")
        k = garde.get(source)
        if k is None or k[0] != self.signature(source):
            if "coques" not in garde:
                garde["coques"] = Coques(self.noeuds, self.mailles, self.mailles_prop, self.mailles_axes)
            k = garde[source] = (self.signature(source), garde["coques"].efforts(self._combiner(source)[0]))
        return k[1]

    def von_mises(self, sources: list[str]) -> tuple[np.ndarray, list[str]]:
        """Contrainte équivalente (MPa) la plus forte de chaque maille au centre, sur ses deux faces, et sa combinaison."""
        from .panneaux import von_mises

        v = np.array([von_mises(self.efforts_panneaux(s), self.mailles_prop[:, 0]) for s in sources])
        k = v.argmax(axis=0)
        return v.max(axis=0), [sources[i] for i in k]

    def _polynomes(self, source: str, t: np.ndarray) -> np.ndarray:
        """(6, len(t), 4) coefficients croissants en x de N, Vy, Vz, Mt, My, Mz sur chaque tronçon."""
        _, e, q = self._combiner(source)
        e, q = e[t], q[t]
        L = self.longueur[t]
        q0, dq = q[..., 0], (q[..., 1] - q[..., 0]) / L[:, None]
        p = np.zeros((6, len(t), 4))
        p[0, :, 0], p[0, :, 1], p[0, :, 2] = -e[:, 0], -q0[:, 0], -dq[:, 0] / 2
        p[3, :, 0] = -e[:, 3]
        for eff, mom, d, r, s in ((1, 5, 1, 5, -1.0), (2, 4, 2, 4, 1.0)):
            p[eff, :, 0], p[eff, :, 1], p[eff, :, 2] = e[:, d], q0[:, d], dq[:, d] / 2
            p[mom, :, 0], p[mom, :, 1], p[mom, :, 2], p[mom, :, 3] = s * e[:, r], e[:, d], q0[:, d] / 2, dq[:, d] / 6
        return p

    def _abscisses(self, p: np.ndarray, L: np.ndarray, n: int) -> np.ndarray:
        """Stations régulières, plus les points où un effort tranchant s'annule (extremums exacts des moments)."""
        x = np.linspace(0, 1, n)[None] * L[:, None]
        sup = []
        for v in (1, 2):
            c, b, a = p[v, :, 0], p[v, :, 1], p[v, :, 2]
            with np.errstate(divide="ignore", invalid="ignore"):
                lin = np.where(np.abs(b) > 0, -c / b, 0)
                disc = np.sqrt(np.maximum(b * b - 4 * a * c, 0))
                quad = np.abs(a) * L > 1e-12 * (np.abs(b) + 1e-30)
                for s in (1, -1):
                    sup.append(np.where(quad, (-b + s * disc) / np.where(quad, 2 * a, 1), lin))
        extra = np.clip(np.nan_to_num(np.array(sup).T), 0, L[:, None])
        return np.sort(np.concatenate([x, extra], axis=1), axis=1)

    def efforts(self, source: str, barre: str, n: int = 11) -> dict[str, np.ndarray]:
        """Efforts le long de la barre. « x » : abscisse depuis son origine, m."""
        t = self._troncons(barre)
        p = self._polynomes(source, t)
        x = self._abscisses(p, self.longueur[t], n)
        v = _evaluer(p, x)
        r = {e: v[k].ravel() for k, e in enumerate(EFFORTS)}
        r["x"] = (x + self.debut[t][:, None]).ravel()
        return r

    def _troncons(self, barre):
        if barre not in self._t:
            raise DonneesInvalides(f"La barre {barre} ne figure pas dans cette analyse.")
        return self._t[barre]

    def deformees(self, source: str, t: np.ndarray, n: int = 11) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Déplacements exacts le long des tronçons `t` (m) : abscisses (t, n) depuis l'origine de chaque tronçon, translations locales (t, n, 3), puis globales."""
        p, L = self._polynomes(source, t), self.longueur[t]
        x = np.linspace(0, 1, n)[None] * L[:, None]
        R = self.rotation[t]
        ui, uj = (np.einsum("tij,tj->ti", R, v) for v in self.deplacement_bouts(source, t))
        loc = ui[:, None] + (uj - ui)[:, None] * (x / L[:, None])[..., None]
        gav = self.proprietes[t, 6:8] if self.proprietes.shape[1] > 6 else np.full((len(t), 2), np.inf)
        for d, mom, ei in ((1, 5, self.proprietes[t, 2]), (2, 4, self.proprietes[t, 1])):
            # EI v'' = M : double intégration, puis raccord aux déplacements des deux nœuds
            c = p[mom] / np.array([2, 6, 12, 20]) / ei[:, None]
            v = p[mom, :, 1:] / gav[:, d - 1:d]  # effort tranchant : la pente gagne -V/(G·Av), donc le déplacement -(M(x) - M(0))/(G·Av)
            f = lambda s, c=c, v=v: sum(c[:, k:k + 1] * s ** (k + 2) for k in range(4)) - sum(v[:, k:k + 1] * s ** (k + 1) for k in range(3))  # noqa: E731
            loc[..., d] += f(x) - f(L[:, None]) * x / L[:, None]
        ea = self.proprietes[t, 0]
        n_ = p[0] / np.array([1, 2, 3, 4]) / ea[:, None]
        g = lambda s: sum(n_[:, k:k + 1] * s ** (k + 1) for k in range(4))  # noqa: E731
        loc[..., 0] += g(x) - g(L[:, None]) * x / L[:, None]
        return x, loc, np.einsum("tji,tsj->tsi", R, loc)

    def deformee(self, source: str, barre: str, n: int = 11) -> dict[str, np.ndarray]:
        """Déplacements exacts le long de la barre (m), repère global, et flèches locales par rapport à sa corde."""
        t = self._troncons(barre)
        x, loc, u = self.deformees(source, t, n)
        s = (x + self.debut[t][:, None]).ravel()
        locp = loc.reshape(-1, 3)
        corde = locp[0] + (locp[-1] - locp[0]) * (s / s[-1])[:, None]
        base = self.noeuds[self.connexion[t[0], 0]] + self.excentre[t[0]] + s[:, None] * self.rotation[t[0], 0]
        return {"x": s, "position": base, "u": u.reshape(-1, 3), "fleche_y": locp[:, 1] - corde[:, 1], "fleche_z": locp[:, 2] - corde[:, 2]}

    # -- lecture groupée, pour l'affichage et les tableaux des grandes structures

    def _rang(self, barres: list[str]) -> tuple[np.ndarray, np.ndarray]:
        """Tronçons de ces barres, bout à bout, et début de chaque barre dans cette suite."""
        return np.concatenate([self._t[b] for b in barres]), np.cumsum([0, *(len(self._t[b]) for b in barres)])

    def valeurs(self, source: str, effort: str, t: np.ndarray, n: int) -> np.ndarray:
        """(t, n) valeurs d'un effort aux stations régulières de chaque tronçon."""
        return _evaluer(self._polynomes(source, t)[EFFORTS.index(effort)], np.linspace(0, 1, n)[None] * self.longueur[t][:, None])

    def valeurs_extremes(self, sources: list[str], effort: str, t: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
        """Minimum et maximum, station par station, d'un effort sous plusieurs combinaisons."""
        bas = haut = None
        for s in sources:
            v = self.valeurs(s, effort, t, n)
            bas, haut = (v, v) if bas is None else (np.minimum(bas, v), np.maximum(haut, v))
        return bas, haut

    def fleches_groupees(self, barres: list[str], sources: list[str], progres=None) -> dict[str, np.ndarray]:
        """Flèches y et z maximales de chaque barre par rapport à sa corde (m, signées) : les mêmes que `fleches`, en un seul passage par combinaison."""
        t, bornes = self._rang(barres)
        compte = np.diff(bornes)
        r = {k: np.zeros(len(barres)) for k in ("fleche_y", "fleche_z")}
        n = 21
        premier, dernier = np.repeat(bornes[:-1], compte), np.repeat(bornes[1:] - 1, compte)
        for rang, s in enumerate(sources):
            x, loc, _ = self.deformees(s, t, n)
            absc = x + self.debut[t][:, None]
            total = absc[dernier, -1]
            for k, d in (("fleche_y", 1), ("fleche_z", 2)):
                y = loc[..., d]
                y0, y1 = y[premier, 0], y[dernier, -1]
                e = y - y0[:, None] - (y1 - y0)[:, None] * absc / total[:, None]
                i = np.argmax(np.abs(e), axis=1)
                pic = e[np.arange(len(t)), i]
                dans = (i > 0) & (i < n - 1)  # sommet de la parabole par trois stations voisines, comme pour une barre seule
                j = np.nonzero(dans)[0]
                a, b, c = e[j, i[j] - 1], e[j, i[j]], e[j, i[j] + 1]
                courbure, pente = (a + c - 2 * b) / 2, (c - a) / 2
                ok = (courbure != 0) & (np.abs(pente) < 2 * np.abs(courbure))
                pic[j[ok]] = b[ok] - pente[ok] ** 2 / (4 * courbure[ok])
                fort = np.maximum.reduceat(np.abs(pic), bornes[:-1])
                signe = np.where(np.maximum.reduceat(pic, bornes[:-1]) >= fort, 1.0, -1.0)
                r[k] = np.where(fort > np.abs(r[k]), signe * fort, r[k])
            if progres:
                progres(rang + 1, len(sources))
        return r

    def contraintes(self, barres: list[str], sources: list[str], W: dict[str, tuple[float, float]]) -> tuple[np.ndarray, np.ndarray]:
        """Contrainte normale élastique |N|/A + |My|/Wel,y + |Mz|/Wel,z la plus forte de chaque barre (MPa), et rang de sa combinaison. Section brute, sans flambement ni cisaillement : une image, non une vérification. W en m³ ; barre absente : non calculée."""
        t, bornes = self._rang(barres)
        w = np.array([W.get(b, (np.nan, np.nan)) for b in barres], float).reshape(-1, 2)
        wy, wz = (np.repeat(w[:, k], np.diff(bornes))[:, None] for k in (0, 1))
        A = self.proprietes[t, 4][:, None]
        sigma, qui = np.full(len(barres), np.nan), np.zeros(len(barres), int)
        for rang, s in enumerate(sources):
            p = self._polynomes(s, t)
            v = _evaluer(p, self._abscisses(p, self.longueur[t], 11))
            m = np.maximum.reduceat((np.abs(v[0]) / A + np.abs(v[4]) / wy + np.abs(v[5]) / wz).max(axis=1), bornes[:-1]) / 1000
            mieux = ~(m <= sigma) & ~np.isnan(m)
            sigma, qui = np.where(mieux, m, sigma), np.where(mieux, rang, qui)
        return sigma, qui

    def forme(self, nom: str, barre: str) -> dict[str, np.ndarray]:
        """Forme de flambement ou mode propre, le long d'une barre (échelle arbitraire)."""
        t = self._troncons(barre)
        i = [*self.connexion[t, 0], self.connexion[t[-1], 1]]
        return {"x": np.array([*self.debut[t], self.debut[t[-1]] + self.longueur[t[-1]]]), "position": self.noeuds[i], "u": self.formes[nom][i, :3]}

    # -- enveloppes

    def enveloppe(self, barre: str, sources: list[str]) -> dict[str, tuple[Extremum, Extremum]]:
        """Minimum et maximum de chaque effort. Les valeurs peuvent venir de combinaisons différentes."""
        self._troncons(barre)
        return self.enveloppes(sources, [barre])[barre]

    def enveloppes(self, sources: list[str], barres: list[str] | None = None) -> dict[str, dict[str, tuple[Extremum, Extremum]]]:
        """Enveloppes de plusieurs barres (toutes par défaut), calculées ensemble."""
        barres = list(self._t) if barres is None else barres
        t = np.concatenate([self._t[b] for b in barres])
        bornes = np.cumsum([0, *(len(self._t[b]) for b in barres)])
        meilleur: list = [None, None]  # minimum, maximum : (valeur, abscisse, source) par effort et par barre
        for rang, s in enumerate(sources):
            p = self._polynomes(s, t)
            x = self._abscisses(p, self.longueur[t], 11)
            v, xs = _evaluer(p, x), x + self.debut[t][:, None]
            for sens, (arg, red, mieux) in enumerate(((np.argmin, np.minimum, np.less), (np.argmax, np.maximum, np.greater))):
                k = arg(v, axis=2)  # meilleure station de chaque tronçon
                val = np.take_along_axis(v, k[..., None], 2)[..., 0]
                ou = np.take_along_axis(np.broadcast_to(xs, v.shape), k[..., None], 2)[..., 0]
                ext = red.reduceat(val, bornes[:-1], axis=1)
                abscisse = np.empty_like(ext)
                egal = val == np.repeat(ext, np.diff(bornes), axis=1)
                for e in range(6):  # premier tronçon qui atteint l'extremum
                    i = np.nonzero(egal[e])[0]
                    b, premier = np.unique(np.searchsorted(bornes, i, side="right") - 1, return_index=True)
                    abscisse[e, b] = ou[e, i[premier]]
                if meilleur[sens] is None:
                    meilleur[sens] = [ext, abscisse, np.full(ext.shape, rang)]
                else:
                    m = mieux(ext, meilleur[sens][0])
                    for cible, neuf in zip(meilleur[sens], (ext, abscisse, rang), strict=True):
                        np.copyto(cible, neuf, where=m)
        ex = lambda q, e, b: Extremum(float(q[0][e, b]), sources[q[2][e, b]], float(q[1][e, b]))  # noqa: E731
        return {nom: {k: (ex(meilleur[0], e, b), ex(meilleur[1], e, b)) for e, k in enumerate(EFFORTS)} for b, nom in enumerate(barres)}

    def fleches(self, barre: str, sources: list[str]) -> dict[str, Extremum]:
        r = {k: Extremum(0.0, "", 0.0) for k in ("fleche_y", "fleche_z", "deplacement")}
        for s in sources:
            d = self.deformee(s, barre, 21)
            d["deplacement"] = np.linalg.norm(d["u"], axis=1)
            for k in r:
                v, x = _sommet(d["x"], d[k])
                if not r[k].source or abs(v) > abs(r[k].valeur):
                    r[k] = Extremum(v, s, x)
        return r

    def grandeur(self, code: str, barre: str) -> tuple[float, str, Extremum] | None:
        """Valeur d'une liaison « analyse.CODE » : (valeur, unité, provenance). None si aucune combinaison du bon type n'existe."""
        if code not in GRANDEURS_ANALYSE or barre not in self._t:
            return None
        _, unite, type_ = GRANDEURS_ANALYSE[code]
        sources = self.sources(type_)
        if not sources:
            return None
        if type_ == "ELS":
            e = self.fleches(barre, sources)[code]
            return abs(e.valeur) * 1000, unite, e
        eff, quoi = code.rsplit("_", 1)
        lo, hi = self.enveloppe(barre, sources)[eff]
        e = lo if quoi == "min" else hi if quoi == "max" else max(lo, hi, key=lambda z: abs(z.valeur))
        return (abs(e.valeur) if quoi == "abs" else e.valeur), unite, e


SEUIL_PARALLELE = 40_000  # combinaisons × tronçons au-delà desquels la répartition fait gagner du temps


def _memoire_second(ddl: int) -> float:
    """Mo demandés par une combinaison au second ordre. Mesuré : 0,55 Go à 102 000 inconnues, 1,15 à 202 000, 4,8 à 511 000 (docs/PERFORMANCES.md)."""
    return 550.0 * (ddl / 1.02e5) ** 1.35


def _capacite(a, etats: int, dossier: Path) -> bool:
    """Vrai si les états des combinaisons doivent aller sur le disque. Refuse avant de commencer un calcul pour lequel la place ou la mémoire manque : le poste s'arrêterait après de longues minutes."""
    octets = gros_resultats.octets(len(a.noeuds), len(a.longueur), etats)
    if octets < gros_resultats.SEUIL:
        return False
    go = lambda x: f"{x:.1f}".replace(".", ",")  # noqa: E731
    place, libre, une = gros_resultats.place_libre(dossier), memoire_disponible(), 1.5 * _memoire_second(int((~a.bloque).sum())) + 500
    if 1.1 * octets + 1e9 > place:
        cause = f"ses résultats occuperaient {go(octets / 1e9)} Go sur le disque, et {go(place / 1e9)} Go sont libres"
    elif libre is not None and une > libre:
        cause = f"une seule combinaison demande environ {go(une / 1024)} Go de mémoire, et {go(libre / 1024)} Go sont libres"
    else:
        return True
    raise DonneesInvalides(f"Analyse non lancée : {cause}. Chacune des {etats} combinaisons est calculée et gardée à part, à cause du second ordre, des grands déplacements ou des barres en traction seule. Libérez de la place, réduisez le nombre de combinaisons, ou partagez la structure.")


class _Depot:
    """Recueille les états des combinaisons, dans l'ordre : en mémoire, ou sur le disque au fur et à mesure."""

    def __init__(self, r: ResultatAnalyse, dossier: Path | None):
        self.r, self.ecriture = r, gros_resultats.Ecriture(dossier) if dossier else None
        self.etats: dict = {}
        self._cas()

    def _cas(self) -> None:
        if self.ecriture:
            for nom in gros_resultats.GRANDEURS:
                self.ecriture.ajouter(nom, getattr(self.r, nom))

    def reprendre(self) -> None:
        """Le calcul réparti a échoué en route : tout est refait sur place."""
        self.etats.clear()
        if self.ecriture:
            self.ecriture.commencer()
            self._cas()

    def poser(self, nom: str, e) -> None:
        self.etats[nom] = e
        if self.ecriture:
            for g in gros_resultats.GRANDEURS:
                self.ecriture.ajouter(g, getattr(e, g)[None])
                setattr(e, g, None)

    def finir(self) -> dict:
        r = self.r
        if self.ecriture:
            fichiers = self.ecriture.finir()
            r._dossier = str(self.ecriture.dossier)
            for g, t in gros_resultats.lire(self.ecriture.dossier, fichiers, controler=False).items():
                setattr(r, g, t)
            r.fichiers = fichiers
            return self.etats
        for nom in gros_resultats.GRANDEURS:  # chaque état est rendu dès qu'il est copié : la mémoire ne sert qu'une fois
            t = getattr(r, nom)
            tout = np.empty((len(t) + len(self.etats), *t.shape[1:]))
            tout[:len(t)] = t
            for k, e in enumerate(self.etats.values(), len(t)):
                tout[k] = getattr(e, nom)
                setattr(e, nom, None)
            setattr(r, nom, tout)
        return self.etats


LOT = 8  # combinaisons par lot, quand les états vont sur le disque


def _faire(fonction, taches: list, args: tuple, recevoir, depot: _Depot, parallele: bool, avance, memoire: float) -> None:
    """Calcule les tâches, réparties ou sur place, et remet chaque résultat à recevoir(tâche, résultat), dans l'ordre."""
    lot = LOT if depot.ecriture else None
    prendre = lambda debut, l: [recevoir(t, e) for t, e in zip(taches[debut:debut + len(l)], l, strict=True)]  # noqa: E731
    if parallele and repartir(fonction, taches, *args, avance=avance, memoire=memoire, lot=lot, recevoir=prendre) is not None:
        return
    depot.reprendre()
    for i in range(0, len(taches), lot or len(taches)):
        prendre(i, fonction(taches[i:i + (lot or len(taches))], *args, (lambda k, i=i: avance(i + k)) if avance else None))


def _second_ordre(taches: list, a, souples: set[str], phi: float, direction: str, arcs=None, avance=None) -> list:
    """(état du second ordre, états avec défauts en arc, défauts introduits) de chaque combinaison, ou (type d'erreur, texte, nœuds) pour la première combinaison impossible : les erreurs passent ainsi d'un processus à l'autre."""
    from . import nonlineaire as nl

    r: list = []
    try:
        departs = nl.premier_ordre(a, dict(taches), souples, depart=True)
    except DonneesInvalides:
        departs = {}
    for i, f in taches:
        depart = departs.get(i)
        try:
            e = nl.combinaison(a, f, True, souples, phi, direction, depart)
            variantes, introduits = arcs.variantes(a, i, e) if arcs else ([], {})
            r.append([e, {nom: nl.combinaison(a, f, True, souples, phi, direction, e, charges) for nom, charges in variantes}, introduits])
        except DonneesInvalides as e:
            r.append((type(e), str(e), [e.noeuds, e.nature] if hasattr(e, "noeuds") else []))
            return r + r[-1:] * (len(taches) - len(r))
        if avance:
            avance(len(r))
    return r


def _grands(taches: list, a, souples: set[str], cables: dict[str, float], phi: float, direction: str, avance=None) -> list:
    """État en grands déplacements de chaque combinaison, ou (type d'erreur, texte, compléments) pour la première impossible."""
    from . import grands_deplacements as gd

    r: list = []
    for i, f in taches:
        try:
            r.append(gd.combinaison(a, f, souples, cables, phi, direction))
        except DonneesInvalides as e:
            r.append((type(e), f"Combinaison {i} : {e}", [e.noeuds, e.nature, *([e.part] if hasattr(e, "part") else [])] if hasattr(e, "noeuds") else []))
            return r + r[-1:] * (len(taches) - len(r))
        if avance:
            avance(len(r))
    return r


def _montages(taches: list, etapes: list, souples: set[str], avance=None) -> list:
    """Dernier état du montage de chaque (nom, coefficients, nombre de phases), barres en traction seule comprises, ou (type d'erreur, texte, compléments) pour le premier impossible."""
    from . import phases as ph

    r: list = []
    for i, f, k in taches:
        try:
            r.append(ph.suivre(etapes[:k], f, souples, i)[-1])
        except DonneesInvalides as e:
            r.append((type(e), str(e), [e.noeuds, e.nature] if hasattr(e, "noeuds") else []))
            return r + r[-1:] * (len(taches) - len(r))
        if avance:
            avance(len(r))
    return r


def _poser_phases(m: ModeleStructure, r: ResultatAnalyse, montage, combis: dict, souples: set[str], avance=None) -> None:
    """Chaque combinaison, puis chaque état provisoire du montage, devient un cas à part, comme au second ordre."""
    from . import nonlineaire as nl
    from . import phases as ph

    tables = {k: [] for k in ("deplacements", "reactions", "extremites", "q")}
    noms = []

    def poser(i, f, U, R, ext, q):
        noms.append(f"={i}")
        for k, t in zip(tables, (U, R, ext, q), strict=True):
            tables[k].append(np.tensordot(f, t, 1))

    provisoires = [(e, ph.coefficients(m, e)) for e in montage.etapes[:-1]]
    f_provisoires = [np.array([c.get(x, 0.0) for x in r.cas]) for _, c in provisoires]
    if souples:  # la superposition ne vaut plus : toute l'histoire du montage est reprise pour chaque combinaison
        taches = [*((i, r.facteurs(i), len(montage.etapes)) for i in combis), *((e.phase.id, f, k) for k, ((e, _), f) in enumerate(zip(provisoires, f_provisoires, strict=True), 1))]
        travail = sum(k for *_, k in taches) * len(r.longueur)
        faits = repartir(_montages, taches, montage.etapes, souples, avance=avance) if travail > SEUIL_PARALLELE / 4 else None
        for (i, _, _), e in zip(taches, faits or _montages(taches, montage.etapes, souples, avance), strict=True):
            if isinstance(e, tuple):
                raise e[0](e[1], *e[2])
            noms.append(f"={i}")
            for k in tables:
                tables[k].append(getattr(e, k))
            if e.inactives:
                r.complements.setdefault("detendues", {})[i] = e.inactives
            r.qualite["equilibre"] = max(r.qualite["equilibre"], e.equilibre)
    else:
        for i in combis:
            poser(i, r.facteurs(i), r.deplacements, r.reactions, r.extremites, r.q)
        for (e, _), f in zip(provisoires, f_provisoires, strict=True):
            poser(e.phase.id, f, e.U, e.R, e.ext, e.q)
    etats = {}
    for rang, (e, c) in enumerate(provisoires, len(combis)):
        etats[e.phase.id] = {"type": "ELU", "facteurs": c, "nom": f"Montage, {e.phase.nom or e.phase.id}", "origine": "État provisoire du montage ; EN 1990:2002, 6.4.3.2, coefficients défavorables"}
        if m.options.charge_critique:
            x = tables["extremites"][rang][e.troncons]
            lam, forme = nl.ChargeCritique(e.a, souples)((x[:, 6] - x[:, 0]) / 2)
            r.complements.setdefault("alpha_cr", {})[e.phase.id] = float(lam[0]) if np.isfinite(lam[0]) else None
            r.formes[f"Flambement {e.phase.id}"] = forme[0]
    for k, t in tables.items():
        setattr(r, k, np.concatenate([getattr(r, k), np.array(t)]) if t else getattr(r, k))
    r.cas = [*r.cas, *noms]
    combis.update(etats)
    r.combinaisons = {i: {**d, "facteurs": {f"={i}": 1.0}, "facteurs_origine": d["facteurs"]} for i, d in combis.items()}
    if souples:
        r.hypotheses.append("Barres en traction seule, montage repris pour chaque combinaison : " + ", ".join(sorted(souples)[:30]) + ("…" if len(souples) > 30 else ""))
        r.non_traite = [x for x in r.non_traite if x != "barres travaillant en traction seule"]
    r.complements["phases"] = [{"id": e.phase.id, "nom": e.phase.nom, "barres": len(e.a.troncons), "posees": len(e.phase.barres), "retirees": len(e.phase.retirees)} for e in montage.etapes]
    r.hypotheses.append("Calcul par phases de montage : " + " ; ".join(f"{e.phase.nom or e.phase.id}, {len(e.a.troncons)} barres" for e in montage.etapes)
                        + ". Efforts cumulés, une barre posée est sans effort à sa pose, son poids agit dès cette phase. États provisoires vérifiés sous les seules charges déjà en place")
    r.non_traite = [*r.non_traite, "charges propres à l'exécution (EN 1991-1-6), sauf cas ajoutés par l'utilisateur", "longueurs de flambement propres aux états provisoires"]


def _sommet(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Maximum en valeur absolue, affiné par la parabole passant par trois stations voisines."""
    i = int(np.argmax(np.abs(y)))
    if 0 < i < len(x) - 1 and x[i - 1] < x[i] < x[i + 1]:
        a, b, _ = np.polyfit(x[i - 1:i + 2] - x[i], y[i - 1:i + 2], 2)
        if a and abs(d := -b / (2 * a)) < max(x[i + 1] - x[i], x[i] - x[i - 1]):
            return float(y[i] - b * b / (4 * a)), float(x[i] + d)
    return float(y[i]), float(x[i])


INEXPLOITABLE = "Résultat inexploitable"
GRAND_DEPLACEMENT = 0.05  # part de la dimension de la structure au-delà de laquelle l'hypothèse des petits déplacements ne tient plus


RENVERSEE = 0.5  # rad : une barre qui tourne autant sur elle-même s'est déversée


def _renversees(r: ResultatAnalyse, combinaisons) -> list[str]:
    """Grands déplacements : un équilibre élastique existe parfois au-delà du déversement, barre renversée. Il est exact, et sans valeur pour une charpente."""
    pires: dict[str, tuple[float, str]] = {}
    for s in combinaisons:
        w = r.deplacement_noeuds(s)[:, 3:]
        tour = np.abs(np.einsum("tk,tnk->tn", r.rotation[:, 0], w[r.connexion])).max(axis=1)
        for t in np.nonzero(tour > RENVERSEE)[0]:
            b = r.barres[t]
            if tour[t] > pires.get(b, (0.0, ""))[0]:
                pires[b] = (float(tour[t]), s)
    if not pires:
        return []
    b, (a, s) = max(pires.items(), key=lambda x: x[1][0])
    return [f"{INEXPLOITABLE} : {b} tourne de {np.degrees(a):.0f}° sur elle-même sous {s}" + (f", et {len(pires) - 1} autres barres avec elle" if len(pires) > 1 else "")
            + ". Elle s'est déversée : tenez sa semelle comprimée, ou choisissez un profil plus raide en torsion."]


SEUIL_PROCHE = 1.5  # seuil d'instabilité estimé, en multiple de la combinaison, sous lequel il est dit


def _seuils(stabilite: dict[str, dict]) -> list[str]:
    """Grands déplacements : seuils d'instabilité rencontrés sur le chemin du chargement, puis le plus proche au-delà."""
    franchis = sorted(((x["seuil"], i, x["texte"]) for i, x in stabilite.items() if "texte" in x), key=lambda t: t[:2])
    devant = min(((x["seuil"], i) for i, x in stabilite.items() if "texte" not in x and x["seuil"] is not None), default=(np.inf, ""))
    t = []
    if franchis:
        _, i, texte = franchis[0]
        autres = ", ".join(j for _, j, _ in franchis[1:6]) + ("…" if len(franchis) > 6 else "")
        t.append(f"{INEXPLOITABLE} : combinaison {i}, {texte}. L'équilibre rendu au-delà est celui d'une structure qui a déjà cédé" + (f". Même constat pour {len(franchis) - 1} autre(s) combinaison(s) : {autres}" if autres else "") + ".")
    if devant[0] < SEUIL_PROCHE:
        t.append(f"Seuil d'instabilité élastique estimé à {devant[0]:.2f} fois la combinaison {devant[1]}".replace(".", ",") + ", par prolongement de la rigidité restante : peu de marge. Ce n'est pas une résistance de l'EN 1993-1-1, 6.3.")
    return t


def _deplacements_excessifs(r: ResultatAnalyse, grands: bool = False) -> list[str]:
    taille = float(np.ptp(r.noeuds, axis=0).max())
    pire, tous = (0.0, "", ""), np.arange(len(r.longueur))
    for s in r.sources():
        d = np.linalg.norm(r.deplacement_noeuds(s)[:, :3], axis=1)
        pire = max(pire, (float(d.max()), s, r.points[int(d.argmax())]))
        p = r._polynomes(s, tous)  # fléchissement propre de chaque tronçon entre ses deux nœuds
        for mom, ei in ((5, r.proprietes[:, 2]), (4, r.proprietes[:, 1])):
            c = p[mom] / np.array([2, 6, 12, 20]) / ei[:, None]
            v = np.abs(sum(c[:, k] * r.longueur ** (k + 2) * (0.5 ** (k + 2) - 0.5) for k in range(4)))
            pire = max(pire, (float(v.max()), s, r.barres[int(v.argmax())]))
    if pire[0] <= GRAND_DEPLACEMENT * taille:
        return []
    u, t = (f"{v:.3g}".replace(".", ",") for v in (pire[0], taille))
    if grands:
        return [f"{pire[2]} se déplace de {u} m sous {pire[1]}, pour une structure de {t} m. L'équilibre élastique existe, mais une ossature d'acier aurait plastifié bien avant. Et une barre très déformée dès le départ s'assouplit sans seuil distinct : aucune perte de stabilité ne peut alors être annoncée."]
    return [f"{INEXPLOITABLE} : {pire[2]} se déplace de {u} m sous {pire[1]}, pour une structure de {t} m. "
            "Elle est presque instable, beaucoup trop souple, ou une unité est fausse."]


def _evaluer(p: np.ndarray, x: np.ndarray) -> np.ndarray:
    return ((p[..., 3:4] * x + p[..., 2:3]) * x + p[..., 1:2]) * x + p[..., 0:1]


def analyser(m: ModeleStructure, sections: dict, materiaux: dict, progres=None, dossier: Path | None = None) -> ResultatAnalyse:
    """Construit le modèle analytique, le résout et rend un résultat autonome.

    Au second ordre ou avec des barres en traction seule, chaque combinaison devient un cas à part, nommé « =ELU1 », que la combinaison ELU1 reprend avec le
    coefficient 1 : enveloppes, diagrammes, moteurs et rapports lisent les résultats de la même façon. progres(fait, total), appelé entre deux combinaisons, peut interrompre : rien n'est alors rendu.
    dossier : où garder les états des combinaisons s'ils sont trop gros pour la mémoire ; à défaut, un dossier temporaire, effacé avec le résultat.
    """
    from . import grands_deplacements as gd
    from . import nonlineaire as nl
    from . import phases as ph
    from .analytique import construire, constats_sismiques
    from .generees import anciennes
    from .imperfections import Introduction

    o = m.options
    souples = {b.id for b in m.barres if b.traction_seule}
    cables = {b.id: b for b in m.barres if b.cable}
    grands, second = o.grands_deplacements, o.second_ordre and not o.grands_deplacements
    separe = grands or second or bool(souples)
    a: Analytique = construire(m, sections, materiaux, gd.DIVISIONS if grands else nl.DIVISIONS if o.second_ordre or o.charge_critique or o.modes else 1)
    montage = ph.calculer(m, a) if m.phases else None
    if montage:
        fin = montage.etapes[-1]
        s = Solution(fin.U, fin.R, fin.ext, montage.rcond, montage.residu, montage.equilibre, montage.avertissements)
    else:
        s = resoudre(a)
    hyp = [*HYPOTHESES, "Structure plane : aucun mouvement hors du plan XZ" if m.type_analyse == "plan" else "Structure dans l'espace"]
    if a.excentre is not None and a.excentre.any():
        hyp.append("Barres décalées reliées à leurs points par des bras rigides")
    else:
        hyp.append("Assemblages sans excentricité")
    if o.cisaillement:
        hyp = [h.replace("déformation d'effort tranchant négligée (Euler-Bernoulli)", "déformation d'effort tranchant comprise (Timoshenko, aires Avy et Avz du catalogue)") for h in hyp]
    non_traite = list(NON_TRAITE)
    if a.raideur is not None and a.raideur.any():
        non_traite.remove("assemblages semi-rigides")
        hyp.append("Assemblages semi-rigides : raideurs en rotation saisies par l'utilisateur, linéaires. Leur valeur est à justifier (EN 1993-1-8, 6.3)")
    if a.ressorts is not None and a.ressorts.any():
        hyp.append("Appuis élastiques linéaires, agissant dans les deux sens : raideurs saisies par l'utilisateur, à justifier par l'étude de sol")
    if a.imposes is not None and a.imposes.any():
        hyp.append("Déplacements d'appui imposés")
    if any(c.poids_propre for c in m.cas):
        hyp.append(f"Poids propre : masse linéique du catalogue × g = {m.gravite:g} m/s²".replace(".", ","))
    combis = {c.id: {"type": c.type, "facteurs": c.facteurs, "nom": c.nom, "origine": c.origine} for c in m.combinaisons}
    r = ResultatAnalyse(
        cas=a.cas, combinaisons=combis, points=a.points, barres=a.barre_du_troncon, noeuds=a.noeuds, connexion=a.connexion, debut=a.debut, longueur=a.longueur,
        excentre=a.excentre, rotation=a.rotation, proprietes=a.proprietes, q=fin.q if montage else a.q, deplacements=s.deplacements, reactions=s.reactions, extremites=s.extremites,
        qualite={"rcond": s.rcond, "residu": s.residu, "equilibre": s.equilibre, "noeuds": len(a.noeuds), "troncons": len(a.longueur)},
        avertissements=s.avertissements, hypotheses=hyp, non_traite=non_traite)
    if a.coques is not None:
        r.panneaux, r.mailles, r.mailles_prop, r.mailles_axes = list(a.panneaux), a.coques.mailles, a.coques.prop, a.coques.R
        hyp.append(f"Panneaux : coques planes élastiques, {len(a.panneaux)} mailles, reliées nœud à nœud aux barres et aux points posés sur elles. Contraintes lues au centre des mailles : réduisez la maille et comparez")
        non_traite += ["voilement des panneaux", "attaches des panneaux aux barres", "effets du second ordre dans les panneaux"]
    facteurs = {c.id: r.facteurs(c.id) for c in m.combinaisons}
    total = len(facteurs) * (int(second or grands) + int(o.charge_critique)) + (len(facteurs) + len(m.phases) if montage and souples else 0)  # étapes longues : une par combinaison et par calcul
    if separe and not montage:
        ici = Path(dossier or tempfile.gettempdir()) / (f"charpente-{os.getpid()}-{id(r)}" if dossier is None else "")
        depot = _Depot(r, ici if _capacite(a, len(facteurs), ici) else None)
        if depot.ecriture and dossier is None:
            weakref.finalize(r, gros_resultats.effacer, ici)
        taches = list(facteurs.items())
        avance = (lambda k: progres(k, total)) if progres else None
        charge = _memoire_second(int((~a.bloque).sum()))
        introduits: dict[str, dict] = {}
        try:
            if grands:
                pose = {i: b.tension_pose / a.proprietes[a.troncons[i][0], 0] if b.tension_pose else 1 / (1 + b.surlongueur / 100) - 1 for i, b in cables.items()}

                def recevoir(t, e):
                    if isinstance(e, tuple):
                        raise e[0](e[1], *e[2])
                    depot.poser(t[0], e)

                _faire(_grands, taches, (a, souples, pose, o.defaut_aplomb, o.direction_aplomb), recevoir, depot, len(taches) * len(a.longueur) > SEUIL_PARALLELE / 40, avance, charge)
            elif second:
                arcs = Introduction(m, sections, materiaux) if o.defaut_arc else None
                variantes = []

                def recevoir(t, e):
                    i = t[0]
                    if isinstance(e, tuple):
                        raise e[0](f"Combinaison {i} : {e[1]}", *e[2])
                    depot.poser(i, e[0])
                    if e[2]:
                        introduits[i] = e[2]
                    for nom, z in e[1].items():
                        depot.poser(f"{i}, {nom}", z)
                        variantes.append((i, nom))

                _faire(_second_ordre, taches, (a, souples, o.defaut_aplomb, o.direction_aplomb, arcs), recevoir, depot, len(taches) * len(a.longueur) > SEUIL_PARALLELE, avance, charge)
                for i, nom in dict.fromkeys(variantes):
                    combis[f"{i}, {nom}"] = {**combis[i], "nom": f"{combis[i]['nom'] or i}, {nom}", "base": i}
            else:
                pas = 4 * LOT if depot.ecriture else max(1, len(taches))
                for k in range(0, len(taches), pas):
                    for i, e in nl.premier_ordre(a, dict(taches[k:k + pas]), souples).items():
                        depot.poser(i, e)
            etats = depot.finir()
        except BaseException:
            if depot.ecriture:
                depot.ecriture.abandonner()
            raise
        r.cas = [*r.cas, *(f"={i}" for i in etats)]
        r.combinaisons = {i: {**d, "facteurs": {f"={i}": 1.0}, "facteurs_origine": d["facteurs"]} for i, d in combis.items()}
        r.qualite["equilibre"] = max(r.qualite["equilibre"], *(e.equilibre for e in etats.values()))
        r.complements["detendues"] = {i: e.inactives for i, e in etats.items() if e.inactives}
        if grands:
            r.hypotheses[0] = ("Combinaisons : analyse élastique en grands déplacements, équilibre écrit sur la structure déformée, rotations finies, charge appliquée par pas et stabilité contrôlée à chaque pas. "
                               "Comprend le couplage de la flexion et de la torsion, donc le déversement élastique, sans la raideur de gauchissement. Sans flambement par torsion sous effort normal, ni défaut de rectitude, ni plasticité : la vérification au flambement et au déversement de l'EN 1993-1-1, 6.3, reste nécessaire. Les charges gardent leur direction. Cas de charge isolés : premier ordre" + (", câbles comptés comme des barres : à titre indicatif seulement" if cables else ""))
            r.non_traite = [x for x in non_traite if x != "effets du second ordre"] + (["résistance des câbles et de leurs ancrages", "vibrations des câbles"] if cables else [])
            r.complements["second_ordre"] = r.complements["grands_deplacements"] = True
            r.complements["stabilite"] = {i: {**e.stabilite, "seuil": e.stabilite["seuil"] if np.isfinite(e.stabilite["seuil"]) else None} for i, e in etats.items() if e.stabilite}
            r.avertissements += _seuils(r.complements["stabilite"])
            if cables:
                tendus = [f"{i} posé à {b.tension_pose:g} kN" if b.tension_pose else f"{i}, longueur à vide +{b.surlongueur:g} %" if b.surlongueur else i for i, b in cables.items()]
                r.hypotheses.append("Câbles sans flexion ni compression, élastiques : " + ", ".join(tendus[:30]).replace(".", ",") + ("…" if len(tendus) > 30 else ""))
        if second:
            r.hypotheses[0] = "Combinaisons : analyse élastique au second ordre des efforts normaux (P-Δ et P-δ), petites rotations, sans couplage de la flexion avec la torsion ni défaut de rectitude des barres. Cas de charge isolés : premier ordre"
            r.non_traite = [x for x in non_traite if x != "effets du second ordre"]
            r.complements["second_ordre"] = True
            if arcs:
                r.complements["defaut_arc"] = introduits
                r.hypotheses[0] = r.hypotheses[0].replace(" ni défaut de rectitude des barres", "")
                r.hypotheses.append(arcs.dire(introduits))
        if second or grands:
            if o.defaut_aplomb:
                r.hypotheses.append(f"Défaut d'aplomb φ = {o.defaut_aplomb:.5f} rad selon {o.direction_aplomb}, par forces horizontales équivalentes. ".replace(".", ",", 1)
                                    + (o.origine_aplomb or "Origine non renseignée"))
        if souples:
            r.hypotheses.append("Barres en traction seule : " + ", ".join(sorted(souples)[:30]) + ("…" if len(souples) > 30 else ""))
            r.non_traite = [x for x in r.non_traite if x != "barres travaillant en traction seule"]
    if montage:
        _poser_phases(m, r, montage, combis, souples, (lambda k: progres(k, total)) if progres and souples else None)
    if o.charge_critique:
        critique = nl.ChargeCritique(fin.a if montage else a, souples)
        en_place = np.isin(np.array(a.barre_du_troncon), list(fin.a.troncons)) if montage else slice(None)
        for rang, i in enumerate(facteurs):
            if progres:
                progres(total - len(facteurs) + rang, total)
            e = r._combiner(i)[1][en_place]
            lam, forme = critique((e[:, 6] - e[:, 0]) / 2)
            r.complements.setdefault("alpha_cr", {})[i] = float(lam[0]) if np.isfinite(lam[0]) else None
            r.formes[f"Flambement {i}"] = forme[0]
        fini = [v for i, v in r.complements.get("alpha_cr", {}).items() if v is not None and combis[i]["type"] == "ELU"]
        if fini and min(fini) < 10 and not (second or grands):
            r.avertissements.append(f"αcr = {min(fini):.2f}, inférieur à 10 : les effets du second ordre ne peuvent pas être négligés (EN 1993-1-1, 5.2.1).".replace(".", ",", 1))
        if fini and min(fini) <= 1:
            r.avertissements.insert(0, f"{INEXPLOITABLE} : la charge critique est dépassée (αcr = {min(fini):.2f}).".replace(".", ",", 1))
    if o.modes:
        freq, formes, part = nl.modes_propres(a, np.array([o.masses.get(c, 0.0) for c in a.cas]), o.modes, m.gravite, sum(o.masses.get(c.id, 0.0) for c in m.cas if c.poids_propre))
        r.complements["modes"] = [{"frequence": float(f), "masses": [float(x) for x in p]} for f, p in zip(freq, part, strict=True) if np.isfinite(f)]
        for k in range(len(r.complements["modes"])):
            r.formes[f"Mode {k + 1}"] = formes[k]
    r.avertissements += [*constats_sismiques(m), *anciennes(m)]
    if r.panneaux:
        from .panneaux import grandes_fleches

        r.avertissements += grandes_fleches(m, r)
    if not grands:  # l'hypothèse des petits déplacements n'est plus faite
        r.avertissements = [*_deplacements_excessifs(r), *r.avertissements]
    else:
        r.avertissements = sorted([*_deplacements_excessifs(r, True), *r.avertissements, *_renversees(r, combis)], key=lambda x: not x.startswith(INEXPLOITABLE))
    return r
