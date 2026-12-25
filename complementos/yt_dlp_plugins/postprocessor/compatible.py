"""Complemento de yt-dlp que usan el PC y Android: deja el vídeo en MP4 con H.264 y AAC.

Es lo que Discord, WhatsApp y compañía enseñan con reproductor; lo demás (H.265, VP9, MKV…) sale como un archivo suelto.
Si ya está bien no toca nada, y si solo falla el sonido o el contenedor no vuelve a comprimir la imagen.
Con «limite» (en bytes) además baja calidad y tamaño lo justo para no pasarse.
Con «corte» («30-50», en segundos) lo deja exacto: lo bajado a trozos empieza en el fotograma clave de antes.

SinPatrocinio pregunta a SponsorBlock qué ratos de un vídeo de YouTube son publicidad. En un audio los quita él mismo;
en un vídeo los deja apuntados y los quita Compatible, para no comprimir dos veces.
"""
import os
import re
import subprocess

from yt_dlp.downloader.external import FFmpegFD
from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor
from yt_dlp.postprocessor.sponsorblock import SponsorBlockPP
from yt_dlp.utils import DownloadCancelled, PostProcessingError

MAX_CONVERTIR = 1080  # lado corto. Un 4K tardaría una eternidad: se deja con su códec
MAX_LIMITE = 8 * 60    # segundos. Con más, en 10 MB no se vería nada
MAX_SOBRA = 6          # segundos de anuncio que se perdonan con tal de no volver a comprimir el vídeo


class CompatiblePP(FFmpegPostProcessor):
    def __init__(self, downloader=None, avisar=None, limite=0, corte=None, contar=None):
        super().__init__(downloader)
        self.contar = contar or self.contar
        self.limite = int(limite)  # desde la línea de comandos llega como texto
        self.corte = tuple(map(float, corte.split("-"))) if corte else None
        self.entrada = []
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

    def contar(self, segundos):
        """Cuánto patrocinio se ha quitado; -1 si no se ha podido."""
        self._downloader.to_stdout(f"@S|{segundos:.1f}")

    def run(self, info):
        ruta = info.get("filepath")
        if not ruta or not os.path.isfile(ruta):
            return [], info
        m = self.mirar(ruta)
        self.entrada = []
        quitar = info.get("patrocinio") or []
        if self.corte and m["dura"] < min(1, (self.corte[1] - self.corte[0]) / 2):
            raise PostProcessingError("El vídeo no llega hasta ahí.")
        if not m["video"]:
            return [], info
        entero = False
        if self.corte:
            desde, hasta = self.corte
            entero = info.get("section_end") is None  # la web no se dejaba leer a trozos y está todo
            if entero and 0 < m["dura"] <= desde:
                raise PostProcessingError("El vídeo no llega hasta ahí.")
            self.entrada = [*(["-ss", str(desde)] if entero else []), "-t", str(hasta - desde)]
            m["dura"] = hasta - desde
        video_bien = m["video"] == "h264" and m["normal"]
        audio_bien = m["audio"] in (None, "aac")
        base, ext = os.path.splitext(ruta)
        marca = " sin patrocinio" if quitar else ""  # otro nombre: el vídeo entero es otra cosa
        cabe = not self.limite or os.path.getsize(ruta) <= self.limite
        if video_bien and audio_bien and cabe and ext.lower() == ".mp4" and not self.corte and not quitar:
            return [], info
        if self.limite:
            return self.ajustar(ruta, base, m, info, quitar, marca)
        # para cortar en el fotograma justo hay que comprimir otra vez
        copiar = (video_bien and not self.corte) or m["lado"] > MAX_CONVERTIR
        if copiar and audio_bien and ext.lower() == ".mp4" and not entero and not quitar:
            return [], info
        lista = None
        if quitar and copiar:  # sin comprimir solo se puede volver en un fotograma clave
            vuelta = [(a, self.clave(ruta, a, b) if b < m["dura"] - 1 else b) for a, b in quitar]
            if m["lado"] <= MAX_CONVERTIR and any(b - v > MAX_SOBRA for (_, b), (_, v) in zip(quitar, vuelta)):
                copiar = False
            else:
                quitar = [(a, v) for a, v in vuelta if v > a]
                lista = apuntar_trozos(ruta, quitar, m["dura"])
                self.entrada = ["-f", "concat", "-safe", "0"]
        fuera = sum(b - a for a, b in quitar)
        m["dura"] -= fuera
        orden = ["-map", "0:V:0", "-map", "0:a:0?", "-map_metadata", "0"]
        if copiar:
            orden += ["-c:v", "copy", *(["-tag:v", "hvc1"] if m["video"] == "hevc" else [])]
        else:
            orden += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                      "-vf", saltar(quitar, "") + "scale=trunc(iw/2)*2:trunc(ih/2)*2"]
        if audio_bien and (copiar or not quitar):
            orden += ["-c:a", "copy"]
        else:
            orden += ["-c:a", "aac", "-b:a", "192k"]
            if quitar and not copiar:
                orden += ["-af", saltar(quitar, "a") + "anull"]
        nuevo, final = f"{base}.temp.mp4", f"{base}{marca}.mp4"
        self.avisar(0)
        try:
            bien = self.convertir(lista or ruta, nuevo, orden, m["dura"])
        except BaseException:
            self.borrar(nuevo)
            raise
        finally:
            if lista:
                self.borrar(lista)
        if not bien:  # mejor el vídeo como venía que nada
            self.borrar(nuevo)
            if entero:
                raise PostProcessingError("No he podido recortarlo. ¿Llega el vídeo hasta ahí?")
            self.report_warning("no se ha podido convertir; se queda como estaba")
            if quitar:
                self.contar(-1)
            return [], info
        os.replace(nuevo, final)
        info.update(filepath=final, ext="mp4")
        if quitar:
            self.contar(fuera)
        return [ruta] if ruta != final else [], info

    def clave(self, ruta, desde, hasta):
        """El último fotograma clave antes de «hasta»; «desde» si no hay ninguno en medio."""
        r = subprocess.run([self.executable, "-hide_banner", "-nostats", "-copyts", "-skip_frame", "nokey", "-ss", str(max(desde, hasta - 30)),
                            "-to", str(hasta + 0.1), "-i", ruta, "-map", "0:V:0", "-vf", "showinfo", "-f", "null", "-"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **SIN_CONSOLA)
        claves = [float(x) for x in re.findall(rb"pts_time:([\d.]+)", r.stderr)]
        return max((c for c in claves if desde < c <= hasta + 0.05), default=desde)

    def ajustar(self, ruta, base, m, info, quitar, marca):
        dura = m["dura"] or float(info.get("duration") or 0)
        fuera = sum(b - a for a, b in quitar)
        dura -= fuera
        if not dura:
            raise PostProcessingError("No sé cuánto dura este vídeo y no puedo ajustarlo para Discord. Elige otra calidad.")
        if dura > MAX_LIMITE:
            raise PostProcessingError(f"Dura demasiado para Discord: como mucho {MAX_LIMITE // 60} minutos.")
        nuevo, final = f"{base}.temp.mp4", f"{base}{marca}.mp4"
        total = self.limite * 8 / dura / 1000 * 0.97  # kbit/s para todo, menos lo que ocupa el contenedor
        self.avisar(0)
        try:
            for _ in range(4):
                sonido = 0 if not m["audio"] else 128 if total >= 900 else 96 if total >= 500 else 64 if total >= 250 else 40
                video = min(8000, total - sonido)
                lado = next(lado for minimo, lado in ((1500, 720), (700, 480), (250, 360), (0, 240)) if video >= minimo)
                lado = min(lado, m["lado"] or lado) // 2 * 2
                orden = ["-map", "0:V:0", "-map", "0:a:0?", "-map_metadata", "0", "-fpsmax", "30",
                         "-vf", saltar(quitar, "") + f"scale='if(gt(iw,ih),-2,{lado})':'if(gt(iw,ih),{lado},-2)'",
                         # calidad normal, pero sin pasar nunca de lo que cabe
                         "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-maxrate", f"{video:.0f}k",
                         "-bufsize", f"{video * 2:.0f}k", "-pix_fmt", "yuv420p",
                         "-c:a", "aac", "-b:a", f"{sonido or 128}k", "-ac", "2",
                         *(["-af", saltar(quitar, "a") + "anull"] if quitar else [])]
                if not self.convertir(ruta, nuevo, orden, dura):
                    raise PostProcessingError("No he podido ajustar el vídeo para Discord. Elige otra calidad.")
                pesa = os.path.getsize(nuevo)
                if pesa <= self.limite:
                    break
                total *= self.limite / pesa * 0.95  # se ha pasado por poco: otra vez, más apretado
            else:
                raise PostProcessingError("No consigo que este vídeo quepa en Discord.")
        except BaseException:
            self.borrar(nuevo)
            raise
        os.replace(nuevo, final)
        info.update(filepath=final, ext="mp4")
        if quitar:
            self.contar(fuera)
        return [ruta] if ruta != final else [], info

    def convertir(self, ruta, nuevo, orden, dura):
        p = subprocess.Popen(
            [self.executable, "-y", "-v", "error", "-nostats", "-progress", "pipe:1", *self.entrada, "-i", ruta, *orden,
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


class SinPatrocinioPP(CompatiblePP):
    def __init__(self, downloader=None, contar=None, audio=False):
        # audio: solo se quiere el sonido, aunque venga dentro de un vídeo
        self.audio = bool(audio)
        super().__init__(downloader, avisar=lambda p: None, contar=contar)  # es un momento

    def run(self, info):
        ruta = info.get("filepath")
        if info.get("extractor_key") != "Youtube" or not ruta or not os.path.isfile(ruta):
            return [], info
        try:
            # solo manda el principio de un resumen del identificador: SponsorBlock no sabe qué vídeo es
            SponsorBlockPP(self._downloader, ["sponsor"]).run(info)
            ratos = sorted((float(c["start_time"]), float(c["end_time"])) for c in info.pop("sponsorblock_chapters") or [])
        except DownloadCancelled:
            raise
        except Exception as e:  # sin respuesta, mejor el vídeo con anuncios que nada
            self.report_warning(f"no se ha podido mirar el patrocinio: {e}")
            self.contar(-1)
            return [], info
        quitar = []
        for a, b in ratos:
            if quitar and a <= quitar[-1][1] + 1:
                quitar[-1] = quitar[-1][0], max(b, quitar[-1][1])
            elif b - a >= 1:
                quitar.append((a, b))
        m = self.mirar(ruta)
        fuera = sum(b - a for a, b in quitar)
        if not quitar or fuera > m["dura"] * 0.9:  # todo es anuncio: algo está mal apuntado
            self.contar(0)
            return [], info
        info["patrocinio"] = quitar
        if m["video"] and not self.audio:
            return [], info
        base = os.path.splitext(ruta)[0]
        nuevo, final = f"{base}.temp.flac", f"{base} sin patrocinio.flac"
        try:  # FLAC no pierde nada: comprimir de verdad, solo una vez, al sacar el MP3
            bien = self.convertir(ruta, nuevo, ["-map", "0:a:0", "-af", saltar(quitar, "a") + "anull",
                                                "-c:a", "flac", "-sample_fmt", "s16"], 0)
        except BaseException:
            self.borrar(nuevo)
            raise
        if not bien:
            self.borrar(nuevo)
            self.report_warning("no se ha podido quitar el patrocinio")
            self.contar(-1)
            return [], info
        os.replace(nuevo, final)
        # los capítulos van dentro del MP3: que sigan cayendo en su sitio
        antes = lambda t: t - sum(min(b, t) - a for a, b in quitar if a < t)  # noqa: E731
        movidos = [{**c, "start_time": antes(c["start_time"]), "end_time": antes(c["end_time"])}
                   for c in info.get("chapters") or [] if c.get("end_time")]
        info.update(filepath=final, ext="flac", chapters=[c for c in movidos if c["end_time"] - c["start_time"] >= 1] or None)
        self.contar(fuera)
        return [ruta], info


def apuntar_trozos(ruta, quitar, dura):
    """La lista que ffmpeg necesita para pegar lo que queda sin volver a comprimir."""
    lineas, desde = ["ffconcat version 1.0"], 0
    for a, b in [*quitar, (None, None)]:
        if a is None or a > desde:
            lineas.append("file '" + ruta.replace("'", "'\\''") + "'")
            if desde:
                lineas.append(f"inpoint {desde:.6f}")
            if a is not None:
                lineas.append(f"outpoint {a:.6f}")
        if b is None or b >= dura - 1:
            break
        desde = b
    lista = ruta + ".trozos.temp"
    with open(lista, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    return lista


def saltar(quitar, a):
    """Filtro que se come esos ratos y junta lo demás. a: «a» para el sonido y nada para la imagen."""
    if not quitar:
        return ""
    dentro = "+".join(f"gte(t,{x:.3f})*lt(t,{y:.3f})" for x, y in quitar)
    menos = "+".join(f"gte(T,{y:.3f})*{y - x:.3f}" for x, y in quitar)
    return f"{a}select='not({dentro})',{a}setpts='PTS-({menos})/TB',"


# ffmpeg no acierta al saltar dentro de un HLS que solo lleva sonido: saldría desfasado varios segundos.
# Se da por fallido, y la app lo baja entero y lo recorta.
_bajar_trozo = FFmpegFD._call_downloader


def bajar_trozo(self, destino, info):
    if info.get("section_end") and any(
            str(f.get("protocol")).startswith("m3u8") and f.get("vcodec") == "none"
            for f in info.get("requested_formats") or [info]):
        return 1
    return _bajar_trozo(self, destino, info)


if _bajar_trozo.__name__ != "bajar_trozo":
    FFmpegFD._call_downloader = bajar_trozo

SIN_CONSOLA = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
