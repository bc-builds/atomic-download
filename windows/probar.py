"""Prueba de principio a fin contra la app abierta: monta una web con un vídeo y lo baja. Uso: probar.py PUERTO CARPETA"""
import ctypes
import functools
import http.server
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

import imageio_ffmpeg

puerto, carpeta = sys.argv[1], pathlib.Path(sys.argv[2])
ff = imageio_ffmpeg.get_ffmpeg_exe()
web = pathlib.Path(tempfile.mkdtemp())
subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc=s=640x360:r=25", "-f", "lavfi", "-i", "sine=440", "-t", "6",
                "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-f", "hls",
                "-hls_time", "2", "-hls_playlist_type", "vod", "-master_pl_name", "master.m3u8",
                "-var_stream_map", "v:0,agroup:a a:0,agroup:a", "s%v.m3u8"], cwd=web, check=True)
subprocess.run([ff, "-v", "error", "-i", "s0.m3u8", "-frames:v", "1", "t.jpg"], cwd=web, check=True)


class Web(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Web, directory=str(web)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"
(web / "v.html").write_text(f"""<html><head><title>x</title><script type="application/ld+json">{json.dumps({
    "@context": "https://schema.org", "@type": "VideoObject", "name": "Canción: ¿prueba?", "description": "d",
    "author": {"@type": "Person", "name": "Los Átomos"}, "thumbnailUrl": base + "/t.jpg", "uploadDate": "2026-01-01",
    "duration": "PT6S", "contentUrl": base + "/master.m3u8"})}</script></head></html>""", encoding="utf-8")

abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


def api(ruta, datos=None):
    r = urllib.request.Request(f"http://127.0.0.1:{puerto}/api/{ruta}", data=json.dumps(datos).encode() if datos else None,
                               headers={"Content-Type": "application/json"})
    with abrir(r, timeout=30) as x:
        return json.loads(x.read() or b"null")


def hay_archivos_copiados():
    return bool(ctypes.windll.user32.IsClipboardFormatAvailable(15))


assert api("ajustes") == {"copiar": True, "atajo": False, "calidadAtajo": "1080", "teclas": "Ctrl+Alt+D", "sinPatrocinio": False}
api("ajustes", {"copiar": False})
info = api("info", {"url": base + "/v.html"})
assert info["calidades"] == [360], info
ids = {api("trabajos", {"url": base + "/v.html", "calidad": c})["id"] for c in ("max", "audio")}
fin = time.time() + 90
while time.time() < fin:
    mios = [t for t in api("trabajos") if t["id"] in ids]
    if all(t["estado"] in ("listo", "error") for t in mios):
        break
    time.sleep(0.5)
print(json.dumps(mios, ensure_ascii=True, indent=1))
assert all(t["estado"] == "listo" for t in mios)
mp3 = next(carpeta.glob("*.mp3"))
mp4 = next(carpeta.glob("Canci*.mp4"))
dentro = subprocess.run([ff, "-i", str(mp3)], capture_output=True).stderr.decode("utf-8", "replace")
assert "attached pic" in dentro and "Los Átomos" in dentro, dentro
assert mp4.stat().st_size > 10000 and not list(carpeta.glob(".tmp-*"))

assert not hay_archivos_copiados(), "ha copiado con el ajuste quitado"
api("ajustes", {"copiar": True})

# un VP9 con Opus tiene que acabar en MP4 con H.264 y AAC, que es lo que Discord reproduce
subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x240:r=25", "-f", "lavfi", "-i", "sine=440", "-t", "2",
                "-c:v", "libvpx-vp9", "-cpu-used", "8", "-deadline", "realtime", "-c:a", "libopus", "raro.webm"], cwd=web, check=True)
raro = api("trabajos", {"url": base + "/raro.webm", "titulo": "raro", "calidad": "max"})["id"]
while (t := next(t for t in api("trabajos") if t["id"] == raro))["estado"] not in ("listo", "error") and time.time() < fin:
    time.sleep(0.3)
dentro = subprocess.run([ff, "-i", str(next(carpeta.glob("raro*.mp4")))], capture_output=True).stderr.decode("utf-8", "replace")
assert "Video: h264" in dentro and "Audio: aac" in dentro and not list(carpeta.glob("*.webm")), dentro
assert hay_archivos_copiados(), "no ha copiado el vídeo"

# dos enlaces a la vez: se copian juntos (lo comprueba probar.ps1)
for n in "ab":
    shutil.copy(web / "raro.webm", web / f"junto-{n}.webm")
ids = {t["id"] for t in api("varios", {"urls": [f"{base}/junto-{n}.webm" for n in "ab"], "calidad": "discord"})}
while time.time() < fin and any(t["estado"] not in ("listo", "error") for t in api("trabajos") if t["id"] in ids):
    time.sleep(0.3)
print("TODO BIEN")
