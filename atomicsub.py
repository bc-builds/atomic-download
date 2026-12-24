"""Atomic Sub, la app que subtitula: saber si está en este ordenador y pasarle vídeos."""
import os
import subprocess
import sys

# Lo deja su instalador para el clic derecho «Subtitular con Atomic Sub» (instalador.iss de atomic-sub), y lo borra al quitarla
CLAVE = r"Software\Classes\SystemFileAssociations\.mp4\shell\AtomicSub\command"


def orden():
    """Cómo se abre: ["…\\Atomic Sub.exe", …, "%1"], o None si no está."""
    if sys.platform != "win32":
        return None
    import ctypes
    import winreg
    from ctypes import wintypes as w
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLAVE) as k:
            linea = winreg.QueryValueEx(k, None)[0]
    except OSError:
        return None
    partir = ctypes.windll.shell32.CommandLineToArgvW
    partir.argtypes, partir.restype = [w.LPCWSTR, ctypes.POINTER(ctypes.c_int)], ctypes.POINTER(w.LPWSTR)
    n = ctypes.c_int()
    trozos = partir(linea, ctypes.byref(n))
    if not trozos:
        return None
    try:
        partes = trozos[:n.value]
    finally:
        libre = ctypes.windll.kernel32.LocalFree
        libre.argtypes = [ctypes.c_void_p]
        libre(trozos)
    return partes if "%1" in partes and os.path.isfile(partes[0]) else None


def abrir(rutas):
    """Se los pasa. Si ya estaba abierta, ella misma los recoge y se pone delante."""
    import ctypes
    partes = orden()
    if not partes:
        raise FileNotFoundError("Atomic Sub")
    i = partes.index("%1")
    ctypes.windll.user32.AllowSetForegroundWindow(-1)  # si no, Windows no la deja ponerse delante
    subprocess.Popen([*partes[:i], *rutas, *partes[i + 1:]], cwd=os.path.dirname(partes[0]),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
