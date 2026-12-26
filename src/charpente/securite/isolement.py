"""Exécution isolée d'un programme local : ni réseau, ni fichiers de l'utilisateur, ni mémoire ou processus sans limite.

Windows : conteneur d'application (AppContainer) sans aucune capacité. Le système lui-même refuse le réseau, les documents, le registre de l'utilisateur et les autres processus.
Seul un dossier de travail temporaire lui est ouvert. Un objet « travail » borne la mémoire, le nombre de processus, le bureau, et tue tout à la fin du délai.
Si Windows refuse de créer cet isolement, le programme n'est PAS lancé : il n'y a pas de repli sans protection.

Autres systèmes (développement seulement) : limites de mémoire et de temps, session séparée ; ni le réseau ni les fichiers n'y sont fermés.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

NOM = "CalculCharpentes.ModuleLocal"
SORTIE_MAX = 4_000_000  # octets lus au plus


class IsolementImpossible(OSError):
    pass


class DelaiDepasse(Exception):
    pass


def executer(programme: Path, entree: str, delai: float, memoire: int = 2 << 30, processus: int = 8) -> tuple[int, str]:
    """(code de sortie, sortie standard). Le programme est copié dans un dossier de travail neuf, détruit ensuite."""
    with tempfile.TemporaryDirectory(prefix="charpente_module_", ignore_cleanup_errors=True) as td:
        dossier = Path(td).resolve()
        exe = dossier / programme.name
        shutil.copy2(programme, exe)
        (dossier / "entree.json").write_text(entree, "utf-8")
        code = (_windows if os.name == "nt" else _unix)(exe, dossier, delai, memoire, processus)
        with open(dossier / "sortie.txt", "rb") as f:
            return code, f.read(SORTIE_MAX).decode("utf-8", "replace")


def isole() -> bool:
    """Vrai si ce système offre l'isolement complet."""
    return os.name == "nt"


def _unix(exe: Path, dossier: Path, delai: float, memoire: int, processus: int) -> int:
    import resource
    import signal

    def limites():
        resource.setrlimit(resource.RLIMIT_AS, (memoire, memoire))
        resource.setrlimit(resource.RLIMIT_CPU, (int(delai) + 1, int(delai) + 1))
        resource.setrlimit(resource.RLIMIT_FSIZE, (SORTIE_MAX, SORTIE_MAX))

    env = {"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8", "HOME": str(dossier), "TMPDIR": str(dossier)}
    with open(dossier / "entree.json", "rb") as e, open(dossier / "sortie.txt", "wb") as s:
        p = subprocess.Popen([str(exe)], stdin=e, stdout=s, stderr=subprocess.DEVNULL, cwd=dossier, env=env, start_new_session=True, preexec_fn=limites)  # noqa: PLW1509
        try:
            return p.wait(delai)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            raise DelaiDepasse from None


def _windows(exe: Path, dossier: Path, delai: float, memoire: int, processus: int) -> int:  # pragma: no cover - essayé sous Windows
    import ctypes
    import msvcrt
    from ctypes import wintypes as w

    k32, adv, usr = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("advapi32", use_last_error=True), ctypes.WinDLL("userenv", use_last_error=True)
    P, SZ = ctypes.c_void_p, ctypes.c_size_t

    class STARTUPINFO(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("r1", w.LPWSTR), ("bureau", w.LPWSTR), ("titre", w.LPWSTR), ("x", w.DWORD), ("y", w.DWORD), ("xs", w.DWORD), ("ys", w.DWORD), ("xc", w.DWORD), ("yc", w.DWORD),
                    ("fill", w.DWORD), ("flags", w.DWORD), ("show", w.WORD), ("cb2", w.WORD), ("r2", P), ("entree", w.HANDLE), ("sortie", w.HANDLE), ("erreur", w.HANDLE)]

    class STARTUPINFOEX(ctypes.Structure):
        _fields_ = [("si", STARTUPINFO), ("attributs", P)]

    class PROCESSUS(ctypes.Structure):
        _fields_ = [("processus", w.HANDLE), ("fil", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]

    class CAPACITES(ctypes.Structure):
        _fields_ = [("sid", P), ("capacites", P), ("nombre", w.DWORD), ("reserve", w.DWORD)]

    class BASIC(ctypes.Structure):
        _fields_ = [("t1", ctypes.c_int64), ("t2", ctypes.c_int64), ("flags", w.DWORD), ("wmin", SZ), ("wmax", SZ), ("actifs", w.DWORD), ("aff", SZ), ("prio", w.DWORD), ("sched", w.DWORD)]

    class ETENDU(ctypes.Structure):
        _fields_ = [("b", BASIC), ("io", ctypes.c_uint64 * 6), ("mem_processus", SZ), ("mem_travail", SZ), ("pic1", SZ), ("pic2", SZ)]

    def signer(f, res, *args):
        f.restype, f.argtypes = res, args
        return f

    creer_profil = signer(usr.CreateAppContainerProfile, ctypes.c_long, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, P, w.DWORD, ctypes.POINTER(P))
    deriver = signer(usr.DeriveAppContainerSidFromAppContainerName, ctypes.c_long, w.LPCWSTR, ctypes.POINTER(P))
    en_texte = signer(adv.ConvertSidToStringSidW, w.BOOL, P, ctypes.POINTER(w.LPWSTR))
    init = signer(k32.InitializeProcThreadAttributeList, w.BOOL, P, w.DWORD, w.DWORD, ctypes.POINTER(SZ))
    poser = signer(k32.UpdateProcThreadAttribute, w.BOOL, P, w.DWORD, SZ, P, SZ, P, P)
    lancer = signer(k32.CreateProcessW, w.BOOL, w.LPCWSTR, w.LPWSTR, P, P, w.BOOL, w.DWORD, P, w.LPCWSTR, P, ctypes.POINTER(PROCESSUS))
    fermer = signer(k32.CloseHandle, w.BOOL, w.HANDLE)
    travail = signer(k32.CreateJobObjectW, w.HANDLE, P, w.LPCWSTR)
    regler = signer(k32.SetInformationJobObject, w.BOOL, w.HANDLE, ctypes.c_int, P, w.DWORD)
    affecter = signer(k32.AssignProcessToJobObject, w.BOOL, w.HANDLE, w.HANDLE)
    reprendre = signer(k32.ResumeThread, w.DWORD, w.HANDLE)
    attendre = signer(k32.WaitForSingleObject, w.DWORD, w.HANDLE, w.DWORD)
    tuer = signer(k32.TerminateJobObject, w.BOOL, w.HANDLE, w.UINT)
    code_sortie = signer(k32.GetExitCodeProcess, w.BOOL, w.HANDLE, ctypes.POINTER(w.DWORD))
    signer(k32.LocalFree, P, P)
    signer(adv.FreeSid, P, P)

    def verifier(ok, quoi):
        if not ok:
            raise IsolementImpossible(f"{quoi} : {ctypes.FormatError(ctypes.get_last_error()).strip()}")

    sid = P()
    h = creer_profil(NOM, "Calcul Charpentes, module local", "Exécution isolée d'un module de calcul local", None, 0, ctypes.byref(sid)) & 0xFFFFFFFF
    if h == 0x800700B7:  # le profil existe déjà
        h = deriver(NOM, ctypes.byref(sid)) & 0xFFFFFFFF
    if h or not sid:
        raise IsolementImpossible(f"conteneur d'application refusé par Windows (0x{h:08X})")
    fichiers, poignees, job = [], [], None
    try:
        txt = w.LPWSTR()
        verifier(en_texte(sid, ctypes.byref(txt)), "identifiant du conteneur")
        nom_sid = txt.value
        k32.LocalFree(ctypes.cast(txt, P))
        systeme = os.environ.get("SystemRoot", r"C:\Windows")
        r = subprocess.run([os.path.join(systeme, "System32", "icacls.exe"), str(dossier), "/grant", f"*{nom_sid}:(OI)(CI)M", "/T", "/C", "/Q"], capture_output=True, timeout=30, check=False, creationflags=subprocess.CREATE_NO_WINDOW)
        if r.returncode:
            raise IsolementImpossible("droits du dossier de travail refusés")
        for nom, mode in (("entree.json", "rb"), ("sortie.txt", "wb"), ("erreurs.txt", "wb")):
            f = open(dossier / nom, mode)  # noqa: SIM115
            fichiers.append(f)
            p = msvcrt.get_osfhandle(f.fileno())
            os.set_handle_inheritable(p, True)
            poignees.append(p)
        taille = SZ()
        init(None, 2, 0, ctypes.byref(taille))
        tampon = ctypes.create_string_buffer(taille.value)
        verifier(init(tampon, 2, 0, ctypes.byref(taille)), "attributs du processus")
        cap, liste = CAPACITES(sid, None, 0, 0), (w.HANDLE * 3)(*poignees)
        verifier(poser(tampon, 0, 0x00020009, ctypes.byref(cap), ctypes.sizeof(cap), None, None), "conteneur du processus")
        verifier(poser(tampon, 0, 0x00020002, liste, ctypes.sizeof(liste), None, None), "fichiers du processus")
        si = STARTUPINFOEX()
        si.si.cb, si.si.flags, si.attributs = ctypes.sizeof(si), 0x100, ctypes.cast(tampon, P)
        si.si.entree, si.si.sortie, si.si.erreur = poignees
        env = {"SystemRoot": systeme, "windir": systeme, "PATH": os.path.join(systeme, "System32"), "TEMP": str(dossier), "TMP": str(dossier), "LOCALAPPDATA": str(dossier), "USERPROFILE": str(dossier)}
        bloc = ctypes.create_unicode_buffer("".join(f"{c}={v}\0" for c, v in sorted(env.items(), key=lambda x: x[0].upper())) + "\0")
        job = travail(None, None)
        verifier(job, "objet travail")
        lim = ETENDU()
        lim.b.flags, lim.b.actifs, lim.mem_processus, lim.mem_travail = 0x2000 | 0x400 | 0x200 | 0x100 | 0x8, processus, memoire, memoire
        verifier(regler(job, 9, ctypes.byref(lim), ctypes.sizeof(lim)), "limites")
        ui = w.DWORD(0xFF)  # ni presse-papiers, ni bureau, ni fermeture de session
        verifier(regler(job, 4, ctypes.byref(ui), ctypes.sizeof(ui)), "limites d'interface")
        pi, ligne = PROCESSUS(), ctypes.create_unicode_buffer(f'"{exe}"')
        # suspendu, attributs étendus, sans fenêtre, environnement Unicode
        verifier(lancer(str(exe), ligne, None, None, True, 0x4 | 0x80000 | 0x08000000 | 0x400, bloc, str(dossier), ctypes.byref(si), ctypes.byref(pi)), "lancement")
        try:
            if not affecter(job, pi.processus):
                err = ctypes.FormatError(ctypes.get_last_error()).strip()
                signer(k32.TerminateProcess, w.BOOL, w.HANDLE, w.UINT)(pi.processus, 1)
                raise IsolementImpossible(f"mise en travail : {err}")
            reprendre(pi.fil)
            if attendre(pi.processus, int(delai * 1000)) != 0:
                tuer(job, 1)
                attendre(pi.processus, 5000)
                raise DelaiDepasse
            c = w.DWORD()
            code_sortie(pi.processus, ctypes.byref(c))
            return c.value
        finally:
            fermer(pi.fil)
            fermer(pi.processus)
    finally:
        if job:
            fermer(job)  # tue ce qui resterait
        for f in fichiers:
            f.close()
        adv.FreeSid(sid)
