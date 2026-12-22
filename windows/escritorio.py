"""Arranque de la versión instalada: la app en su propia ventana, sin consola.

Se cierra sola al cerrar la ventana (si hay descargas en marcha, espera a que acaben).
yt-dlp se actualiza en segundo plano en una carpeta aparte y se estrena en el siguiente arranque.
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

AQUI = Path(__file__).resolve().parent
DATOS = Path(os.environ.get("ATOMIC_DOWNLOAD_DATOS")
             or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Atomic Download")
MOTOR = DATOS / "motor"
PUERTOS = range(8765, 8775)
LATIDO = 5           # segundos entre comprobaciones
SIN_NOTICIAS = 36    # latidos sin saber de la ventana para darla por cerrada (3 min; minimizada pregunta menos)
TRAS_ADIOS = 2       # latidos de margen cuando la ventana avisa de que se cierra (puede ser una recarga)
SIN_CONSOLA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def version(texto):
    return tuple(int(n) for n in texto.split(".") if n.isdigit())


def elegir_motor():
    """Usa el yt-dlp más nuevo que se haya bajado entero y borra los demás."""
    listos = sorted((d for d in MOTOR.glob("*") if (d / "listo").is_file()), key=lambda d: version(d.name))
    for d in MOTOR.glob("*"):
        if not listos or d != listos[-1]:
            shutil.rmtree(d, ignore_errors=True)
    if not listos:
        return
    from importlib.metadata import version as instalada
    if version(listos[-1].name) > version(instalada("yt-dlp")):
        sys.path.insert(0, str(listos[-1]))
    else:  # el instalador ya trae uno igual o más nuevo
        shutil.rmtree(listos[-1], ignore_errors=True)


def actualizar_motor():
    try:
        from yt_dlp.version import __version__ as actual
        with urllib.request.urlopen("https://pypi.org/pypi/yt-dlp/json", timeout=20) as r:
            nueva = json.load(r)["info"]["version"]
        if version(nueva) <= version(actual):
            return
        destino = MOTOR / nueva
        shutil.rmtree(destino, ignore_errors=True)
        python = str(Path(sys.executable).with_name("python.exe")) if os.name == "nt" else sys.executable
        subprocess.run([python, "-I", "-m", "pip", "install", "-q", "--disable-pip-version-check", "--no-warn-script-location",
                        "--only-binary=:all:", "--target", str(destino), f"yt-dlp[default]=={nueva}"],
                       check=True, creationflags=SIN_CONSOLA, stdin=subprocess.DEVNULL, stdout=sys.stdout, stderr=sys.stderr)
        # que arranque de verdad antes de darlo por bueno
        subprocess.run([python, "-I", "-c", f"import sys; sys.path.insert(0, {str(destino)!r}); import yt_dlp; yt_dlp.YoutubeDL()"],
                       check=True, creationflags=SIN_CONSOLA, stdin=subprocess.DEVNULL, stdout=sys.stdout, stderr=sys.stderr)
        (destino / "listo").touch()
        print(f"yt-dlp {nueva} listo para el próximo arranque", flush=True)
    except Exception as e:  # sin internet o PyPI caído: se sigue con el que hay
        print(f"yt-dlp sin actualizar: {e}", flush=True)


def abrir_ventana(url):
    if os.environ.get("ATOMIC_DOWNLOAD_SIN_VENTANA"):
        return
    carpetas = [os.environ.get(v) for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for exe in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
        for c in carpetas:
            if c and (Path(c) / exe).is_file():
                subprocess.Popen([str(Path(c) / exe), f"--app={url}", f"--user-data-dir={DATOS / 'ventana'}",
                                  "--no-first-run", "--no-default-browser-check", "--disable-background-mode",
                                  "--window-size=1100,860"])
                return
    webbrowser.open(url)


def ya_abierta(puerto):
    try:
        abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
        with abrir(f"http://127.0.0.1:{puerto}/api/config", timeout=3) as r:
            return json.load(r).get("app") == "atomic-download"
    except (OSError, ValueError):
        return False


def main():
    elegir_motor()
    sys.path.insert(1, str(AQUI))
    import app as atomic

    vida = {"quedan": SIN_NOTICIAS}

    @atomic.app.before_request
    def hay_alguien():
        if atomic.request.path != "/api/adios":
            vida["quedan"] = SIN_NOTICIAS

    @atomic.app.post("/api/adios")
    def adios():
        if atomic.es_local():
            vida["quedan"] = TRAS_ADIOS
        return "", 204

    for puerto in PUERTOS:
        if ya_abierta(puerto):
            return abrir_ventana(f"http://localhost:{puerto}")
        try:
            servidor = atomic.crear_servidor("127.0.0.1", puerto)
            break
        except OSError:
            continue  # ese puerto lo usa otro programa
    else:
        raise RuntimeError("No encuentro ningún puerto libre.")

    atomic.empezar()
    threading.Thread(target=servidor.run, daemon=True).start()
    threading.Thread(target=actualizar_motor, daemon=True).start()
    print(f"En marcha en el puerto {puerto}", flush=True)
    abrir_ventana(f"http://localhost:{puerto}")
    while vida["quedan"] > 0 or atomic.hay_activos():
        time.sleep(LATIDO)
        vida["quedan"] -= 1
    atomic.terminar()
    print("Cerrada", flush=True)


if __name__ == "__main__":
    DATOS.mkdir(parents=True, exist_ok=True)
    # pythonw no tiene consola: lo que se escriba va a un registro
    registro = DATOS / "registro.txt"
    try:
        modo = "w" if registro.exists() and registro.stat().st_size > 200_000 else "a"
        sys.stdout = sys.stderr = open(registro, modo, encoding="utf-8", errors="replace", buffering=1)
    except OSError:
        sys.stdout = sys.stderr = open(os.devnull, "w")
    try:
        main()
    except Exception:
        traceback.print_exc()
        if os.name == "nt" and not os.environ.get("ATOMIC_DOWNLOAD_SIN_VENTANA"):
            ctypes.windll.user32.MessageBoxW(None, f"No he podido arrancar.\n\nEl detalle está en:\n{registro}",
                                             "Atomic Download", 0x10)
        sys.exit(1)
