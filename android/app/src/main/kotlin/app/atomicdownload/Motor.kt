package app.atomicdownload

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import android.util.Log
import android.webkit.MimeTypeMap
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.UUID
import java.util.concurrent.Executors
import java.util.concurrent.locks.ReentrantReadWriteLock
import kotlin.concurrent.read
import kotlin.concurrent.thread
import kotlin.concurrent.write

class ErrorUsuario(mensaje: String) : Exception(mensaje)

class Trabajo(
    val url: String, val calidad: String, val titulo: String, val miniatura: String?, val lista: Boolean,
) {
    val id: String = UUID.randomUUID().toString().replace("-", "")
    @Volatile var estado = "en cola"
    @Volatile var fase: String? = null
    @Volatile var porcentaje: Double? = null
    @Volatile var velocidad: Double? = null
    @Volatile var restante: Double? = null
    @Volatile var error: String? = null
    @Volatile var cancelado = false
    @Volatile var archivos: List<Pair<String, Uri>> = emptyList()

    val activo get() = !cancelado && estado !in setOf("listo", "error")

    fun json() = JSONObject()
        .put("id", id).put("titulo", titulo).put("calidad", calidad).put("estado", estado)
        .put("miniatura", miniatura ?: JSONObject.NULL)
        .put("fase", fase ?: JSONObject.NULL)
        .put("porcentaje", porcentaje ?: JSONObject.NULL)
        .put("velocidad", velocidad ?: JSONObject.NULL)
        .put("restante", restante ?: JSONObject.NULL)
        .put("error", error ?: JSONObject.NULL)
        .put("archivos", JSONArray(archivos.map { it.first }))
}

/** Lo mismo que app.py, pero con el yt-dlp que va dentro del APK. */
object Motor {
    private const val TAG = "Atomic Download"
    const val CARPETA = "Download/Atomic Download"
    private const val MAX_LISTA = 50
    private val CALIDADES_LISTA = listOf(2160, 1440, 1080, 720, 480, 360)
    private const val PROGRESO = "download:@P|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|" +
        "%(progress.total_bytes_estimate)s|%(progress.fragment_index)s|%(progress.fragment_count)s|" +
        "%(progress.speed)s|%(progress.eta)s|%(info.vcodec)s"

    private lateinit var ctx: Context
    private val trabajos = LinkedHashMap<String, Trabajo>()
    private val pool = Executors.newFixedThreadPool(2)
    // escribir = instalar o actualizar yt-dlp; leer = usarlo
    private val cerrojo = ReentrantReadWriteLock()
    @Volatile private var fallo: String? = null

    fun preparar(contexto: Context) {
        ctx = contexto.applicationContext
        val listo = java.util.concurrent.CountDownLatch(1)
        thread(name = "preparar") {
            cerrojo.write {
                listo.countDown()
                try {
                    YoutubeDL.init(ctx)
                    FFmpeg.init(ctx)
                    temporal().deleteRecursively()  // restos de una vez anterior
                } catch (e: Exception) {
                    Log.e(TAG, "no arranca", e)
                    fallo = "No he podido preparar la app: ${e.message}"
                    return@thread
                }
                actualizar()
            }
        }
        listo.await()  // nadie usa yt-dlp antes de que esté instalado
    }

    /** Una vez al día. Las webs cambian a menudo y yt-dlp se arregla al momento. */
    private fun actualizar() {
        val prefs = ctx.getSharedPreferences("motor", Context.MODE_PRIVATE)
        if (System.currentTimeMillis() - prefs.getLong("actualizado", 0) < 24 * 3600_000L) return
        try {
            if (YoutubeDL.updateYoutubeDL(ctx) == YoutubeDL.UpdateStatus.DONE) {
                try {
                    YoutubeDL.execute(YoutubeDLRequest(emptyList<String>()).addOption("--version"))
                } catch (e: Exception) {
                    // la versión nueva no funciona en este móvil: volver a la que trae el APK
                    Log.w(TAG, "vuelvo al yt-dlp del APK", e)
                    val dir = File(ctx.noBackupFilesDir, "${YoutubeDL.baseName}/${YoutubeDL.ytdlpDirName}")
                    dir.deleteRecursively()
                    YoutubeDL.init_ytdlp(ctx, dir)
                }
            }
            prefs.edit().putLong("actualizado", System.currentTimeMillis()).apply()
        } catch (e: Exception) {
            Log.w(TAG, "sin actualizar", e)  // sin red: ya se hará
        }
    }

    private fun temporal() = File(ctx.getExternalFilesDir(null) ?: ctx.filesDir, "tmp")

    // ---------- API para la interfaz ----------

    fun atender(ruta: String, metodo: String, cuerpo: String?): Any? {
        val datos = if (cuerpo.isNullOrEmpty()) JSONObject() else JSONObject(cuerpo)
        return when {
            ruta == "/api/config" -> JSONObject().put("carpeta", "Descargas/Atomic Download").put("android", true)
            ruta == "/api/info" -> analizar(leerUrl(datos))
            ruta == "/api/trabajos" && metodo == "GET" ->
                synchronized(trabajos) { JSONArray(trabajos.values.map { it.json() }) }
            ruta == "/api/trabajos" -> crear(datos).json()
            ruta.startsWith("/api/trabajos/") && metodo == "DELETE" -> { quitar(ruta.substringAfterLast('/')); null }
            else -> throw ErrorUsuario("Petición incorrecta.")
        }
    }

    fun activos(): List<Trabajo> = synchronized(trabajos) { trabajos.values.filter { it.activo } }

    fun archivo(id: String, n: Int): Uri? = synchronized(trabajos) { trabajos[id] }?.archivos?.getOrNull(n)?.second

    private fun leerUrl(datos: JSONObject): String {
        val texto = datos.optString("url").trim()
        Regex("https?://\\S+").find(texto)?.let { return it.value }
        if (Regex("[\\w-]+(\\.[\\w-]+)+(/\\S*)?").matches(texto)) return "https://$texto"
        throw ErrorUsuario("Eso no parece un enlace.")
    }

    private fun peticion(url: String): YoutubeDLRequest {
        fallo?.let { throw ErrorUsuario(it) }
        return YoutubeDLRequest(url)
            .addOption("--no-playlist")
            .addOption("--playlist-items", "1-$MAX_LISTA")
            .addOption("--socket-timeout", 20)
            .addOption("--no-warnings")
    }

    private fun analizar(url: String): JSONObject {
        val info = try {
            val salida = cerrojo.read {
                YoutubeDL.execute(peticion(url).addOption("--flat-playlist").addOption("--dump-single-json")).out
            }
            JSONObject(salida.lineSequence().first { it.startsWith("{") })
        } catch (e: ErrorUsuario) {
            throw e
        } catch (e: Exception) {
            throw ErrorUsuario(mensajeError(e))
        }
        fun texto(o: JSONObject, vararg claves: String) =
            claves.firstNotNullOfOrNull { k -> if (o.isNull(k)) null else o.optString(k).ifEmpty { null } }

        if (info.optString("_type") == "playlist") {
            val entradas = info.optJSONArray("entries")?.objetos().orEmpty()
            if (entradas.isEmpty()) throw ErrorUsuario("No encuentro ningún vídeo en ese enlace.")
            val mini = info.optJSONArray("thumbnails")?.objetos()?.lastOrNull()
                ?: entradas[0].optJSONArray("thumbnails")?.objetos()?.lastOrNull()
            return JSONObject().put("url", url)
                .put("titulo", texto(info, "title") ?: "Lista de vídeos")
                .put("autor", texto(info, "uploader", "extractor_key"))
                .put("miniatura", mini?.let { texto(it, "url") })
                .put("cantidad", entradas.size)
                .put("calidades", JSONArray(CALIDADES_LISTA))
        }
        val alturas = info.optJSONArray("formats")?.objetos().orEmpty()
            .filter { it.optString("vcodec") != "none" && it.optInt("height") > 0 }
            .map { it.optInt("height") }.distinct().sortedDescending()
        return JSONObject().put("url", url)
            .put("titulo", texto(info, "title") ?: url)
            .put("autor", texto(info, "uploader", "extractor_key"))
            .put("miniatura", texto(info, "thumbnail"))
            .put("duracion", if (info.isNull("duration")) null else info.optDouble("duration"))
            .put("cantidad", 1)
            .put("calidades", JSONArray(alturas))
    }

    private fun JSONArray.objetos() = (0 until length()).mapNotNull { optJSONObject(it) }

    private fun crear(datos: JSONObject): Trabajo {
        val url = leerUrl(datos)
        val calidad = datos.optString("calidad", "max")
        if (calidad != "max" && calidad != "audio" && !Regex("\\d{2,4}").matches(calidad))
            throw ErrorUsuario("Calidad no válida.")
        val t = synchronized(trabajos) {
            trabajos.values.firstOrNull { it.activo && it.url == url && it.calidad == calidad }?.let { return it }
            Trabajo(url, calidad, datos.optString("titulo").ifEmpty { url }.take(300),
                datos.optString("miniatura").takeIf { it.startsWith("http") }, datos.optBoolean("lista"))
                .also { trabajos[it.id] = it }
        }
        ServicioDescargas.arrancar(ctx)
        pool.execute { descargar(t) }
        return t
    }

    /** Cancela si está en marcha y lo quita del muro. El archivo ya bajado no se borra. */
    private fun quitar(id: String) {
        val t = synchronized(trabajos) { trabajos.remove(id) } ?: return
        t.cancelado = true
        YoutubeDL.destroyProcessById(id)
    }

    private fun descargar(t: Trabajo) {
        if (t.cancelado) return
        val dir = File(temporal(), t.id)
        try {
            t.estado = "preparando"
            cerrojo.read {
                if (t.cancelado) return
                dir.mkdirs()
                val p = peticion(t.url)
                    .addOption("--paths", dir.absolutePath)
                    .addOption("--output", "%(title).150B [%(id).40B]%(height& {}p|)s.%(ext)s")
                    .addOption("--windows-filenames")
                    .addOption("--no-mtime")
                    .addOption("--newline")
                    .addOption("--progress-template", PROGRESO)
                    .addOption("--progress-template", "postprocess:@M")
                    .addOption("--concurrent-fragments", 4)
                if (t.calidad == "audio") {
                    p.addOption("--format", "ba/b").addOption("--extract-audio")
                        .addOption("--audio-format", "mp3").addOption("--audio-quality", 0)
                } else {
                    val res = if (t.calidad == "max") "res" else "res:${t.calidad}"
                    p.addOption("--format", "bv*+ba/b")
                        .addOption("--format-sort", "$res,fps,vcodec:h264,acodec:aac")
                        .addOption("--merge-output-format", "mp4/mkv")
                }
                try {
                    YoutubeDL.execute(p, t.id) { _, _, linea -> progreso(t, linea) }
                } catch (e: Exception) {
                    // en una lista puede fallar alguno: nos quedamos con los que sí han bajado
                    if (t.cancelado || !t.lista || terminados(dir).isEmpty()) throw e
                }
            }
            if (t.cancelado) return
            t.estado = "procesando"
            val hechos = terminados(dir)
            if (hechos.isEmpty()) throw ErrorUsuario("No se ha podido descargar nada de ese enlace.")
            t.archivos = hechos.map { it.name to publicar(it) }
            t.estado = "listo"
        } catch (e: Exception) {
            if (!t.cancelado) {
                Log.w(TAG, "falla ${t.id}", e)
                t.error = mensajeError(e)
                t.estado = "error"
            }
        } finally {
            dir.deleteRecursively()
        }
    }

    private val aMedias = Regex(".*\\.(part|ytdl|temp|tmp)(-Frag.*)?$|.*\\.(f[\\w-]+|temp)\\.\\w+$")
    private fun terminados(dir: File) =
        dir.listFiles().orEmpty().filter { it.isFile && it.length() > 0 && !aMedias.matches(it.name) }.sortedBy { it.name }

    private fun progreso(t: Trabajo, linea: String) {
        if (linea.startsWith("@M")) {
            t.estado = "procesando"
            return
        }
        if (!linea.startsWith("@P|")) return
        val c = linea.split('|')
        if (c.size < 9) return
        fun n(i: Int) = c[i].toDoubleOrNull()
        val total = n(2) ?: n(3)
        val frags = n(5)
        t.porcentaje = when {
            total != null && total > 0 -> 100 * (n(1) ?: 0.0) / total
            frags != null && frags > 0 -> 100 * (n(4) ?: 0.0) / frags
            else -> null
        }?.coerceIn(0.0, 100.0)
        t.velocidad = n(6)
        t.restante = n(7)
        t.fase = if (c[8] == "none") "audio" else "vídeo"
        t.estado = "bajando"
    }

    /** Copia el archivo a Descargas/Atomic Download, donde lo ven la galería y el resto de apps. */
    private fun publicar(f: File): Uri {
        val cr = ctx.contentResolver
        val mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(f.extension.lowercase())
            ?: "application/octet-stream"
        val valores = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, f.name)
            put(MediaStore.MediaColumns.MIME_TYPE, mime)
            put(MediaStore.MediaColumns.RELATIVE_PATH, "${Environment.DIRECTORY_DOWNLOADS}/Atomic Download")
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        val uri = cr.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, valores)
            ?: throw ErrorUsuario("No puedo escribir en la carpeta Descargas.")
        try {
            cr.openOutputStream(uri)!!.use { salida -> f.inputStream().use { it.copyTo(salida, 1 shl 20) } }
            cr.update(uri, ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }, null, null)
        } catch (e: Exception) {
            cr.delete(uri, null, null)
            throw e
        }
        f.delete()
        return uri
    }

    private fun mensajeError(e: Exception): String {
        if (e is ErrorUsuario) return e.message!!
        val texto = (e.message ?: "").lineSequence().lastOrNull { it.startsWith("ERROR:") }
            ?.removePrefix("ERROR:")?.trim() ?: (e.message ?: "").trim()
        val t = texto.lowercase()
        val sesion = "La web pide iniciar sesión, y eso solo lo puede hacer la versión de ordenador."
        return when {
            "drm" in t -> "Este vídeo tiene protección DRM y no se puede descargar."
            "unsupported url" in t -> "No encuentro ningún vídeo en ese enlace."
            "sign in" in t || "log in" in t || "login" in t -> sesion
            "private" in t -> "El vídeo es privado."
            "no space left" in t || "enospc" in t -> "No queda espacio en el móvil."
            "unable to resolve" in t || "failed to resolve" in t || "no address associated" in t -> "No hay conexión a internet."
            else -> texto.take(300).ifEmpty { "Algo ha fallado." }
        }
    }
}
