"""Logiciel de calcul de charpentes métalliques — fonctionnement 100 % local."""

import os as _os

# Les matrices traitées sont petites : plusieurs fils de calcul s'attendent plus qu'ils ne s'aident (deux fois plus lent, mesuré). À fixer avant NumPy.
for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
    _os.environ.setdefault(_v, "1")

__version__ = "0.13.0"
NOM_APPLICATION = "Calcul Charpentes Métalliques"
NOM_COURT = "CalculCharpentes"
