"""Erreurs métier. Leur texte est destiné à l'utilisateur : clair, en français,
et sans jamais recopier une formule ou une valeur issue d'un classeur confidentiel."""


class ErreurCharpente(Exception):
    """Erreur attendue, affichable telle quelle à l'utilisateur."""


class ErreurUnite(ErreurCharpente):
    pass


class DonneesInvalides(ErreurCharpente):
    def __init__(self, problemes: list[str] | str):
        self.problemes = [problemes] if isinstance(problemes, str) else list(problemes)
        super().__init__("\n".join(self.problemes))


class MoteurIndisponible(ErreurCharpente):
    pass


class ClasseurIllisible(ErreurCharpente):
    pass


class FormuleNonPriseEnCharge(ErreurCharpente):
    pass


class IntegriteCompromise(ErreurCharpente):
    pass


class CycleDependances(ErreurCharpente):
    pass


class Interrompu(BaseException):
    """L'utilisateur a arrêté un travail long. Hors des erreurs ordinaires : aucun « except Exception » ne doit l'avaler."""
