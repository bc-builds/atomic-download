"""Atomic Player, el reproductor: saber si está en este ordenador y pasarle vídeos."""
import os
import subprocess
import sys


def programa():
    """Su .exe, o None si no está. Su instalador siempre lo deja ahí."""
    r = os.environ.get("ATOMIC_PLAYER_EXE") or os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "atomic-player", "Atomic Player.exe")
    return r if (sys.platform == "win32" or "ATOMIC_PLAYER_EXE" in os.environ) and os.path.isfile(r) else None


def abrir(ruta):
    """Se lo pasa. Si ya estaba abierto, él mismo lo recoge y se pone delante."""
    p = programa()
    if not p:
        raise FileNotFoundError("Atomic Player")
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # si no, Windows no le deja ponerse delante
    subprocess.Popen([p, ruta], cwd=os.path.dirname(p), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
