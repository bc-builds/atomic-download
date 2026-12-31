// El ejecutable de Atomic Download.app: el Python que lleva dentro, pero en nuestro proceso.
// Así macOS le pone nuestro nombre y nuestro icono, y no los de Python.
#include <Python.h>
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>

int main(int argc, char **argv) {
    char crudo[PATH_MAX], yo[PATH_MAX], raiz[PATH_MAX], ruta[PATH_MAX];
    uint32_t n = sizeof crudo;
    if (_NSGetExecutablePath(crudo, &n) || !realpath(crudo, yo)) return 1;
    snprintf(raiz, sizeof raiz, "%s/../Resources", dirname(yo));

    PyPreConfig antes;
    PyPreConfig_InitIsolatedConfig(&antes);
    antes.utf8_mode = 1;
    PyStatus s = Py_PreInitialize(&antes);
    if (PyStatus_Exception(s)) Py_ExitStatusException(s);

    PyConfig c;
    PyConfig_InitIsolatedConfig(&c);
    c.write_bytecode = 0;  // escribir dentro de la app rompería su firma
    char limpia[PATH_MAX];
    if (!realpath(raiz, limpia)) return 1;
    snprintf(ruta, sizeof ruta, "%s/python", limpia);
    PyConfig_SetBytesString(&c, &c.home, ruta);
    snprintf(ruta, sizeof ruta, "%s/python/bin/python3", limpia);
    PyConfig_SetBytesString(&c, &c.executable, ruta);
    snprintf(ruta, sizeof ruta, "%s/app/mac.py", limpia);
    PyConfig_SetBytesString(&c, &c.run_filename, ruta);
    c.parse_argv = 0;
    PyConfig_SetBytesArgv(&c, argc, argv);
    s = Py_InitializeFromConfig(&c);
    PyConfig_Clear(&c);
    if (PyStatus_Exception(s)) Py_ExitStatusException(s);
    return Py_RunMain();
}
