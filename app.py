"""Atomic Download: descargador de vídeos personal (interfaz web local sobre yt-dlp)."""
import argparse
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import imageio_ffmpeg
import yt_dlp
from flask import Flask, abort, jsonify, request, send_file
from yt_dlp.downloader import external
from yt_dlp.postprocessor import (
    EmbedThumbnailPP, FFmpegExtractAudioPP, FFmpegMetadataPP, FFmpegPostProcessor, FFmpegThumbnailsConvertorPP)
from yt_dlp.utils import DownloadCancelled, PostProcessingError, download_range_func

import atomicplayer
import atomicsub
import portapapeles

sys.path.append(str(Path(__file__).resolve().parent / "complementos"))
from yt_dlp_plugins.postprocessor.compatible import MAX_LIMITE, SIN_CONSOLA, CompatiblePP, SinPatrocinioPP  # noqa: E402

CARPETA = Path(os.environ.get("ATOMIC_DOWNLOAD_CARPETA", Path.home() / "Downloads" / "Atomic Download"))
HISTORIAL = Path(os.environ.get("ATOMIC_DOWNLOAD_HISTORIAL", Path.home() / ".atomic-download" / "historial.json"))
AJUSTES = HISTORIAL.with_name("ajustes.json")
MAX_HISTORIAL = 200
ACTIVOS = ("en cola", "preparando", "bajando", "procesando")
NAVEGADORES = {"chrome", "firefox", "edge", "brave", "safari", "opera", "vivaldi", "chromium"}
CALIDADES_LISTA = [2160, 1440, 1080, 720, 480, 360]
MAX_BUSCAR = 20
MAX_LISTA = 100
MAX_RAPIDA = 10
MAX_ENLACES = 100
LIMITE_DISCORD = 9_500_000  # deja 10 MB en las cuentas gratis
MAX_GIF = 15  # segundos
TAMANOS_GIF = [(540, 15), (480, 12), (400, 12), (320, 10), (240, 8), (160, 8)]  # lado largo y fotogramas por segundo

app = Flask(__name__, static_folder="static", static_url_path="/static")
pool = ThreadPoolExecutor(max_workers=3)
trabajos: dict[str, dict] = {}
cerrojo = threading.RLock()
cerrando = threading.Event()
# Los pone la versión instalada (windows/escritorio.py)
poner_atajo = None      # poner_atajo(sí o no, teclas): False si no se ha podido
al_acabar = None        # al_acabar(trabajo): el aviso de Windows


class ErrorUsuario(Exception):
    pass


# ---------- historial ----------

def guardar():
    """Deja el muro en disco. Se escribe aparte y se cambia de golpe, para no dejarlo a medias."""
    with cerrojo:
        if cerrando.is_set():
            return
        lista = [{k: v for k, v in t.items() if k != "cancelar"} for t in trabajos.values()]
        try:
            HISTORIAL.parent.mkdir(parents=True, exist_ok=True)
            tmp = HISTORIAL.with_suffix(".tmp")
            tmp.write_text(json.dumps(lista[-MAX_HISTORIAL:], ensure_ascii=False), encoding="utf-8")
            tmp.replace(HISTORIAL)
        except OSError as e:
            print(f"No he podido guardar el historial: {e}", file=sys.stderr)


def cargar():
    try:
        lista = json.loads(HISTORIAL.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return
    except (OSError, ValueError) as e:
        print(f"No he podido leer el historial: {e}", file=sys.stderr)
        return
    for t in lista:
        t["cancelar"] = t["copiado"] = False
        if t["estado"] in ACTIVOS:
            t.update(estado="error", error="Se cortó al cerrar la app.")
        elif t["estado"] == "listo":
            # si falta la carpeta entera, será un disco sin conectar: no lo damos por borrado
            t["archivos"] = [a for a in t["archivos"] if os.path.isfile(a) or not os.path.isdir(os.path.dirname(a))]
            if not t["archivos"]:
                continue  # lo has borrado o movido: fuera del muro
        trabajos[t["id"]] = t


# ---------- ajustes y copiar al terminar ----------

def guardados():
    try:
        datos = json.loads(AJUSTES.read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def leer_ajustes():
    """None en lo que aquí no se puede: copiar solo en Windows; el atajo, solo en la versión instalada."""
    a = guardados()
    return {
        "copiar": a.get("copiar", True) if portapapeles.DISPONIBLE else None,
        "atajo": a.get("atajo", False) if poner_atajo else None,
        "calidadAtajo": a.get("calidadAtajo", "1080"),
        "teclas": a.get("teclas", "Ctrl+Alt+D"),
        "sinPatrocinio": a.get("sinPatrocinio", False),
    }


def destino():
    """La carpeta donde se guarda todo."""
    if "ATOMIC_DOWNLOAD_CARPETA" in os.environ:
        return CARPETA
    return Path(guardados().get("carpeta") or CARPETA)


def copiar_al_terminar(trabajo, archivos):
    """Deja lo recién bajado en el portapapeles. Si venía en tanda, junto con lo que ya haya acabado de ella."""
    if trabajo["cancelar"] or not leer_ajustes()["copiar"]:
        return
    with cerrojo:
        tanda = [t for t in trabajos.values() if t is trabajo or (
            trabajo.get("tanda") and t.get("tanda") == trabajo["tanda"] and t["estado"] == "listo")]
        rutas = [os.path.abspath(a) for t in tanda for a in (archivos if t is trabajo else t["archivos"]) if os.path.isfile(a)]
        try:
            portapapeles.copiar(rutas)
        except Exception as e:  # el vídeo está bajado igualmente
            print(f"No he podido copiar al portapapeles: {e}", file=sys.stderr)
            return
        for t in trabajos.values():
            t["copiado"] = any(t is x for x in tanda)


# ---------- yt-dlp ----------

def opciones_base(navegador=None):
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "playlist_items": f"1-{MAX_LISTA}",
        "socket_timeout": 20,
        "ffmpeg_location": shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe(),
    }
    # YouTube necesita un motor de JavaScript; usamos el Deno instalado en el entorno.
    python = Path(sys.executable).parent
    deno = shutil.which("deno", path=os.pathsep.join([str(python), str(python / "Scripts")])) or shutil.which("deno")
    if deno:
        opts["js_runtimes"] = {"deno": {"path": deno}}
    if navegador:
        opts["cookiesfrombrowser"] = (navegador,)
    return opts


espia = threading.local()


class PopenVigilado(external.Popen):
    """Los trozos los baja ffmpeg y yt-dlp lo espera a ciegas: así se puede cancelar y ver cuánto lleva."""

    def wait(self, timeout=None):
        mirar = getattr(espia, "mirar", None)
        if timeout is not None or not mirar:
            return super().wait(timeout=timeout)
        while True:
            try:
                return super().wait(timeout=0.3)
            except subprocess.TimeoutExpired:
                mirar()


external.Popen = PopenVigilado


def detalle_error(e):
    """El error tal cual, para «Copiar error», sin tu carpeta de usuario."""
    texto = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).replace(str(Path.home()), "~")
    return f"{type(e).__name__}: {texto}"[:1500]


def mensaje_error(e):
    if isinstance(e, ErrorUsuario):
        return str(e)
    texto = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).removeprefix("ERROR: ").removeprefix("Postprocessing: ").strip()
    texto = re.sub(r"^\[spotify\] \S+: ", "", texto)
    t = texto.lower()
    pistas = [
        ("drm", "Este vídeo tiene protección DRM y no se puede descargar."),
        ("unsupported url", "No encuentro ningún vídeo en ese enlace."),
        ("could not find", "No he podido leer la sesión de ese navegador."),
        ("--cookies", "La web pide iniciar sesión. Elige tu navegador en «usar mi sesión»."),
        ("authentication", "La web pide iniciar sesión. Elige tu navegador en «usar mi sesión»."),
        ("sign in", "La web pide iniciar sesión. Elige tu navegador en «usar mi sesión»."),
        ("log in", "La web pide iniciar sesión. Elige tu navegador en «usar mi sesión»."),
        ("login", "La web pide iniciar sesión. Elige tu navegador en «usar mi sesión»."),
        ("playlist does not exist", "Esa lista no existe, o es privada."),
        ("private", "El vídeo es privado."),
        ("no space left", "No queda espacio en el disco."),
    ]
    for clave, bonito in pistas:
        if clave in t:
            return bonito
    return texto[:300] or "Algo ha fallado."


def es_spotify(url):
    return bool(re.match(r"https?://open\.spotify\.com/", url or ""))


def analizar(url, navegador):
    with yt_dlp.YoutubeDL({**opciones_base(navegador), "extract_flat": "in_playlist"}) as ydl:
        info = ydl.extract_info(url, download=False)
    if info.get("_type") == "playlist":
        entradas = [e for e in info.get("entries") or [] if e]
        if not entradas:
            raise ErrorUsuario("No encuentro ningún vídeo en ese enlace.")
        mini = info.get("thumbnails") or entradas[0].get("thumbnails") or [{}]
        return {
            "titulo": info.get("title") or "Lista de vídeos",
            "autor": info.get("uploader") or info.get("extractor_key"),
            "miniatura": mini[-1].get("url"),
            "duracion": None,
            "cantidad": len(entradas),
            "total": info.get("playlist_count"),
            "entradas": elegibles(entradas),
            "musica": info.get("atomic_musica"),  # solo Spotify
            "calidades": CALIDADES_LISTA,
        }
    # La calidad es el lado corto, como la entiende yt-dlp: un vertical de 1080x1920 es 1080p
    duracion = info.get("duration") or 0
    formatos = [{
        "res": min(f["width"], f["height"]) if f.get("height") and f.get("width") else f.get("height"),
        "video": f.get("vcodec"), "audio": f.get("acodec"), "fps": f.get("fps"), "tbr": f.get("tbr"),
        "bytes": f.get("filesize") or f.get("filesize_approx") or (f.get("tbr") or 0) * duracion * 125 or None,
    } for f in info.get("formats") or [] if not f.get("has_drm")]
    alturas = {f["res"] for f in formatos if f["res"] and f["video"] != "none"}
    return {
        "titulo": info.get("title") or url,
        **({"url": info["webpage_url"]} if es_spotify(info.get("webpage_url")) else {}),  # ya lleva cuál es en YouTube
        "autor": info.get("uploader") or info.get("extractor_key"),
        "miniatura": info.get("thumbnail"),
        "duracion": info.get("duration"),
        "cantidad": 1,
        "calidades": sorted(alturas, reverse=True),
        "formatos": formatos,
    }


def resumen(e):
    """Lo que se enseña de un vídeo en la búsqueda y en las listas, antes de mirarlo a fondo."""
    youtube = e.get("ie_key") == "Youtube"
    minis = [m["url"] for m in e.get("thumbnails") or [] if str(m.get("url")).startswith("http")]
    return {
        "url": f"https://www.youtube.com/watch?v={e['id']}" if youtube else e.get("url"),
        "titulo": e.get("title") or e.get("id") or e.get("url"),
        "autor": e.get("channel") or e.get("uploader"), "duracion": e.get("duration"),
        "visitas": e.get("view_count"), "directo": e.get("live_status") == "is_live",
        "duda": e.get("duda"),  # Spotify: el vídeo que ha salido, si no está claro que sea la canción
        # las que da YouTube llevan firma y tamaños raros; esta existe siempre
        "miniatura": f"https://i.ytimg.com/vi/{e['id']}/mqdefault.jpg" if youtube else minis[-1] if minis else None,
    }


def elegibles(entradas):
    """Los vídeos de una lista para elegir, o None si no tienen cada uno su enlace (varios en una misma publicación)."""
    if any(e.get("_type") not in ("url", "url_transparent") or not str(e.get("url")).startswith("http") for e in entradas):
        return None
    lista = [resumen(e) for e in entradas if e.get("title") not in ("[Private video]", "[Deleted video]")]
    return lista if lista and len({v["url"] for v in lista}) > 1 else None


def buscar_en_youtube(texto, navegador):
    opts = {**opciones_base(navegador), "extract_flat": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{MAX_BUSCAR}:{texto}", download=False)
    return [resumen(e) for e in info.get("entries") or [] if e and e.get("id")]


class Caratula(EmbedThumbnailPP):
    """Pone la carátula al MP3. Si la imagen da guerra, mejor la canción sin carátula que nada."""

    @classmethod
    def pp_key(cls):
        return "EmbedThumbnail"

    def run(self, info):
        try:
            sobras, info = FFmpegThumbnailsConvertorPP(self._downloader, "jpg").run(info)
            mas, info = super().run(info)
            return [*sobras, *mas], info
        except PostProcessingError as e:
            self.report_warning(f"sin carátula: {e}")
            return [m["filepath"] for m in info.get("thumbnails") or [] if m.get("filepath")], info


def identificar(trabajo):
    """Los enlaces que entran en tanda llegan sin título: se mira justo antes de bajar."""
    info = analizar(trabajo["url"], trabajo["navegador"])
    trabajo.update(titulo=info["titulo"][:300], miniatura=info["miniatura"], cantidad=info["cantidad"])
    if info["cantidad"] > MAX_RAPIDA:
        raise ErrorUsuario(f"Es una lista de {info['cantidad']} vídeos. Pega solo ese enlace para elegir cuáles.")
    if trabajo["calidad"] == "discord" and (info["duracion"] or 0) > MAX_LIMITE:  # mejor saberlo antes de bajarlo
        raise ErrorUsuario(f"Dura demasiado para Discord: como mucho {MAX_LIMITE // 60} minutos.")


# ffmpeg no ha podido, o la web no deja saltar dentro del archivo y ha salido vacío
SIN_TROZO = "exited with code|no llega hasta ahí|ffprobe"


def descargar(trabajo, entero=False):
    """entero: el trozo no se ha dejado bajar suelto; se baja todo y se recorta."""
    def progreso(d):
        if trabajo["cancelar"]:
            raise DownloadCancelled()
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            hecho = d.get("downloaded_bytes") or 0
            if total:
                porcentaje = 100 * hecho / total
            elif d.get("fragment_count"):
                porcentaje = 100 * (d.get("fragment_index") or 0) / d["fragment_count"]
            else:
                porcentaje = None
            info = d.get("info_dict") or {}
            trabajo.update(
                estado="bajando",
                fase="audio" if info.get("vcodec") == "none" else "vídeo",
                porcentaje=None if porcentaje is None else round(min(porcentaje, 100), 1),
                velocidad=d.get("speed"),
                restante=d.get("eta"),
            )

    def posproceso(d):
        if trabajo["cancelar"]:
            raise DownloadCancelled()
        if d["status"] == "started" and d.get("postprocessor") != "MoveFiles":
            trabajo.update(estado="procesando", fase=None)

    def conversion(porcentaje):
        if trabajo["cancelar"]:
            raise DownloadCancelled()
        trabajo.update(estado="procesando", fase="conversión", porcentaje=round(porcentaje, 1))

    def contar(segundos):
        trabajo["patrocinio"] = segundos

    if trabajo["cancelar"]:
        return
    if trabajo.get("rapida"):
        trabajo["estado"] = "preparando"
        try:
            identificar(trabajo)
        except Exception as e:
            trabajo.update(estado="error", error=mensaje_error(e), detalle=detalle_error(e))
            guardar()
            avisar_fin(trabajo)
            return
        if trabajo["cancelar"]:
            return
    # Lo que está a medias va a su propia carpeta: al cancelar o fallar se borra entera.
    carpeta = destino()
    temporal = carpeta / f".tmp-{uuid.uuid4().hex}"

    opts = {
        **opciones_base(trabajo["navegador"]),
        "paths": {"home": str(carpeta), "temp": str(temporal)},
        "outtmpl": "%(title).150B [%(id).40B]%(height& {}p|)s.%(ext)s",
        "windowsfilenames": True,
        "progress_hooks": [progreso],
        "postprocessor_hooks": [posproceso],
        "concurrent_fragment_downloads": 4,
        "ignoreerrors": "only_download" if trabajo["cantidad"] > 1 else False,
    }
    calidad = trabajo["calidad"]
    trozo = trabajo.get("trozo")
    otra = False
    avance = temporal / "avance.txt"

    def mirar_trozo():
        if trabajo["cancelar"] or cerrando.is_set():
            espia.mirar = None  # yt-dlp mata a ffmpeg y vuelve a esperarlo
            raise DownloadCancelled()
        try:
            hecho = re.findall(r"out_time_us=(\d+)", avance.read_text())
        except OSError:
            hecho = []
        porcentaje = min(100, int(hecho[-1]) / 1e4 / (trozo[1] - trozo[0])) if hecho else None
        trabajo.update(estado="bajando", fase="el trozo", porcentaje=porcentaje and round(porcentaje, 1), velocidad=None, restante=None)

    # con «solo un trozo» eliges tú lo que quieres
    sin_patrocinio = leer_ajustes()["sinPatrocinio"] and not trozo
    aparte = trozo or calidad == "audio" or sin_patrocinio
    if aparte:
        # Se acaban aparte: si ya tienes ese vídeo, yt-dlp lo usaría de base, y al sacar el MP3 lo borraría
        opts["paths"]["home"] = str(temporal / "listo")
    if trozo and not entero:
        # lo que baja trozos no mira ffmpeg_location, solo esto (vale para este hilo)
        FFmpegPostProcessor._ffmpeg_location.set(opts["ffmpeg_location"])
        opts["download_ranges"] = download_range_func(None, [tuple(trozo)])
        opts["external_downloader_args"] = {"ffmpeg_o": ["-f", "mp4", "-progress", str(avance)]}  # el MP4 apunta dónde empieza de verdad el trozo
    if calidad == "audio":
        opts["format"] = "ba/b"
        opts["writethumbnail"] = True
        if trozo and entero:
            opts["postprocessor_args"] = {"extractaudio+ffmpeg_i": ["-ss", str(trozo[0]), "-t", str(trozo[1] - trozo[0])]}
    else:
        # A igual resolución, H.264/AAC: se reproduce en cualquier aparato.
        res = {"max": "res", "discord": "res:720"}.get(calidad, f"res:{calidad}")
        if calidad == "discord":  # otro nombre, para no pisar el vídeo normal
            opts["outtmpl"] = "%(title).150B [%(id).40B] Discord.%(ext)s"
        opts["format"] = "bv*+ba/b"
        opts["format_sort"] = [res, "fps", "vcodec:h264", "acodec:aac"]
        opts["merge_output_format"] = "mp4" if trozo else "mp4/mkv"
    if trozo:
        opts["outtmpl"] = opts["outtmpl"].replace(".%(ext)s", f" {nombre_trozo(trozo)}.%(ext)s")

    try:
        trabajo["estado"] = "preparando"
        try:
            carpeta.mkdir(parents=True, exist_ok=True)
        except OSError:
            raise ErrorUsuario(f"No encuentro la carpeta {carpeta}. ¿Está conectado el disco?")
        with yt_dlp.YoutubeDL(opts) as ydl:
            if sin_patrocinio:
                ydl.add_post_processor(SinPatrocinioPP(ydl, contar, calidad == "audio"))
            if calidad == "audio":
                ydl.add_post_processor(FFmpegExtractAudioPP(ydl, "mp3", "0"))
                ydl.add_post_processor(FFmpegMetadataPP(ydl, add_infojson=False))  # título, artista, álbum…
                ydl.add_post_processor(Caratula(ydl))
            else:
                ydl.add_post_processor(CompatiblePP(ydl, conversion, LIMITE_DISCORD if calidad == "discord" else 0,
                                                    corte=trozo and f"{trozo[0]}-{trozo[1]}", contar=contar))
            temporal.mkdir(exist_ok=True)
            espia.mirar = mirar_trozo if trozo and not entero else None
            try:
                info = ydl.extract_info(trabajo["url"], download=True) or {}
            finally:
                espia.mirar = None
        entradas = info["entries"] if "entries" in info else [info]
        archivos = [r["filepath"] for e in entradas if e
                    for r in e.get("requested_downloads") or [] if r.get("filepath")]
        archivos = [a for a in archivos if os.path.isfile(a)]
        if not archivos:
            raise ErrorUsuario("No se ha podido descargar nada de ese enlace.")
        if aparte:
            archivos = [str(shutil.move(a, carpeta / os.path.basename(a))) for a in archivos]
        copiar_al_terminar(trabajo, archivos)
        trabajo.update(archivos=archivos, porcentaje=100, estado="listo")
    except DownloadCancelled:
        pass  # ya no está en el muro
    except Exception as e:  # yt-dlp puede lanzar casi cualquier cosa
        if trozo and not entero and re.search(SIN_TROZO, str(e)):
            shutil.rmtree(temporal, ignore_errors=True)
            print(f"El trozo no se deja bajar suelto: {e}", file=sys.stderr)
            otra = True
        else:
            trabajo.update(estado="error", error=mensaje_error(e), detalle=detalle_error(e))
    finally:
        shutil.rmtree(temporal, ignore_errors=True)
        if not otra:
            guardar()
            avisar_fin(trabajo)
    if otra:
        descargar(trabajo, entero=True)


def nombre_trozo(trozo):
    """0m30s-1m05s: sin dos puntos, que Windows no los deja en los nombres."""
    return "-".join(f"{int(s // 60)}m{s % 60:04.1f}s".replace(".0s", "s") for s in trozo)


def hacer_gif(trabajo):
    """Un trozo de un vídeo ya bajado, en GIF. Se achica hasta que quepa en Discord."""
    g, temporal = trabajo["gif"], None
    if trabajo["cancelar"]:
        return
    try:
        trabajo.update(estado="procesando", fase="gif")
        if not os.path.isfile(g["origen"]):
            raise ErrorUsuario("El vídeo ya no está: lo has movido o borrado.")
        carpeta = destino()
        try:
            carpeta.mkdir(parents=True, exist_ok=True)
        except OSError:
            raise ErrorUsuario(f"No encuentro la carpeta {carpeta}. ¿Está conectado el disco?")
        temporal = carpeta / f".tmp-{uuid.uuid4().hex}"
        temporal.mkdir()
        salida = temporal / "s.gif"
        cabe = float("inf")  # lo que pesa va más o menos con píxeles por segundo
        for lado, fps in TAMANOS_GIF:
            if lado * lado * fps > cabe and (lado, fps) != TAMANOS_GIF[-1]:
                continue
            filtro = (f"fps={fps},scale='if(gte(iw,ih),min({lado},iw),-2)':'if(gte(iw,ih),-2,min({lado},ih))':flags=lanczos,"
                      "split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle")
            orden = [opciones_base(None)["ffmpeg_location"], "-v", "error", "-y", "-nostdin", "-ss", str(g["desde"]),
                     "-t", str(g["dura"]), "-i", g["origen"], "-an", "-sn", "-vf", filtro, "-loop", "0", str(salida)]
            with subprocess.Popen(orden, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  **SIN_CONSOLA) as p:
                while p.poll() is None:
                    if trabajo["cancelar"] or cerrando.wait(0.1):
                        p.kill()
            if trabajo["cancelar"]:
                return
            if p.returncode or not salida.is_file() or salida.stat().st_size < 100:
                raise ErrorUsuario("No he podido hacer el GIF. ¿Llega el vídeo hasta ese segundo?")
            if salida.stat().st_size <= LIMITE_DISCORD:
                break
            cabe = lado * lado * fps * LIMITE_DISCORD / salida.stat().st_size
        nombre = Path(g["origen"]).stem
        with cerrojo:  # dos a la vez no se pisan
            n = 1
            while (final := carpeta / f"{nombre} GIF{f' {n}' if n > 1 else ''}.gif").exists():
                n += 1
            salida.replace(final)
        copiar_al_terminar(trabajo, [str(final)])
        trabajo.update(archivos=[str(final)], porcentaje=100, estado="listo")
    except Exception as e:
        trabajo.update(estado="error", error=mensaje_error(e), detalle=detalle_error(e))
    finally:
        if temporal:
            shutil.rmtree(temporal, ignore_errors=True)
        guardar()
        avisar_fin(trabajo)


def lanzar(trabajo):
    pool.submit(hacer_gif if trabajo.get("gif") else descargar, trabajo)


def avisar_fin(trabajo):
    if al_acabar and not trabajo["cancelar"]:
        try:
            al_acabar(trabajo)
        except Exception as e:
            print(f"Sin aviso: {e}", file=sys.stderr)


# ---------- API ----------

def es_local():
    return ipaddress.ip_address(request.remote_addr).is_loopback


@app.before_request
def comprobar_host():
    """Solo localhost o una IP: evita que otra web use la app (DNS rebinding)."""
    host = urlsplit(f"//{request.host}").hostname or ""
    if host == "localhost":
        return
    try:
        ipaddress.ip_address(host)
    except ValueError:
        abort(403)


def leer_peticion():
    datos = request.get_json()  # exige application/json: corta peticiones de otras webs
    if not isinstance(datos, dict):
        raise ErrorUsuario("Petición incorrecta.")
    return datos, leer_url(datos), leer_navegador(datos)


def leer_url(datos):
    url = str(datos.get("url") or "").strip()
    # En el móvil «compartir» suele pegar texto + enlace: nos quedamos con el enlace.
    m = re.search(r"https?://\S+", url)
    if m:
        url = m.group()
    elif re.fullmatch(r"[\w-]+(\.[\w-]+)+(/\S*)?", url):
        url = "https://" + url
    else:
        raise ErrorUsuario("Eso no parece un enlace.")
    return url


def leer_navegador(datos):
    navegador = datos.get("navegador") or None
    if navegador and (navegador not in NAVEGADORES or not es_local()):
        raise ErrorUsuario("La sesión del navegador solo se puede usar desde el propio ordenador.")
    return navegador


def leer_calidad(datos):
    calidad = str(datos.get("calidad") or "max")
    if calidad not in ("max", "audio", "discord") and not re.fullmatch(r"\d{2,4}", calidad):
        raise ErrorUsuario("Calidad no válida.")
    return calidad


def leer_miniatura(datos):
    mini = str(datos.get("miniatura") or "")[:2000]
    return mini if re.match(r"https?://", mini) else None


def leer_trozo(datos):
    trozo = datos.get("trozo")
    if not trozo:
        return None
    try:
        desde, hasta = (round(float(x), 2) for x in trozo)
    except (TypeError, ValueError):
        raise ErrorUsuario("Escribe el trozo así: de 0:30 a 0:50.")
    if not 0 <= desde < hasta < 1e6 or hasta - desde < 0.5 or datos.get("lista"):
        raise ErrorUsuario("Ese trozo no vale: tiene que acabar después de empezar.")
    return [desde, hasta]


@app.errorhandler(ErrorUsuario)
def error_usuario(e):
    return jsonify(error=str(e), detalle=detalle_error(e.__cause__) if e.__cause__ else None), 400


def publico(t):
    return {
        **{k: t[k] for k in ("id", "titulo", "miniatura", "calidad", "estado", "fase", "porcentaje",
                             "velocidad", "restante", "error")},
        "archivos": [os.path.basename(a) for a in t["archivos"]],
        "copiado": bool(t.get("copiado")), "trozo": t.get("trozo"), "patrocinio": t.get("patrocinio"),
        **({"url": t["url"], "detalle": t.get("detalle")} if t["estado"] == "error" else {}),
    }


@app.get("/")
def inicio():
    return app.send_static_file("index.html")


@app.get("/api/config")
def config():
    return jsonify(app="atomic-download", carpeta=str(destino()), local=es_local(),
                   atomicSub=es_local() and atomicsub.orden() is not None,
                   atomicPlayer=es_local() and atomicplayer.programa() is not None,
                   version=version_app(), motor=yt_dlp.version.__version__)


def version_app():
    nombre = {"win32": "Windows", "darwin": "Mac"}.get(sys.platform, "Linux")
    try:
        return f"{Path(__file__).with_name('version.txt').read_text(encoding='utf-8').strip()} {nombre}"
    except OSError:
        return f"sin instalar, {nombre}"


@app.get("/api/ajustes")
def ver_ajustes():
    return jsonify(leer_ajustes())


@app.post("/api/ajustes")
def cambiar_ajustes():
    datos = request.get_json()
    if not es_local():
        abort(403)
    if not isinstance(datos, dict) or not datos.keys() <= {"copiar", "atajo", "calidadAtajo", "teclas", "carpeta", "sinPatrocinio"} \
            or not all(isinstance(datos[k], bool) for k in ("copiar", "atajo", "sinPatrocinio") if k in datos):
        raise ErrorUsuario("Petición incorrecta.")
    if "calidadAtajo" in datos:
        datos["calidadAtajo"] = leer_calidad({"calidad": datos["calidadAtajo"]})
    if "teclas" in datos:
        datos["teclas"] = comprobar_teclas(datos["teclas"])
    if "carpeta" in datos:
        datos["carpeta"] = comprobar_carpeta(datos["carpeta"])
    with cerrojo:
        if poner_atajo and datos.keys() & {"atajo", "teclas"}:
            quedan = {**leer_ajustes(), **datos}
            if not poner_atajo(quedan["atajo"], quedan["teclas"]):
                raise ErrorUsuario(f"Otro programa ya usa {quedan['teclas']}. Elige otras teclas en Ajustes.")
        AJUSTES.parent.mkdir(parents=True, exist_ok=True)
        tmp = AJUSTES.with_suffix(".tmp")
        tmp.write_text(json.dumps({**guardados(), **datos}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(AJUSTES)
    return "", 204


def comprobar_teclas(teclas):
    """Dos de Ctrl, Alt y Mayús más una letra, número o F1-F12. Con menos se pisarían atajos de cualquier programa."""
    m = re.fullmatch(r"(Ctrl\+)?(Alt\+)?(Mayús\+)?([A-Z0-9]|F[1-9]|F1[0-2])", str(teclas))
    if not m or sum(map(bool, m.groups()[:3])) < 2:
        raise ErrorUsuario("Usa al menos dos de Ctrl, Alt y Mayús, más una letra, un número o F1-F12.")
    if m[1] and m[2] and not m[3] and m[4] in "E123456":  # es AltGr: € | @ # ~ ¬
        raise ErrorUsuario("Con esas teclas se escriben símbolos como @ o €. Elige otras.")
    return m[0]


def comprobar_carpeta(ruta):
    ruta = Path(str(ruta).strip().strip('"')).expanduser()
    if not ruta.is_absolute():
        raise ErrorUsuario("Escribe la ruta entera de la carpeta.")
    try:
        ruta.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=ruta):
            pass
    except OSError:
        raise ErrorUsuario("No puedo guardar en esa carpeta. Elige otra.")
    return str(ruta)


@app.post("/api/info")
def info():
    _, url, navegador = leer_peticion()
    try:
        return jsonify({"url": url, **analizar(url, navegador)})
    except Exception as e:
        raise ErrorUsuario(mensaje_error(e)) from e


@app.post("/api/buscar")
def buscar():
    datos = request.get_json()
    texto = " ".join(str(datos.get("texto") or "").split())[:200] if isinstance(datos, dict) else ""
    if not texto:
        raise ErrorUsuario("Escribe qué quieres buscar.")
    try:
        return jsonify(buscar_en_youtube(texto, leer_navegador(datos)))
    except ErrorUsuario:
        raise
    except Exception as e:
        raise ErrorUsuario(mensaje_error(e)) from e


@app.get("/api/trabajos")
def listar():
    with cerrojo:
        return jsonify([publico(t) for t in trabajos.values()])


@app.post("/api/trabajos")
def crear():
    datos, url, navegador = leer_peticion()
    t = encolar(url, leer_calidad(datos), navegador, titulo=str(datos.get("titulo") or url)[:300],
                miniatura=leer_miniatura(datos),
                cantidad=2 if datos.get("lista") else 1, trozo=leer_trozo(datos))
    return jsonify(publico(t)), 201


@app.post("/api/varios")
def crear_varios():
    datos = request.get_json()
    # «videos» son los elegidos de una lista: ya se sabe el título. «urls», enlaces sueltos
    videos = datos.get("videos") if isinstance(datos, dict) else None
    urls = [isinstance(v, dict) and v.get("url") for v in videos] if isinstance(videos, list) else \
        datos.get("urls") if isinstance(datos, dict) else None
    if not isinstance(urls, list) or not urls:
        raise ErrorUsuario("Petición incorrecta.")
    if len(urls) > MAX_ENLACES:
        raise ErrorUsuario(f"Son demasiados: como mucho {MAX_ENLACES} enlaces de una vez.")
    urls = [leer_url({"url": u}) for u in urls]
    calidad, navegador = leer_calidad(datos), leer_navegador(datos)
    tanda = uuid.uuid4().hex
    if not videos:
        return jsonify([publico(encolar(u, calidad, navegador, titulo=u[:300], rapida=True, tanda=tanda)) for u in urls]), 201
    # para Discord se mira antes, por si dura demasiado
    return jsonify([publico(encolar(u, calidad, navegador, titulo=str(v.get("titulo") or u)[:300], miniatura=leer_miniatura(v),
                                    rapida=calidad == "discord", tanda=tanda)) for u, v in zip(urls, videos)]), 201


def encolar(url, calidad, navegador, titulo, miniatura=None, cantidad=1, rapida=False, tanda=None, atajo=False,
            trozo=None):
    with cerrojo:
        for t in trabajos.values():  # la misma descarga ya en marcha: no duplicar
            if (t["url"], t["calidad"], t.get("trozo")) == (url, calidad, trozo) and not t["cancelar"] \
                    and t["estado"] in ACTIVOS:
                return t
        t = {
            "id": uuid.uuid4().hex, "url": url, "calidad": calidad, "navegador": navegador,
            "titulo": titulo, "miniatura": miniatura, "cantidad": cantidad, "rapida": rapida,
            "tanda": tanda, "copiado": False, "atajo": atajo, "trozo": trozo,
            "estado": "en cola", "fase": None, "porcentaje": None, "velocidad": None,
            "restante": None, "error": None, "archivos": [], "cancelar": False,
        }
        trabajos[t["id"]] = t
        guardar()
    lanzar(t)
    return t


@app.post("/api/trabajos/<id>/gif")
def crear_gif(id):
    datos = request.get_json()
    try:
        desde, dura = float(datos["desde"]), float(datos["dura"])
    except (KeyError, TypeError, ValueError):
        raise ErrorUsuario("Escribe desde qué segundo, por ejemplo 1:30.")
    if not 0 <= desde < 1e6 or not 0.5 <= dura <= MAX_GIF:
        raise ErrorUsuario(f"El GIF puede durar como mucho {MAX_GIF} segundos.")
    with cerrojo:
        o = trabajos.get(id)
        if not o or o["estado"] != "listo" or o["calidad"] in ("audio", "gif") or not o["archivos"]:
            raise ErrorUsuario("Ese vídeo ya no está.")
        t = {
            **o, "id": uuid.uuid4().hex, "calidad": "gif", "gif": {"origen": o["archivos"][0], "desde": desde, "dura": dura},
            "cantidad": 1, "rapida": False, "tanda": None, "copiado": False, "atajo": False, "avisado": False,
            "estado": "en cola", "fase": None, "porcentaje": None, "error": None, "archivos": [], "cancelar": False,
        }
        trabajos[t["id"]] = t
        guardar()
    lanzar(t)
    return jsonify(publico(t)), 201


@app.post("/api/trabajos/<id>/reintentar")
def reintentar(id):
    datos = request.get_json()
    navegador = (datos.get("navegador") if isinstance(datos, dict) else None) or None
    if navegador and (navegador not in NAVEGADORES or not es_local()):
        raise ErrorUsuario("La sesión del navegador solo se puede usar desde el propio ordenador.")
    with cerrojo:
        t = trabajos.get(id)
        if not t:
            abort(404)
        if t["estado"] != "error":  # doble clic
            return jsonify(publico(t))
        t.update(estado="en cola", error=None, detalle=None, avisado=False, fase=None, porcentaje=None, velocidad=None, restante=None,
                 navegador=navegador or t["navegador"])
        guardar()
    lanzar(t)
    return jsonify(publico(t))


@app.delete("/api/trabajos/<id>")
def quitar(id):
    """Cancela si está en marcha y lo quita del muro. El archivo ya bajado no se borra."""
    with cerrojo:
        t = trabajos.pop(id, None)
    if t:
        t["cancelar"] = True
        guardar()
    return "", 204


@app.post("/api/trabajos/<id>/borrar")
def borrar(id):
    """Borra los archivos y los quita del muro. En Windows y Mac van a la papelera."""
    request.get_json()
    if not es_local():
        abort(403)
    with cerrojo:
        t = trabajos.get(id)
        if not t or t["estado"] != "listo":
            raise ErrorUsuario("Esa descarga ya no está.")
        rutas = [os.path.abspath(a) for a in t["archivos"] if os.path.isfile(a)]
        try:
            if portapapeles.DISPONIBLE:
                portapapeles.a_la_papelera(rutas)
            else:
                for r in rutas:
                    os.remove(r)
        except OSError:
            raise ErrorUsuario("No he podido borrarlo. ¿Lo tienes abierto en otro programa?")
        for otro in [x for x in trabajos.values() if x["estado"] == "listo"]:  # el mismo archivo puede estar dos veces
            otro["archivos"] = [a for a in otro["archivos"] if os.path.abspath(a) not in rutas]
            if otro is t or not otro["archivos"]:
                del trabajos[otro["id"]]
        guardar()
    return "", 204


@app.get("/api/trabajos/<id>/archivo/<int:n>")
def archivo(id, n):
    t = trabajos.get(id)
    if not t or n >= len(t["archivos"]) or not os.path.isfile(t["archivos"][n]):
        abort(404)
    return send_file(t["archivos"][n], as_attachment="ver" not in request.args)


@app.post("/api/trabajos/<id>/carpeta")
def carpeta(id):
    """Abre la carpeta con el archivo ya seleccionado. Solo en el propio ordenador."""
    request.get_json()  # como en las demás: corta peticiones de otras webs
    if not es_local():
        abort(403)
    t = trabajos.get(id)
    ruta = next((a for a in t["archivos"] if os.path.isfile(a)), None) if t else None
    if not ruta:
        raise ErrorUsuario("El archivo ya no está: lo has movido o borrado.")
    mostrar_en_carpeta(ruta)
    return "", 204


@app.post("/api/trabajos/<id>/abrir/<int:n>")
def abrir(id, n):
    """Abre el archivo con el programa de siempre. Lo usan las versiones instaladas."""
    request.get_json()
    if not es_local() or sys.platform not in ("win32", "darwin"):
        abort(403)
    t = trabajos.get(id)
    if not t or n >= len(t["archivos"]) or not os.path.isfile(t["archivos"][n]):
        raise ErrorUsuario("El archivo ya no está: lo has movido o borrado.")
    try:
        if sys.platform == "darwin":
            subprocess.run(["open", t["archivos"][n]], check=True, capture_output=True)
        else:
            os.startfile(t["archivos"][n])
    except (OSError, subprocess.CalledProcessError):
        raise ErrorUsuario("No tienes ningún programa que abra este archivo.")
    return "", 204


@app.post("/api/trabajos/<id>/player/<int:n>")
def en_player(id, n):
    """Lo abre con Atomic Player, si está instalado."""
    request.get_json()
    if not es_local():
        abort(403)
    t = trabajos.get(id)
    if not t or n >= len(t["archivos"]) or not os.path.isfile(t["archivos"][n]):
        raise ErrorUsuario("El archivo ya no está: lo has movido o borrado.")
    try:
        atomicplayer.abrir(os.path.abspath(t["archivos"][n]))
    except OSError:
        raise ErrorUsuario("No he podido abrir Atomic Player. ¿Sigue instalado?")
    return "", 204


@app.post("/api/trabajos/<id>/traducir")
def traducir(id):
    """Le pasa el vídeo a Atomic Sub, si está instalada."""
    request.get_json()
    if not es_local():
        abort(403)
    t = trabajos.get(id)
    rutas = [os.path.abspath(a) for a in t["archivos"] if os.path.isfile(a)] if t else []
    if not rutas:
        raise ErrorUsuario("El archivo ya no está: lo has movido o borrado.")
    try:
        atomicsub.abrir(rutas)
    except OSError:
        raise ErrorUsuario("No he podido abrir Atomic Sub. ¿Sigue instalada?")
    return "", 204


def mostrar_en_carpeta(ruta):
    ruta = os.path.abspath(ruta)
    if sys.platform == "win32":
        subprocess.Popen(f'explorer /select,"{ruta}"')  # explorer no entiende la ruta entre comillas de otra forma
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", ruta])
    else:
        try:
            subprocess.Popen(["xdg-open", os.path.dirname(ruta)])
        except FileNotFoundError:
            raise ErrorUsuario(f"No puedo abrir la carpeta. Está en {os.path.dirname(ruta)}")


def ip_wifi():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # UDP: no envía nada, solo elige la interfaz
            return s.getsockname()[0]
        except OSError:
            return "IP-DE-ESTE-ORDENADOR"


def crear_servidor(host, puerto):
    from waitress import create_server
    return create_server(app, host=host, port=puerto, threads=12)


def empezar():
    for resto in destino().glob(".tmp-*"):
        shutil.rmtree(resto, ignore_errors=True)
    cargar()


def hay_activos():
    with cerrojo:
        return any(t["estado"] in ACTIVOS for t in trabajos.values())


def terminar():
    guardar()  # lo que esté a medias saldrá como cortado, listo para reintentar
    cerrando.set()
    for t in list(trabajos.values()):
        t["cancelar"] = True
    pool.shutdown(cancel_futures=True)


def main():
    p = argparse.ArgumentParser(description="Descargador de vídeos personal")
    p.add_argument("--wifi", action="store_true", help="permite entrar desde el móvil (misma red)")
    p.add_argument("--puerto", type=int, default=8765)
    p.add_argument("--sin-navegador", action="store_true", help="no abrir el navegador al arrancar")
    a = p.parse_args()

    # Primero coger el puerto: si la app ya está abierta, falla aquí sin tocarle nada a la otra
    servidor = crear_servidor("0.0.0.0" if a.wifi else "127.0.0.1", a.puerto)
    empezar()
    url = f"http://localhost:{a.puerto}"
    print(f"\n  Atomic Download en {url}")
    if a.wifi:
        print(f"  Desde el móvil: http://{ip_wifi()}:{a.puerto}  (cualquiera en tu wifi puede entrar)")
    print(f"  Los vídeos van a {destino()}\n  Ctrl+C para cerrar\n", flush=True)
    if not a.sin_navegador:
        threading.Timer(1, webbrowser.open, [url]).start()
    try:
        servidor.run()
    finally:
        terminar()


if __name__ == "__main__":
    main()
