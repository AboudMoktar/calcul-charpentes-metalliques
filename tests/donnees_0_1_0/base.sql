PRAGMA user_version=1;
BEGIN TRANSACTION;
CREATE TABLE elements (
	id VARCHAR(32) NOT NULL, 
	projet_id VARCHAR(32) NOT NULL, 
	repere VARCHAR(60) NOT NULL, 
	nature VARCHAR(80) NOT NULL, 
	fonction VARCHAR(80) NOT NULL, 
	configuration VARCHAR(80) NOT NULL, 
	sollicitations JSON NOT NULL, 
	quantite INTEGER NOT NULL, 
	longueur FLOAT, 
	longueur_unite VARCHAR(10) NOT NULL, 
	geometrie JSON NOT NULL, 
	appuis VARCHAR(120) NOT NULL, 
	profil_id INTEGER, 
	materiau_id INTEGER, 
	parametres JSON NOT NULL, 
	plan_id VARCHAR(32), 
	source VARCHAR(200) NOT NULL, 
	valide BOOLEAN NOT NULL, 
	valide_par VARCHAR(120) NOT NULL, 
	valide_le DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (projet_id, repere), 
	FOREIGN KEY(projet_id) REFERENCES projets (id) ON DELETE CASCADE, 
	FOREIGN KEY(profil_id) REFERENCES profils (id), 
	FOREIGN KEY(materiau_id) REFERENCES materiaux (id), 
	FOREIGN KEY(plan_id) REFERENCES plans (id) ON DELETE SET NULL
);
INSERT INTO "elements" VALUES('67895f0b757444d6bffd616f4d66386e','d97dc5cdba7b4acb909aa274800204d8','P1','Poutre','Panne','','["Flexion"]',2,6.0,'m','{}','',1,1,'{"M05.mode": {"valeur": "A", "unite": "-"}}',NULL,'Saisie manuelle',1,'Testeur','2026-12-24 22:53:17.695634');
CREATE TABLE executions (
	id VARCHAR(32) NOT NULL, 
	projet_id VARCHAR(32) NOT NULL, 
	element_id VARCHAR(32), 
	element_repere VARCHAR(60) NOT NULL, 
	lot VARCHAR(32) NOT NULL, 
	ordre INTEGER NOT NULL, 
	moteur_id VARCHAR(3) NOT NULL, 
	moteur_version VARCHAR(20) NOT NULL, 
	moteur_empreinte VARCHAR(64) NOT NULL, 
	niveau VARCHAR(60) NOT NULL, 
	mode VARCHAR(40) NOT NULL, 
	demande JSON NOT NULL, 
	demande_empreinte VARCHAR(64) NOT NULL, 
	resultat JSON NOT NULL, 
	date DATETIME NOT NULL, 
	auteur VARCHAR(120) NOT NULL, 
	PRIMARY KEY (id)
);
INSERT INTO "executions" VALUES('bc6a97e46fdc411896be444794cc2a63','d97dc5cdba7b4acb909aa274800204d8','67895f0b757444d6bffd616f4d66386e','P1','1fd47d46a1c2410fab23d46180c456ba',1,'M05','1','298fd88f2d2baba562d016bf3684e66bab414b41683fb8bf43199c42fc9531e9','Vérification structurelle effectuée','Production','{"projet_id": "d97dc5cdba7b4acb909aa274800204d8", "element_id": "67895f0b757444d6bffd616f4d66386e", "moteur_id": "M05", "mode": "Production", "entrees": {"x": {"valeur": 3.0, "unite": "mm", "origine": "TEST 100 \u2014 Catalogue fictif"}, "y": {"valeur": 0.4, "unite": "cm", "origine": "Y fictif \u2014 Test"}, "mode": {"valeur": "A", "unite": "-", "origine": "Saisie sur l''\u00e9l\u00e9ment"}}, "normes_projet": [], "hypotheses": [{"code": "Y0", "libelle": "Y fictif", "valeur": 0.4, "unite": "cm", "norme": null, "edition": null, "origine": "Test"}]}','1581bb497076326f5b74f29c1c3f183c56fd881aaae5b969efea5a96622d222c','{"moteur_id": "M05", "moteur_nom": "Moteur fictif de test", "moteur_version": "1", "moteur_empreinte": "298fd88f2d2baba562d016bf3684e66bab414b41683fb8bf43199c42fc9531e9", "moteur_statut": "Valid\u00e9", "mode": "Production", "niveau": "V\u00e9rification structurelle effectu\u00e9e", "entrees": {"x": {"valeur": 3.0, "unite": "mm", "origine": "TEST 100 \u2014 Catalogue fictif"}, "y": {"valeur": 0.4, "unite": "cm", "origine": "Y fictif \u2014 Test"}, "mode": {"valeur": "A", "unite": "-", "origine": "Saisie sur l''\u00e9l\u00e9ment"}}, "libelles": {"x": "Grandeur X", "y": "Grandeur Y", "mode": "Mode", "R": "R\u00e9sultat R", "taux": "Taux fictif", "verdict": "Verdict"}, "sorties": {"R": {"valeur": 22.0, "unite": "mm", "origine": "Moteur M05"}, "taux": {"valeur": 0.88, "unite": "-", "origine": "Moteur M05"}, "verdict": {"valeur": "OK", "unite": "-", "origine": "Moteur M05"}}, "controles": [{"libelle": "Taux fictif", "etat": "satisfait", "portee": "structurelle", "reference": "", "detail": "0,88 \u2264 1"}, {"libelle": "Verdict", "etat": "satisfait", "portee": "structurelle", "reference": "", "detail": "OK"}], "taux_max": 0.88, "messages": [], "avertissements": [], "non_couvert": ["Flambement (fictif)"], "normes": [], "domaine_validite": "", "demande_empreinte": "1581bb497076326f5b74f29c1c3f183c56fd881aaae5b969efea5a96622d222c", "date": "2026-12-24T22:53:17.827334+01:00", "duree_ms": 0.8852149999256653}','2026-12-24 22:53:17.829471','Testeur');
INSERT INTO "executions" VALUES('4f71b1c9363e4d74a8894d3eb0e4402e','d97dc5cdba7b4acb909aa274800204d8','67895f0b757444d6bffd616f4d66386e','P1','5b91f9bb9dd346f88fc27191188ceba2',1,'M07','1','','Calcul impossible','Essai (moteur non validé)','{"projet_id": "d97dc5cdba7b4acb909aa274800204d8", "element_id": "67895f0b757444d6bffd616f4d66386e", "moteur_id": "M07", "mode": "Essai (moteur non valid\u00e9)", "entrees": {}, "normes_projet": [], "hypotheses": []}','afe5e9dee9ce193b12d925e2a548ba9acf42202d0e983b2502d9a3583fe6cd14','{"moteur_id": "M07", "moteur_nom": "Moteur fictif de test", "moteur_version": "1", "moteur_empreinte": "", "moteur_statut": "En cours de validation", "mode": "Essai (moteur non valid\u00e9)", "niveau": "Calcul impossible", "entrees": {}, "libelles": {"x": "Grandeur X", "y": "Grandeur Y", "mode": "Mode", "R": "R\u00e9sultat R", "taux": "Taux fictif", "verdict": "Verdict"}, "sorties": {}, "controles": [], "taux_max": null, "messages": ["Donn\u00e9e obligatoire manquante : Grandeur X.", "Donn\u00e9e obligatoire manquante : Grandeur Y.", "Donn\u00e9e obligatoire manquante : Mode."], "avertissements": [], "non_couvert": ["Flambement (fictif)"], "normes": [], "domaine_validite": "", "demande_empreinte": "afe5e9dee9ce193b12d925e2a548ba9acf42202d0e983b2502d9a3583fe6cd14", "date": "2026-12-24T22:53:17.836259+01:00", "duree_ms": 0.04606899994996638}','2026-12-24 22:53:17.837280','Testeur');
CREATE TABLE hypotheses (
	id INTEGER NOT NULL, 
	projet_id VARCHAR(32) NOT NULL, 
	categorie VARCHAR(60) NOT NULL, 
	code VARCHAR(60) NOT NULL, 
	libelle VARCHAR(200) NOT NULL, 
	valeur JSON NOT NULL, 
	unite VARCHAR(30) NOT NULL, 
	norme_code VARCHAR(60), 
	origine VARCHAR(250) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (projet_id, code), 
	FOREIGN KEY(projet_id) REFERENCES projets (id) ON DELETE CASCADE, 
	FOREIGN KEY(norme_code) REFERENCES normes (code)
);
INSERT INTO "hypotheses" VALUES(1,'d97dc5cdba7b4acb909aa274800204d8','Autre','Y0','Y fictif','{"v": 0.4}','cm',NULL,'Test');
CREATE TABLE journal (
	id INTEGER NOT NULL, 
	date DATETIME NOT NULL, 
	auteur VARCHAR(120) NOT NULL, 
	projet_id VARCHAR(32), 
	categorie VARCHAR(40) NOT NULL, 
	action VARCHAR(250) NOT NULL, 
	detail JSON NOT NULL, 
	PRIMARY KEY (id)
);
INSERT INTO "journal" VALUES(1,'2026-12-24 22:53:17.653765','Testeur',NULL,'Catalogues','Import profil : 1 ajouté(s), 0 déjà présent(s)','{"source": "Catalogue fictif", "remplacer": true}');
INSERT INTO "journal" VALUES(2,'2026-12-24 22:53:17.657808','Testeur',NULL,'Catalogues','Import profil : 1 ajouté(s), 0 déjà présent(s)','{"source": "Catalogue fictif", "remplacer": true}');
INSERT INTO "journal" VALUES(3,'2026-12-24 22:53:17.661022','Testeur',NULL,'Catalogues','Import profil : 1 ajouté(s), 0 déjà présent(s)','{"source": "Catalogue fictif", "remplacer": true}');
INSERT INTO "journal" VALUES(4,'2026-12-24 22:53:17.664816','Testeur',NULL,'Catalogues','Import materiau : 1 ajouté(s), 0 déjà présent(s)','{"source": "Fictif", "remplacer": true}');
INSERT INTO "journal" VALUES(5,'2026-12-24 22:53:17.671593','Testeur','d97dc5cdba7b4acb909aa274800204d8','Projet','Projet créé','{}');
INSERT INTO "journal" VALUES(6,'2026-12-24 22:53:17.684125','Testeur','d97dc5cdba7b4acb909aa274800204d8','Hypothèses','Hypothèse Y0 ajoutée','{"avant": null, "apres": {"valeur": 0.4, "unite": "cm", "origine": "Test"}}');
INSERT INTO "journal" VALUES(7,'2026-12-24 22:53:17.691674','Testeur','d97dc5cdba7b4acb909aa274800204d8','Éléments','Élément P1 ajouté','{}');
INSERT INTO "journal" VALUES(8,'2026-12-24 22:53:17.696429','Testeur','d97dc5cdba7b4acb909aa274800204d8','Éléments','Élément P1 validé','{}');
INSERT INTO "journal" VALUES(9,'2026-12-24 22:53:17.746076','Testeur',NULL,'Moteurs','M05 — version 1 intégrée localement','{"statut_avant": "En attente d''int\u00e9gration", "statut_apres": "Int\u00e9gr\u00e9", "version": "1"}');
INSERT INTO "journal" VALUES(10,'2026-12-24 22:53:17.751653','Testeur',NULL,'Moteurs','M05 — contrôle de concordance','{"statut_avant": "Int\u00e9gr\u00e9", "statut_apres": "En cours de validation", "version": "1"}');
INSERT INTO "journal" VALUES(11,'2026-12-24 22:53:17.756796','Testeur',NULL,'Moteurs','M05 — moteur validé','{"statut_avant": "En cours de validation", "statut_apres": "Valid\u00e9", "version": "1"}');
INSERT INTO "journal" VALUES(12,'2026-12-24 22:53:17.798961','Testeur',NULL,'Moteurs','M07 — version 1 intégrée localement','{"statut_avant": "En attente d''int\u00e9gration", "statut_apres": "Int\u00e9gr\u00e9", "version": "1"}');
INSERT INTO "journal" VALUES(13,'2026-12-24 22:53:17.804704','Testeur',NULL,'Moteurs','M07 — contrôle de concordance','{"statut_avant": "Int\u00e9gr\u00e9", "statut_apres": "En cours de validation", "version": "1"}');
INSERT INTO "journal" VALUES(14,'2026-12-24 22:53:17.810615','Testeur',NULL,'Moteurs','M09 — intégration commencée','{"statut_avant": "En attente d''int\u00e9gration", "statut_apres": "En pr\u00e9paration", "version": ""}');
INSERT INTO "journal" VALUES(15,'2026-12-24 22:53:17.813621','Testeur',NULL,'Routage','Règle de routage enregistrée (M05)','{"conditions": {}, "depend_de": []}');
INSERT INTO "journal" VALUES(16,'2026-12-24 22:53:17.817231','Testeur',NULL,'Routage','Règle de routage enregistrée (M12)','{"conditions": {"nature": ["Poteau"]}, "depend_de": []}');
INSERT INTO "journal" VALUES(17,'2026-12-24 22:53:17.829784','Testeur','d97dc5cdba7b4acb909aa274800204d8','Calculs','Calcul de P1 : M05 (Production)','{"lot": "1fd47d46a1c2410fab23d46180c456ba", "ordre": ["M05"]}');
INSERT INTO "journal" VALUES(18,'2026-12-24 22:53:17.837443','Testeur','d97dc5cdba7b4acb909aa274800204d8','Calculs','Calcul de P1 : M07 (Essai (moteur non validé))','{"lot": "5b91f9bb9dd346f88fc27191188ceba2", "ordre": ["M07"]}');
INSERT INTO "journal" VALUES(19,'2026-12-24 22:53:17.843283','Testeur','d97dc5cdba7b4acb909aa274800204d8','Projet','Version 1 enregistrée','{"libelle": "v1"}');
INSERT INTO "journal" VALUES(20,'2026-12-24 22:53:17.847365','Testeur',NULL,'Moteurs','M05 — moteur suspendu','{"statut_avant": "Valid\u00e9", "statut_apres": "Suspendu", "version": "1"}');
INSERT INTO "journal" VALUES(21,'2026-12-24 22:53:17.850597','Testeur',NULL,'Moteurs','M05 — moteur retiré, emplacement de nouveau en attente','{"statut_avant": "Suspendu", "statut_apres": "En attente d''int\u00e9gration", "version": ""}');
CREATE TABLE materiaux (
	id INTEGER NOT NULL, 
	designation VARCHAR(80) NOT NULL, 
	cle VARCHAR(80) NOT NULL, 
	caracteristiques JSON NOT NULL, 
	source VARCHAR(250) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (cle)
);
INSERT INTO "materiaux" VALUES(1,'ACIER-TEST','ACIERTEST','{"fy": {"valeur": 1, "unite": "MPa"}}','Fictif');
CREATE TABLE moteurs (
	identifiant VARCHAR(3) NOT NULL, 
	statut VARCHAR(40) NOT NULL, 
	version VARCHAR(20) NOT NULL, 
	empreinte VARCHAR(64) NOT NULL, 
	concordance JSON NOT NULL, 
	valide_par VARCHAR(120) NOT NULL, 
	valide_le DATETIME, 
	commentaire TEXT NOT NULL, 
	PRIMARY KEY (identifiant)
);
INSERT INTO "moteurs" VALUES('M01','En attente d''intégration','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M02','En attente d''intégration','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M03','En attente d''intégration','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M04','En attente d''intégration','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M05','En attente d''intégration','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M06','En attente d''intégration','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M07','En cours de validation','1','254b460560a1dbb49bec3817a1b99681a51c085a0c07959e50103f101075ba9a','{"date": "2026-12-24T22:53:17", "cas": 3, "distincts": 3, "comparaisons": 12, "refus": 0, "ecart_max": 0.0, "suffisant": true, "empreinte": "254b460560a1dbb49bec3817a1b99681a51c085a0c07959e50103f101075ba9a"}','',NULL,'');
INSERT INTO "moteurs" VALUES('M08','En attente d''intégration','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M09','En préparation','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M10','En attente d''intégration','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M11','En attente d''intégration','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M12','En attente d''intégration','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M13','En attente d''intégration','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M14','En attente d''intégration','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M15','En attente d''intégration','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M16','En attente d''intégration','','','{}','',NULL,'');
INSERT INTO "moteurs" VALUES('M17','En attente d''intégration','','','{}','',NULL,'');
CREATE TABLE normes (
	code VARCHAR(60) NOT NULL, 
	intitule VARCHAR(250) NOT NULL, 
	edition VARCHAR(80) NOT NULL, 
	famille VARCHAR(40) NOT NULL, 
	PRIMARY KEY (code)
);
INSERT INTO "normes" VALUES('EN 1990','Eurocode 0 — Bases de calcul des structures','À préciser','Eurocodes');
INSERT INTO "normes" VALUES('EN 1991-1-1','Eurocode 1 — Poids volumiques, poids propres, charges d''exploitation','À préciser','Eurocodes');
INSERT INTO "normes" VALUES('EN 1991-1-3','Eurocode 1 — Charges de neige','À préciser','Eurocodes');
INSERT INTO "normes" VALUES('EN 1991-1-4','Eurocode 1 — Actions du vent','À préciser','Eurocodes');
INSERT INTO "normes" VALUES('EN 1993-1-1','Eurocode 3 — Structures en acier, règles générales','À préciser','Eurocodes');
INSERT INTO "normes" VALUES('EN 1993-1-8','Eurocode 3 — Calcul des assemblages','À préciser','Eurocodes');
INSERT INTO "normes" VALUES('CM66','Règles de calcul des constructions en acier CM66','À préciser','CM66 / NV65');
INSERT INTO "normes" VALUES('NV65','Règles neige et vent NV65','À préciser','CM66 / NV65');
CREATE TABLE parametres (
	cle VARCHAR(60) NOT NULL, 
	valeur JSON NOT NULL, 
	PRIMARY KEY (cle)
);
INSERT INTO "parametres" VALUES('normes_initialisees','{"v": true}');
INSERT INTO "parametres" VALUES('utilisateur','{"v": "Testeur"}');
CREATE TABLE plans (
	id VARCHAR(32) NOT NULL, 
	projet_id VARCHAR(32) NOT NULL, 
	nom VARCHAR(250) NOT NULL, 
	format VARCHAR(10) NOT NULL, 
	fichier VARCHAR(300) NOT NULL, 
	empreinte VARCHAR(64) NOT NULL, 
	unite VARCHAR(10) NOT NULL, 
	statut VARCHAR(30) NOT NULL, 
	valide_par VARCHAR(120) NOT NULL, 
	valide_le DATETIME, 
	importe_le DATETIME NOT NULL, 
	notes JSON NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(projet_id) REFERENCES projets (id) ON DELETE CASCADE
);
CREATE TABLE profils (
	id INTEGER NOT NULL, 
	famille VARCHAR(60) NOT NULL, 
	designation VARCHAR(80) NOT NULL, 
	cle VARCHAR(80) NOT NULL, 
	caracteristiques JSON NOT NULL, 
	source VARCHAR(250) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (cle)
);
INSERT INTO "profils" VALUES(1,'TEST','TEST 100','TEST100','{"h": {"valeur": 3.0, "unite": "mm"}, "masse": {"valeur": 10, "unite": "kg/m"}}','Catalogue fictif');
INSERT INTO "profils" VALUES(2,'TEST','TEST 200','TEST200','{"h": {"valeur": 30.0, "unite": "mm"}, "masse": {"valeur": 5, "unite": "kg/m"}}','Catalogue fictif');
INSERT INTO "profils" VALUES(3,'TEST','TEST 300','TEST300','{"h": {"valeur": 0.5, "unite": "cm"}, "masse": {"valeur": 8, "unite": "kg/m"}}','Catalogue fictif');
CREATE TABLE projet_normes (
	projet_id VARCHAR(32) NOT NULL, 
	norme_code VARCHAR(60) NOT NULL, 
	PRIMARY KEY (projet_id, norme_code), 
	FOREIGN KEY(projet_id) REFERENCES projets (id) ON DELETE CASCADE, 
	FOREIGN KEY(norme_code) REFERENCES normes (code)
);
CREATE TABLE projets (
	id VARCHAR(32) NOT NULL, 
	reference VARCHAR(80) NOT NULL, 
	designation VARCHAR(200) NOT NULL, 
	client VARCHAR(200) NOT NULL, 
	localisation VARCHAR(200) NOT NULL, 
	responsable VARCHAR(120) NOT NULL, 
	description TEXT NOT NULL, 
	statique VARCHAR(40) NOT NULL, 
	cree_le DATETIME NOT NULL, 
	modifie_le DATETIME NOT NULL, 
	archive BOOLEAN NOT NULL, 
	supprime_le DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (reference)
);
INSERT INTO "projets" VALUES('d97dc5cdba7b4acb909aa274800204d8','T-001','Projet d''essai','Client é','','','','Isostatique','2026-12-24 22:53:17.672420','2026-12-24 22:53:17.683385',0,NULL);
CREATE TABLE rapports (
	id VARCHAR(32) NOT NULL, 
	projet_id VARCHAR(32) NOT NULL, 
	type VARCHAR(20) NOT NULL, 
	fichier VARCHAR(300) NOT NULL, 
	empreinte VARCHAR(64) NOT NULL, 
	date DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(projet_id) REFERENCES projets (id) ON DELETE CASCADE
);
CREATE TABLE regles_routage (
	id INTEGER NOT NULL, 
	moteur_id VARCHAR(3) NOT NULL, 
	ordre INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	conditions JSON NOT NULL, 
	depend_de JSON NOT NULL, 
	commentaire VARCHAR(250) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(moteur_id) REFERENCES moteurs (identifiant)
);
INSERT INTO "regles_routage" VALUES(1,'M05',100,1,'{}','[]','');
INSERT INTO "regles_routage" VALUES(2,'M12',100,1,'{"nature": ["Poteau"]}','[]','');
CREATE TABLE validations_resultats (
	id INTEGER NOT NULL, 
	execution_id VARCHAR(32) NOT NULL, 
	par VARCHAR(120) NOT NULL, 
	date DATETIME NOT NULL, 
	commentaire TEXT NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (execution_id), 
	FOREIGN KEY(execution_id) REFERENCES executions (id)
);
CREATE TABLE versions_projet (
	id INTEGER NOT NULL, 
	projet_id VARCHAR(32) NOT NULL, 
	numero INTEGER NOT NULL, 
	libelle VARCHAR(200) NOT NULL, 
	date DATETIME NOT NULL, 
	auteur VARCHAR(120) NOT NULL, 
	instantane JSON NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (projet_id, numero), 
	FOREIGN KEY(projet_id) REFERENCES projets (id) ON DELETE CASCADE
);
INSERT INTO "versions_projet" VALUES(1,'d97dc5cdba7b4acb909aa274800204d8',1,'v1','2026-12-24 22:53:17.844109','Testeur','{"projet": {"id": "d97dc5cdba7b4acb909aa274800204d8", "reference": "T-001", "designation": "Projet d''essai", "client": "Client \u00e9", "localisation": "", "responsable": "", "description": "", "statique": "Isostatique", "cree_le": "2026-12-24T22:53:17.672420", "modifie_le": "2026-12-24T22:53:17.683385", "archive": false, "supprime_le": null}, "normes": [], "hypotheses": [{"categorie": "Autre", "code": "Y0", "libelle": "Y fictif", "valeur": {"v": 0.4}, "unite": "cm", "norme_code": null, "origine": "Test"}], "plans": [], "elements": [{"id": "67895f0b757444d6bffd616f4d66386e", "repere": "P1", "nature": "Poutre", "fonction": "Panne", "configuration": "", "sollicitations": ["Flexion"], "quantite": 2, "longueur": 6.0, "longueur_unite": "m", "geometrie": {}, "appuis": "", "profil_id": 1, "materiau_id": 1, "parametres": {"M05.mode": {"valeur": "A", "unite": "-"}}, "plan_id": null, "source": "Saisie manuelle", "valide": true, "valide_par": "Testeur", "valide_le": "2026-12-24T22:53:17.695634", "profil": {"famille": "TEST", "designation": "TEST 100", "cle": "TEST100", "caracteristiques": {"h": {"valeur": 3.0, "unite": "mm"}, "masse": {"valeur": 10, "unite": "kg/m"}}, "source": "Catalogue fictif"}, "materiau": {"designation": "ACIER-TEST", "cle": "ACIERTEST", "caracteristiques": {"fy": {"valeur": 1, "unite": "MPa"}}, "source": "Fictif"}}]}');
CREATE INDEX ix_executions_date ON executions (date);
CREATE INDEX ix_executions_element_id ON executions (element_id);
CREATE INDEX ix_executions_projet_id ON executions (projet_id);
CREATE INDEX ix_executions_lot ON executions (lot);
CREATE INDEX ix_journal_date ON journal (date);
CREATE INDEX ix_journal_projet_id ON journal (projet_id);
CREATE INDEX ix_versions_projet_projet_id ON versions_projet (projet_id);
CREATE INDEX ix_rapports_projet_id ON rapports (projet_id);
CREATE TRIGGER executions_figees BEFORE UPDATE ON executions BEGIN SELECT RAISE(ABORT, 'Un résultat enregistré ne peut pas être modifié.'); END;
CREATE TRIGGER executions_conservees BEFORE DELETE ON executions WHEN EXISTS (SELECT 1 FROM projets WHERE id = OLD.projet_id) BEGIN SELECT RAISE(ABORT, 'Un résultat enregistré ne peut pas être supprimé.'); END;
CREATE TRIGGER journal_fige BEFORE UPDATE ON journal BEGIN SELECT RAISE(ABORT, 'Le journal ne peut pas être modifié.'); END;
COMMIT;
