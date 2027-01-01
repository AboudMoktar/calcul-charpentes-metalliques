"""Lecture d'une ligne de commande : commandes simples, redirections, sous-commandes, documents. Rien n'est exécuté ni développé."""

import re
from dataclasses import dataclass, field
from pathlib import Path

LANCEURS = {  # programme placé devant un autre, et ses options qui prennent une valeur
    "timeout": "-s -k --signal --kill-after", "nohup": "", "env": "-u -C --unset --chdir", "sudo": "-u -g -C -D -h -p -r -t -U", "command": "", "nice": "-n", "ionice": "-c -n -p", "time": "-f -o", "stdbuf": "-i -o -e", "builtin": "", "exec": "-a", "setsid": "", "doas": "-u",
    "xargs": "-n -I -P -L -d -s -a -E --max-args --max-procs --replace",
}
MOTS_CLES = {"{", "}", "!", "then", "do", "else", "elif", "if", "while", "until", "fi", "done", "esac"}
INERTES = {"git", "gh", "echo", "printf", "grep", "egrep", "rg", "sed", "awk", "cat", "ls", "cd", "test", "[", "[[", "python", "python3", "which", "type", "rm", "curl", "jq", "for", "export", "pgrep", "pkill"}
COQUILLES = re.compile(r"(ba|z|da|k)?sh|powershell|pwsh")


class Illisible(ValueError):
    pass


@dataclass
class Simple:
    mots: list[str] = field(default_factory=list)
    sorties: list[str] = field(default_factory=list)  # fichiers écrits par redirection
    entree: bool = False  # reçoit un document, un tuyau ou un fichier
    cachee: str = ""  # ce qui empêche de lire la commande telle qu'elle sera exécutée

    @property
    def nom(self) -> str:
        return Path(self.mots[0].replace("\\", "/")).name.lower().removesuffix(".exe") if self.mots else ""


def lire(texte: str, niveau: int = 0) -> list[Simple]:
    """Toutes les commandes simples, sous-commandes et textes donnés à un interpréteur compris."""
    if niveau > 6:
        raise Illisible("commande trop imbriquée")
    brut, r = _Lecteur(texte).tout(), []
    for c in brut:
        avant = c.mots
        c.mots = depouiller(avant)
        devant = avant[:len(avant) - len(c.mots)]
        if any(Path(x).name == "xargs" for x in devant):
            c.cachee = "ses arguments viennent d'une autre commande"
        if any(re.match(r"GIT_(DIR|WORK_TREE|CONFIG|INDEX_FILE)|GH_REPO", x) for x in devant) or c.mots[:1] == ["export"] and any(re.match(r"GIT_|GH_REPO", x) for x in c.mots):
            c.cachee = "une variable d'environnement change le dépôt visé"
        if not c.mots:
            if c.sorties:
                r.append(c)
            continue
        if c.nom == "eval":
            r += lire(" ".join(c.mots[1:]), niveau + 1)
        elif COQUILLES.fullmatch(c.nom):
            k = next((i for i, x in enumerate(c.mots) if i and (x.lower() in ("-command", "-c") or re.fullmatch(r"-[a-z]*c[a-z]*", x))), None)
            if k is not None and c.mots[k + 1:]:
                r += lire(c.mots[k + 1], niveau + 1)
                if c.mots[k + 1].startswith("$"):
                    c.cachee = "le texte à exécuter vient d'une variable ou d'une autre commande"
            elif not [x for x in c.mots[1:] if not x.startswith("-")] and not c.entree:
                c.cachee = "l'interpréteur exécute ce qu'il reçoit"
        elif c.nom == "find":
            for k, x in enumerate(c.mots):
                if x in ("-exec", "-execdir", "-ok", "-okdir"):
                    suite = [w for w in c.mots[k + 1:] if w not in (";", "+", "{}")]
                    r += lire(suite[2], niveau + 1) if len(suite) > 2 and COQUILLES.fullmatch(suite[0]) and suite[1] == "-c" else lire(" ".join(suite), niveau + 1)
        elif c.nom not in INERTES:  # lanceur inconnu : ce qui le suit est lu comme une commande
            k = next((i for i, x in enumerate(c.mots) if i and Path(x).name in ("git", "gh")), None)
            if k:
                r += lire(" ".join("'" + x.replace("'", "") + "'" for x in c.mots[k:]), niveau + 1)
            for x in c.mots[1:]:
                if re.search(r"\b(git|gh)\s+\w", x):
                    r += lire(x, niveau + 1)
        r.append(c)
    return r


def depouiller(mots: list[str]) -> list[str]:
    mots = list(mots)
    while mots:
        x = Path(mots[0]).name
        if re.match(r"[A-Za-z_]\w*\+?=", mots[0]) or mots[0] in MOTS_CLES:
            mots.pop(0)
        elif x in LANCEURS:
            valeurs = LANCEURS[x].split()
            mots.pop(0)
            while mots and mots[0].startswith("-") and len(mots[0]) > 1:
                o = mots.pop(0)
                if o in valeurs and mots:
                    mots.pop(0)
            if x == "timeout" and mots:
                mots.pop(0)
        else:
            break
    return mots


class _Lecteur:
    def __init__(self, texte: str):
        self.t, self.i, self.r, self.attente = texte, 0, [], []

    def tout(self) -> list[Simple]:
        while self.i < len(self.t):
            self.suite(None)
        return self.r

    def suite(self, fin: str | None) -> None:
        """Lit jusqu'à la parenthèse `fin`, ou jusqu'au bout."""
        t, c, mot = self.t, Simple(), None
        role = "mot"  # ce que sera le prochain mot : argument, fichier écrit, entrée ignorée, fin de document

        def poser():
            nonlocal mot, role
            if mot is None:
                return
            if role == "mot":
                c.mots.append(mot)
            elif role == "sortie":
                c.sorties.append(mot)
            elif role.startswith("document"):
                c.entree = True
                self.attente.append((mot, role.endswith("brut"), c))
            mot, role = None, "mot"

        def clore():
            nonlocal c
            poser()
            if c.mots or c.sorties:
                self.r.append(c)
            c = Simple()

        while self.i < len(t):
            x, deux = t[self.i], t[self.i:self.i + 2]
            if deux == "\\\n":
                self.i += 2
            elif x == "\\":
                mot = (mot or "") + t[self.i + 1:self.i + 2]
                self.i += 2
            elif x == "'":
                j = t.find("'", self.i + 1)
                if j < 0:
                    raise Illisible("guillemet non fermé")
                mot, self.i = (mot or "") + t[self.i + 1:j], j + 1
                role = role + "brut" if role == "document" else role
            elif x == '"':
                mot = (mot or "") + self.guillemets()
                role = role + "brut" if role == "document" else role
            elif x == "$" and t[self.i + 1:self.i + 2] == "'":
                raise Illisible("écriture $'…' non contrôlée")
            elif deux == "$(" or x == "`":
                self.substitution()
                mot = (mot or "") + "$()"
            elif x == "#" and mot is None:
                j = t.find("\n", self.i)
                self.i = len(t) if j < 0 else j
            elif x == "\n":
                clore()
                self.i += 1
                self.documents()
            elif x in " \t\r":
                poser()
                self.i += 1
            elif deux in ("<(", ">("):
                self.i += 2
                self.suite(")")
                mot = (mot or "") + "$()"
            elif t.startswith("<<<", self.i):
                poser()
                role, self.i = "entree", self.i + 3
            elif deux == "<<":
                poser()
                self.i += 3 if t[self.i + 2:self.i + 3] == "-" else 2
                role = "document"
            elif deux == "&>" or x == ">":
                if x == ">" and mot is not None and mot.isdigit():
                    mot = None
                poser()
                m = re.compile(r"&?>{1,2}\|?").match(t, self.i)
                self.i = m.end()
                if t[self.i:self.i + 1] == "&":
                    self.i += 1
                    d = re.compile(r"\d+|-").match(t, self.i)
                    if d:
                        self.i = d.end()
                        continue
                role = "sortie"
            elif x == "<":
                poser()
                role, self.i = "entree", self.i + 1
            elif x == ")":
                clore()
                self.i += 1
                if fin == ")":
                    return
            elif x in ";|&(":
                clore()
                self.i += 1
            else:
                mot = (mot or "") + x
                self.i += 1
        clore()
        self.documents()
        if fin:
            raise Illisible("parenthèse non fermée")

    def guillemets(self) -> str:
        t, r = self.t, ""
        self.i += 1
        while self.i < len(t):
            x = t[self.i]
            if x == '"':
                self.i += 1
                return r
            if x == "\\" and t[self.i + 1:self.i + 2] in ('"', "\\", "$", "`", "\n"):
                r += "" if t[self.i + 1] == "\n" else t[self.i + 1]
                self.i += 2
            elif x == "`" or t.startswith("$(", self.i):
                self.substitution()
                r += "$()"
            else:
                r += x
                self.i += 1
        raise Illisible("guillemet non fermé")

    def substitution(self) -> None:
        t = self.t
        if t[self.i] == "`":
            j = self.i + 1
            while j < len(t) and t[j] != "`":
                j += 2 if t[j] == "\\" else 1
            if j >= len(t):
                raise Illisible("accent grave non fermé")
            self.r += _Lecteur(t[self.i + 1:j].replace("\\`", "`")).tout()
            self.i = j + 1
        elif t.startswith("$((", self.i):
            n, j = 0, self.i + 1
            while j < len(t):
                n += {"(": 1, ")": -1}.get(t[j], 0)
                j += 1
                if not n:
                    break
            self.i = j
        else:
            self.i += 2
            self.suite(")")

    def documents(self) -> None:
        """Contenu des « << FIN ». Lu comme des commandes s'il est donné à un interpréteur ; sinon, seules ses substitutions comptent."""
        for fin, brut, c in self.attente:
            lignes = []
            while self.i < len(self.t):
                j = self.t.find("\n", self.i)
                j = len(self.t) if j < 0 else j
                ligne, self.i = self.t[self.i:j], j + 1
                if ligne.strip() == fin:
                    break
                lignes.append(ligne)
            texte, mots = "\n".join(lignes), depouiller(c.mots)
            if mots and COQUILLES.fullmatch(Path(mots[0]).name):
                self.r += _Lecteur(texte).tout()
            elif not brut:
                for m in re.finditer(r"(?<!\\)(\$\((?!\()|`)", texte):
                    x = _Lecteur(texte)
                    x.i = m.start()
                    try:
                        x.substitution()
                    except Illisible:
                        continue
                    self.r += x.r
        self.attente = []
