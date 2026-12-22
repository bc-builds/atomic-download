package app.atomicdownload

import android.content.Context
import android.net.Uri
import android.webkit.CookieManager
import android.webkit.WebStorage
import java.io.File
import java.util.UUID

/**
 * Webs en las que has iniciado sesión dentro de la app. Las cookies las guarda el WebView, en la zona
 * privada de la app; yt-dlp las recibe en un archivo temporal que se borra al terminar.
 */
object Sesiones {
    private val ENTRADAS = mapOf(
        "instagram.com" to "https://www.instagram.com/accounts/login/",
        "x.com" to "https://x.com/i/flow/login",
        "tiktok.com" to "https://www.tiktok.com/login",
        "facebook.com" to "https://m.facebook.com/login/",
    )
    private val ALIAS = mapOf("twitter.com" to "x.com", "t.co" to "x.com", "fb.watch" to "facebook.com",
        "fb.com" to "facebook.com", "youtu.be" to "youtube.com", "instagr.am" to "instagram.com")
    private val SEGUNDO_NIVEL = setOf("co", "com", "org", "net", "gob", "gov", "edu", "ac")

    private fun prefs(ctx: Context) = ctx.getSharedPreferences("sesiones", Context.MODE_PRIVATE)

    fun lista(ctx: Context): Set<String> = prefs(ctx).getStringSet("sitios", null).orEmpty().toSortedSet()

    fun anotar(ctx: Context, sitio: String) {
        CookieManager.getInstance().flush()
        prefs(ctx).edit().putStringSet("sitios", lista(ctx) + sitio).apply()
    }

    fun entrada(sitio: String) = ENTRADAS[sitio] ?: "https://$sitio/"

    /** www.instagram.com -> instagram.com, m.sitio.co.uk -> sitio.co.uk */
    fun sitioDe(url: String): String? {
        val partes = Uri.parse(url).host?.lowercase()?.split('.')?.filter { it.isNotEmpty() } ?: return null
        if (partes.size < 2 || partes.last().all(Char::isDigit)) return null
        val n = if (partes.size > 2 && partes.last().length == 2 && partes[partes.size - 2] in SEGUNDO_NIVEL) 3 else 2
        val base = partes.takeLast(n).joinToString(".")
        return ALIAS[base] ?: base
    }

    private fun direcciones(sitio: String) = listOf("https://$sitio/", "https://www.$sitio/", entrada(sitio)).distinct()

    private fun cookies(sitio: String): Map<String, String> {
        val cm = CookieManager.getInstance()
        return direcciones(sitio).flatMap { cm.getCookie(it).orEmpty().split("; ") }
            .filter { '=' in it }.associate { it.substringBefore('=') to it.substringAfter('=') }
    }

    /** Todas las sesiones en formato Netscape; yt-dlp solo manda a cada web las suyas. Null si no hay. */
    fun archivo(ctx: Context): File? {
        val lineas = lista(ctx).flatMap { sitio ->
            cookies(sitio).filter { (k, v) -> (k + v).none { it == '\t' || it == '\n' || it == '\r' } }
                .map { (k, v) -> ".$sitio\tTRUE\t/\tTRUE\t0\t$k\t$v" }
        }
        if (lineas.isEmpty()) return null
        return File(carpeta(ctx).apply { mkdirs() }, UUID.randomUUID().toString()).apply {
            writeText("# Netscape HTTP Cookie File\n" + lineas.joinToString("\n", postfix = "\n"))
        }
    }

    fun limpiar(ctx: Context) = carpeta(ctx).deleteRecursively()
    private fun carpeta(ctx: Context) = File(ctx.noBackupFilesDir, "cookies")

    fun cerrar(ctx: Context, sitio: String) {
        val quedan = lista(ctx) - sitio
        prefs(ctx).edit().putStringSet("sitios", quedan).apply()
        val cm = CookieManager.getInstance()
        if (quedan.isEmpty()) {
            cm.removeAllCookies(null)
            WebStorage.getInstance().deleteAllData()
        } else {
            for (nombre in cookies(sitio).keys) for (d in direcciones(sitio)) {
                cm.setCookie(d, "$nombre=; Max-Age=0; Path=/; Secure")
                cm.setCookie(d, "$nombre=; Max-Age=0; Path=/; Secure; Domain=.$sitio")
            }
            for (d in direcciones(sitio)) WebStorage.getInstance().deleteOrigin(Uri.parse(d).run { "$scheme://$host" })
        }
        cm.flush()
    }
}
