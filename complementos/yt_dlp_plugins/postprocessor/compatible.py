"""Complemento de yt-dlp que usan el PC y Android: deja el vídeo en MP4 con H.264 y AAC.

Es lo que Discord, WhatsApp y compañía enseñan con reproductor; lo demás (H.265, VP9, MKV…) sale como un archivo suelto.
Si ya está bien no toca nada, y si solo falla el sonido o el contenedor no vuelve a comprimir la imagen.
"""
import os
import re
import subprocess

from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor

MAX_CONVERTIR = 1080  # lado corto. Un 4K tardaría una eternidad: se deja con su códec


class CompatiblePP(FFmpegPostProcessor):
    def __init__(self, downloader=None, avisar=None):
        super().__init__(downloader)
        # avisar(porcentaje): la app del PC lo usa para pintar el avance y puede lanzar una excepción para cancelar
        self.avisar = avisar or (lambda p: self._downloader.to_stdout(f"@C|{p:.1f}"))

    def mirar(self, ruta):
        """Con ffmpeg a secas: en el PC no hay ffprobe."""
        r = subprocess.run([self.executable, "-hide_banner", "-i", ruta], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **SIN_CONSOLA)
        texto = r.stderr.decode("utf-8", "replace")
        video = next((v for v in re.findall(r"Stream #.*?: Video: (.*)", texto) if "attached pic" not in v), None)
        audio = re.search(r"Stream #.*?: Audio: (\w+)", texto)
        lados = re.search(r"\b(\d{2,5})x(\d{2,5})\b", video or "")
        dura = re.search(r"Duration: (\d+):(\d+):([\d.]+)", texto)
        return {
            "video": video and re.match(r"\w+", video).group(),
            "normal": bool(video and re.search(r"\byuvj?420p\b", video)),  # 8 bits; lo demás no lo abre casi nadie
            "lado": min(map(int, lados.groups())) if lados else 0,
            "audio": audio and audio.group(1),
            "dura": sum(float(x) * n for x, n in zip(dura.groups(), (3600, 60, 1))) if dura else 0,
        }

    def run(self, info):
        ruta = info.get("filepath")
        if not ruta or not os.path.isfile(ruta):
            return [], info
        m = self.mirar(ruta)
        if not m["video"]:
            return [], info
        video_bien = m["video"] == "h264" and m["normal"]
        audio_bien = m["audio"] in (None, "aac")
        base, ext = os.path.splitext(ruta)
        if video_bien and audio_bien and ext.lower() == ".mp4":
            return [], info
        copiar = video_bien or m["lado"] > MAX_CONVERTIR
        if copiar and audio_bien and ext.lower() == ".mp4":
            return [], info
        orden = ["-map", "0:V:0", "-map", "0:a:0?", "-map_metadata", "0"]
        if copiar:
            orden += ["-c:v", "copy", *(["-tag:v", "hvc1"] if m["video"] == "hevc" else [])]
        else:
            orden += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                      "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"]
        orden += ["-c:a", "copy"] if audio_bien else ["-c:a", "aac", "-b:a", "192k"]
        nuevo, final = f"{base}.temp.mp4", f"{base}.mp4"
        self.avisar(0)
        try:
            bien = self.convertir(ruta, nuevo, orden, m["dura"])
        except BaseException:
            self.borrar(nuevo)
            raise
        if not bien:  # mejor el vídeo como venía que nada
            self.borrar(nuevo)
            self.report_warning("no se ha podido convertir; se queda como estaba")
            return [], info
        os.replace(nuevo, final)
        info.update(filepath=final, ext="mp4")
        return [ruta] if ruta != final else [], info

    def convertir(self, ruta, nuevo, orden, dura):
        p = subprocess.Popen(
            [self.executable, "-y", "-v", "error", "-nostats", "-progress", "pipe:1", "-i", ruta, *orden,
             "-movflags", "+faststart", nuevo],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **SIN_CONSOLA)
        try:
            for linea in p.stdout:
                hecho = re.match(rb"out_time_us=(\d+)", linea)
                if hecho:
                    self.avisar(min(100, int(hecho.group(1)) / 1e4 / dura) if dura else 0)
            return p.wait() == 0 and os.path.getsize(nuevo) > 0
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            p.stdout.close()

    @staticmethod
    def borrar(ruta):
        if os.path.exists(ruta):
            os.remove(ruta)


SIN_CONSOLA = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
