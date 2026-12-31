"""Arranque de la versión instalada: la app en su propia ventana, sin consola.

Se cierra sola al cerrar la ventana (si hay descargas en marcha, espera a que acaben). Con el atajo de teclado activado
se queda en segundo plano: cerrar la ventana solo la esconde, y arranca con Windows (--fondo, sin enseñar la ventana).
yt-dlp se actualiza en segundo plano en una carpeta aparte y se estrena en el siguiente arranque.
"""
import ctypes
import json
import os
import re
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
ID = "AtomicDownload.App"  # el mismo que en los accesos directos (instalador.iss): así se puede anclar a la barra de tareas
TITULO = "Atomic Download"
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


class Puente:
    """Lo que la página puede pedirle a la ventana. Con guion bajo, lo que pywebview no debe enseñarle."""

    _ventana = None

    def portapapeles(self):
        import portapapeles
        return portapapeles.leer()

    def elegirCarpeta(self, actual):
        import webview
        elegida = self._ventana.create_file_dialog(webview.FileDialog.FOLDER, directory=actual)
        return elegida[0] if elegida else None


def ventana_abierta():
    """La ventana que ya haya, aunque sea de otra copia. Se mira la clase: una carpeta puede llamarse igual."""
    from ctypes import wintypes as w
    user, halladas = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def mirar(h, _):
        titulo, clase = ctypes.create_unicode_buffer(99), ctypes.create_unicode_buffer(99)
        user.GetWindowTextW(w.HWND(h), titulo, 99)
        user.GetClassNameW(w.HWND(h), clase, 99)
        if titulo.value == TITULO and clase.value.startswith("WindowsForms10.") and user.IsWindowVisible(w.HWND(h)):
            halladas.append(h)
        return True

    user.EnumWindows(mirar, 0)
    return halladas[0] if halladas else None


def traer_delante(h):
    from ctypes import wintypes as w
    user = ctypes.windll.user32
    if user.IsIconic(w.HWND(h)):
        user.ShowWindow(w.HWND(h), 9)  # SW_RESTORE
    user.SetForegroundWindow(w.HWND(h))


def en_la_ventana(ventana, hacer):
    """Ejecuta algo en el hilo de la ventana. Son retoques: si fallan, se sigue sin ellos."""
    try:
        for _ in range(300):  # recién abierta puede no existir aún
            if ventana.native and ventana.native.IsHandleCreated:
                break
            time.sleep(0.1)
        from System import Action
        ventana.native.Invoke(Action(hacer))
    except Exception as e:
        print(f"Ventana sin retocar: {e}", flush=True)


def titulo_negro(ventana):
    h = ctypes.c_void_p(ventana.native.Handle.ToInt64())
    for atributo, valor in ((20, 1), (35, 0x000000), (36, 0xEDEDED)):  # lo que no conozca Windows 10 lo ignora
        ctypes.windll.dwmapi.DwmSetWindowAttribute(h, atributo, ctypes.byref(ctypes.c_int(valor)), 4)


def clic_derecho(ventana):
    ventana.native.browser.webview.CoreWebView2.Settings.AreDefaultContextMenusEnabled = True


def apagando():
    return os.name == "nt" and ctypes.windll.user32.GetSystemMetrics(0x2000)  # Windows se está cerrando


def mantener_al_dia(actualizador, escritorio, atomic):
    """Busca versión nueva al abrir y cada 6 horas. Escondida y sin descargas, la instala y vuelve a su sitio."""
    faltan = 0  # minutos
    while True:
        if faltan <= 0:
            faltan = 360
            try:
                actualizador.preparar()
            except (OSError, ValueError) as e:
                print(f"Sin poder mirar si hay versión nueva: {e}", flush=True)
                faltan = 10  # recién encendido puede no haber internet aún
        time.sleep(60)
        faltan -= 1
        try:
            if escritorio.escondida() and not atomic.hay_activos() and not apagando():
                actualizador.instalar_sola(reabrir=True)
        except Exception:
            traceback.print_exc()


class Escritorio:
    """La ventana y lo que la rodea: esconderse, el atajo y los avisos. Solo en la copia que lleva el servidor."""

    PEGAR = "Ctrl+V"

    def __init__(self, atomic):
        self.atomic, self.ventana, self.fondo, self.saliendo = atomic, None, False, False
        self.empezada = threading.Event()  # ya tiene ventana, o se sabe que no la habrá

    def preparar(self, ventana):
        import fondo
        self.ventana = ventana
        self.atajo = fondo.Atajo(self.bajar_copiado)
        self.icono = fondo.Icono(lambda f: en_la_ventana(ventana, f), self.mostrar, self.salir)
        self.arranque = fondo.arrancar_con_windows
        ventana.events.closing += self.al_cerrar
        self.atomic.poner_atajo, self.atomic.al_acabar = self.poner_atajo, self.avisar_fin
        self.empezada.set()

    def al_empezar(self):
        """Lo llama pywebview al arrancar. Con el atajo quitado también, para que no quede el arranque con Windows."""
        with self.atomic.cerrojo:  # que no se cruce con un cambio en Ajustes
            a = self.atomic.leer_ajustes()
            bien = self.poner_atajo(a["atajo"], a["teclas"])
        if not bien:
            print(f"{a['teclas']} lo tiene otro programa", flush=True)

    def poner_atajo(self, si, teclas):
        if si and not self.atajo.cambiar(teclas):
            return False
        self.fondo = si
        self.arranque(si)
        if si:
            self.icono.poner(teclas)
        else:
            self.atajo.quitar()
            self.icono.quitar()
        return True

    def al_cerrar(self):
        if self.saliendo or apagando() or not self.fondo:
            return True
        # después de contestar: el hilo de la ventana está esperando esta respuesta
        threading.Timer(0.05, lambda: en_la_ventana(self.ventana, self.ventana.native.Hide)).start()
        return False

    def escondida(self):
        nativa = self.fondo and self.ventana and self.ventana.native
        return bool(nativa and nativa.IsHandleCreated
                    and not ctypes.windll.user32.IsWindowVisible(ctypes.c_void_p(nativa.Handle.ToInt64())))

    def mostrar(self):
        self.empezada.wait(20)  # el servidor contesta antes de que haya ventana: si no, se abriría otra copia
        if not self.ventana:
            return False

        def delante():
            self.ventana.native.Show()
            self.ventana.native.Activate()
            traer_delante(self.ventana.native.Handle.ToInt64())

        en_la_ventana(self.ventana, delante)
        return True

    def salir(self):
        self.saliendo = True
        self.icono.quitar()
        threading.Timer(0.05, lambda: en_la_ventana(self.ventana, self.ventana.native.Close)).start()

    def bajar_copiado(self):
        import portapapeles
        a = self.atomic
        try:
            urls = list(dict.fromkeys(u for u in re.findall(r"https?://\S+", portapapeles.leer() or "")
                                      if "tiktok.com/tiktoklite" not in u))[:a.MAX_ENLACES]
            print(f"Atajo: {len(urls)} enlaces", flush=True)
            if not urls:
                return self.icono.avisar("No hay ningún enlace copiado", f"Copia el enlace del vídeo y pulsa otra vez {self.atajo.teclas}.")
            tanda, calidad = a.uuid.uuid4().hex, a.leer_ajustes()["calidadAtajo"]
            for u in urls:
                a.encolar(u, "audio" if a.es_spotify(u) else calidad, None, titulo=u[:300], rapida=True, tanda=tanda, atajo=True)
            self.icono.avisar("Bajando" if len(urls) == 1 else f"Bajando {len(urls)}", "Te aviso cuando esté.")
        except Exception:
            traceback.print_exc()
            self.icono.avisar("No he podido bajarlo", "Abre la app y prueba desde ahí.")

    def delante(self):
        nativa = self.ventana and self.ventana.native
        return bool(nativa and nativa.IsHandleCreated
                    and ctypes.windll.user32.GetForegroundWindow() == nativa.Handle.ToInt64())

    def avisar_fin(self, trabajo):
        """Al acabar algo, si no lo estás viendo ya en la ventana. Lo del atajo se avisa siempre."""
        a = self.atomic
        if not trabajo.get("atajo") and self.delante():
            return
        with a.cerrojo:
            tanda = [t for t in a.trabajos.values() if t is trabajo or (trabajo.get("tanda") and t.get("tanda") == trabajo["tanda"])]
        if any(t["estado"] in a.ACTIVOS for t in tanda) or trabajo.get("avisado"):
            return  # cuando acabe el último
        for t in tanda:
            t["avisado"] = True
        mal = [t for t in tanda if t["estado"] == "error"]
        pegar = f" Ya puedes pegarlo con {self.PEGAR}." if any(t.get("copiado") for t in tanda) else ""
        if len(tanda) == 1:
            self.icono.avisar("No se ha podido bajar" if mal else "Listo", mal[0]["error"] if mal else tanda[0]["titulo"] + "." + pegar)
        else:
            self.icono.avisar(f"Listos {len(tanda) - len(mal)} de {len(tanda)}", (f"Han fallado {len(mal)}." if mal else "") + pegar)


def ventana_propia(url, escritorio=None, escondida=False):
    """Enseña la app en una ventana normal de Windows hasta que se cierre. False si aquí no se puede."""
    try:
        ancho, alto = (ctypes.windll.user32.GetSystemMetrics(n) for n in (0, 1))
        w, h = min(1100, ancho - 40), min(860, alto - 80)
        import webview
        from webview.platforms import winforms
        if not winforms._is_chromium():
            raise RuntimeError("falta WebView2")
        puente = Puente()
        ventana = webview.create_window(TITULO, url, js_api=puente, hidden=escondida, width=w, height=h,
                                        x=(ancho - w) // 2, y=max(0, (alto - 48 - h) // 2), min_size=(380, 480),
                                        background_color="#000000", text_select=True)
        puente._ventana = ventana
        if escritorio:
            escritorio.preparar(ventana)
        ventana.events.shown += lambda: en_la_ventana(ventana, lambda: titulo_negro(ventana))
        ventana.events.loaded += lambda: en_la_ventana(ventana, lambda: clic_derecho(ventana))
        webview.start(escritorio and escritorio.al_empezar, gui="edgechromium", private_mode=False, storage_path=str(DATOS / "ventana"))
        return True
    except Exception as e:
        print(f"Sin ventana propia, uso el navegador: {e}", flush=True)
        return False


def abrir_ventana(url, escritorio=None, escondida=False):
    """True si ha sido una ventana propia y ya se ha cerrado."""
    if os.environ.get("ATOMIC_DOWNLOAD_SIN_VENTANA"):
        return False
    if os.name == "nt":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ID)
        if ventana_propia(url, escritorio, escondida):
            return True
    abrir_navegador(url)
    return False


def abrir_navegador(url):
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


def pedir_que_se_muestre(puerto):
    """La app ya está en marcha, quizá escondida: que saque ella su ventana."""
    if os.name == "nt":
        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # si no, Windows no le deja ponerse delante
    try:
        abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
        with abrir(urllib.request.Request(f"http://127.0.0.1:{puerto}/api/mostrar", data=b"{}",
                                          headers={"Content-Type": "application/json"}), timeout=25) as r:
            return json.load(r)["hecho"]
    except (OSError, ValueError):
        return False


def main(en_fondo=False):
    elegir_motor()
    sys.path.insert(1, str(AQUI))
    import app as atomic
    import novedad

    if en_fondo and not atomic.guardados().get("atajo"):
        return
    escritorio = Escritorio(atomic)
    actualizador = novedad.Actualizador(DATOS / "actualizacion")

    @atomic.app.post("/api/mostrar")
    def mostrar():
        atomic.request.get_json()
        if not atomic.es_local():
            atomic.abort(403)
        return atomic.jsonify(hecho=escritorio.mostrar())

    @atomic.app.get("/api/novedad")
    def hay_novedad():
        nueva = novedad.buscar() if atomic.es_local() else None
        sola = nueva and actualizador.intentos(nueva["version"]) < actualizador.INTENTOS
        return atomic.jsonify(nueva and {"version": nueva["version"], "sola": sola})

    @atomic.app.post("/api/novedad/buscar")
    def buscar_novedad():
        """El botón de Ajustes: mira ahora mismo, dice si no ha podido y la va bajando."""
        atomic.request.get_json()
        if not atomic.es_local():
            atomic.abort(403)
        try:
            nueva = novedad.buscar(estricto=True)
        except (OSError, ValueError) as e:
            raise atomic.ErrorUsuario("No he podido mirarlo. ¿Tienes internet?") from e

        def bajar():
            try:
                actualizador.preparar()
            except (OSError, ValueError) as e:
                print(f"Sin poder bajar la versión nueva: {e}", flush=True)

        if nueva:
            threading.Thread(target=bajar, daemon=True).start()
        sola = nueva and actualizador.intentos(nueva["version"]) < actualizador.INTENTOS
        return atomic.jsonify(nueva and {"version": nueva["version"], "sola": sola})

    @atomic.app.post("/api/novedad")
    def actualizar():
        atomic.request.get_json()
        if not atomic.es_local():
            atomic.abort(403)
        nueva = novedad.buscar()
        if not nueva:
            raise atomic.ErrorUsuario("Ya tienes la última versión.")
        try:
            actualizador.abrir(nueva)
        except (OSError, ValueError) as e:
            print(f"No se ha podido actualizar: {e}", flush=True)
            raise atomic.ErrorUsuario("No he podido bajar la versión nueva. Prueba más tarde.")
        return "", 204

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
            if en_fondo or pedir_que_se_muestre(puerto):
                return
            abierta = os.name == "nt" and ventana_abierta()
            if abierta:
                return traer_delante(abierta)
            return abrir_ventana(f"http://localhost:{puerto}")  # se cerró con descargas a medias: la misma, otra vez a la vista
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
    threading.Thread(target=mantener_al_dia, args=(actualizador, escritorio, atomic), daemon=True).start()
    print(f"En marcha en el puerto {puerto}", flush=True)
    if abrir_ventana(f"http://localhost:{puerto}", escritorio, en_fondo):
        vida["quedan"] = 0
    escritorio.ventana = atomic.poner_atajo = atomic.al_acabar = None  # cerrada, o abierta en el navegador
    escritorio.empezada.set()
    while vida["quedan"] > 0 or atomic.hay_activos():
        time.sleep(LATIDO)
        vida["quedan"] -= 1
    atomic.terminar()
    print("Cerrada", flush=True)
    if not apagando():
        actualizador.instalar_sola(reabrir=False)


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
        main("--fondo" in sys.argv)
    except Exception:
        traceback.print_exc()
        if os.name == "nt" and not os.environ.get("ATOMIC_DOWNLOAD_SIN_VENTANA"):
            ctypes.windll.user32.MessageBoxW(None, f"No he podido arrancar.\n\nEl detalle está en:\n{registro}",
                                             "Atomic Download", 0x10)
        sys.exit(1)
