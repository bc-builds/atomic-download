"""Portapapeles de Windows y Mac: copia archivos como el Explorador o Finder (en Discord basta con pegar) y lee texto."""
import ctypes
import importlib.util
import struct
import sys
import threading
import time

MAC = sys.platform == "darwin" and importlib.util.find_spec("AppKit") is not None  # lo trae la versión instalada
DISPONIBLE = sys.platform == "win32" or MAC
_uno = threading.Lock()


def _paquete(rutas):
    """Estructura DROPFILES: cabecera de 20 bytes y las rutas en UTF-16, acabadas en doble cero."""
    return struct.pack("<IiiII", 20, 0, 0, 0, 1) + ("\0".join(rutas) + "\0\0").encode("utf-16-le")


def copiar(rutas):
    from ctypes import wintypes as w
    user, kernel = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    for f, vuelve, *args in (
            (user.CreateWindowExW, w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
             ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID),
            (user.DestroyWindow, w.BOOL, w.HWND), (user.OpenClipboard, w.BOOL, w.HWND), (user.EmptyClipboard, w.BOOL),
            (user.CloseClipboard, w.BOOL), (user.SetClipboardData, w.HANDLE, w.UINT, w.HANDLE),
            (kernel.GlobalAlloc, w.HGLOBAL, w.UINT, ctypes.c_size_t), (kernel.GlobalLock, w.LPVOID, w.HGLOBAL),
            (kernel.GlobalUnlock, w.BOOL, w.HGLOBAL), (kernel.GlobalFree, w.HGLOBAL, w.HGLOBAL)):
        f.restype, f.argtypes = vuelve, args
    datos = _paquete(rutas)
    with _uno:
        ventana = user.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)  # el portapapeles pide un dueño
        try:
            for _ in range(20):  # otro programa puede tenerlo cogido un instante
                if user.OpenClipboard(ventana):
                    break
                time.sleep(0.05)
            else:
                raise OSError("el portapapeles está ocupado")
            try:
                bloque = kernel.GlobalAlloc(0x0002, len(datos))  # GMEM_MOVEABLE
                if not bloque:
                    raise MemoryError
                ctypes.memmove(kernel.GlobalLock(bloque), datos, len(datos))
                kernel.GlobalUnlock(bloque)
                user.EmptyClipboard()
                if not user.SetClipboardData(15, bloque):  # CF_HDROP; si va bien, el bloque ya es de Windows
                    error = ctypes.get_last_error()
                    kernel.GlobalFree(bloque)
                    raise OSError(f"SetClipboardData: {error}")
            finally:
                user.CloseClipboard()
        finally:
            if ventana:
                user.DestroyWindow(ventana)


def leer():
    """El texto copiado, o None. La ventana propia lo usa para pegar el enlace sin pedir permiso."""
    from ctypes import wintypes as w
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user.OpenClipboard.argtypes = [w.HWND]
    user.GetClipboardData.restype, user.GetClipboardData.argtypes = w.HANDLE, [w.UINT]
    kernel.GlobalLock.restype, kernel.GlobalLock.argtypes = w.LPVOID, [w.HGLOBAL]
    kernel.GlobalUnlock.argtypes = [w.HGLOBAL]
    with _uno:
        if not user.OpenClipboard(None):
            return None
        try:
            bloque = user.GetClipboardData(13)  # CF_UNICODETEXT
            sitio = bloque and kernel.GlobalLock(bloque)
            if not sitio:
                return None
            try:
                return ctypes.wstring_at(sitio)[:100_000]
            finally:
                kernel.GlobalUnlock(bloque)
        finally:
            user.CloseClipboard()


def a_la_papelera(rutas):
    from ctypes import wintypes as w

    class Operacion(ctypes.Structure):
        _fields_ = [("hwnd", w.HWND), ("que", w.UINT), ("de", w.LPCWSTR), ("a", w.LPCWSTR), ("opciones", w.WORD),
                    ("abortado", w.BOOL), ("nombres", w.LPVOID), ("titulo", w.LPCWSTR)]

    if not rutas:
        return
    lista = ctypes.create_unicode_buffer("\0".join(rutas) + "\0")  # acaba en doble cero
    # borrar; con papelera, sin preguntar, sin ventanas y sin avisos de error
    op = Operacion(None, 3, ctypes.cast(lista, w.LPCWSTR), None, 0x0040 | 0x0010 | 0x0004 | 0x0400, False, None, None)
    error = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if error or op.abortado:
        raise OSError(f"SHFileOperation: {error}")


if MAC:
    def copiar(rutas):  # noqa: F811
        from AppKit import NSURL, NSPasteboard
        with _uno:
            p = NSPasteboard.generalPasteboard()
            p.clearContents()
            if not p.writeObjects_([NSURL.fileURLWithPath_(r) for r in rutas]):
                raise OSError("el portapapeles no lo acepta")

    def leer():  # noqa: F811
        from AppKit import NSPasteboard, NSPasteboardTypeString
        with _uno:
            texto = NSPasteboard.generalPasteboard().stringForType_(NSPasteboardTypeString)
        return str(texto)[:100_000] if texto else None

    def a_la_papelera(rutas):  # noqa: F811
        from AppKit import NSURL, NSFileManager
        for r in rutas:
            bien, _, error = NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(NSURL.fileURLWithPath_(r), None, None)
            if not bien:
                raise OSError(str(error))
