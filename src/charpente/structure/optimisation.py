"""Recherche du profilé le plus léger par groupe de barres, avec réanalyse complète de la structure à chaque tour.

Un choix fait sur des efforts figés n'est qu'une piste : seul compte le dernier tour, où tout est réanalysé et revérifié.
Pour finir à coup sûr, un groupe insuffisant après réanalyse est renforcé et ne peut plus redescendre.
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, field

from ..domaine.erreurs import DonneesInvalides, ErreurCharpente
from ..domaine.unites import convertir
from .modele import ModeleStructure
from .resultats import INEXPLOITABLE, analyser
from .verification import CALCULES, CONVIENT, SATISFAIT, section_du_catalogue, verifier_modele

TOURS = 25
RAPPEL = ("Recherche approchée : un choix un peu plus léger peut exister. Seules les vérifications de barres programmées sont prises en compte. Le résultat n'atteste pas la conformité : revoyez les assemblages, dont les dimensions dépendent des profilés, "
          "la flèche d'ensemble, l'approvisionnement et les contrôles listés comme non traités.")


@dataclass
class Groupe:
    nom: str
    barres: list[str]
    actuel: str
    candidats: list[str]  # clés du catalogue


@dataclass
class Tour:
    numero: int
    profils: dict[str, str]
    masse: float
    taux: dict[str, float | None]
    etats: dict[str, str]
    note: str = ""


@dataclass
class Resultat:
    groupes: list[Groupe]
    tours: list[Tour]
    initial: Tour
    final: Tour
    abouti: bool
    modele: ModeleStructure | None  # modèle avec les profilés retenus ; None si rien n'est meilleur
    remarques: list[str] = field(default_factory=list)

    @property
    def gain(self) -> float:
        return self.initial.masse - self.final.masse


def groupes_possibles(m: ModeleStructure, par: str = "auto") -> dict[str, list[str]]:
    """Barres qui recevront le même profilé : par groupe nommé, par nature, ou groupe si donné et nature sinon."""
    g = defaultdict(list)
    for b in m.barres:
        n = {"nature": b.nature, "groupe": b.groupe}.get(par) or b.nature or "Autres barres"
        g[f"{n}, {b.profil}" if b.profil else n].append(b.id)
    return dict(g)


def _masse(car) -> float:
    c = car.get("masse")
    if not c:
        raise DonneesInvalides("Un profilé sans masse linéique ne peut pas être comparé.")
    return convertir(float(c["valeur"]), c["unite"], "kg/m")


class Optimiseur:
    def __init__(self, m: ModeleStructure, groupes: list[Groupe], profils: dict, materiaux: dict, taux_max: float = 1.0, avance=None):
        if not groupes:
            raise DonneesInvalides("Choisissez au moins un groupe de barres.")
        if not 0.1 <= taux_max <= 1:
            raise DonneesInvalides("Le taux de travail visé doit être compris entre 0,1 et 1.")
        self.m, self.groupes, self.P, self.M, self.limite, self.avance = m.model_copy(deep=True), groupes, profils, materiaux, taux_max, avance
        self.kg = {k: _masse(v) for k, v in profils.items()}
        self.sec = {}
        self.remarques: list[str] = []
        for g in groupes:
            ok = []
            for c in dict.fromkeys([*g.candidats, g.actuel]):
                try:
                    self.sec[c] = section_du_catalogue(c, profils[c])
                    ok.append(c)
                except (ErreurCharpente, KeyError):
                    if c == g.actuel:
                        raise DonneesInvalides(f"{g.nom} : le profilé actuel {c or '(non défini)'} n'est pas vérifiable.") from None
            g.candidats = sorted(ok, key=lambda c: (self.kg[c], c))
        self.barres = {b.id: b for b in self.m.barres}
        self._manques: dict[str, str] = {}  # groupe → ce qui reste à vérifier à la main
        from .equipements import FIGE, rails_tordus

        tordus = rails_tordus(m)
        for g in groupes:
            if tordus & set(g.barres) and set(g.candidats) - {g.actuel}:
                g.candidats = [g.actuel]
                self.remarques.append(f"{g.nom} : profilé gardé, {FIGE}.")
        vus: set[str] = set()
        for g in groupes:
            if vus & set(g.barres):
                raise DonneesInvalides("Une barre figure dans deux groupes.")
            vus |= set(g.barres)

    def _poser(self, choix: dict[str, str]):
        for g in self.groupes:
            for i in g.barres:
                self.barres[i].profil = choix[g.nom]

    def _evaluer(self, choix, n, note="") -> tuple[Tour, object, dict]:
        """Analyse et vérification complètes de la structure avec ces profilés."""
        if self.avance:  # une interruption demandée prend effet ici
            self.avance(self._etape, TOURS)
        self._poser(choix)
        masse = sum(self.m.longueur(b) * self.kg.get(b.profil, 0.0) for b in self.m.barres)
        try:
            r = analyser(self.m, self.P, self.M)
        except ErreurCharpente as e:
            return Tour(n, dict(choix), masse, {}, {g.nom: "Analyse impossible" for g in self.groupes}, f"{note} {e}".strip()), None, {}
        if any(a.startswith(INEXPLOITABLE) for a in r.avertissements):
            return Tour(n, dict(choix), masse, {}, {g.nom: "Analyse inexploitable" for g in self.groupes}, "Déplacements excessifs ou charge critique dépassée."), r, {}
        v = verifier_modele(self.m, r, self.P, self.M)
        taux, etats = {}, {}
        for g in self.groupes:
            x = [v[i] for i in g.barres]
            t = [z.taux for z in x if z.taux is not None]
            taux[g.nom] = max(t) if t else None
            e = {z.etat_calculable for z in x} - {"Exclue"}
            etats[g.nom] = "Non satisfait" if "Non satisfait" in e or (taux[g.nom] or 0) > self.limite else next(iter(e - set(CONVIENT)), CALCULES if CALCULES in e else SATISFAIT)
            if manque := next((f"{z.barre} : {z.manque}" for z in x if z.etat_calculable == CALCULES), ""):
                self._manques[g.nom] = manque
        return Tour(n, dict(choix), masse, taux, etats, note), r, v

    def _convient(self, r, ids, candidat) -> bool:
        """Essai sur efforts figés, sans la flèche, qui dépend de la nouvelle rigidité."""
        m = self.m.model_copy(update={"barres": [b.model_copy(update={"profil": candidat}) if b.id in ids else b for b in self.m.barres], "verifications": [
            v.model_copy(update={"fleche_z": None, "fleche_y": None}) if v.barre in ids else v for v in self.m.verifications]})
        v = verifier_modele(m, r, self.P, self.M, barres=ids)
        return all(z.etat_calculable in CONVIENT and (z.taux or 0) <= self.limite for z in v.values())

    def _domine(self, a: str, b: str) -> bool:
        """Vrai si toutes les caractéristiques de a sont inférieures ou égales à celles de b : si b échoue, a échoue."""
        x, y = self.sec[a], self.sec[b]
        return x.forme == y.forme and all(getattr(x.c, k) <= getattr(y.c, k) * (1 + 1e-9) for k in ("A", "Iy", "Iz", "It", "Wply", "Wplz", "Wely", "Welz")) and all(x.d.get(k, 0) <= y.d.get(k, 0) for k in ("tw", "tf", "t"))

    def _descendre(self, g: Groupe, r, v, plancher: int) -> str:
        """Candidat le plus léger qui convient aux barres les plus chargées du groupe."""
        critiques = {}
        for i in g.barres:
            for c in v[i].controles:
                if c.taux is not None and not c.code.startswith("fleche"):
                    k = critiques.get(c.code)
                    if k is None or c.taux > k[0]:
                        critiques[c.code] = (c.taux, i)
        ids = list(dict.fromkeys(i for _, i in sorted(critiques.values(), reverse=True)))[:5] or g.barres[:1]
        rates: list[str] = []
        for c in g.candidats[plancher:]:
            if any(self._domine(c, x) for x in rates):
                continue
            if self._convient(r, ids, c):
                return c
            rates.append(c)
        return g.candidats[-1]

    def _affiner(self, t: Tour, vus: set, tours: list[Tour], essais: int = 60, duree: float = 300.0) -> Tour:
        """Autour du meilleur choix : un groupe descend, un autre monte s'il le faut. Chaque essai est une réanalyse complète."""
        fin = time.monotonic() + duree
        L = {b.id: self.m.longueur(b) for b in self.m.barres}
        poids = {g.nom: sum(L[i] for i in g.barres) for g in self.groupes}
        rang = lambda g, t: g.candidats.index(t.profils[g.nom])  # noqa: E731
        while essais > 0:
            voisins = []
            for g in self.groupes:
                for d in (-1, -2, -3):
                    i = rang(g, t) + d
                    if i < 0:
                        continue
                    for h in [None, *(x for x in self.groupes if x is not g)]:
                        for u in (1, 2) if h else (0,):
                            c = {**t.profils, g.nom: g.candidats[i]}
                            if h:
                                j = rang(h, t) + u
                                if j >= len(h.candidats):
                                    continue
                                c[h.nom] = h.candidats[j]
                            dm = sum(poids[x.nom] * (self.kg[c[x.nom]] - self.kg[t.profils[x.nom]]) for x in self.groupes)
                            if dm < -1e-6 and tuple(c.values()) not in vus:
                                voisins.append((dm, tuple(c.values()), c))
            voisins.sort(key=lambda x: -x[0])  # du plus proche au plus éloigné
            mieux = None
            for _, k, c in voisins:
                if essais <= 0 or time.monotonic() > fin:
                    self.remarques.append("Recherche arrêtée avant d'avoir essayé tous les choix voisins.")
                    return t
                if k in vus:
                    continue
                vus.add(k)
                essais -= 1
                n, _, _ = self._evaluer(c, len(tours), "Voisin")
                if all(e in CONVIENT for e in n.etats.values()):
                    tours.append(n)
                    mieux = n
                    break
            if mieux is None:
                break
            t = mieux
        return t

    def optimiser(self) -> Resultat:
        choix = {g.nom: g.actuel for g in self.groupes}
        plancher = {g.nom: 0 for g in self.groupes}
        def dit(n):
            self._etape = n
            if self.avance:
                self.avance(n, TOURS)

        dit(0)
        t0, r, v = self._evaluer(choix, 0, "Départ")
        dit(1)
        tours, vus = [t0], {tuple(choix.values())}
        if r is None:
            raise DonneesInvalides("La structure de départ ne peut pas être analysée : " + t0.note)
        bons = [t0] if all(e in CONVIENT for e in t0.etats.values()) else []
        dernier = t0
        for n in range(1, TOURS + 1):
            neuf = {}
            for g in self.groupes:
                i = g.candidats.index(dernier.profils[g.nom])
                ko = dernier.etats[g.nom] not in CONVIENT
                if ko and dernier.numero > 0:  # insuffisant après réanalyse : on monte d'un cran, définitivement
                    plancher[g.nom] = max(plancher[g.nom], min(i + 1, len(g.candidats) - 1))
                neuf[g.nom] = self._descendre(g, r, v, plancher[g.nom]) if v else g.candidats[min(i + 1, len(g.candidats) - 1)]
            if tuple(neuf.values()) in vus:
                if all(e in CONVIENT for e in dernier.etats.values()):
                    break
                monte = False
                for g in self.groupes:
                    if dernier.etats[g.nom] not in CONVIENT:
                        i = g.candidats.index(dernier.profils[g.nom])
                        if i + 1 < len(g.candidats):
                            neuf[g.nom], monte = g.candidats[i + 1], True
                            plancher[g.nom] = i + 1
                if not monte:  # groupes insuffisants déjà au maximum : une structure voisine plus raide peut les soulager
                    for g in sorted(self.groupes, key=lambda g: self.kg[neuf[g.nom]]):
                        i = g.candidats.index(dernier.profils[g.nom])
                        if dernier.etats[g.nom] in CONVIENT and i + 1 < len(g.candidats):
                            neuf = {**dernier.profils, g.nom: g.candidats[i + 1]}
                            plancher[g.nom], monte = i + 1, True
                            break
                if not monte or tuple(neuf.values()) in vus:
                    break
            vus.add(tuple(neuf.values()))
            t, r2, v2 = self._evaluer(neuf, n)
            tours.append(t)
            dit(n + 1)
            if v2:
                r, v = r2, v2
            else:
                v = {}
            dernier = t
            if all(e in CONVIENT for e in t.etats.values()):
                bons.append(t)
        else:
            self.remarques.append(f"Arrêt après {TOURS} tours.")
        if bons:
            bons.append(self._affiner(min(bons, key=lambda t: t.masse), vus, tours))
        dit(TOURS)
        final = min(bons, key=lambda t: t.masse) if bons else dernier
        if not bons:
            pb = [g.nom for g in self.groupes if final.etats[g.nom] not in CONVIENT]
            self.remarques.append("Aucune combinaison satisfaisante parmi les profilés proposés : " + ", ".join(pb) + ". Élargissez les familles ou revoyez la conception.")
        self._poser(final.profils)
        change = bool(bons) and final.profils != t0.profils
        if change and self.m.assemblages:
            touches = {b for g in self.groupes if final.profils[g.nom] != g.actuel for b in g.barres}
            n = sum(a.barre in touches or a.support in touches for a in self.m.assemblages)
            if n:
                self.remarques.append(f"{n} assemblage(s) touchent des barres modifiées : leurs dimensions sont à reprendre et à revérifier.")
        for nom, t in self._manques.items():
            if final.etats[nom] == CALCULES:
                self.remarques.append(f"{nom} : VÉRIFICATION INCOMPLÈTE. {t}.")
        return Resultat(self.groupes, tours, t0, final, bool(bons), self.m if change else None, [RAPPEL, *self.remarques])
