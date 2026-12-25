"""Verrou réseau : le logiciel n'a aucune raison d'ouvrir une connexion, donc il ne le peut pas.

Le verrou coupe les connexions au niveau de Python pour tout le processus, y compris pour les
bibliothèques tierces et les moteurs Python locaux. Il complète (sans le remplacer) un pare-feu.
"""

import socket

_installe = False


class ConnexionInterdite(OSError):
    pass


def _refuser(*_args, **_kwargs):
    raise ConnexionInterdite("Connexion réseau refusée : ce logiciel fonctionne uniquement en local.")


def verrouiller() -> None:
    global _installe
    if _installe:
        return
    # Seulement ce qui existe sur cette plateforme : asyncio déduit ses capacités de la présence de « sendmsg », absente sous Windows.
    coupees = {f: _refuser for f in ("connect", "connect_ex", "sendto", "sendmsg", "bind", "listen") if hasattr(socket.socket, f)}
    SocketVerrouille = type("SocketVerrouille", (socket.socket,), {**coupees, "__slots__": ()})
    socket.socket = SocketVerrouille  # type: ignore[misc]
    for f in ("create_connection", "create_server", "getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr", "getnameinfo"):
        if hasattr(socket, f):
            setattr(socket, f, _refuser)
    _installe = True


def est_verrouille() -> bool:
    return _installe
