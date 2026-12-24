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
    class SocketVerrouille(socket.socket):
        connect = _refuser
        connect_ex = _refuser
        sendto = _refuser
        sendmsg = _refuser
        bind = _refuser
        listen = _refuser

    socket.socket = SocketVerrouille  # type: ignore[misc]
    for f in ("create_connection", "create_server", "getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr", "getnameinfo"):
        setattr(socket, f, _refuser)
    _installe = True


def est_verrouille() -> bool:
    return _installe
