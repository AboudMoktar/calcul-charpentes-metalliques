"""Logiciel INSTALLÉ, piloté à l'écran comme par un utilisateur : créer un projet, le modéliser, l'analyser, fermer, rouvrir, comparer.

    python essai_projet.py <CalculCharpentes.exe> <base charpente.db> <dossier des captures>

Windows, session graphique et pywinauto requis. Le logiciel n'est pas modifié ; la base n'est lue que logiciel fermé."""

import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from pywinauto import Desktop
from pywinauto.application import Application
from pywinauto.keyboard import send_keys

EXE, BASE, CAP = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
CAP.mkdir(parents=True, exist_ok=True)
REF, NOM = "EVAL-001", "Portique d'essai"


def dire(ok, quoi):
    print(("OK     " if ok else "ECHEC  ") + quoi, flush=True)
    if not ok:
        photo("echec")
        sys.exit(1)


def photo(nom):
    try:
        Desktop(backend="uia").window(title="Calcul Charpentes Métalliques", found_index=0).capture_as_image().save(CAP / f"{nom}.png")
    except Exception as e:  # noqa: BLE001 : une capture manquée n'arrête pas l'essai
        print("capture impossible :", type(e).__name__)


def degager():
    """Machine virtuelle neuve : Windows 11 y affiche en plein écran sa configuration de compte, et la machine ses consoles. Les consoles sont masquées, l'écran de compte est arrêté sans être rempli."""
    import ctypes
    from ctypes import wintypes

    u = ctypes.windll.user32
    if not os.environ.get("GITHUB_ACTIONS"):
        return  # jamais sur le poste d'une personne
    for w in Desktop(backend="win32").windows():
        if w.class_name() == "ConsoleWindowClass" or w.window_text() == "System Properties":
            u.ShowWindow(w.handle, 0)
    for _ in range(5):
        h, pid = u.GetForegroundWindow(), wintypes.DWORD()
        t = ctypes.create_unicode_buffer(200)
        u.GetWindowTextW(h, t, 200)
        if t.value != "Microsoft account":
            break
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        nom = subprocess.run(["tasklist", "/FI", f"PID eq {pid.value}", "/FO", "CSV", "/NH"], capture_output=True, text=True, check=False).stdout.split(",")[0].strip().strip('"')
        print(f"  écran de compte de Windows arrêté : {nom}", flush=True)
        if nom.lower() in ("explorer.exe", "csrss.exe", "dwm.exe", ""):
            break
        subprocess.run(["taskkill", "/PID", str(pid.value), "/F", "/T"], check=False, capture_output=True)
        time.sleep(3)


def ouvrir():
    degager()
    p = subprocess.Popen([str(EXE)])
    app = Application(backend="uia").connect(process=p.pid, timeout=90)
    f = app.window(title="Calcul Charpentes Métalliques", control_type="Window", found_index=0)
    f.wait("visible ready", timeout=90)
    degager()
    f.maximize()
    f.set_focus()
    time.sleep(2)
    return p, app, f


def cliquer(ou, nom, genre="Button"):
    b = next((x for x in ou.descendants(control_type=genre) if x.window_text().strip() == nom and x.is_visible()), None) or next((x for x in ou.descendants(control_type="CheckBox") if x.window_text().strip() == nom and x.is_visible()), None)
    if b is None:
        noms = sorted({x.window_text() for x in ou.descendants(control_type=genre) if x.is_visible()})
        dire(False, f"commande « {nom} » introuvable parmi {noms}")
    b.click_input()
    time.sleep(1.2)


def fenetres():
    """Tout ce qui est ouvert sur le bureau : une fenêtre du système peut couvrir le logiciel."""
    import ctypes

    for w in Desktop(backend="win32").windows():
        if w.is_visible() and w.window_text():
            print("  fenêtre", repr(w.window_text()), w.class_name(), w.rectangle())
    h = ctypes.windll.user32.GetForegroundWindow()
    t = ctypes.create_unicode_buffer(200)
    ctypes.windll.user32.GetWindowTextW(h, t, 200)
    print("  premier plan :", repr(t.value), flush=True)


def activer(b):
    """Action d'accessibilité du bouton, celle qu'emploie un lecteur d'écran : ne dépend ni de la souris, ni de ce qui couvre la fenêtre."""
    for attribut, action in (("iface_invoke", "Invoke"), ("iface_toggle", "Toggle"), ("iface_selection_item", "Select")):
        try:
            getattr(getattr(b, attribut), action)()
            return action
        except Exception:  # noqa: BLE001 : ce bouton n'offre pas cette action
            continue
    return None


def boutons(f):
    return {x.window_text().strip() for x in f.descendants(control_type="Button") if x.is_visible()}


def aller(f, ecran, temoin):
    """Change d'écran et attend une commande qui n'existe que là. Écran bas : le menu défile, la souris peut manquer le bouton ; il est alors atteint par la recherche Ctrl+K, comme le ferait un utilisateur."""
    b = next(x for genre in ("Button", "CheckBox", "RadioButton") for x in f.descendants(control_type=genre) if x.window_text().strip() == ecran)
    for essai in range(3):
        if essai == 0:
            b.click_input()
        else:
            fenetres()
            print("  action d'accessibilité :", activer(b), flush=True)
        for _ in range(10):
            time.sleep(1)
            if temoin in boutons(f):
                return
    print("bouton du menu :", b.rectangle(), "fenêtre :", f.rectangle())
    dire(False, f"écran « {ecran} » non atteint, commandes visibles : {sorted(boutons(f))}")


def dialogue(app, titre, delai=40):
    fin = time.time() + delai
    while time.time() < fin:
        for w in app.windows() + Desktop(backend="uia").windows():
            try:
                if w.window_text() == titre:
                    return w
                for d in w.descendants(control_type="Window"):
                    if d.window_text() == titre:
                        return d
            except Exception:  # noqa: BLE001 : fenêtre fermée entre-temps
                continue
        time.sleep(0.5)
    dire(False, f"fenêtre « {titre} » non trouvée")


def ecrire(ou, k, texte):
    e = [x for x in ou.descendants(control_type="Edit") if x.is_visible()][k]
    e.click_input()
    e.type_keys("^a" + texte, with_spaces=True)


def fermer(p, f):
    f.close()
    try:
        p.wait(60)
    except subprocess.TimeoutExpired:
        dire(False, "le logiciel ne s'est pas fermé")


def lire():
    c = sqlite3.connect(f"file:{BASE.as_posix()}?mode=ro", uri=True)
    pr = c.execute("select id, reference, designation, supprime_le from projets where reference = ?", (REF,)).fetchall()
    dire(len(pr) == 1 and pr[0][2] == NOM, f"projet {REF} présent une fois dans la base")
    m = c.execute("select revision, contenu, empreinte from modeles_structure where projet_id = ? order by revision desc", (pr[0][0],)).fetchone()
    an = c.execute("select empreinte, length(resultat) from analyses where projet_id = ? order by date desc", (pr[0][0],)).fetchone()
    c.close()
    d = json.loads(m[1])
    return {"revision": m[0], "empreinte": m[2], "points": len(d["points"]), "barres": len(d["barres"]), "profilés": sorted({b["profil"] for b in d["barres"]}), "appuis": len(d["appuis"]), "cas": len(d["cas"]), "combinaisons": len(d["combinaisons"]), "analyse, empreinte et taille": an and list(an)}


p, app, f = ouvrir()
dire(True, "logiciel installé ouvert à l'écran")
aller(f, "Matériaux et profilés", "Bibliothèque européenne")
cliquer(f, "Bibliothèque européenne")
cliquer(dialogue(app, "Bibliothèque européenne"), "Installer")
cliquer(dialogue(app, "Information", 120), "OK")
aller(f, "Projets", "Importer un projet")
cliquer(f, "Nouveau projet")
d = dialogue(app, "Nouveau projet")
ecrire(d, 0, REF), ecrire(d, 1, NOM)
cliquer(d, "Créer le projet")
time.sleep(4)
photo("1_projet_cree")
cliquer(f, "Générer")
menu = next((x for w in Desktop(backend="uia").windows() for x in w.descendants(control_type="MenuItem") if x.window_text() == "Portiques"), None)
dire(menu is not None, "menu Générer ouvert")
menu.click_input()
time.sleep(1)
d = dialogue(app, "Portiques")
listes = [x for x in d.descendants(control_type="ComboBox") if x.is_visible()]
for liste, nom in zip(listes[:3], ("HEA 200", "IPE 300", "S235"), strict=True):  # comme un utilisateur : ouvrir la liste, taper le nom, valider
    liste.click_input()
    time.sleep(1)
    send_keys(nom.replace(" ", "{SPACE}"), pause=0.04)
    time.sleep(0.5)
    send_keys("{ENTER}")
    time.sleep(0.5)
    dire(liste.iface_value.CurrentValue.startswith(nom), f"choix dans la liste : {liste.iface_value.CurrentValue}")
cliquer(d, "Générer")
cliquer(f, "Cas", "TabItem")
cliquer(f, "Ajouter")
d = dialogue(app, "Nouveau cas de charge")
ecrire(d, 0, "G")
cliquer(d, "Ajouter le poids propre des barres", "CheckBox")
cliquer(d, "Enregistrer")
cliquer(f, "Combinaisons", "TabItem")
cliquer(f, "Générer EN 1990")
cliquer(dialogue(app, "Combinaisons EN 1990"), "Générer")
cliquer(f, "Analyser")
for _ in range(30):
    time.sleep(1)
    if "Hypothèses et qualité" in boutons(f):  # commande de l'onglet Résultats, montré à la fin de l'analyse
        break
else:
    print("textes à l'écran :", sorted({x.window_text() for w in app.windows() for x in w.descendants(control_type="Text") if x.is_visible()})[:60])
    dire(False, "analyse terminée à l'écran")
dire(True, "analyse terminée à l'écran, résultats affichés")
photo("2_analyse")
fermer(p, f)
avant = lire()
dire(avant["barres"] == 4 and avant["appuis"] == 2 and avant["cas"] == 1 and avant["combinaisons"] >= 2 and avant["analyse, empreinte et taille"], f"modèle saisi, analysé et enregistré par le logiciel installé : {avant}")

p, app, f = ouvrir()
aller(f, "Projets", "Importer un projet")
textes = {x.window_text() for x in f.descendants() if x.element_info.control_type in ("DataItem", "ListItem", "Custom", "Text", "TreeItem")}
dire(REF in textes and NOM in textes, "projet visible dans la liste après réouverture")
aller(f, "Structure", "Analyser")
time.sleep(3)
textes = {x.window_text() for x in f.descendants()}
dire(any(t.startswith(f"{REF} — {NOM}") for t in textes), "projet rouvert à l'écran, repris là où il avait été laissé")
photo("3_projet_rouvert")
fermer(p, f)
apres = lire()
dire(apres == avant, f"modèle identique après fermeture et réouverture, empreinte {apres['empreinte']}")
print("RESULTAT : enregistrement et réouverture conformes")
