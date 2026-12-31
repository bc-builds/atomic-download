"""Versiones nuevas en Windows y Mac: mira en GitHub, baja el instalador, comprueba que es el publicado y lo instala."""
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

AQUI = Path(__file__).resolve().parent
REPOSITORIO = "bc-builds/atomic-download"
# Con el repo en privado GitHub no enseña nada y no hay aviso
LISTA = os.environ.get("ATOMIC_DOWNLOAD_VERSIONES") or f"https://api.github.com/repos/{REPOSITORIO}/releases?per_page=30"

# cómo empieza la etiqueta y cómo acaba el archivo de este sistema
ETIQUETA, ACABA = ("mac-v", "-Apple-Silicon.dmg" if platform.machine() == "arm64" else "-Intel.dmg") if sys.platform == "darwin" \
    else ("pc-v", ".exe")


def numeros(texto):
    return tuple(int(n) for n in texto.split(".") if n.isdigit())


def instalada():
    try:
        return (AQUI / "version.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def buscar(estricto=False):
    """{version, url, sha256} de la última, o None si ya la tienes o no se puede saber (en estricto, eso es un error)."""
    mia = instalada()
    if not mia:
        return None
    try:
        with urllib.request.urlopen(urllib.request.Request(LISTA, headers={"Accept": "application/vnd.github+json"}), timeout=10) as r:
            lista = json.load(r)
    except (OSError, ValueError):  # sin red o repo privado
        if estricto:
            raise
        return None
    mejor = None
    for v in lista:  # las del móvil van en el mismo sitio, sin nada delante de la «v»
        exe = next((a for a in v.get("assets") or [] if a["name"].endswith(ACABA)), None)
        if v["tag_name"].startswith(ETIQUETA) and not v.get("draft") and exe and (exe.get("digest") or "").startswith("sha256:"):
            n = v["tag_name"].removeprefix(ETIQUETA)
            if numeros(n) > numeros(mejor["version"] if mejor else mia):
                mejor = {"version": n, "url": exe["browser_download_url"], "sha256": exe["digest"].removeprefix("sha256:")}
    return mejor


def suma(ruta):
    with open(ruta, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class Actualizador:
    """Baja la versión nueva en segundo plano y la instala sin preguntar cuando no molesta."""

    INTENTOS = 2  # si una versión no se deja instalar sola, se queda el botón

    def __init__(self, carpeta):
        self.carpeta, self.apuntes = carpeta, carpeta.with_name("actualizaciones.txt")
        self.cerrojo, self.lista = threading.Lock(), None

    def bajar(self, nueva):
        """Deja el instalador en disco, comprobado, y devuelve dónde está."""
        exe = self.carpeta / f"Atomic-Download-Instalador-{nueva['version']}{Path(ACABA).suffix}"
        with self.cerrojo:
            if not (exe.is_file() and suma(exe) == nueva["sha256"]):
                shutil.rmtree(self.carpeta, ignore_errors=True)
                self.carpeta.mkdir(parents=True)
                medio = exe.with_suffix(".medio")
                with urllib.request.urlopen(nueva["url"], timeout=30) as r, open(medio, "wb") as f:
                    shutil.copyfileobj(r, f, 1 << 20)
                if suma(medio) != nueva["sha256"]:
                    medio.unlink()
                    raise ValueError("el instalador bajado no coincide con el publicado")
                medio.replace(exe)
        return exe

    def intentos(self, version):
        try:
            v, n = self.apuntes.read_text(encoding="utf-8").split()
            return int(n) if v == version else 0
        except (OSError, ValueError):
            return 0

    def preparar(self):
        """Busca y baja. Se llama cada pocas horas."""
        nueva = buscar(estricto=True)
        print(f"Versiones: tengo {instalada()}, nueva {nueva and nueva['version']}, en {LISTA.split('/')[2]}", flush=True)
        if nueva and self.intentos(nueva["version"]) < self.INTENTOS and self.lista != (nueva, self.carpeta):
            self.bajar(nueva)
            self.lista = (nueva, self.carpeta)
            print(f"Versión {nueva['version']} lista para instalarse", flush=True)

    def lanzar(self, exe, reabrir):
        subprocess.Popen([str(exe), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/ACTUALIZAR=1",
                          f"/REABRIR={int(reabrir)}"], cwd=str(self.carpeta))

    def abrir(self, nueva):
        """El botón «Actualizar»."""
        subprocess.Popen([str(self.bajar(nueva))])

    def instalar_sola(self, reabrir):
        """Lanza el instalador sin ventanas; él cierra la app. True si lo ha lanzado."""
        if not self.lista:
            return False
        nueva, self.lista = self.lista[0], None
        try:
            exe = self.bajar(nueva)  # por si alguien lo ha tocado desde que se bajó
            self.apuntes.write_text(f"{nueva['version']} {self.intentos(nueva['version']) + 1}", encoding="utf-8")
            self.lanzar(exe, reabrir)
        except (OSError, ValueError) as e:
            print(f"No se ha podido actualizar sola: {e}", flush=True)
            return False
        print(f"Instalando la versión {nueva['version']}", flush=True)
        return True
