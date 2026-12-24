package app.atomicdownload

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.DownloadManager
import android.content.ActivityNotFoundException
import android.content.ClipboardManager
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.provider.DocumentsContract
import android.util.Log
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Toast
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.IOException
import java.util.concurrent.Executors

class MainActivity : Activity() {
    private lateinit var web: WebView
    private val hilos = Executors.newCachedThreadPool()
    @Volatile private var compartido: String? = null
    @Volatile private var ultimaCopia = -1L

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(estado: Bundle?) {
        super.onCreate(estado)
        if (estado == null) compartido = textoCompartido(intent)
        web = WebView(this).apply {
            setBackgroundColor(0xFF000000.toInt())
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true  // qué novedades has visto ya
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.textZoom = 100
            webViewClient = Cliente()
            addJavascriptInterface(Puente(), "Nativo")
            loadUrl("$ORIGEN/")
        }
        setContentView(web)
        if (estado == null) pedirPermisoAvisos()
    }

    override fun onStart() {
        super.onStart()
        Avisos.appDelante = true
    }

    override fun onStop() {
        Avisos.appDelante = false
        super.onStop()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        val texto = textoCompartido(intent) ?: return
        web.evaluateJavascript("recibir(${JSONObject.quote(texto)})", null)
    }

    // Android solo deja leer el portapapeles con la app delante
    override fun onWindowFocusChanged(delante: Boolean) {
        super.onWindowFocusChanged(delante)
        if (delante) web.evaluateJavascript("window.mirarPortapapeles && mirarPortapapeles()", null)
    }

    private fun textoCompartido(i: Intent?) =
        if (i?.action == Intent.ACTION_SEND) i.getStringExtra(Intent.EXTRA_TEXT) else null

    @Deprecated("Basta con mandar la app al fondo; las descargas siguen")
    override fun onBackPressed() {
        moveTaskToBack(true)
    }

    override fun onDestroy() {
        hilos.shutdown()
        web.destroy()
        super.onDestroy()
    }

    /** Sirve la interfaz desde el APK y no deja navegar a ningún otro sitio. */
    private inner class Cliente : WebViewClient() {
        override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest) = true

        override fun shouldInterceptRequest(v: WebView, r: WebResourceRequest): WebResourceResponse? {
            if (!r.url.toString().startsWith("$ORIGEN/")) return null  // miniaturas
            val ruta = r.url.path.orEmpty()
            val archivo = if (ruta == "/") "index.html" else ruta.removePrefix("/static/")
            val tipo = when (archivo.substringAfterLast('.')) {
                "html" -> "text/html"
                "css" -> "text/css"
                "js" -> "text/javascript"
                "svg" -> "image/svg+xml"
                "ttf" -> "font/ttf"
                else -> "application/octet-stream"
            }
            return try {
                WebResourceResponse(tipo, "utf-8", assets.open(archivo))
            } catch (e: IOException) {
                WebResourceResponse("text/plain", "utf-8", 404, "No existe", emptyMap(), ByteArrayInputStream(ByteArray(0)))
            }
        }
    }

    private inner class Puente {
        @JavascriptInterface
        fun pedir(n: Int, ruta: String, metodo: String, cuerpo: String?) {
            hilos.execute {
                val r = JSONObject()
                try {
                    r.put("datos", Motor.atender(ruta, metodo, cuerpo) ?: JSONObject.NULL)
                } catch (e: Exception) {
                    if (e !is ErrorUsuario) Log.e("Atomic Download", ruta, e)
                    r.put("sesion", (e as? ErrorUsuario)?.sesion ?: JSONObject.NULL)
                    r.put("detalle", (e as? ErrorUsuario)?.detalle ?: "${e.javaClass.simpleName}: ${e.message}")
                    r.put("error", (e as? ErrorUsuario)?.message ?: "Algo ha fallado.")
                }
                runOnUiThread { if (!isDestroyed) web.evaluateJavascript("responder($n, $r)", null) }
            }
        }

        @JavascriptInterface
        fun compartido(): String? = compartido.also { compartido = null }

        /** Lo copiado, si es nuevo desde la última vez (así Android no avisa a cada rato). */
        @JavascriptInterface
        fun portapapeles(): String? {
            val cb = getSystemService(ClipboardManager::class.java)
            val momento = cb.primaryClipDescription?.timestamp ?: return null
            if (momento == ultimaCopia) return null
            val texto = cb.primaryClip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.text ?: return null
            ultimaCopia = momento
            return texto.toString()
        }

        @JavascriptInterface
        fun iniciarSesion(sitio: String) = runOnUiThread {
            @Suppress("DEPRECATION")
            startActivityForResult(SesionActivity.intent(this@MainActivity, sitio), SESION)
        }

        /** Abre en el navegador la descarga de la versión nueva. */
        @JavascriptInterface
        fun actualizar(url: String) = runOnUiThread {
            if (url.startsWith(Novedad.WEB)) try {
                startActivity(Intent(Intent.ACTION_VIEW, android.net.Uri.parse(url)))
            } catch (e: ActivityNotFoundException) {
                Toast.makeText(this@MainActivity, "No tienes navegador", Toast.LENGTH_LONG).show()
            }
        }

        @JavascriptInterface
        fun compartir(id: String) = runOnUiThread {
            val uris = Motor.archivos(id)
            if (uris.isNotEmpty()) startActivity(Avisos.compartir(this@MainActivity, uris))
        }

        /** La carpeta de las descargas en la app de archivos; si el móvil no deja, Descargas. */
        @JavascriptInterface
        fun carpeta() = runOnUiThread {
            val uri = DocumentsContract.buildDocumentUri("com.android.externalstorage.documents", "primary:${Motor.CARPETA}")
            val intentos = listOf(
                Intent(Intent.ACTION_VIEW).setDataAndType(uri, DocumentsContract.Document.MIME_TYPE_DIR),
                Intent(DownloadManager.ACTION_VIEW_DOWNLOADS))
            val abierta = intentos.any {
                try { startActivity(it); true } catch (e: ActivityNotFoundException) { false } catch (e: SecurityException) { false }
            }
            if (!abierta) Toast.makeText(this@MainActivity, "Está en Descargas/Atomic Download", Toast.LENGTH_LONG).show()
        }

        @JavascriptInterface
        fun abrir(id: String, n: Int) = runOnUiThread {
            val uri = Motor.archivo(id, n) ?: return@runOnUiThread
            try {
                startActivity(Avisos.ver(this@MainActivity, uri))
            } catch (e: ActivityNotFoundException) {
                Toast.makeText(this@MainActivity, "No tienes ninguna app que abra esto", Toast.LENGTH_LONG).show()
            }
        }

        @JavascriptInterface
        fun conPlayer() = packageManager.getLaunchIntentForPackage(PLAYER) != null

        @JavascriptInterface
        fun enPlayer(id: String, n: Int) = runOnUiThread {
            val uri = Motor.archivo(id, n) ?: return@runOnUiThread
            try {
                startActivity(Avisos.ver(this@MainActivity, uri).setPackage(PLAYER))
            } catch (e: ActivityNotFoundException) {
                Toast.makeText(this@MainActivity, "No he podido abrir Atomic Player", Toast.LENGTH_LONG).show()
            }
        }
    }

    @Deprecated("Suficiente para una sola pantalla")
    override fun onActivityResult(peticion: Int, resultado: Int, datos: Intent?) {
        if (peticion == SESION) web.evaluateJavascript("sesionLista(${resultado == RESULT_OK})", null)
    }

    private fun pedirPermisoAvisos() {
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
    }

    companion object {
        private const val PLAYER = "app.atomicplayer"
        private const val SESION = 2
        private const val ORIGEN = "https://atomicdownload.invalid"
    }
}
