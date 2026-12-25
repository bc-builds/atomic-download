"""Quitar patrocinios con los datos reales de SponsorBlock, sobre un vídeo inventado que dura lo mismo. Uso: patrocinio.py APP"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, sys.argv[1])
os.environ["ATOMIC_DOWNLOAD_HISTORIAL"] = str(pathlib.Path(tempfile.mkdtemp()) / "h.json")
import app  # noqa: E402
import yt_dlp  # noqa: E402
from yt_dlp.postprocessor.sponsorblock import SponsorBlockPP  # noqa: E402

ff = app.imageio_ffmpeg.get_ffmpeg_exe()


def dura(ruta):
    s = subprocess.run([ff, "-hide_banner", "-i", ruta], capture_output=True).stderr.decode("utf-8", "replace")
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", s).groups()
    return int(h) * 3600 + int(m) * 60 + float(s)


with yt_dlp.YoutubeDL({"quiet": True, "ffmpeg_location": ff}) as ydl:
    pregunta = SponsorBlockPP(ydl, ["sponsor"])
    # un grupo cualquiera: de ahí, un vídeo corto con un patrocinio normal en medio
    try:
        lista = pregunta._download_json(pregunta._API_URL + "/api/skipSegments/aaaa?categories=%5B%22sponsor%22%5D&service=YouTube")
    except yt_dlp.utils.PostProcessingError as e:  # está caído: no es un fallo de la app
        print("SponsorBlock no contesta:", e)
        sys.exit()
    print("SponsorBlock contesta:", len(lista), "vídeos")
    v, s = next((v, s) for v in lista for s in v["segments"] if s["actionType"] == "skip" and 60 < s["videoDuration"] < 1200
                and len(v["segments"]) == 1 and s["segment"][0] > 5 and 10 < s["segment"][1] - s["segment"][0] < 200)
    total, rato = s["videoDuration"], s["segment"][1] - s["segment"][0]
    print(f"{v['videoID']}: {total} s, patrocinio {s['segment']}")
    for audio in (False, True):
        ruta = os.path.join(tempfile.mkdtemp(), "canción d'hoy.mp4")
        subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=10", "-f", "lavfi", "-i", "sine=440", "-t", str(total),
                        "-c:v", "libx264", "-preset", "ultrafast", "-g", "50", "-pix_fmt", "yuv420p", "-c:a", "aac", ruta], check=True)
        info = {"id": v["videoID"], "extractor_key": "Youtube", "duration": total, "filepath": ruta, "ext": "mp4", "title": "x"}
        quitado = []
        app.SinPatrocinioPP(ydl, quitado.append, audio).run(info)
        if not audio:
            app.CompatiblePP(ydl, lambda p: None, contar=quitado.append).run(info)
        queda = dura(info["filepath"])
        print("audio" if audio else "vídeo", f"queda en {queda:.1f} s, quitado {quitado}")
        assert quitado and rato - 5.5 < quitado[-1] < rato + 0.5, quitado
        assert abs(total - quitado[-1] - queda) < 1, queda
