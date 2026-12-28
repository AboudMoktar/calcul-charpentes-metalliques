"""Captures d'écran du logiciel installé sous Windows : installation, ouverture, projet, conception, résultats, plans, rapport.

    python captures_windows.py <installateur.exe> <dossier des captures>

Session graphique et pywinauto requis, machine d'essai seulement. Le logiciel n'est pas modifié ; projet et charges sont fictifs."""

import os
import subprocess
import sys
import time
from pathlib import Path

from PIL import ImageGrab
from pywinauto import Desktop
from pywinauto.application import Application
from pywinauto.keyboard import send_keys

INST, CAP = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
EXE = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "CalculCharpentes" / "CalculCharpentes.exe"
CAP.mkdir(parents=True, exist_ok=True)


def photo(nom):
    ImageGrab.grab().convert("RGB").save(CAP / f"{nom}.jpg", quality=88)
    print("capture", nom, flush=True)


def dire(ok, quoi):
    print(("OK     " if ok else "ECHEC  ") + quoi, flush=True)
    if not ok:
        photo("echec")
        sys.exit(1)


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


def installer():
    degager()
    p = subprocess.Popen([str(INST)])
    app = Application(backend="win32").connect(process=p.pid, timeout=60)
    f = app.window(title_re="Installation de.*")
    f.wait("visible ready", timeout=60)
    degager()

    def presser(debut):
        for _ in range(240):
            b = next((x for x in f.descendants(class_name="Button") if x.window_text().replace("&", "").startswith(debut) and x.is_visible() and x.is_enabled()), None)
            if b:
                b.click()
                return
            time.sleep(0.5)
        dire(False, f"bouton « {debut} » de l'installateur, présents : {[x.window_text() for x in f.descendants(class_name='Button')]}")

    f.set_focus()
    time.sleep(2)
    photo("01_installation_accueil")
    presser("Suivant")
    time.sleep(1.5)
    photo("02_installation_dossier")
    presser("Installer")
    time.sleep(6)
    photo("03_installation_en_cours")
    for _ in range(300):
        if any(x.window_text().replace("&", "") in ("Fermer", "Terminer") and x.is_visible() and x.is_enabled() for x in f.descendants(class_name="Button")):
            break
        time.sleep(1)
    time.sleep(1.5)
    photo("04_installation_terminee")
    c = next((x for x in f.descendants(class_name="Button") if "Ouvrir le logiciel" in x.window_text()), None)
    if c:
        c.click()  # décochée : le logiciel est ouvert ensuite par son raccourci
    next(x for x in f.descendants(class_name="Button") if x.window_text().replace("&", "") in ("Fermer", "Terminer")).click()
    p.wait(60)
    dire(EXE.is_file(), "logiciel installé par les fenêtres de l'installateur")
    time.sleep(3)
    degager()
    photo("05_bureau_raccourci")


def champ(f, nom, valeur):
    e = next((x for x in f.descendants() if x.element_info.name == nom and x.element_info.control_type in ("Edit", "Spinner")), None)
    dire(e is not None, f"champ « {nom} »")
    try:
        e.iface_value.SetValue(valeur)
    except Exception:  # noqa: BLE001 : compteur
        e.iface_range_value.SetValue(float(valeur))
    time.sleep(0.2)


def rubrique(f, nom):
    c = next(x for x in f.descendants(control_type="ComboBox") if x.is_visible() and x.iface_value.CurrentValue in ("Bâtiment", "Charges"))
    c.click_input()
    time.sleep(1)
    send_keys({"Bâtiment": "{HOME}{ENTER}", "Charges": "{HOME}{DOWN}{DOWN}{ENTER}"}[nom])
    time.sleep(1.5)


def libre(f, bouton, delai):
    """Attend qu'une commande grisée pendant un calcul redevienne disponible."""
    fin = time.time() + delai
    while time.time() < fin:
        b = next((x for x in f.descendants(control_type="Button") if x.window_text().strip() == bouton and x.is_visible()), None)
        if b is not None and b.is_enabled():
            return
        time.sleep(3)
    dire(False, f"« {bouton} » toujours indisponible après {delai} s")


def ecran(f, nom, temoin, photo_, attente=3):
    aller(f, nom, temoin)
    time.sleep(attente)
    photo(photo_)


installer()
p, app, f = ouvrir()
photo("06_premiere_ouverture")
aller(f, "Matériaux et profilés", "Bibliothèque européenne")
cliquer(f, "Bibliothèque européenne")
d = dialogue(app, "Bibliothèque européenne")
time.sleep(1)
photo("07_bibliotheque")
cliquer(d, "Installer")
cliquer(dialogue(app, "Information", 120), "OK")
aller(f, "Projets", "Importer un projet")
cliquer(f, "Nouveau projet")
d = dialogue(app, "Nouveau projet")
ecrire(d, 0, "DEMO-01"), ecrire(d, 1, "Hangar 12 x 20 m"), ecrire(d, 2, "Exemple fictif")
time.sleep(0.5)
photo("08_nouveau_projet")
cliquer(d, "Créer le projet")
time.sleep(4)
aller(f, "Conception", "Concevoir")
for nom, v in (("Longueur (m)", "20"), ("Portées des nefs (m)", "12"), ("Hauteur à l'égout (m)", "5"), ("Nombre de portiques", "5")):
    champ(f, nom, v)
rubrique(f, "Charges")
for nom, v in (("Origine de ces charges", "Valeurs fictives"), ("Vent de base vb (m/s)", "28"), ("Origine de vb et sk", "Valeurs fictives")):
    champ(f, nom, v)
photo("09_conception_charges")
rubrique(f, "Bâtiment")
cliquer(f, "Aperçu")
time.sleep(6)
photo("10_conception_apercu")
cliquer(f, "Concevoir")
time.sleep(15)
photo("11_calcul_en_cours")
libre(f, "Concevoir", 1500)
time.sleep(2)
photo("12_conception_solution")
cliquer(f, "Adopter dans la structure")
d = dialogue(app, "Confirmation", 15)
cliquer(d, "Adopter")
cliquer(dialogue(app, "Information", 600), "OK")
ecran(f, "Structure", "Analyser", "13_structure", 5)
ecran(f, "Maquette 3D", "Chercher les interférences", "14_maquette", 25)
aller(f, "Vérification EC3", "Vérifier")
time.sleep(3)
photo("15_verification")
aller(f, "Assemblages", "Reprendre les rigidités")
time.sleep(3)
photo("16_assemblages")
aller(f, "Plans d'exécution", "Produire les plans")
cliquer(f, "Produire les plans")
time.sleep(5)
libre(f, "Produire les plans", 600)
time.sleep(4)
photo("17_plans")
aller(f, "Rapports", "Note de calcul PDF")
cliquer(f, "Note de calcul PDF")
time.sleep(5)
libre(f, "Note de calcul PDF", 600)
time.sleep(3)
photo("18_rapport")
fermer(p, f)
print("RESULTAT : captures faites")
