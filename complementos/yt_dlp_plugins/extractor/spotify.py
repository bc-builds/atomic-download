"""Complemento de yt-dlp que usan el PC y Android: canciones, discos y listas de Spotify.

De Spotify solo sale qué canciones son; el sonido va cifrado y no se toca. Cada una se busca en YouTube y se elige
la que más se parece en nombre, artista y duración. Las que no están claras llevan «duda» con el título que ha salido.
Cada canción es un enlace suyo con lo elegido detrás de la almohadilla, para no volver a buscar al bajarla.
"""
import re
import threading
import unicodedata
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import yt_dlp
from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError

TOPE = 100  # Spotify no enseña más de una lista
A_LA_VEZ = 6
# si el vídeo lo dice y la canción no, es otra cosa
OTRAS = re.compile(
    r"\b(live|en vivo|en directo|directo|concert|concierto|tour|session|sessions|sesion|performance|cover|covers|remix|remake|"
    r"mashup|karaoke|instrumental|nightcore|slowed|sped|speed|reverb|8d|432|hour|hours|hora|horas|loop|acoustic|acustico|"
    r"acustica|acapella|reaction|reaccion|tutorial|piano|guitar|medley|teaser|preview|trailer|snl|awards|unplugged|demo)\b")


def llano(texto):
    texto = unicodedata.normalize("NFKD", texto or "").lower()
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", re.sub(r"['’`´]", "", texto)))


def limpio(titulo):
    """Sin «(feat. …)», «- Remastered 2011» ni «[From …]»: en YouTube casi nunca viene igual."""
    corto = re.sub(r"\s*[(\[](feat|ft|with|con|from)\b[^)\]]*[)\]]", "", titulo, flags=re.I)
    corto = re.sub(r"\s+-\s+[^-]*\b(remaster(ed)?|version|versión|edit|mix|from)\b.*$", "", corto, flags=re.I)
    corto = re.sub(r"\s*[(\[][^)\]]*\bremaster(ed)?\b[^)\]]*[)\]]", "", corto, flags=re.I)
    return corto.strip() or titulo


def puntos(cancion, v, puesto):
    """(se fía, puntos) de un resultado de YouTube."""
    titulo, canal = llano(v.get("title")), llano(v.get("channel") or v.get("uploader"))
    artistas = [llano(a) for a in cancion["artistas"]]
    palabras, hay = llano(limpio(cancion["titulo"])).split(), titulo.split()
    nombre = sum(p in hay for p in palabras) / len(palabras) if palabras else 0
    pega, compacto = f" {titulo} {canal} ", canal.replace(" ", "")
    artista = any(a and (f" {a} " in pega or a.replace(" ", "") in compacto) for a in artistas)
    otra = set(OTRAS.findall(titulo)) - set(llano(cancion["titulo"]).split())
    if not cancion["duracion"] or not v.get("duration"):
        lejos = 99
    else:
        lejos = abs(v["duration"] - cancion["duracion"])
    suyo = any(a and compacto.startswith(a.replace(" ", "")) for a in artistas)
    p = 10 * nombre + 5 * artista + 3 * suyo - 8 * bool(otra) - min(lejos, 40) * 0.4 - puesto * 0.2
    p += bool(re.search(r"\baudio\b", titulo))
    return nombre == 1 and artista and not otra and lejos <= 4, p, nombre


def elegir(cancion, videos):
    """(vídeo, se fía), o (None, False) si no hay nada que se le parezca."""
    con = [(*puntos(cancion, v, i), v) for i, v in enumerate(videos)]
    con = [c for c in con if c[2] >= 0.5]
    if not con:
        return None, False
    mejor = max(con, key=lambda c: (c[0], c[1]))
    return mejor[3], mejor[0]


class AtomicSpotifyIE(InfoExtractor):
    IE_NAME = "spotify"
    _VALID_URL = r"https?://(?:(?:open|play)\.spotify\.com/(?:[\w-]+/)*?(?P<tipo>track|album|playlist|artist|episode|show)/(?P<id>\w+)|spotify\.(?:link|app\.link)/(?P<corto>\w+))"

    def _real_extract(self, url):
        m = self._match_valid_url(url)
        elegida = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).fragment))
        if re.fullmatch(r"[\w-]{11}", elegida.get("v", "")):
            return self.en_youtube(url, elegida)
        if m["corto"]:
            pagina, final = self._download_webpage_handle(url, m["corto"])
            m = re.search(self._VALID_URL, final.url) or re.search(self._VALID_URL.replace("|spotify", "|nada"), pagina)
            if not m or not m["tipo"]:
                raise ExtractorError("No entiendo ese enlace corto de Spotify. Ábrelo y copia el largo.", expected=True)
        tipo, ident = m["tipo"], m["id"]
        if tipo in ("episode", "show"):
            raise ExtractorError("De Spotify solo puedo con canciones, discos y listas, no con pódcast.", expected=True)

        todo = self.mirar(tipo, ident)
        nombre = todo.get("name") or todo.get("title")
        canciones = [self.leer(c, todo if tipo == "album" else None, n)
                     for n, c in enumerate(todo.get("trackList") or [todo], 1) if c.get("entityType", "track") == "track"]
        faltan = sum(c is None for c in canciones)  # vacías: no están en este país
        canciones = [c for c in canciones if c]
        if not canciones:
            raise ExtractorError("Spotify no deja ver ninguna canción ahí.", expected=True)

        entradas = [e for e in self.buscar(canciones) if e]
        if len(canciones) == 1:
            if not entradas or entradas[0]["duda"]:
                raise ExtractorError(f"No encuentro claro «{self.titulo(canciones[0])}» en YouTube. Búscala escribiendo su nombre.", expected=True)
            return self.url_result(entradas[0]["url"], AtomicSpotifyIE)
        if not self.solo_mirar():  # se baja sin haber podido elegir: solo lo seguro
            entradas = [e for e in entradas if not e["duda"]]
        if not entradas:
            raise ExtractorError("No encuentro esas canciones en YouTube.", expected=True)
        return self.playlist_result(entradas, ident, nombre, uploader="Spotify", atomic_musica={
            "dudosas": sum(bool(e["duda"]) for e in entradas), "faltan": faltan + len(canciones) - len(entradas),
            "tope": tipo == "playlist" and len(todo["trackList"]) >= TOPE})

    def solo_mirar(self):
        """Se está eligiendo, no bajando. En la línea de comandos bajar es «discard_in_playlist», no vacío."""
        return self.get_param("extract_flat") in (True, "in_playlist")

    def mirar(self, tipo, ident):
        pagina = self._download_webpage(f"https://open.spotify.com/embed/{tipo}/{ident}", ident, expected_status=404)
        props = self._search_nextjs_data(pagina, ident)["props"]["pageProps"]
        if props.get("status") == 404:
            raise ExtractorError("Eso no existe en Spotify, o es una lista privada.", expected=True)
        return props["state"]["data"]["entity"]

    @staticmethod
    def caratula(cosa):
        """La más grande del disco. Las listas no la traen por canción."""
        fotos = (cosa.get("visualIdentity") or {}).get("image") or []
        return max(fotos, key=lambda f: f.get("maxWidth") or 0)["url"] if fotos else None

    @staticmethod
    def leer(c, disco, n):
        titulo = (c.get("title") or c.get("name") or "").replace("\xa0", " ").strip()
        artistas = [a["name"] for a in c.get("artists") or []] or re.split(r",\s+", (c.get("subtitle") or "").replace("\xa0", " "))
        artistas = [a.strip() for a in artistas if a.strip()]
        if not titulo or not artistas:
            return None
        return {"id": c["uri"].rsplit(":", 1)[-1], "titulo": titulo, "artistas": artistas, "duracion": (c.get("duration") or 0) / 1000,
                "disco": disco and (disco.get("name") or disco.get("title")), "n": n if disco else None,
                "foto": AtomicSpotifyIE.caratula(disco or c)}

    @staticmethod
    def titulo(c):
        return f"{', '.join(c['artistas'][:3])} - {limpio(c['titulo'])}"

    def buscar(self, canciones):
        aparte, fallos = threading.local(), []

        def una(c):
            if len(fallos) > 5:  # YouTube no quiere: no insistir
                return None
            if not hasattr(aparte, "ydl"):  # cada hilo con el suyo
                aparte.ydl = yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noprogress": True, "extract_flat": True,
                                               "socket_timeout": self.get_param("socket_timeout"), "proxy": self.get_param("proxy")})
            try:
                r = aparte.ydl.extract_info(f"ytsearch8:{' '.join(c['artistas'][:2])} {limpio(c['titulo'])}", download=False)
            except Exception as e:
                fallos.append(e)
                return None
            v, fiable = elegir(c, [v for v in r.get("entries") or [] if v and v.get("id")])
            return v and self.entrada(c, v, fiable)

        self.to_screen(f"Buscando {len(canciones)} canciones en YouTube")
        with ThreadPoolExecutor(min(A_LA_VEZ, len(canciones))) as hilos:
            hechas = list(hilos.map(una, canciones))
        if fallos and (len(fallos) > 5 or not any(hechas)):
            raise ExtractorError(str(getattr(fallos[0], "orig_msg", None) or fallos[0]), expected=True)
        return hechas

    def entrada(self, c, v, fiable):
        datos = {"v": v["id"], "t": c["titulo"], "a": "\n".join(c["artistas"])}
        if c["disco"]:
            datos.update(d=c["disco"], n=c["n"])
        if c["foto"]:
            datos["f"] = c["foto"]
        return self.url_result(
            f"https://open.spotify.com/track/{c['id']}#{urllib.parse.urlencode(datos)}", AtomicSpotifyIE, v["id"], self.titulo(c),
            channel=v.get("channel") or v.get("uploader"), duration=v.get("duration"), view_count=v.get("view_count"),
            thumbnails=[{"url": f"https://i.ytimg.com/vi/{v['id']}/mqdefault.jpg"}], duda=None if fiable else v.get("title"))

    def en_youtube(self, url, e):
        """El vídeo de YouTube, con el título y el artista de Spotify."""
        c = {"titulo": e.get("t") or "", "artistas": [a for a in e.get("a", "").split("\n") if a]}
        suyo = {"webpage_url": url}
        if c["titulo"] and c["artistas"]:
            suyo.update(title=self.titulo(c), track=c["titulo"], artists=c["artistas"])
        if e.get("d"):
            suyo.update(album=e["d"], track_number=int(e["n"]) if e.get("n", "").isdigit() else None)
        foto = e.get("f")
        if not foto and not self.solo_mirar():  # viene de una lista: se mira al bajarla
            try:
                foto = self.caratula(self.mirar("track", self._match_valid_url(url)["id"]))
            except Exception as x:
                self.report_warning(f"sin la carátula de Spotify: {x}")
        if re.fullmatch(r"https://[\w.-]+\.(spotifycdn\.com|scdn\.co)/image/\w+", foto or ""):
            suyo["thumbnails"] = [  # se usa la última que se deje bajar
                {"url": f"https://i.ytimg.com/vi/{e['v']}/hqdefault.jpg", "preference": 0}, {"url": foto, "preference": 1}]
        return self.url_result(f"https://www.youtube.com/watch?v={e['v']}", "Youtube", e["v"], url_transparent=True, **suyo)
