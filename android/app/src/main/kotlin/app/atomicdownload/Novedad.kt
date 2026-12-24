package app.atomicdownload

import android.os.Build
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** Mira en GitHub si hay una versión más nueva. Con el repo en privado GitHub no lo enseña, y no avisa. */
object Novedad {
    const val WEB = "https://github.com/"

    /** estricto: si no se puede mirar, lo dice en vez de callarse. */
    fun buscar(estricto: Boolean = false): JSONObject? {
        if (BuildConfig.REPOSITORIO.isEmpty()) return null
        val c = URL("https://api.github.com/repos/${BuildConfig.REPOSITORIO}/releases/latest").openConnection() as HttpURLConnection
        val ultima = try {
            c.connectTimeout = 10_000
            c.readTimeout = 10_000
            c.setRequestProperty("Accept", "application/vnd.github+json")
            if (c.responseCode != 200) throw java.io.IOException("GitHub contesta ${c.responseCode}")
            JSONObject(c.inputStream.bufferedReader().readText())
        } catch (e: java.io.IOException) {
            if (estricto) throw ErrorUsuario("No he podido mirarlo. ¿Tienes internet?")
            return null  // sin red: otra vez será
        } finally {
            c.disconnect()
        }
        val version = ultima.getString("tag_name").removePrefix("v")
        if (!esMasNueva(version, BuildConfig.VERSION_NAME)) return null
        val adjuntos = ultima.getJSONArray("assets")
        val apk = (0 until adjuntos.length()).map { adjuntos.getJSONObject(it) }
            .firstOrNull { it.getString("name").endsWith("${Build.SUPPORTED_ABIS[0]}.apk") } ?: return null
        return JSONObject().put("version", version).put("url", apk.getString("browser_download_url"))
    }

    fun esMasNueva(a: String, b: String): Boolean {
        fun n(v: String) = v.split('.').map { it.toIntOrNull() ?: 0 }
        val x = n(a)
        val y = n(b)
        for (i in 0 until maxOf(x.size, y.size)) {
            val d = x.getOrElse(i) { 0 } - y.getOrElse(i) { 0 }
            if (d != 0) return d > 0
        }
        return false
    }
}
