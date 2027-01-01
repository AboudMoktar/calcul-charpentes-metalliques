#!/usr/bin/env python3
"""Contrôle un appel d'outil de Claude Code avant son exécution. Ne modifie jamais un fichier du projet.

    garde.py commande            Bash, PowerShell, Monitor : branches protégées, opérations Git dangereuses, publication, fichiers confidentiels ou sensibles
    garde.py fichier [agent]     Edit, Write : branche protégée, fichier confidentiel ou sensible, périmètre de l'agent
    garde.py ecriture <agent>    Bash d'un spécialiste : fichiers écrits par redirection, tee, cp, mv ou sed -i, comparés à son périmètre
    garde.py lecture             Bash de l'auditeur : lecture et essais seulement, écriture sous /tmp

L'appel arrive en JSON sur l'entrée standard. Toute erreur de ce script bloque l'appel (code 2) : un contrôle en panne ne laisse rien passer.
Principe, pour git et gh : ce qui est reconnu sûr passe, le reste demande l'accord, l'interdit est refusé.

Limite : ces contrôles arrêtent l'erreur, pas la volonté de contourner. Un programme lancé (python -c, script .sh) n'est pas lu. Seule une règle de protection de branche, sur GitHub, garantit main.

Accord du propriétaire : lancer Claude Code avec CHARPENTES_AUTORISE="main", "publication", ou les deux. Une commande ne peut pas se le donner : seul compte l'environnement de la session."""

import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
import coquille  # noqa: E402
import journal  # noqa: E402

POLITIQUE = json.loads((ICI / "politique.json").read_text("utf-8"))
PROTEGEES = set(POLITIQUE["branches_protegees"])
AUTORISE = set(re.split(r"[ ,;]+", os.environ.get("CHARPENTES_AUTORISE", "")))
CONFIDENTIEL = re.compile(rf"\.({'|'.join(POLITIQUE['extensions_confidentielles'])}|xls\*)(?![\w.])", re.I)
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


def confidentiel(nom: str) -> bool:
    return bool(CONFIDENTIEL.search(nom)) or bool(set(Path(nom).parts) & set(POLITIQUE["dossiers_confidentiels"]))


def chemin(ou: Path, x: str) -> Path:
    p = Path(x).expanduser()
    return Path(os.path.normpath(p if p.is_absolute() else ou / p))


# -- commandes


class Seance:
    """Dossier et branche, suivis d'une commande à l'autre dans une même ligne."""

    def __init__(self, ou: Path):
        self.ou, self.prises = ou, {}

    def racine(self, ou: Path) -> str:
        return git(ou, "rev-parse", "--show-toplevel") or str(ou)

    def branche(self, ou: Path) -> str:
        return self.prises.get(self.racine(ou)) or git(ou, "symbolic-ref", "--short", "-q", "HEAD")


def commande(appel: dict, avis: Avis, agent: str | None = None) -> None:
    s, toutes = Seance(Path(appel.get("cwd") or ".")), coquille.lire(appel["tool_input"].get("command", ""))
    if agent is None and any(c.nom == "gh" and "workflow" in c.mots and "run" in c.mots for c in toutes) and any(c.sorties or c.nom not in ("gh", "cd", "sleep", "echo", "tail", "head", "grep") for c in toutes):
        avis.demander("Lancez l'essai Windows seul : ses conditions sont contrôlées avant la ligne entière, pas au milieu.")
    for c in toutes:
        a = c.mots[1:]
        if c.nom in ("cd", "pushd", "set-location") and a:
            s.ou = chemin(s.ou, a[-1])
        for x in ecrits(c):
            cible(chemin(s.ou, x), avis, agent)
        if agent is not None:
            continue
        if c.cachee and not (c.nom == "git" and set(c.mots[1:2]) & LIT or c.nom not in ("git", "gh", "export") and not coquille.COQUILLES.fullmatch(c.nom)) or c.mots and c.mots[0].startswith("$"):
            avis.demander(f"Commande impossible à contrôler : {c.cachee or 'le programme vient d’une variable'}. Écrivez-la directement.")
        if c.nom == "git":
            regle_git(a, s, avis)
        elif c.nom == "gh":
            regle_gh(a, s.ou, avis)
        elif c.nom in ("rm", "rmdir", "del", "remove-item", "unlink", "shred", "mv", "move-item"):
            regle_rm(a if c.nom not in ("mv", "move-item") else a[:-1], s.ou, avis)
        elif c.nom == "find" and "-delete" in a:
            regle_rm(a[:1] or ["."], s.ou, avis)
        elif c.nom in ("curl", "wget", "scp", "rsync", "rclone", "sftp", "aws", "gsutil", "invoke-webrequest"):
            regle_reseau(c.nom, a, avis)


def ecrits(c: coquille.Simple) -> list[str]:
    """Fichiers qu'une commande simple écrit, autant que sa forme le montre."""
    a = c.mots[1:]
    noms = [x for x in a if not x.startswith("-")]
    r = [x for x in c.sorties if x not in ("/dev/null", "/dev/stderr", "/dev/stdout") and "$" not in x]
    if c.nom == "tee":
        r += noms
    elif c.nom in ("cp", "mv", "install", "ln") and len(noms) > 1:
        r.append(str(Path(noms[-1]) / Path(noms[0]).name) if noms[-1].endswith("/") or Path(noms[-1]).is_dir() else noms[-1])
    elif c.nom in ("sed", "perl") and any(re.match(r"-[a-zA-Z]*i|--in-place", x) for x in a):
        r += noms if any(x in ("-e", "-f") for x in a) else noms[1:]
    elif c.nom == "touch":
        r += noms
    elif c.nom == "uniq":
        r += noms[1:2]
    options = {"--output", "--output-file"} | ({"-o"} if c.nom in ("sort", "tree", "curl", "pandoc", "ruff", "git") else set()) | {"--basetemp", "--junitxml", "--junit-xml", "--report-log"}
    for k, x in enumerate(a):
        o, egal, v = x.partition("=")
        if o in options and (egal or a[k + 1:]):
            r.append(v if egal else a[k + 1])
    return r


LIT = {"log", "show", "diff", "status", "ls-files", "ls-tree", "ls-remote", "rev-parse", "rev-list", "cat-file", "blame", "annotate", "grep", "shortlog", "describe", "merge-base", "name-rev", "for-each-ref", "diff-tree", "diff-index", "diff-files", "check-ignore", "check-attr", "count-objects", "fsck", "help", "version", "var", "show-ref", "show-branch", "whatchanged", "range-diff", "cherry", "verify-commit", "verify-tag", "archive", "format-patch", "bundle"}


DANGER = ("--no-verify", "--amend", "--force", "--hard", "--delete", "--move", "--unset")


def regle_git(a: list[str], s: Seance, avis: Avis) -> None:
    ou, detourne = s.ou, False
    while a and a[0].startswith("-"):
        if a[0] == "-C" and len(a) > 1:
            ou, a = chemin(ou, a[1]), a[2:]
        elif a[0] == "-c" and len(a) > 1:
            if a[1].lower().startswith("core.hookspath"):
                avis.refuser("Le garde-fou Git du dépôt (core.hooksPath) ne se contourne pas.")
            detourne |= a[1].lower().startswith(("alias.", "remote.", "url.", "include", "push.", "branch."))
            a = a[2:]
        else:
            detourne |= a[0].startswith(("--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"))
            a = a[2:] if a[0] in ("--git-dir", "--work-tree", "--namespace") else a[1:]
    if not a:
        return
    sous, a = a[0], a[1:]
    options, noms = [x for x in a if x.startswith("-")], [x for x in a if not x.startswith("-")]
    court = {y for x in options if re.fullmatch(r"-[a-zA-Z]+", x) for y in x[1:]}  # « -uf » vaut « -u -f »
    long = {x.split("=", 1)[0] for x in options if x.startswith("--")}
    long |= {d for d in DANGER for x in long if len(x) >= 4 and d.startswith(x)}  # git accepte « --no-verif » pour « --no-verify »
    if sous in LIT:
        return
    libre = "main" in AUTORISE
    if detourne:
        avis.demander("Cette commande change de dépôt ou de réglages en cours de route : ses effets ne peuvent pas être contrôlés.")
    if not ou.is_dir():
        avis.demander("Ce dossier n'existe pas encore : sa branche ne peut pas être contrôlée. Séparez sa création et l'écriture en deux commandes.")
        ou = s.ou if s.ou.is_dir() else Path(".")
    ici = s.branche(ou)
    if "--no-verify" in long or sous == "commit" and "n" in court:
        avis.refuser("--no-verify saute le garde-fou contre les fichiers confidentiels.")
    if sous in ("add", "stage", "commit") and any(confidentiel(x) for x in noms if not (sous == "commit" and " " in x)):
        avis.refuser("Classeur, projet ou base de données : rien de cela n'entre dans le dépôt.")
    if sous in ("commit", "merge", "rebase", "reset", "cherry-pick", "revert", "am", "pull", "apply", "rm", "mv", "stash") and ici in PROTEGEES and not libre and not {"--abort", "--quit"} & long and not (sous == "stash" and noms[:1] in (["list"], ["show"])):
        avis.refuser(f"La branche « {ici} » est protégée : rien ne s'y écrit sans l'accord du propriétaire. Travaillez dans une autre branche.")

    if sous == "push":
        regle_push(a, ou, ici, avis, libre)
    elif sous in ("checkout", "switch"):
        if court & {"B", "C"} or "--force-create" in long:
            (avis.refuser if set(noms) & PROTEGEES and not libre else avis.demander)("Cette option déplace une branche existante.")
        if "--" in a or "f" in court or {"--force", "--discard-changes"} & long or "." in noms:
            avis.demander("Des modifications non enregistrées seraient perdues.")
        elif noms:
            x = noms[0]
            if sous == "checkout" and noms[1:] and not court & {"b", "B"} and "--orphan" not in long:
                avis.demander("Des modifications non enregistrées de ces fichiers seraient perdues.")
            if court & {"b", "c", "B", "C"} or {"--create", "--orphan"} & long or any(git(ou, "rev-parse", "-q", "--verify", f"{r}{x}") for r in ("refs/heads/", "refs/remotes/origin/")):
                s.prises[s.racine(ou)] = x
            elif not git(ou, "rev-parse", "-q", "--verify", f"{x}^{{commit}}"):
                avis.demander("Des modifications non enregistrées de ces fichiers seraient perdues.")
    elif sous in ("filter-branch", "filter-repo", "replace", "update-ref") or sous == "reflog" and noms[:1] in (["expire"], ["delete"]) or sous == "symbolic-ref" and len(noms) > 1:
        avis.refuser(f"« git {sous} » réécrit ou efface l'historique.")
    elif sous == "fetch":
        if any(":" in x for x in noms if "//" not in x and "@" not in x) or "f" in court or "--force" in long:
            (avis.refuser if any(x.rpartition(":")[2].removeprefix("refs/heads/") in PROTEGEES for x in noms) else avis.demander)("Cette récupération déplace une branche locale.")
    elif sous == "merge":
        if not {"--abort", "--continue", "--quit"} & long:
            avis.demander("Fusion de branches : elle demande un accord explicite.")
    elif sous == "pull":
        if "--ff-only" not in long:
            avis.demander("« git pull » fusionne. Préférez git fetch, ou git pull --ff-only.")
    elif sous == "rebase":
        if not {"--abort", "--quit"} & long:
            avis.demander("« git rebase » réécrit des commits : à éviter s'ils sont déjà poussés.")
    elif sous == "commit":
        if "--amend" in long:
            avis.demander("« git commit --amend » réécrit un commit : à éviter s'il est déjà poussé.")
    elif sous == "branch":
        if court & set("dDfMmC") or {"--delete", "--force", "--move"} & long:
            if set(noms) & PROTEGEES and not libre:
                avis.refuser("Une branche protégée ne se supprime, ne se déplace ni ne se renomme.")
            else:
                avis.demander("Suppression ou déplacement d'une branche.")
    elif sous == "reset":
        if {"--hard", "--merge", "--keep"} & long:
            avis.demander("« git reset --hard » efface un travail non enregistré.")
    elif sous == "clean":
        if not ("n" in court or "--dry-run" in long):
            avis.demander("« git clean » efface des fichiers jamais enregistrés.")
    elif sous == "stash":
        if noms[:1] in (["drop"], ["clear"]):
            avis.demander("Cette commande efface un travail mis de côté.")
    elif sous == "restore":
        if "--staged" not in long and "S" not in court or "--worktree" in long or "W" in court:
            avis.demander("Des modifications non enregistrées seraient perdues.")
    elif sous == "worktree":
        if noms[:1] == ["remove"] and ("f" in court or "--force" in long):
            avis.demander("Ce dossier de travail contient peut-être des modifications non enregistrées.")
    elif sous == "tag":
        if noms and not ({"--list", "--points-at", "--contains", "--merged", "--verify"} & long or court & {"l", "v"}):
            avis.demander("Une étiquette Git identifie une version publiée.")
    elif sous == "rm":
        if "--cached" not in long:
            avis.demander("Suppression de fichiers suivis.")
    elif sous in ("add", "stage"):
        if "f" in court or "--force" in long:
            avis.demander("« git add -f » passe outre la liste des fichiers exclus.")
    elif sous == "config":
        if len(noms) > 1 and noms[0] not in ("get", "list") or {"--unset", "--unset-all", "--add", "--replace-all", "--edit", "--remove-section"} & long:
            avis.demander("Modification des réglages Git du dépôt.")
    elif sous == "remote":
        if noms[:1] not in ([], ["show"], ["get-url"]):
            avis.demander("Modification de l'adresse du dépôt distant.")
    elif sous not in ("cherry-pick", "revert", "am", "apply", "mv", "clone", "init", "gc", "maintenance", "update-index", "symbolic-ref", "reflog", "lfs", "submodule", "notes"):
        avis.demander(f"« git {sous} » n'est pas une commande reconnue par les contrôles du projet.")
    elif sous == "gc" and any(x.startswith("--prune") for x in options):
        avis.demander("« git gc --prune » efface des commits devenus inaccessibles.")


def regle_push(a: list[str], ou: Path, ici: str, avis: Avis, libre: bool) -> None:
    """Un envoi sûr : « git push [-u] [origin] [branche[:branche]] », vers des branches locales connues et non protégées."""
    sans_effet = {"-u", "--set-upstream", "-q", "--quiet", "-v", "--verbose", "--progress", "--porcelain", "-4", "-6", "--no-follow-tags", "--no-tags"}
    options, noms = [x for x in a if x.startswith("-")], [x for x in a if not x.startswith("-")]
    if {"-n", "--dry-run"} & set(options):
        return
    autres = [x for x in options if x not in sans_effet and not re.fullmatch(r"-[uqv46]+", x)]
    if autres:
        grave = any(re.match(r"--(force|mirror|all|branches|tags|follow-tags|delete|prune|repo|receive-pack|exec)", x) or re.fullmatch(r"-[a-zA-Z]+", x) and set(x) & set("fd") for x in autres)
        (avis.refuser if grave else avis.demander)("Envoi forcé, global, d'étiquettes, avec suppression ou vers un autre dépôt : poussez une seule branche nommée.")
    cibles = noms[1:]
    if not cibles:
        suivie = git(ou, "rev-parse", "--abbrev-ref", "@{push}").partition("/")[2]
        cibles = [x for x in dict.fromkeys((ici, suivie)) if x]
        if not cibles:
            return avis.demander("Aucune branche active : nommez celle à pousser.")
    for x in cibles:
        if x.startswith("+"):
            avis.refuser("Un « + » force l'envoi et réécrit la branche distante.")
        source, deux, but = x.lstrip("+").partition(":")
        if deux and not source:
            avis.refuser("Cet envoi supprimerait une branche distante.")
        but = re.sub(r"^(refs/)?heads/", "", but or source)
        but = ici if but in ("HEAD", "@") else but
        if but in PROTEGEES:
            if not libre:
                avis.refuser(f"La branche « {but} » est protégée : aucun envoi sans l'accord du propriétaire.")
        elif re.search(r"[*$`]", but):
            avis.refuser("La branche visée doit être écrite en toutes lettres, pour pouvoir être contrôlée.")
        elif x == "tag" or but.startswith(("refs/", "tags/")) or git(ou, "rev-parse", "-q", "--verify", f"refs/tags/{but}"):
            avis.refuser("Envoi d'une étiquette : il peut déclencher une publication.")
        elif but != ici and not git(ou, "rev-parse", "-q", "--verify", f"refs/heads/{but}"):
            avis.demander(f"« {but} » n'est pas une branche connue de ce dépôt.")


GH_LIT = {("run", "view"), ("run", "list"), ("run", "watch"), ("run", "download"), ("workflow", "view"), ("workflow", "list"), ("pr", "view"), ("pr", "list"), ("pr", "diff"), ("pr", "checks"), ("pr", "status"), ("repo", "view"), ("repo", "list"), ("repo", "clone"), ("release", "list"), ("release", "view"), ("release", "download"), ("issue", "list"), ("issue", "view"), ("auth", "status"), ("search",), ("status",), ("help",), ("version",), ("--version",)}


def regle_gh(a: list[str], ou: Path, avis: Avis) -> None:
    b, i = [], 0
    while i < len(a):  # -R peut se placer partout
        if a[i] in ("-R", "--repo", "--hostname"):
            i += 2
        elif a[i].startswith(("-R", "--repo=", "--hostname=")):
            i += 1
        else:
            b.append(a[i])
            i += 1
    tete = tuple([x for x in b if not x.startswith("-")][:2])
    if any(confidentiel(x) for x in b) and tete[:1] != ("api",):
        avis.refuser("Un classeur, un projet ou une base de données ne quitte jamais l'ordinateur.")
    if tete in GH_LIT or tete[:1] in GH_LIT or not tete or tete in (("run", "cancel"), ("run", "rerun")):
        return
    if tete[0] == "release":
        if "publication" not in AUTORISE:
            avis.refuser("Aucune publication sans l'accord du propriétaire.")
    elif tete == ("pr", "merge"):
        if "main" not in AUTORISE:
            avis.refuser("Aucune fusion sans l'accord du propriétaire.")
    elif tete[0] in ("repo", "secret", "variable", "ruleset", "ssh-key", "gpg-key"):
        avis.refuser("Les réglages du dépôt GitHub appartiennent à son propriétaire.")
    elif tete == ("workflow", "run"):
        import livraison

        for x in livraison.defauts(ou):
            avis.refuser(f"Essai Windows non lancé : {x}.")
    elif tete[0] == "api":
        methode = None
        for k, x in enumerate(b):
            m = re.fullmatch(r"(?:-[a-zA-Z]*X|--method)(?:=)?(.*)", x)
            if m:
                methode = (m.group(1) or (b[k + 1] if k + 1 < len(b) else "")).upper()
        if methode is None and any(re.match(r"-[fF]|--(field|raw-field|input)", x) for x in b) or methode not in (None, "GET"):
            avis.refuser("Écriture directe par l'API GitHub (fusion, publication, suppression, réglage). Utilisez git, ou les commandes gh permises.")
    else:
        avis.demander(f"« gh {' '.join(tete)} » écrit sur GitHub ou n'est pas reconnue.")


def regle_reseau(nom: str, a: list[str], avis: Avis) -> None:
    envoie = nom in ("scp", "rsync", "rclone", "sftp", "aws", "gsutil")
    for k, x in enumerate(a):
        prec = a[k - 1] if k else ""
        if confidentiel(x) and (envoie or "@" in x and not x.startswith("http") or prec in ("-T", "--upload-file", "--post-file") or x.startswith(("-T", "--upload-file=", "--post-file="))):
            avis.refuser("Un classeur, un projet ou une base de données ne quitte jamais l'ordinateur.")
    ecrit = any(re.match(r"-X\s*(?!GET)[A-Z]|--request=(?!GET)|-d|--data|-F|--form|-T|--json|--upload", x) for x in a) or any(a[k] in ("-X", "--request") and a[k + 1:k + 2] not in (["GET"], []) for k in range(len(a)))
    if ecrit and any("api.github.com" in x or "uploads.github.com" in x for x in a):
        avis.refuser("Écriture directe par l'API GitHub : interdite.")


def regle_rm(a: list[str], ou: Path, avis: Avis) -> None:
    noms = [y for y in a if not y.startswith("-")]
    if not noms or any("$" in x for x in noms):
        avis.demander("Ce qui serait supprimé n'est pas écrit en toutes lettres.")
    for x in noms:
        p = chemin(ou, x)
        if ".git" in p.parts:
            avis.refuser("Le dossier .git contient tout l'historique.")
            continue
        if p.is_dir() and ((p / ".git").exists() or any(p.glob("*/.git"))):
            avis.refuser(f"{x} contient un dépôt Git et son historique.")
            continue
        parent = p if p.is_dir() else p.parent
        if (set(x) & set("*?[") or p.exists()) and parent.is_dir() and git(parent, "ls-files", "--", str(p)):
            avis.demander(f"Suppression ou déplacement de fichiers du dépôt : {x}.")


# -- fichiers


def dans(nom: str, motifs) -> bool:
    return any(fnmatch.fnmatch(nom, x) for x in motifs if not x.startswith("!")) and not any(fnmatch.fnmatch(nom, x[1:]) for x in motifs if x.startswith("!"))


def situer(p: Path) -> tuple[Path, str] | None:
    """(racine du dépôt, chemin dans le dépôt) du projet, ou None hors du projet."""
    d = p.parent
    while not d.is_dir():
        d = d.parent
    racine = git(d, "rev-parse", "--show-toplevel")
    if not racine or not (Path(racine) / "src/charpente").is_dir():
        return None
    return Path(racine), (p.parent.resolve() / p.name).relative_to(Path(racine).resolve()).as_posix()


def cible(p: Path, avis: Avis, agent: str | None = None) -> None:
    """Un fichier va être écrit, quel que soit l'outil."""
    if ".git" in p.parts:
        return avis.refuser("Le dossier .git ne se modifie pas à la main.")
    lieu = situer(p)
    if lieu is None:
        return
    racine, rel = lieu
    if agent is not None:
        motifs = json.loads((ICI / "perimetres.json").read_text("utf-8"))[agent]
        if not dans(rel, motifs):
            avis.refuser(f"{rel} est hors du périmètre de l'agent « {agent} ». Décrivez la modification voulue dans votre rapport : le CTO la coordonne." if motifs else f"L'agent « {agent} » n'écrit aucun fichier du dépôt. Écrivez vos scripts de contrôle sous /tmp.")
        return
    b = git(racine, "symbolic-ref", "--short", "-q", "HEAD")
    if b in PROTEGEES and "main" not in AUTORISE:
        avis.refuser(f"La branche « {b} » est protégée : aucun fichier n'y est modifié. Créez une branche de travail.")
    if confidentiel(rel):
        avis.refuser("Classeur, projet ou base de données : rien de cela n'entre dans le dépôt.")
    for cle in ("a_confirmer", "a_confirmer_si_existe"):
        for motif, pourquoi in POLITIQUE[cle].items():
            if fnmatch.fnmatch(rel, motif) and (cle == "a_confirmer" or p.exists()):
                avis.demander(f"{rel} : {pourquoi}.")
    avis.rappels += [v for motif, v in POLITIQUE["a_signaler"].items() if fnmatch.fnmatch(rel, motif) and v not in avis.rappels]


def fichier(appel: dict, avis: Avis, agent: str | None) -> None:
    e = appel["tool_input"]
    cible(chemin(Path(appel.get("cwd") or "."), e.get("file_path") or e.get("notebook_path") or ""), avis, agent)


# -- auditeur

LECTURE = {"ls", "cat", "head", "tail", "wc", "grep", "egrep", "rg", "diff", "cmp", "stat", "file", "uniq", "cut", "tr", "nl", "pwd", "cd", "echo", "printf", "date", "sha256sum", "md5sum", "du", "df", "free", "nproc", "ps", "pgrep", "which", "type", "test", "[", "[[", "true", "false", "jq", "sleep", "zcat", "pdftotext", "pdfinfo", "basename", "dirname", "realpath", "tree", "for", "set", "export", "column", "comm", "seq", "read", "sort"}
GIT_AUDIT = LIT - {"archive", "format-patch", "bundle", "bisect"}


def sous_tmp(ou: Path, x: str) -> bool:
    return str(chemin(ou, x)).startswith("/tmp/") and situer(chemin(ou, x)) is None


def lecture(appel: dict, avis: Avis) -> None:
    """L'auditeur lit et essaie ; il n'écrit que sous /tmp, hors de tout dépôt du projet."""
    s = Seance(Path(appel.get("cwd") or "."))
    for c in coquille.lire(appel["tool_input"].get("command", "")):
        a, nom = c.mots[1:], c.nom
        if nom == "cd" and a:
            s.ou = chemin(s.ou, a[-1])
        for x in ecrits(c):
            if not sous_tmp(s.ou, x):
                avis.refuser(f"L'auditeur n'écrit que sous /tmp : {x}")
        if not c.mots:
            continue
        noms = [x for x in a if not x.startswith("-")]
        if nom == "git":
            while a[:1] == ["-C"]:
                a = a[2:]
            noms = [x for x in a if not x.startswith("-")]
            ok = bool(a) and (a[0] in GIT_AUDIT and not any(x.startswith("--output") or x == "-o" for x in a) or a[0] == "branch" and (not noms[1:] or {"--contains", "--list", "--merged", "--no-merged"} & set(a)) and not any(re.match(r"-[dDmMcCfu]|--(delete|move|copy|force|set|unset|edit)", x) for x in a)
                              or a[0] == "fetch" and not any(":" in x for x in noms) and "-f" not in a or a[0] == "tag" and "-l" in a or a[:2] in (["worktree", "list"], ["stash", "list"], ["remote", "-v"], ["remote", "get-url"], ["config", "--get"], ["config", "-l"]) or a == ["remote"]
                              or a[:2] == ["worktree", "add"] and "--detach" in a and any(str(chemin(s.ou, x)).startswith("/tmp/") for x in noms[2:3]) or a[0] == "clone" and len(noms) == 3 and str(chemin(s.ou, noms[2])).startswith("/tmp/"))
        elif nom == "gh":
            ok = tuple(noms[:2]) in GH_LIT or noms[:1] == ["api"]  # l'écriture par l'API est refusée par les règles communes
        elif re.fullmatch(r"python[\d.]*|ruff", nom):
            if "-m" in a:
                nom, a = a[a.index("-m") + 1], a[a.index("-m") + 2:]
                noms = [x for x in a if not x.startswith("-")]
            script = chemin(s.ou, noms[0]) if noms else Path()
            ok = nom == "pytest" or nom == "ruff" and a[:1] == ["check"] and not any(x.startswith(("--fix", "--add-noqa", "--unsafe")) for x in a) or a in (["--version"], ["-V"]) \
                or nom not in ("ruff",) and (bool(noms) and sous_tmp(s.ou, noms[0]) or "/outils/validation/" in str(script) or str(script).startswith(str(ICI))) and "-c" not in a[:1]
        elif nom == "find":
            ok = not any(x.startswith(("-delete", "-fprint", "-fls")) for x in a)  # ce que lance -exec est contrôlé à part
        elif nom == "sed":
            scripts = [a[k + 1] for k, x in enumerate(a[:-1]) if x == "-e"] or noms[:1]
            ok = "-n" in a and all(re.fullmatch(r"(\d+|\$|/[^/]*/)?(,(\+?\d+|\$|/[^/]*/))?[p=](;\d+q)?", x) for x in scripts)
        elif nom in ("awk", "gawk"):
            ok = bool(noms) and not re.search(r">|\||system|getline", noms[0])
        elif nom in ("mkdir", "touch", "rm", "cp", "mv", "tee"):
            ok = bool(noms) and all(sous_tmp(s.ou, x) for x in (noms[-1:] if nom == "cp" else noms))
        else:
            ok = nom in LECTURE or nom == "export"
        if not ok:
            avis.refuser(f"Commande hors du rôle de l'auditeur (lecture et essais) : {' '.join(c.mots)[:80]}")


def main() -> int:
    quoi, *reste = sys.argv[1:]
    appel, avis = json.load(sys.stdin), Avis()
    try:
        {"commande": lambda: commande(appel, avis), "ecriture": lambda: commande(appel, avis, reste[0]), "fichier": lambda: fichier(appel, avis, reste[0] if reste else None), "lecture": lambda: lecture(appel, avis)}[quoi]()
    except coquille.Illisible as e:
        avis.demander(f"Commande impossible à lire sûrement ({e}) : écrivez-la plus simplement.")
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
