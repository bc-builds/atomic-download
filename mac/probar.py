"""Prueba de principio a fin en un Mac de usar y tirar (GitHub): instala el .dmg, baja, copia, borra, se actualiza y se cierra.
Uso: probar.py DMG"""
import functools
import hashlib
import http.server
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

dmg = pathlib.Path(sys.argv[1]).resolve()
APP = pathlib.Path("/Applications/Atomic Download.app")
DATOS = pathlib.Path.home() / "Library/Application Support/Atomic Download"
CAPTURAS = pathlib.Path("capturas")
CAPTURAS.mkdir(exist_ok=True)
carpeta = pathlib.Path(tempfile.mkdtemp()).resolve() / "videos"
web = pathlib.Path(tempfile.mkdtemp())
versiones = web / "versiones.json"
versiones.write_text("[]")
abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
SALIR = 'tell application "Atomic Download" to quit'


def orden(*a, **k):
    return subprocess.run(a, capture_output=True, text=True, **k)


def api(ruta, datos=None):
    r = urllib.request.Request(f"http://127.0.0.1:8765/api/{ruta}", data=None if datos is None else json.dumps(datos).encode(),
                               headers={"Content-Type": "application/json"})
    with abrir(r, timeout=60) as x:
        return json.loads(x.read() or b"null")


def captura(nombre):
    orden("screencapture", "-x", str(CAPTURAS / f"{nombre}.png"))


def esperar(que, segundos, mirar):
    ini = time.time()
    while time.time() - ini < segundos:
        try:
            if v := mirar():
                print(f"ok: {que} ({time.time() - ini:.1f} s)", flush=True)
                return v
        except OSError:
            pass
        time.sleep(0.5)
    captura("fallo")
    sys.exit(f"No ha pasado: {que}")


def procesos():
    return orden("pgrep", "-f", str(APP / "Contents/MacOS")).stdout.split()


def bajar(url, calidad):
    n = api("trabajos", {"url": url, "calidad": calidad, "titulo": "Prueba"})["id"]
    t = esperar(f"baja {calidad}", 90, lambda: next((t for t in api("trabajos") if t["id"] == n and t["estado"] in ("listo", "error")), None))
    assert t["estado"] == "listo", t
    return t


class Web(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class Lenta(http.server.BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", "90000000")
        self.end_headers()

    def do_GET(self):
        self.do_HEAD()
        try:
            while True:
                self.wfile.write(b"\0" * 20000)
                time.sleep(0.2)
        except OSError:
            pass

    def log_message(self, *a):
        pass


def servir(clase):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), clase)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_port}"


def main():
    for v, x in (("ATOMIC_DOWNLOAD_CARPETA", carpeta), ("ATOMIC_DOWNLOAD_VERSIONES", versiones.as_uri())):
        orden("launchctl", "setenv", v, str(x), check=True)  # las hereda todo lo que se abra
    orden("open", str(dmg))
    disco = pathlib.Path("/Volumes/Atomic Download")
    esperar("se abre el .dmg", 60, lambda: (disco / "Atomic Download.app").is_dir())
    time.sleep(6)
    captura("1-dmg")
    orden("ditto", str(disco / "Atomic Download.app"), str(APP), check=True)
    orden("hdiutil", "detach", str(disco), "-force")
    orden("open", str(APP), check=True)
    esperar("la app responde", 90, lambda: api("config")["app"] == "atomic-download")
    print(api("config"))
    esperar("abre su ventana", 40, lambda: orden(
        "osascript", "-e", 'tell application "System Events" to get name of windows of process "Atomic Download"').stdout.strip())
    time.sleep(5)
    captura("2-ventana")
    a = api("ajustes")
    assert a["copiar"] is True and a["atajo"] is None, a

    ff = next((APP / "Contents/Resources/python").rglob("ffmpeg-macos*"))
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x240:r=25", "-f", "lavfi", "-i", "sine=440", "-t", "3",
                    "-c:v", "libvpx-vp9", "-cpu-used", "8", "-deadline", "realtime", "-c:a", "libopus", str(web / "raro.webm")], check=True)
    base = servir(functools.partial(Web, directory=str(web)))
    t = bajar(base + "/raro.webm", "max")
    mp4 = next(carpeta.glob("*.mp4"))
    dentro = orden(str(ff), "-i", str(mp4)).stderr
    assert "Video: h264" in dentro and "Audio: aac" in dentro, dentro
    copiado = orden("osascript", "-e", "POSIX path of (the clipboard as «class furl»)")
    assert t["copiado"] and copiado.stdout.strip() == str(mp4), (t, copiado)
    print("ok: el vídeo queda copiado, listo para pegar")
    bajar(base + "/raro.webm", "audio")
    assert list(carpeta.glob("*.mp3"))
    api(f"trabajos/{t['id']}/carpeta", {})
    time.sleep(3)
    captura("3-finder")
    api(f"trabajos/{t['id']}/borrar", {})
    assert not mp4.exists()
    print("ok: borrar lo quita de la carpeta")
    try:
        print("spotify:", str(api("info", {"url": "https://open.spotify.com/album/4yP0hdKOZPNshxUOjY0cZj"}))[:200])
    except OSError as e:
        print("spotify: no,", e)
    orden("open", str(APP))
    time.sleep(3)
    assert len(procesos()) == 1, procesos()
    print("ok: abrirla dos veces no la duplica")
    captura("4-lista")

    # versión nueva: el mismo .dmg diciendo que es la siguiente
    mio = "Apple-Silicon" if os.uname().machine == "arm64" else "Intel"
    versiones.write_text(json.dumps([{"tag_name": "pc-v9.9.9", "assets": []}, {"tag_name": "mac-v1.9.9999", "assets": [
        {"name": f"Atomic-Download-1.9.9999-{x}.dmg", "browser_download_url": dmg.as_uri() if x == mio else "file:///nada",
         "digest": "sha256:" + hashlib.sha256(dmg.read_bytes()).hexdigest()} for x in ("Intel", "Apple-Silicon")]}]))
    assert api("novedad/buscar", {})["version"] == "1.9.9999"
    antes, nodo = procesos(), APP.stat().st_ino
    api("novedad", {})
    esperar("se cierra para actualizarse", 60, lambda: antes[0] not in procesos())
    esperar("cambia la app", 90, lambda: APP.exists() and APP.stat().st_ino != nodo)
    esperar("y se vuelve a abrir", 60, lambda: api("config")["app"])
    orden("codesign", "--verify", "--deep", "--strict", str(APP), check=True)
    assert not list(APP.parent.glob(".atomic-download*"))
    print("ok: la firma sigue bien y no deja restos")

    nodo = APP.stat().st_ino
    esperar("tiene la nueva lista otra vez", 60,
            lambda: "lista para instalarse" in (DATOS / "registro.txt").read_text().rsplit("En marcha", 1)[-1])
    orden("osascript", "-e", SALIR)
    esperar("se cierra con Salir", 30, lambda: not procesos())
    esperar("y se actualiza sola al cerrar", 90, lambda: APP.exists() and APP.stat().st_ino != nodo)
    time.sleep(5)
    assert not procesos(), "se ha vuelto a abrir"

    # con una descarga en marcha: primero avisa, a la segunda se cierra
    versiones.write_text("[]")
    orden("open", str(APP), check=True)
    esperar("reabierta", 60, lambda: api("config")["app"])
    time.sleep(4)
    api("trabajos", {"url": servir(Lenta) + "/x.mp4", "calidad": "max", "titulo": "Lenta"})
    esperar("baja algo largo", 30, lambda: any(t["estado"] == "bajando" for t in api("trabajos")))
    subprocess.Popen(["osascript", "-e", SALIR], stderr=subprocess.DEVNULL)
    time.sleep(5)
    captura("5-sigo-bajando")
    assert procesos(), "se ha cerrado a media descarga"
    print("ok: con descargas en marcha no se cierra a la primera")
    subprocess.Popen(["osascript", "-e", SALIR], stderr=subprocess.DEVNULL)
    esperar("a la segunda sí", 30, lambda: not procesos())
    print("TODO BIEN")


try:
    main()
except Exception:
    captura("fallo")
    raise
finally:
    for f in ("registro.txt", "instalar.txt"):
        if (DATOS / f).exists():
            print(f"--- {f}\n" + (DATOS / f).read_text()[-5000:])
