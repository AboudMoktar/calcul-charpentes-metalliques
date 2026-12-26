"""Journal technique local. Aucune formule, aucune valeur de classeur n'y est écrite."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

journal = logging.getLogger("charpente")


def configurer(dossier: Path) -> None:
    dossier.mkdir(parents=True, exist_ok=True)
    for h in list(journal.handlers):
        journal.removeHandler(h)
        h.close()
    h = RotatingFileHandler(dossier / "application.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    journal.addHandler(h)
    journal.setLevel(logging.INFO)
    journal.propagate = False


def liberer(dossier: Path) -> None:
    """Referme le fichier de ce dossier, que Windows interdit sinon de déplacer ou de supprimer. Un message ultérieur le rouvre."""
    for h in journal.handlers:
        if isinstance(h, RotatingFileHandler) and Path(h.baseFilename).parent == Path(dossier).absolute():
            h.close()


def erreur_inattendue(ou: str, exc: BaseException) -> None:
    """Trace le type et l'emplacement dans NOTRE code, sans le message ni les valeurs (possiblement confidentiels)."""
    lieux = []
    tb = exc.__traceback__
    while tb:
        c = tb.tb_frame.f_code
        if "charpente" in c.co_filename:
            lieux.append(f"{Path(c.co_filename).name}:{tb.tb_lineno}")
        tb = tb.tb_next
    journal.error("%s — %s [%s]", ou, type(exc).__name__, " > ".join(lieux[-6:]))
