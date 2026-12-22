"""Copia archivos al portapapeles de Windows, como si los copiaras en el Explorador: en Discord basta con Ctrl+V."""
import ctypes
import struct
import sys
import threading
import time

DISPONIBLE = sys.platform == "win32"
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
