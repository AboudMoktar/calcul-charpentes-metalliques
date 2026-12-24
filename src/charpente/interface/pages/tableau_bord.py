from ...domaine.statuts import StatutMoteur
from ..composants import Page, Tableau, bloc, bouton, libelle, ligne


class PageTableauBord(Page):
    titre = "Tableau de bord"

    def construire(self):
        self.alertes = libelle("", "alerte")
        self.corps_l.addWidget(self.alertes)
        self.chiffres = {}
        h = ligne(etirer_fin=False)
        for cle, nom in (("projets", "Projets actifs"), ("valides", "Moteurs validés sur 17"),
                         ("attente", "Moteurs en attente d'intégration"), ("sauvegarde", "Dernière sauvegarde")):
            c = libelle("—", "chiffre", False)
            f, _ = bloc("", c, libelle(nom, "note"))
            self.chiffres[cle] = c
            h.addWidget(f, 1)
        self.corps_l.addLayout(h)
        self.recents = Tableau(["Référence", "Désignation", "Client", "Modifié le"], etirer=1)
        self.recents.active.connect(self.f.ouvrir_projet)
        f, v = bloc("Projets récents", self.recents,
                    ligne(bouton("Nouveau projet", lambda: self.f.page("Projets").nouveau(), "principal"),
                          bouton("Tous les projets", lambda: self.f.aller("Projets"))))
        self.journal = Tableau(["Date", "Domaine", "Action", "Auteur"], etirer=2)
        g, _ = bloc("Activité récente", self.journal)
        h2 = ligne((f, 1), (g, 1), etirer_fin=False)
        self.corps_l.addLayout(h2, 1)

    def charger(self):
        from ...donnees import sauvegardes

        n = self.n
        projets = n.projets.lister()
        statuts = [m.statut for m in n.registre.tous()]
        s = sauvegardes.lister(n.emp)
        self.chiffres["projets"].setText(str(len(projets)))
        self.chiffres["valides"].setText(str(statuts.count(StatutMoteur.VALIDE)))
        self.chiffres["attente"].setText(str(statuts.count(StatutMoteur.EN_ATTENTE)))
        self.chiffres["sauvegarde"].setText(f"{s[0].date:%d/%m à %H:%M}" if s else "Aucune")
        a = list(n.registre.incidents)
        if not n.utilisateur():
            a.append("Votre nom n'est pas renseigné : il est nécessaire pour valider des données (écran Paramètres).")
        if StatutMoteur.VALIDE not in statuts:
            a.append("Aucun moteur validé : le logiciel ne peut encore produire aucun calcul de production.")
        self.alertes.setText("\n".join(a))
        self.alertes.setVisible(bool(a))
        self.recents.remplir((p.id, [p.reference, p.designation, p.client, p.modifie_le]) for p in projets[:12])
        self.journal.remplir((j.id, [j.date, j.categorie, j.action, j.auteur or "—"]) for j in n.projets.historique(limite=40))
