"""Arranque de la versión de Mac. Es la de Windows (escritorio.py) con lo que cambia aquí: la ventana, los avisos y actualizarse.

Sin atajo de teclado ni segundo plano. Al cerrar con descargas en marcha se va al Dock y avisa; si se cierra otra vez, las corta.
"""
import os
import subprocess
import sys
import threading
import traceback
from pathlib import Path

DATOS = Path.home() / "Library" / "Application Support" / "Atomic Download"
os.environ.setdefault("ATOMIC_DOWNLOAD_DATOS", str(DATOS))
DATOS = Path(os.environ["ATOMIC_DOWNLOAD_DATOS"])
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import certifi  # noqa: E402

os.environ.setdefault("SSL_CERT_FILE", certifi.where())

import escritorio  # noqa: E402
import novedad  # noqa: E402

APP = AQUI.parents[2]  # Atomic Download.app/Contents/Resources/app
actualizador = None


def en_su_sitio():
    """Abierta desde el .dmg (o desde Descargas, que macOS la mueve a escondidas) no se puede actualizar."""
    return APP.suffix == ".app" and not str(APP).startswith("/Volumes/") and "/AppTranslocation/" not in str(APP) \
        and os.access(APP.parent, os.W_OK)


def avisar(titulo, texto):
    subprocess.Popen(["osascript", "-e", "on run a", "-e", "display notification (item 2 of a) with title (item 1 of a)", "-e", "end run",
                      titulo, texto], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Actualizador(novedad.Actualizador):
    def __init__(self, carpeta):
        global actualizador
        super().__init__(carpeta)
        actualizador, self.cerrar = self, None

    def lanzar(self, dmg, reabrir):
        if not en_su_sitio():
            raise OSError(f"no se puede actualizar desde {APP}")
        with open(DATOS / "instalar.txt", "w") as f:
            subprocess.Popen(["/bin/bash", str(AQUI / "instalar.sh"), str(os.getpid()), str(dmg), str(APP), str(int(reabrir))],
                             cwd="/", start_new_session=True, stdin=subprocess.DEVNULL, stdout=f, stderr=f)

    def abrir(self, nueva):
        dmg = self.bajar(nueva)
        if en_su_sitio() and self.intentos(nueva["version"]) < self.INTENTOS:
            self.apuntes.write_text(f"{nueva['version']} {self.intentos(nueva['version']) + 1}", encoding="utf-8")
            self.lanzar(dmg, True)
        else:  # a mano: arrastrarla otra vez
            subprocess.Popen(["open", str(dmg)])
        self.lista = None
        if self.cerrar:
            threading.Timer(0.5, self.cerrar).start()


class Escritorio(escritorio.Escritorio):
    PEGAR = "Cmd+V"

    def preparar(self, ventana):
        self.ventana, self.icono, self.avisada = ventana, self, False
        self.avisar = avisar
        ventana.events.closing += self.al_cerrar
        self.atomic.al_acabar = self.avisar_fin
        actualizador.cerrar = ventana.destroy
        self.empezada.set()

    def al_empezar(self):
        """Con Cmd+Q o al apagar, macOS corta el proceso sin volver a main(): lo que hay que guardar, antes."""
        from AppKit import NSApplicationWillTerminateNotification, NSNotificationCenter
        self.vigia = NSNotificationCenter.defaultCenter().addObserverForName_object_queue_usingBlock_(
            NSApplicationWillTerminateNotification, None, None, lambda _: self.despedida())

    def despedida(self):
        try:
            self.atomic.terminar()
            actualizador.instalar_sola(reabrir=False)
            print("Cerrada", flush=True)
        except Exception:
            traceback.print_exc()

    def al_cerrar(self):
        if not self.atomic.hay_activos() or self.avisada:
            return True
        self.avisada = True
        self.ventana.minimize()
        avisar("Sigo bajando", "Te aviso al acabar. Si la cierras otra vez, se corta.")
        return False

    def mostrar(self):
        self.empezada.wait(20)
        if not self.ventana:
            return False
        self.ventana.restore()
        self.ventana.show()
        return True

    def delante(self):
        from AppKit import NSApplication
        return bool(self.ventana and NSApplication.sharedApplication().isActive() and not self.ventana.native.isMiniaturized())

    def avisar_fin(self, trabajo):
        if not self.atomic.hay_activos():
            self.avisada = False
        super().avisar_fin(trabajo)


def retocar(ventana):
    from AppKit import NSAppearance, NSColor
    from PyObjCTools import AppHelper

    def negra():
        v = ventana.native
        v.setAppearance_(NSAppearance.appearanceNamed_("NSAppearanceNameDarkAqua"))
        v.setTitlebarAppearsTransparent_(True)
        v.setBackgroundColor_(NSColor.blackColor())

    AppHelper.callAfter(negra)


def abrir_ventana(url, suya=None, escondida=False):
    if os.environ.get("ATOMIC_DOWNLOAD_SIN_VENTANA"):
        return False
    try:
        import webview
        from AppKit import NSApplication, NSScreen
        hay = NSScreen.mainScreen().visibleFrame().size
        puente = escritorio.Puente()
        ventana = webview.create_window(escritorio.TITULO, url, js_api=puente, width=int(min(1100, hay.width - 40)),
                                        height=int(min(860, hay.height - 40)), min_size=(380, 480), background_color="#000000", text_select=True)
        puente._ventana = ventana
        if suya:
            suya.preparar(ventana)
        ventana.events.shown += lambda: retocar(ventana)
        webview.start(suya and suya.al_empezar, gui="cocoa", private_mode=False,
                      localization={"cocoa.menu.about": "Acerca de", "cocoa.menu.services": "Servicios", "cocoa.menu.view": "Visualización",
                                    "cocoa.menu.edit": "Edición", "cocoa.menu.hide": "Ocultar", "cocoa.menu.hideOthers": "Ocultar otros",
                                    "cocoa.menu.showAll": "Mostrar todo", "cocoa.menu.quit": "Salir de", "cocoa.menu.fullscreen": "Pantalla completa",
                                    "cocoa.menu.cut": "Cortar", "cocoa.menu.copy": "Copiar", "cocoa.menu.paste": "Pegar",
                                    "cocoa.menu.selectAll": "Seleccionar todo"})
    except Exception:
        traceback.print_exc()
        escritorio.webbrowser.open(url)
        return False
    NSApplication.sharedApplication().setActivationPolicy_(2)  # fuera del Dock mientras recoge
    if suya and suya.atomic.hay_activos():  # ya se avisó de que se cortaban
        suya.atomic.terminar()
        os._exit(0)
    return True


if __name__ == "__main__":
    DATOS.mkdir(parents=True, exist_ok=True)
    registro = DATOS / "registro.txt"
    modo = "w" if registro.exists() and registro.stat().st_size > 200_000 else "a"
    sys.stdout = sys.stderr = open(registro, modo, encoding="utf-8", errors="replace", buffering=1)
    novedad.Actualizador, escritorio.Escritorio, escritorio.abrir_ventana = Actualizador, Escritorio, abrir_ventana
    try:
        escritorio.main()
    except Exception:
        traceback.print_exc()
        subprocess.run(["osascript", "-e", "on run a", "-e", "display alert (item 1 of a) message (item 2 of a) as critical", "-e", "end run",
                        "No he podido arrancar", f"El detalle está en:\n{registro}"], capture_output=True)
        sys.exit(1)
