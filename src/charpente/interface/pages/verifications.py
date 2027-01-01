"""Écran Vérification Eurocode 3 : taux de travail des barres, détail de chaque contrôle, paramètres de stabilité."""

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QLineEdit, QSplitter, QTextBrowser

from ...domaine.erreurs import DonneesInvalides
from ...normes.ec3_barres import NON_TRAITE, NORME
from ...rapports.donnees import nombre_fr
from ...structure.modele import MaintienLateral, ParametresBarre, ReglagesEC3
from ...structure import reductions
from ...structure.verification import bilan
from ..composants import Formulaire, Page, Tableau, bouton, ecrire_nombre, information, libelle, ligne, lire_nombre, liste, recherche, tenter

COULEUR = {"satisfait": "#2B6E4F", "non_satisfait": "#A8261C", "non_traite": "#8A5A00", "partiel": "#8A5A00", "non_applicable": "#4C6070"}
LIBELLES = {"satisfait": "Condition remplie", "non_traite": "Non vérifié", "non_applicable": "Sans objet"}
DEVERSEMENT = [("Appuis latéraux aux deux bouts", "fourches"), ("Bouts encastrés latéralement et en gauchissement", "encastree"), ("Console, début libre", "debut_libre"),
               ("Console, fin libre", "fin_libre"), ("Empêché sur toute la longueur", "empeche")]
POSITIONS = {"s": "superieure", "i": "inferieure", "a": "axe", "t": "section"}


def html_verification(x) -> str:
    h = [f"<h3 style='margin:0'>{escape(x.barre)} — {escape(x.profil)}</h3><p><b>{escape(x.etat)}</b>"
         + (f", taux maximal {nombre_fr(x.taux, 3)}" + (f", classe {x.classe}" if x.classe != "—" else "") if x.taux is not None else "") + "</p>"]
    if getattr(x, "qualification", None):
        h.append(f"<p>Statut : {escape(x.qualification.texte)}.</p>")
    if x.motif:
        h.append(f"<p>{escape(x.motif)}</p>")
    for c in x.controles:
        t = LIBELLES[c.etat] if c.taux is None else nombre_fr(c.taux, 4) + (" partiel" if c.partiel else "")
        v = " ; ".join(f"{escape(k)} = {nombre_fr(a, 4)}{'' if u == '-' else ' ' + u}" for k, (a, u) in c.valeurs.items())
        ou = ", ".join(z for z in (escape(c.source), f"x = {nombre_fr(c.x / 1000, 4)} m" if c.x is not None else "") if z)
        h.append(f"<p style='margin:9px 0 0 0'><b style='color:{COULEUR[c.etat]}'>{t}</b> &nbsp; <b>{escape(c.libelle)}</b>, {escape(c.article)}"
                 + (f"<br><span style='color:#4C6070'>{ou}</span>" if ou else "") + (f"<br>{escape(c.formule)}" if c.formule else "")
                 + (f"<br>{v}" if v else "") + (f"<br>{escape(c.remarque)}" if c.remarque else "") + "</p>")
    if x.reserves:
        h.append("<p style='margin-top:12px'><b>Réserves</b></p>" + "".join(f"<p style='margin:3px 0'>• {escape(r)}</p>" for r in x.reserves))
    return "".join(h)


class PageVerifications(Page):
    titre = "Vérification EC3"
    soustitre = f"Barres du modèle selon l'{NORME}, efforts de l'analyse à jour. Contrôle de barres : il ne vaut pas justification de l'ouvrage."
    exige_projet = True

    def construire(self):
        self.actions.addWidget(bouton("Coefficients", self.reglages))
        self.actions.addWidget(bouton("Créer les bracons", self.bracons, aide="Un bracon à chaque maintien de semelle inférieure déclaré, dans la plus légère cornière qui convienne"))
        self.actions.addWidget(bouton("Vérifier", self.verifier, "principal"))
        self.t = Tableau(["Barre", "Profilé", "Taux max.", "Contrôle dominant", "Combinaison", "Classe", "État"], multiple=True, etirer=3)
        self.t.choisi.connect(self._montrer)
        self.t.active.connect(lambda _: self.parametres())
        self.filtre = liste([("Toutes les barres", ""), ("Non satisfait", "Non satisfait"), ("Incomplet", "Incomplet"), ("Partiel", "Partiel"), ("Impossible", "Impossible"),
                             ("Contrôles satisfaits", "Contrôles satisfaits"), ("Exclue", "Exclue")])
        self.filtre.currentIndexChanged.connect(lambda _: self.t.filtre.definir_colonne(6, self.filtre.currentData()))
        self.corps_l.addLayout(ligne(recherche(self.t, "Rechercher une barre"), self.filtre))
        s = QSplitter(Qt.Orientation.Horizontal)
        s.setHandleWidth(12)
        s.setChildrenCollapsible(False)
        s.addWidget(self.t)
        self.detail = QTextBrowser()
        self.detail.setOpenLinks(False)
        s.addWidget(self.detail)
        s.setSizes([640, 460])
        self.corps_l.addWidget(s, 1)
        self.resume = libelle("", "info")
        self.corps_l.addWidget(self.resume)
        self.corps_l.addLayout(ligne(bouton("Paramètres des barres choisies", self.parametres, aide="Longueurs de flambement, maintiens, flèche admissible"), bouton("Réductions αA et αn", self.reductions, aide="Ce que l'EN 1991-1-1 permet pour les barres choisies, et pourquoi elle le refuse")))
        self.v = {}

    @tenter
    def bracons(self):
        t = self.n.structure.creer_bracons(self.pid)
        p = self.f.page("Structure")
        if p._pid == self.pid:
            p._pid = None
        self.charger()
        information(self, t + ". Relancez la vérification : arbalétriers et pannes sont contrôlés avec eux.")

    def charger(self):
        """N'affiche que des résultats correspondant au modèle et à l'analyse actuels."""
        s = self.n.structure
        e, connues = s.etat(self.pid), s.verifications_connues(self.pid)
        if connues is not None:
            self._afficher(connues)
        else:
            m = s.charger(self.pid)
            self.v = {}
            self.t.remplir((b.id, [b.id, b.profil or "À définir", None, "", "", "", "À vérifier"]) for b in m.barres)
            self.resume.setText("Le modèle ne contient aucune barre." if not m.barres else
                                "Lancez la vérification." if e == "à jour" else f"Analyse de structure {e} : passez d'abord par l'écran Structure.")
            self._montrer(self.t.cle())

    def _afficher(self, v):
        self.v = v
        self.t.remplir((k, [x.barre, x.profil, None if x.taux is None else round(x.taux, 3), x.dominant.libelle if x.dominant else x.motif, x.dominant.source if x.dominant else "",
                            x.classe or "", x.etat]) for k, x in sorted(v.items(), key=lambda z: -(z[1].taux if z[1].taux is not None else 99)))
        self.resume.setText("\n".join([self.n.structure.charger(self.pid).annexe.avertissement(), *bilan(v), f"Projet : {self.n.structure.bilan(self.pid).qualification.statut.value.lower()}. Détail dans l'explorateur du modèle."]))
        self._montrer(self.t.cle())

    def _montrer(self, cle):
        x = self.v.get(cle)
        self.detail.setHtml(html_verification(x) if x else "<p style='color:#4C6070'>Choisissez une barre pour lire ses contrôles, article par article.</p>")

    @tenter
    def verifier(self):
        n, pid = self.n, self.pid
        n.structure.verifier_pret(pid)
        self.f.lancer("Vérification des barres", lambda p: n.structure.verifications(pid, p), self._afficher)

    def _enregistrer(self, m, action):
        self.n.structure.enregistrer(self.pid, m, action)
        p = self.f.page("Structure")
        if p._pid == self.pid:  # l'écran Structure garde sa copie : elle doit suivre
            p._pid = None
        self.charger()

    @tenter
    def reglages(self):
        m = self.n.structure.charger(self.pid)
        g = m.reglages

        def ok():
            v = {k: lire_nombre(w.text(), k) for k, w in ga.items()}
            if any(x is None or x <= 0 for x in v.values()) or not origine.text().strip():
                raise DonneesInvalides("Les trois coefficients et leur origine sont obligatoires.")
            m.reglages = ReglagesEC3(**v, origine=origine.text().strip(), courbes_lt=lt.currentData(), facteur_f=f_.isChecked())
            self._enregistrer(m, "Coefficients Eurocode 3 modifiés")

        f = Formulaire(self, "Coefficients et options", ok, intro="Ces choix relèvent de l'annexe nationale. Les valeurs proposées sont celles recommandées par la norme.")
        ga = {k: f.ajouter(n, QLineEdit(ecrire_nombre(getattr(g, k)))) for k, n in (("gamma_m0", "γM0, sections"), ("gamma_m1", "γM1, stabilité"), ("gamma_m2", "γM2, sections nettes"))}
        origine = f.ajouter("Origine *", QLineEdit(g.origine))
        lt = f.ajouter("Courbes de déversement", liste([("Cas général, 6.3.2.2", "generale"), ("Profilés laminés, 6.3.2.3", "laminee")], g.courbes_lt))
        f_ = f.ajouter("", QCheckBox("Facteur f de 6.3.2.3(2), avec kc = 1/√C1"))
        f_.setChecked(g.facteur_f)
        f.exec()

    @tenter
    def parametres(self):
        ids = self.t.cles()
        if not ids:
            raise DonneesInvalides("Choisissez au moins une barre.")
        m = self.n.structure.charger(self.pid)
        v = m.parametres(ids[0])
        num = lambda w, nom: lire_nombre(w.text(), nom)  # noqa: E731

        def lire_maintiens(t):
            r = []
            for x in t.replace(";", " ").split():
                pos = x[-1].lower() if x[-1].isalpha() else "s"
                if pos not in POSITIONS:
                    raise DonneesInvalides("Maintiens : après la position, écrivez s (semelle supérieure), i (inférieure), a (axe) ou t (section entière).")
                r.append(MaintienLateral(x=lire_nombre(x.rstrip("siatSIAT"), "Maintien"), position=POSITIONS[pos]))
            return r

        def ok():
            if flz.text().strip() + fly.text().strip() and not ofl.text().strip():
                raise DonneesInvalides("Indiquez l'origine de la limite de flèche (norme, annexe nationale, cahier des charges).")
            d = dict(exclue=exclue.isChecked(), Lcr_y=num(ly, "Lcr,y"), Lcr_z=num(lz, "Lcr,z"), Lcr_T=num(lt, "Lcr,T"), deplacable_y=dy.isChecked(), deplacable_z=dz.isChecked(),
                     deversement=dev.currentData(), maintiens=lire_maintiens(mt.text()), charge=ch.currentData(), aire_nette=num(an, "Aire nette"),
                     flexion_negligee=fn.text().strip(), maintien_bouts=mb.currentData(), origine_maintien=om.text().strip(), ligne_charge=li.currentData(), origine_ligne=ol.text().strip(), fleche_z=num(flz, "Flèche z"), fleche_y=num(fly, "Flèche y"), origine_fleche=ofl.text().strip(), reduction=red.currentData() or "")
            if d["maintien_bouts"] == "etabli" and not d["origine_maintien"]:
                raise DonneesInvalides("Maintien des bouts établi : indiquez sur quoi il repose (détail d'exécution, calcul de rigidité, essai).")
            if d["ligne_charge"] in ("cisaillement", "tenue") and not d["origine_ligne"]:
                raise DonneesInvalides("Profil en U : indiquez le détail qui fait passer les charges par le centre de cisaillement, ou ce qui empêche la barre de tourner.")
            if any(x is not None and x <= 0 for x in (d["Lcr_y"], d["Lcr_z"], d["Lcr_T"], d["aire_nette"], d["fleche_z"], d["fleche_y"])):
                raise DonneesInvalides("Les longueurs, aires et limites doivent être strictement positives.")
            m.verifications = [x for x in m.verifications if x.barre not in ids] + [ParametresBarre(barre=i, **d, semelle_seule=m.parametres(i).semelle_seule if roul.checkState() == Qt.CheckState.PartiallyChecked else roul.isChecked()) for i in ids]  # case à demi cochée : les barres choisies diffèrent, chacune garde le sien
            self._enregistrer(m, "Paramètres de vérification modifiés")

        f = Formulaire(self, f"Barre {ids[0]}" if len(ids) == 1 else f"{len(ids)} barres", ok, largeur=600,
                       intro="Laissez une longueur vide pour prendre celle de la barre. " + ("" if len(ids) == 1 else "Ces valeurs seront appliquées à toutes les barres choisies."))
        w = lambda nom, val, aide="": (lambda e: (e.setPlaceholderText(aide), f.ajouter(nom, e))[1])(QLineEdit(ecrire_nombre(val) if not isinstance(val, str) else val))  # noqa: E731
        ly, lz = w("Lcr,y, dans le plan fort (m)", v.Lcr_y), w("Lcr,z, dans le plan faible (m)", v.Lcr_z)
        lt = w("Lcr,T, torsion (m)", v.Lcr_T, "Vide : Lcr,z")
        dy, dz = f.ajouter("Nœuds déplaçables", QCheckBox("selon y (Cmy = 0,9)")), f.ajouter("", QCheckBox("selon z (Cmz = 0,9)"))
        dy.setChecked(v.deplacable_y)
        dz.setChecked(v.deplacable_z)
        dev = f.ajouter("Déversement", liste(DEVERSEMENT, v.deversement))
        inv = {b: a for a, b in POSITIONS.items()}
        mt = w("Maintiens latéraux (m)", " ; ".join(ecrire_nombre(x.x) + inv[x.position] for x in v.maintiens), "Exemple : 2s ; 4s  (s, i, a ou t)")
        ch = f.ajouter("Charges appliquées", liste([("Sur la semelle supérieure", "haut"), ("À mi-hauteur", "centre"), ("Sur la semelle inférieure", "bas")], v.charge))
        an = w("Aire nette (cm²)", v.aire_nette, "Vide : aucun trou")
        fn = w("Flexion négligée en stabilité", v.flexion_negligee, "Justification, pour une barre de treillis")
        mb = f.ajouter("Cornière, bouts tenus", liste([("Rotation des bouts : inconnue", "inconnu"), ("Rotation empêchée par les membrures", "etabli"), ("Rotation mal empêchée", "insuffisant")], v.maintien_bouts))
        om = w("Justification de ce maintien", v.origine_maintien, "Obligatoire si la rotation est empêchée")
        li = f.ajouter("Profil en U, charges", liste([("Position inconnue : torsion non vérifiée", "inconnue"), ("Dans le plan de l'âme", "ame"), ("À l'aplomb du centre de gravité", "gravite"), ("Au centre de cisaillement", "cisaillement"), ("Barre empêchée de tourner sur toute sa longueur", "tenue")], v.ligne_charge))
        ol = w("Justification de cette position", v.origine_ligne, "Obligatoire si les charges ne tordent pas la barre")
        flz, fly = w("Flèche z limitée à L /", v.fleche_z, "Exemple : 200"), w("Flèche y limitée à L /", v.fleche_y)
        ofl = w("Origine de la limite", v.origine_fleche)
        red = f.ajouter("Charges d'exploitation", liste([("Entières", ""), ("Réduites par αA, selon l'aire chargée (poutre)", "alpha_A"), ("Réduites par αn, selon le nombre d'étages (poteau)", "alpha_n")], v.reduction))
        red.setToolTip("EN 1991-1-1, 6.3.1.2. La valeur est calculée à chaque vérification. Hors de son domaine, elle est refusée avec sa raison et les charges entières sont gardées.")
        roul = f.ajouter("Poutre de roulement", QCheckBox("Mz repris par la semelle supérieure seule : compté deux fois"))
        roul.setToolTip("Effort horizontal des galets appliqué en haut du rail : à cocher pour une poutre de roulement. Décochée, Mz est réparti sur toute la section, ce qui est moins sévère.\n"
                        "À demi cochée : les barres choisies n'ont pas toutes le même réglage, et chacune garde le sien.")
        reglages = {m.parametres(i).semelle_seule for i in ids}
        roul.setTristate(len(reglages) > 1)
        roul.setCheckState(Qt.CheckState.PartiallyChecked if len(reglages) > 1 else Qt.CheckState.Checked if True in reglages else Qt.CheckState.Unchecked)
        exclue = f.ajouter("", QCheckBox("Exclure de la vérification"))
        exclue.setChecked(v.exclue)
        f.exec()

    @tenter
    def reductions(self):
        n, pid = self.n.structure, self.pid
        n.verifier_pret(pid)
        m, r, ids = n.charger(pid), n.derniere(pid)[1], set(self.t.cles())
        x = [k for k in reductions.possibles(m, r) if not ids or k.barre in ids]
        if not x:
            raise DonneesInvalides("Choisissez des poutres ou des poteaux.")
        oui = [k for k in x if k.permise]
        refus: dict[str, list[str]] = {}
        for k in x:
            if not k.permise:
                refus.setdefault(k.motif, []).append(k.barre)
        L = [f"{len(oui)} barre(s) sur {len(x)} peuvent recevoir une réduction. Rien n'est appliqué sans votre choix : Paramètres des barres choisies, Charges d'exploitation.", ""]
        L += [f"{k.barre} : {k.texte}" for k in oui[:25]] + (["…"] if len(oui) > 25 else [])
        L += ["", *(f"Refusé pour {', '.join(b[:12])}{'…' if len(b) > 12 else ''} : {t}." for t, b in refus.items())]
        information(self, "\n".join(L), "Réductions αA et αn")

    @tenter
    def limites(self):
        information(self, "Non traité : " + ", ".join(NON_TRAITE) + ".")
