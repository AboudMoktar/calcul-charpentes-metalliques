#!/usr/bin/env python3
"""Contrôle un appel d'outil de Claude Code avant son exécution. Ne modifie jamais un fichier du projet.

    garde.py commande            Bash, PowerShell, Monitor : branches protégées, opérations Git dangereuses, publication, fichiers confidentiels
    garde.py fichier [agent]     Edit, Write : branche protégée, fichier confidentiel ou sensible, périmètre de l'agent
    garde.py lecture             commandes de l'auditeur : lecture et essais seulement

L'appel arrive en JSON sur l'entrée standard. Toute erreur de ce script bloque l'appel (code 2) : un contrôle en panne ne laisse rien passer.
Autorisation du propriétaire : lancer Claude Code avec CHARPENTES_AUTORISE="main" (ou "publication", ou les deux). Une commande ne peut pas se la donner : seul l'environnement de la session compte."""

import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
import journal  # noqa: E402

POLITIQUE = json.loads((ICI / "politique.json").read_text("utf-8"))
PROTEGEES = set(POLITIQUE["branches_protegees"])
AUTORISE = set(re.split(r"[ ,;]+", os.environ.get("CHARPENTES_AUTORISE", "")))
RANG = {"allow": 0, "ask": 1, "deny": 2}


class Avis:
    """Le plus sévère des avis rendus l'emporte."""

    def __init__(self):
        self.decision, self.raisons, self.rappels = "allow", [], []

    def rendre(self, decision: str, raison: str):
        if RANG[decision] > RANG[self.decision]:
            self.decision, self.raisons = decision, []
        if decision == self.decision and raison not in self.raisons:
            self.raisons.append(raison)

    def refuser(self, raison):
        self.rendre("deny", raison)

    def demander(self, raison):
        self.rendre("ask", raison)


def git(dossier, *args) -> str:
    r = subprocess.run(["git", "-C", str(dossier), *args], capture_output=True, text=True, timeout=20)
    return r.stdout.strip() if r.returncode == 0 else ""


def branche(dossier) -> str:
    return git(dossier, "symbolic-ref", "--short", "-q", "HEAD")


def confidentiel(nom: str) -> bool:
    p = Path(nom.strip("\"'"))
    return p.suffix.lower() in POLITIQUE["extensions_confidentielles"] or bool(set(p.parts) & set(POLITIQUE["dossiers_confidentiels"]))


# -- lecture d'une commande


def sans_documents(commande: str) -> str:
    """Retire le contenu des « << FIN … FIN », sauf s'il est donné à un interpréteur de commandes."""
    sortie, fin = [], None
    for ligne in commande.split("\n"):
        if fin is not None:
            if ligne.strip() == fin:
                fin = None
            continue
        sortie.append(ligne)
        x = re.search(r"<<-?\s*(['\"]?)([A-Za-z_][\w.]*)\1", ligne)
        if x and not re.search(r"\b(ba|z|da|k)?sh\b[^|;&]*<<", ligne):
            fin = x.group(2)
    return "\n".join(sortie)


def morceaux(commande: str, niveau: int = 0) -> list[list[str]]:
    """Commandes simples d'une ligne composée, sous-commandes comprises, mots déjà dépouillés de leurs guillemets."""
    if niveau > 4:
        raise ValueError("commande trop imbriquée pour être contrôlée")
    texte = re.sub(r"\d*>&\d", " ", sans_documents(commande).replace("\\\n", " ")).replace("&>", ">")
    r = []
    for dedans in re.findall(r"\$\(([^()]*)\)|`([^`]*)`", texte):
        r += morceaux(next(x for x in (*dedans, "") if x or x == ""), niveau + 1)
    lecteur = shlex.shlex(texte.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
    lecteur.whitespace_split, lecteur.commenters = True, ""
    mots, tout = [], []
    try:
        for m in lecteur:
            if m and set(m) <= set(";&|()"):
                tout.append(mots)
                mots = []
            else:
                mots.append(m)
    except ValueError:  # guillemets non fermés : lecture grossière plutôt que rien
        tout, mots = [x.split() for x in re.split(r"[;&|\n()]+", texte)], []
    for mots in [*tout, mots]:
        mots = depouiller(mots)
        if not mots:
            continue
        nom = Path(mots[0]).name.lower()
        if re.fullmatch(r"(ba|z|da|k)?sh|eval|powershell|pwsh", nom):
            k = next((i for i, x in enumerate(mots) if x.lower() in ("-c", "-command") or re.fullmatch(r"-[a-z]*c", x)), 0 if nom == "eval" else None)
            if k is not None and mots[k + 1:]:
                r += morceaux(" ".join(mots[k + 1:]) if nom == "eval" else mots[k + 1], niveau + 1)
                continue
        if nom in ("xargs", "find"):
            k = next((i for i, x in enumerate(mots) if i and Path(x).name in ("git", "gh", "rm")), None)
            if k:
                r.append(mots[k:])
        r.append(mots)
    return r


def depouiller(mots: list[str]) -> list[str]:
    """Sans affectations ni lanceurs placés devant le programme."""
    mots = list(mots)
    while mots:
        x = Path(mots[0]).name
        if re.fullmatch(r"[A-Za-z_]\w*=.*", mots[0], re.S) or mots[0] in ("{", "}", "!", "then", "do", "else", "if", "while"):
            mots.pop(0)
        elif x in ("timeout", "nohup", "env", "sudo", "command", "nice", "time", "stdbuf", "builtin", "exec", "setsid"):
            mots.pop(0)
            while mots and (mots[0].startswith("-") or x in ("timeout", "nice") and re.fullmatch(r"[\d.]+[smhd]?", mots[0])):
                mots.pop(0)
        else:
            break
    return mots


# -- règles


def commande(appel: dict, avis: Avis) -> None:
    ou, prises = Path(appel.get("cwd") or "."), {}  # prises : branche rejointe plus tôt dans la même ligne, par dossier
    for mots in morceaux(appel["tool_input"].get("command", "")):
        nom = Path(mots[0]).name.lower().removesuffix(".exe")
        if nom == "cd" and len(mots) > 1:
            x = Path(mots[1]).expanduser()
            ou = x if x.is_absolute() else ou / x
        elif nom == "git":
            regle_git(mots[1:], ou, avis, prises)
        elif nom == "gh":
            regle_gh(mots[1:], ou, avis)
        elif nom in ("rm", "rmdir", "del", "remove-item", "unlink", "shred"):
            regle_rm(mots[1:], ou, avis)
        elif nom in ("curl", "wget", "scp", "rsync", "rclone", "sftp", "aws", "gsutil") and any(confidentiel(re.sub(r"^.*[@=]", "", x)) for x in mots[1:]):
            avis.refuser("Un classeur, un projet ou une base de données ne quitte jamais l'ordinateur.")


def regle_git(a: list[str], ou: Path, avis: Avis, prises: dict) -> None:
    while a and a[0].startswith("-"):
        if a[0] == "-C" and len(a) > 1:
            x = Path(a[1]).expanduser()
            ou, a = x if x.is_absolute() else ou / x, a[2:]
        elif a[0] == "-c" and len(a) > 1:
            if a[1].lower().startswith("core.hookspath"):
                avis.refuser("Le garde-fou Git du dépôt (core.hooksPath) ne se contourne pas.")
            a = a[2:]
        else:
            a = a[1:]
    if not a:
        return
    sous, a = a[0], a[1:]
    options, noms = [x for x in a if x.startswith("-")], [x for x in a if not x.startswith("-")]
    libre = "main" in AUTORISE
    ici = prises.get(str(ou)) or branche(ou)
    if sous in ("checkout", "switch") and noms and "--" not in a:
        prises[str(ou)] = noms[0]
    if "--no-verify" in options or sous == "commit" and any(re.fullmatch(r"-[a-zA-Z]*n[a-zA-Z]*", x) for x in options):
        avis.refuser("--no-verify saute le garde-fou contre les fichiers confidentiels.")
    ecrit = {"commit", "merge", "rebase", "reset", "cherry-pick", "revert", "am", "pull", "apply", "rm", "mv"}
    if sous in ecrit | {"push"} and not ou.is_dir():
        avis.demander("Ce dossier n'existe pas encore : sa branche ne peut pas être contrôlée. Séparez la création du dossier et l'écriture en deux commandes.")
    if sous in ecrit and ici in PROTEGEES and not libre and not (sous in ("merge", "rebase") and "--abort" in options):
        avis.refuser(f"La branche « {ici} » est protégée : rien ne s'y écrit sans l'autorisation du propriétaire. Travaillez dans une autre branche.")
    if sous == "push":
        if not noms[1:]:
            suivie = git(ou, "rev-parse", "--abbrev-ref", "@{push}").partition("/")[2]
            noms = [*(noms or ["origin"]), *({ici, suivie} - {""})]
        regle_push(options, noms, ici, avis, libre)
    elif sous in ("filter-branch", "filter-repo", "replace", "update-ref") or sous == "reflog" and noms[:1] in (["expire"], ["delete"]):
        avis.refuser(f"« git {sous} » réécrit ou efface l'historique.")
    elif sous == "merge" and not {"--abort", "--continue", "--quit"} & set(options):
        avis.demander("Fusion de branches : elle demande une autorisation explicite.")
    elif sous == "rebase" or sous == "commit" and "--amend" in options:
        avis.demander(f"« git {sous} » réécrit des commits : à éviter s'ils sont déjà poussés.")
    elif sous == "branch" and any(re.fullmatch(r"-[dDfMmC]+|--delete|--force|--move", x) for x in options):
        if set(noms) & PROTEGEES and not libre:
            avis.refuser("Une branche protégée ne se supprime, ne se déplace ni ne se renomme.")
        else:
            avis.demander("Suppression ou déplacement d'une branche.")
    elif sous == "reset" and "--hard" in options or sous == "clean" and any(re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*|--force", x) for x in options) or sous == "stash" and noms[:1] in (["drop"], ["clear"]):
        avis.demander(f"« git {sous} » efface un travail non enregistré.")
    elif sous == "checkout" and ("--" in a or "-f" in options or "--force" in options or "." in noms) or sous == "restore" and "--staged" not in options:
        avis.demander("Des modifications non enregistrées seraient perdues.")
    elif sous == "worktree" and noms[:1] == ["remove"] and {"-f", "--force"} & set(options):
        avis.demander("Ce dossier de travail contient peut-être des modifications non enregistrées.")
    elif sous == "tag" and noms and not {"-l", "--list", "-v", "--points-at", "--contains"} & set(options):
        avis.demander("Une étiquette Git identifie une version publiée.")
    elif sous == "rm":
        avis.demander("Suppression de fichiers suivis.")
    elif sous == "add":
        if any(confidentiel(x) for x in noms):
            avis.refuser("Classeur, projet ou base de données : rien de cela n'entre dans le dépôt.")
        elif {"-f", "--force"} & set(options):
            avis.demander("« git add -f » passe outre la liste des fichiers exclus.")
    elif sous == "config" and any("core.hookspath" in x.lower() for x in noms) and (len(noms) > 1 or "--unset" in options):
        avis.demander("Modification du garde-fou Git (core.hooksPath).")


def regle_push(options, noms, ici, avis, libre):
    if any(x in ("-f", "--force", "--mirror", "--all", "--tags", "--follow-tags", "--delete", "-d", "--prune") or x.startswith("--force") for x in options):
        avis.refuser("Envoi forcé, global, d'étiquettes ou avec suppression : interdit. Poussez une seule branche nommée.")
    cibles = noms[1:] or [ici]
    for x in cibles:
        if x.startswith("+"):
            avis.refuser("Un « + » force l'envoi et réécrit la branche distante.")
        source, _, but = x.lstrip("+").partition(":")
        if ":" in x and not source:
            avis.refuser("Cet envoi supprimerait une branche distante.")
        but = (but or source).removeprefix("refs/heads/")
        but = ici if but in ("HEAD", "@") else but
        if "$" in but or "`" in but:
            avis.demander("La branche visée vient d'une variable : écrivez son nom, pour qu'elle puisse être contrôlée.")
        if but.startswith("refs/tags/"):
            avis.refuser("Envoi d'une étiquette : cela peut déclencher une publication.")
        if but in PROTEGEES and not libre:
            avis.refuser(f"La branche « {but} » est protégée : aucun envoi sans l'autorisation du propriétaire.")


def regle_gh(a, ou, avis):
    noms = [x for x in a if not x.startswith("-")]
    tete = tuple(noms[:2])
    publie = "publication" in AUTORISE
    if tete[:1] == ("release",) and tete[1:] not in (("list",), ("view",), ("download",)) and not publie:
        avis.refuser("Aucune publication sans l'autorisation du propriétaire.")
    elif tete == ("pr", "merge") and "main" not in AUTORISE:
        avis.refuser("Aucune fusion sans l'autorisation du propriétaire.")
    elif tete[:1] == ("repo",) and tete[1:] not in (("view",), ("list",), ("clone",)):
        avis.refuser("Les réglages du dépôt GitHub appartiennent à son propriétaire.")
    elif tete == ("workflow", "run"):
        import livraison

        for x in livraison.defauts(ou):
            avis.refuser(f"Essai Windows non lancé : {x}")
    elif tete[:1] == ("api",):
        k = next((i for i, x in enumerate(a) if x in ("-X", "--method")), None)
        methode = a[k + 1].upper() if k is not None and k + 1 < len(a) else next((x[2:].upper() for x in a if re.fullmatch(r"-X[A-Za-z]+", x)), next((x.split("=", 1)[1].upper() for x in a if x.startswith("--method=")), None))
        methode = methode or ("POST" if any(x in ("-f", "-F", "--field", "--raw-field", "--input") or x.startswith(("--field=", "--raw-field=", "--input=")) for x in a) else "GET")
        if methode != "GET":
            avis.refuser("Écriture directe par l'API GitHub (fusion, publication, suppression, réglage) : interdite. Utilisez git ou les commandes gh permises.")


def regle_rm(a, ou, avis):
    for x in (y for y in a if not y.startswith("-")):
        p = Path(x).expanduser()
        p = p if p.is_absolute() else ou / p
        if ".git" in p.parts:
            avis.refuser("Le dossier .git contient tout l'historique.")
            continue
        parent = p.parent if p.parent.is_dir() else ou
        if set(x) & set("*?[") or p.exists():
            try:
                suivi = git(parent, "ls-files", "--", str(p))
            except (OSError, subprocess.SubprocessError):
                suivi = ""
            if suivi:
                avis.demander(f"Suppression de fichiers du dépôt : {x}")


def dans(chemin: str, motifs) -> bool:
    return any(fnmatch.fnmatch(chemin, x) for x in motifs if not x.startswith("!")) and not any(fnmatch.fnmatch(chemin, x[1:]) for x in motifs if x.startswith("!"))


def situer(chemin: Path) -> tuple[Path, str] | None:
    """(racine du dépôt, chemin dans le dépôt) du projet, ou None hors du projet."""
    d = chemin.parent
    while not d.is_dir():
        d = d.parent
    racine = git(d, "rev-parse", "--show-toplevel")
    if not racine or not (Path(racine) / "src/charpente").is_dir():
        return None
    return Path(racine), chemin.resolve().relative_to(Path(racine).resolve()).as_posix()


def fichier(appel: dict, avis: Avis, agent: str | None) -> None:
    e = appel["tool_input"]
    p = Path(e.get("file_path") or e.get("notebook_path") or "")
    p = p if p.is_absolute() else Path(appel.get("cwd") or ".") / p
    if ".git" in p.parts:
        return avis.refuser("Le dossier .git ne se modifie pas à la main.")
    lieu = situer(p)
    if lieu is None:
        return
    racine, rel = lieu
    b = branche(racine)
    if b in PROTEGEES and "main" not in AUTORISE:
        avis.refuser(f"La branche « {b} » est protégée : aucun fichier n'y est modifié. Créez une branche de travail.")
    if confidentiel(rel):
        avis.refuser("Classeur, projet ou base de données : rien de cela n'entre dans le dépôt.")
    if agent is not None:
        motifs = json.loads((ICI / "perimetres.json").read_text("utf-8"))[agent]
        if not dans(rel, motifs):
            avis.refuser(f"{rel} est hors du périmètre de l'agent « {agent} ». Décrivez la modification voulue dans votre rapport : le CTO la coordonne." if motifs else f"L'agent « {agent} » ne modifie aucun fichier du dépôt. Écrivez vos scripts de contrôle dans /tmp.")
        return
    for motif, pourquoi in POLITIQUE["a_confirmer"].items():
        if fnmatch.fnmatch(rel, motif) and (racine / rel).exists():
            avis.demander(f"{rel} : {pourquoi}.")
    avis.rappels += [v for motif, v in POLITIQUE["a_signaler"].items() if fnmatch.fnmatch(rel, motif)]


LECTURE = {"ls", "cat", "head", "tail", "wc", "grep", "rg", "find", "diff", "cmp", "stat", "file", "sort", "uniq", "cut", "tr", "nl", "pwd", "cd", "echo", "printf", "date", "sha256sum", "md5sum", "du", "df", "free", "nproc", "ps", "which", "test", "[", "true", "jq", "sleep", "zcat", "pdftotext", "mkdir", "basename", "dirname", "realpath", "tree", "for", "done", "fi", "set", "ruff"}
GIT_LECTURE = {"log", "show", "diff", "status", "ls-files", "ls-tree", "ls-remote", "rev-parse", "rev-list", "cat-file", "blame", "grep", "shortlog", "describe", "merge-base", "fetch", "name-rev", "for-each-ref", "symbolic-ref", "diff-tree", "check-ignore", "count-objects", "fsck"}
GH_LECTURE = {("run", "view"), ("run", "list"), ("run", "download"), ("workflow", "view"), ("workflow", "list"), ("pr", "view"), ("pr", "list"), ("repo", "view"), ("release", "list"), ("release", "view")}


def lecture(appel: dict, avis: Avis) -> None:
    """L'auditeur lit et essaie ; il n'écrit que sous /tmp."""
    texte = sans_documents(appel["tool_input"].get("command", ""))
    for but in re.findall(r"(?<![<>&\d])\d?>{1,2}\s*([^\s;&|)]+)", texte):
        if not but.strip("\"'").startswith(("/tmp/", "/dev/null", "&")):
            avis.refuser(f"L'auditeur n'écrit que sous /tmp : {but}")
    for mots in morceaux(appel["tool_input"].get("command", "")):
        nom, a = Path(mots[0]).name.lower(), mots[1:]
        if nom == "git":
            while a[:1] and a[0].startswith("-"):
                a = a[2:] if a[0] in ("-C", "-c") else a[1:]
            ok = bool(a) and (a[0] in GIT_LECTURE or a[0] == "branch" and not [x for x in a[1:] if x not in ("-a", "-r", "-v", "-vv", "--show-current", "--list", "--contains")] or a[:2] == ["worktree", "list"])
        elif nom == "gh":
            ok = tuple([x for x in a if not x.startswith("-")][:2]) in GH_LECTURE or a[:1] == ["api"]  # l'écriture par l'API est refusée par les règles communes
        elif re.fullmatch(r"python[\d.]*", nom):
            script = next((x for x in a if not x.startswith("-")), "")
            ok = "-m" in a and a[a.index("-m") + 1:][:1] in (["pytest"], ["ruff"]) or script.startswith(("/tmp/", "outils/validation/", ".claude/hooks/")) or "/outils/validation/" in script
        elif nom == "ruff":
            ok = a[:1] == ["check"] and "--fix" not in a
        elif nom == "find":
            ok = not {"-delete", "-exec", "-execdir", "-ok", "-fprint", "-fprintf"} & set(a)
        elif nom == "mkdir":
            ok = all(x.startswith(("/tmp/", "-")) for x in a)
        else:
            ok = nom in LECTURE or nom == "sed" and "-n" in a and not any(x.startswith(("-i", "--in-place")) for x in a)
        if not ok:
            avis.refuser(f"Commande hors du rôle de l'auditeur (lecture et essais) : {' '.join(mots)[:80]}")


def main() -> int:
    quoi, *reste = sys.argv[1:]
    appel, avis = json.load(sys.stdin), Avis()
    if quoi == "commande":
        commande(appel, avis)
    elif quoi == "fichier":
        fichier(appel, avis, reste[0] if reste else None)
    elif quoi == "lecture":
        lecture(appel, avis)
    else:
        raise ValueError(quoi)
    sortie = {"hookEventName": "PreToolUse"}
    if avis.decision != "allow":  # « allow » ne se dit pas : il supprimerait la demande d'accord habituelle
        sortie |= {"permissionDecision": avis.decision, "permissionDecisionReason": " ".join(avis.raisons)}
        journal.noter(appel, avis.decision, " ".join(avis.raisons))
    if avis.rappels:
        sortie["additionalContext"] = " ".join(avis.rappels)
    if len(sortie) > 1:
        print(json.dumps({"hookSpecificOutput": sortie}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        print(f"Contrôle en panne ({type(e).__name__} : {e}). L'appel est bloqué : corrigez .claude/hooks/garde.py.", file=sys.stderr)
        sys.exit(2)
