"""Versiones nuevas en Windows: mira en GitHub, baja el instalador, comprueba que es el publicado y lo abre."""
import hashlib
import json
import os
import shutil
import subprocess
import urllib.request
from pathlib import Path

AQUI = Path(__file__).resolve().parent
REPOSITORIO = "bc-builds/atomic-download"
# Con el repo en privado GitHub no enseña nada y no hay aviso
LISTA = os.environ.get("ATOMIC_DOWNLOAD_VERSIONES") or f"https://api.github.com/repos/{REPOSITORIO}/releases?per_page=30"


def numeros(texto):
    return tuple(int(n) for n in texto.split(".") if n.isdigit())


def instalada():
    try:
        return (AQUI / "version.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def buscar():
    """{version, url, sha256} de la última, o None si ya la tienes o no se puede saber."""
    mia = instalada()
    if not mia:
        return None
    try:
        with urllib.request.urlopen(urllib.request.Request(LISTA, headers={"Accept": "application/vnd.github+json"}), timeout=10) as r:
            lista = json.load(r)
    except (OSError, ValueError):
        return None  # sin red o repo privado
    mejor = None
    for v in lista:  # las del móvil van en el mismo sitio, sin «pc-»
        exe = next((a for a in v.get("assets") or [] if a["name"].endswith(".exe")), None)
        if v["tag_name"].startswith("pc-v") and not v.get("draft") and exe and (exe.get("digest") or "").startswith("sha256:"):
            n = v["tag_name"].removeprefix("pc-v")
            if numeros(n) > numeros(mejor["version"] if mejor else mia):
                mejor = {"version": n, "url": exe["browser_download_url"], "sha256": exe["digest"].removeprefix("sha256:")}
    return mejor


def instalar(nueva, carpeta):
    """Baja el instalador y lo abre. Él mismo cierra la app."""
    shutil.rmtree(carpeta, ignore_errors=True)
    carpeta.mkdir(parents=True)
    exe = carpeta / f"Atomic-Download-Instalador-{nueva['version']}.exe"
    suma = hashlib.sha256()
    with urllib.request.urlopen(nueva["url"], timeout=30) as r, open(exe, "wb") as f:
        while trozo := r.read(1 << 20):
            suma.update(trozo)
            f.write(trozo)
    if suma.hexdigest() != nueva["sha256"]:
        exe.unlink()
        raise ValueError("el instalador bajado no coincide con el publicado")
    subprocess.Popen([str(exe)])
