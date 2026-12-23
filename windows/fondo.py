"""Segundo plano en Windows: atajo de teclado global, icono junto al reloj y arranque con el ordenador."""
import ctypes
import sys
import threading
import winreg
from ctypes import wintypes as w
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NOMBRE = "Atomic Download"  # el mismo valor que borra el desinstalador (instalador.iss)


class Atajo:
    """Ctrl+Alt+D en cualquier programa. Windows lo avisa por la cola de mensajes del hilo que lo pide."""

    def __init__(self, al_pulsar):
        self.al_pulsar, self.hilo, self.numero = al_pulsar, None, None

    def poner(self):
        if self.hilo:
            return True
        listo, bien = threading.Event(), []

        def escuchar():
            user = ctypes.windll.user32
            self.numero = ctypes.windll.kernel32.GetCurrentThreadId()
            bien.append(bool(user.RegisterHotKey(None, 1, 0x0001 | 0x0002 | 0x4000, ord("D"))))  # Alt, Ctrl, sin repetir
            listo.set()
            if not bien[0]:
                return
            m = w.MSG()
            while user.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
                if m.message == 0x0312:  # WM_HOTKEY
                    threading.Thread(target=self.al_pulsar, daemon=True).start()
            user.UnregisterHotKey(None, 1)

        hilo = threading.Thread(target=escuchar, daemon=True)
        hilo.start()
        listo.wait()
        self.hilo = hilo if bien[0] else None
        return bien[0]

    def quitar(self):
        if self.hilo:
            ctypes.windll.user32.PostThreadMessageW(self.numero, 0x0012, 0, 0)  # WM_QUIT
            self.hilo.join(3)
            self.hilo = None


class Icono:
    """El icono junto al reloj. Todo tiene que ir por el hilo de la ventana: «hacer» se encarga."""

    def __init__(self, hacer, mostrar, salir):
        self.hacer, self.mostrar, self.salir, self.icono = hacer, mostrar, salir, None

    def poner(self):
        def crear():
            from System.Drawing import Icon
            from System.Windows.Forms import ContextMenuStrip, MouseButtons, NotifyIcon
            if self.icono:
                return
            menu = ContextMenuStrip()
            menu.Items.Add("Abrir").Click += lambda *_: self.mostrar()
            menu.Items.Add("Salir").Click += lambda *_: self.salir()
            i = NotifyIcon()
            i.Icon, i.Text, i.ContextMenuStrip = Icon(str(AQUI / "icono.ico")), "Atomic Download / Ctrl+Alt+D", menu
            i.MouseClick += lambda _, e: self.mostrar() if e.Button == MouseButtons.Left else None
            i.BalloonTipClicked += lambda *_: self.mostrar()
            i.Visible = True
            self.icono = i
        self.hacer(crear)

    def quitar(self):
        def borrar():
            if self.icono:
                self.icono.Visible = False
                self.icono.Dispose()
                self.icono = None
        self.hacer(borrar)

    def avisar(self, titulo, texto):
        def globo():
            if self.icono:
                self.icono.BalloonTipTitle, self.icono.BalloonTipText = titulo[:60], texto[:250] or " "
                self.icono.ShowBalloonTip(5000)
        self.hacer(globo)


def arrancar_con_windows(si):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as k:
        if si:
            winreg.SetValueEx(k, NOMBRE, 0, winreg.REG_SZ, f'"{sys.executable}" -I "{AQUI / "escritorio.py"}" --fondo')
        else:
            try:
                winreg.DeleteValue(k, NOMBRE)
            except FileNotFoundError:
                pass
