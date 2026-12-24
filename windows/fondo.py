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
    """Unas teclas que valen en cualquier programa. Windows lo avisa por la cola de mensajes del hilo que lo pide."""

    def __init__(self, al_pulsar):
        self.al_pulsar, self.hilo, self.numero, self.teclas = al_pulsar, None, None, None

    def cambiar(self, teclas):
        """Pone estas teclas. Si las tiene otro programa, se quedan las que hubiera y devuelve False."""
        if self.hilo and teclas == self.teclas:
            return True
        antes = self.teclas if self.hilo else None
        self.quitar()
        if self.poner(teclas):
            return True
        if antes:
            self.poner(antes)
        return False

    def poner(self, teclas):
        *modos, tecla = teclas.split("+")
        modo = 0x4000 | sum({"Alt": 1, "Ctrl": 2, "Mayús": 4}[m] for m in modos)  # 0x4000: sin repetir
        codigo = ord(tecla) if len(tecla) == 1 else 0x6F + int(tecla[1:])  # F1 es 0x70
        listo, bien = threading.Event(), []

        def escuchar():
            user = ctypes.windll.user32
            self.numero = ctypes.windll.kernel32.GetCurrentThreadId()
            bien.append(bool(user.RegisterHotKey(None, 1, modo, codigo)))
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
        self.hilo, self.teclas = (hilo, teclas) if bien[0] else (None, None)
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

    def poner(self, teclas):
        def crear():
            from System.Drawing import Icon
            from System.Windows.Forms import ContextMenuStrip, MouseButtons, NotifyIcon
            if self.icono:
                self.icono.Text = f"Atomic Download / {teclas}"
                return
            menu = ContextMenuStrip()
            menu.Items.Add("Abrir").Click += lambda *_: self.mostrar()
            menu.Items.Add("Salir").Click += lambda *_: self.salir()
            i = NotifyIcon()
            i.Icon, i.Text, i.ContextMenuStrip = Icon(str(AQUI / "icono.ico")), f"Atomic Download / {teclas}", menu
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
        """Sin el atajo no hay icono: se pone uno el rato del aviso."""
        def globo():
            from System.Drawing import Icon
            from System.Windows.Forms import NotifyIcon
            i = self.icono
            if not i:
                i = NotifyIcon()
                i.Icon, i.Text = Icon(str(AQUI / "icono.ico")), NOMBRE
                i.BalloonTipClicked += lambda *_: self.mostrar()
                i.Visible = True
                fin = threading.Timer(12, lambda: self.hacer(i.Dispose))
                fin.daemon = True
                fin.start()
            i.BalloonTipTitle, i.BalloonTipText = titulo[:60], texto[:250] or " "
            i.ShowBalloonTip(5000)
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
