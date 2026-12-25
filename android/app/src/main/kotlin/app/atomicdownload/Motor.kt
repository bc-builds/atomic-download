package app.atomicdownload

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import android.util.AtomicFile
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

/** sesion: web en la que hay que entrar para que funcione, si es el caso. */
class ErrorUsuario(mensaje: String, val sesion: String? = null, val detalle: String? = null) : Exception(mensaje)

class Trabajo(
    val url: String, val calidad: String,
    @Volatile var titulo: String, @Volatile var miniatura: String?, @Volatile var lista: Boolean,
    /** Compartida desde otra app: aún no sabemos ni el título */
    val rapida: Boolean = false,
    /** Desde qué segundo hasta cuál; null si es entero */
    val trozo: Pair<Double, Double>? = null,
    val id: String = UUID.randomUUID().toString().replace("-", ""),
) {
    @Volatile var estado = "en cola"
    @Volatile var fase: String? = null
    @Volatile var porcentaje: Double? = null
    @Volatile var velocidad: Double? = null
    @Volatile var restante: Double? = null
    @Volatile var error: String? = null
    @Volatile var sesion: String? = null
    @Volatile var detalle: String? = null
    /** Segundos de patrocinio quitados; -1 si no se ha podido mirar */
    @Volatile var patrocinio: Double? = null
    @Volatile var cancelado = false
    /** «Bajar ya»: no esperar al wifi */
    @Volatile var conDatos = false
    @Volatile var pausado = false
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
        .put("sesion", sesion ?: JSONObject.NULL)
        .put("archivos", JSONArray(archivos.map { it.first }))
        .put("trozo", trozo?.let { JSONArray(listOf(it.first, it.second)) } ?: JSONObject.NULL)
        .put("patrocinio", patrocinio ?: JSONObject.NULL)
        .put("detalle", detalle ?: JSONObject.NULL).put("url", url)

    fun paraGuardar() = json().put("lista", lista).put("rapida", rapida)
        .put("uris", JSONArray(archivos.map { it.second.toString() }))

    companion object {
        fun leer(o: JSONObject): Trabajo {
            fun texto(k: String) = if (o.isNull(k)) null else o.getString(k)
            val nombres = o.getJSONArray("archivos")
            val uris = o.getJSONArray("uris")
            return Trabajo(o.getString("url"), o.getString("calidad"), o.getString("titulo"),
                texto("miniatura"), o.getBoolean("lista"), o.optBoolean("rapida"),
                o.optJSONArray("trozo")?.let { it.getDouble(0) to it.getDouble(1) }, o.getString("id")).apply {
                estado = o.getString("estado")
                error = texto("error")
                sesion = texto("sesion")
                detalle = texto("detalle")
                patrocinio = o.optDouble("patrocinio").takeIf { !it.isNaN() }
                archivos = (0 until uris.length()).map { nombres.getString(it) to Uri.parse(uris.getString(it)) }
                if (activo) {
                    estado = "error"
                    error = "Se cortó al cerrarse la app."
                }
            }
        }
    }
}

/** Lo mismo que app.py, pero con el yt-dlp que va dentro del APK. */
object Motor {
    private const val TAG = "Atomic Download"
    const val CARPETA = "Download/Atomic Download"
    private const val MAX_LISTA = 100
    private const val MAX_BUSCAR = 20
    private const val MAX_HISTORIAL = 200
    private const val MAX_RAPIDA = 10
    private const val MAX_ENLACES = 100
    private const val LIMITE_DISCORD = 9_500_000  // deja 10 MB en las cuentas gratis
    private const val MAX_DISCORD = 8 * 60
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
        cargar()
        Red.vigilar(ctx, ::cambiaRed)
        val listo = java.util.concurrent.CountDownLatch(1)
        thread(name = "preparar") {
            cerrojo.write {
                listo.countDown()
                try {
                    YoutubeDL.init(ctx)
                    FFmpeg.init(ctx)
                    temporal().deleteRecursively()  // restos de una vez anterior
                    Sesiones.limpiar(ctx)
                    copiarComplementos()
                    quitarBorrados()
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

    private fun complementos() = File(ctx.noBackupFilesDir, "complementos")

    private fun copiarComplementos() {
        for (ruta in listOf("yt_dlp_plugins/postprocessor/compatible.py", "yt_dlp_plugins/extractor/spotify.py")) {
            val f = File(complementos(), "atomic/$ruta")  // yt-dlp busca un nivel más abajo de la carpeta que se le da
            f.parentFile!!.mkdirs()
            ctx.assets.open(ruta).use { de -> f.outputStream().use { de.copyTo(it) } }
        }
    }

    // ---------- historial ----------

    private val historial get() = AtomicFile(File(ctx.filesDir, "historial.json"))

    private fun guardar() = synchronized(trabajos) {
        val lista = JSONArray(trabajos.values.toList().takeLast(MAX_HISTORIAL).map { it.paraGuardar() })
        val f = historial
        var salida: java.io.FileOutputStream? = null
        try {
            salida = f.startWrite()
            salida.write(lista.toString().toByteArray())
            f.finishWrite(salida)
        } catch (e: java.io.IOException) {
            Log.w(TAG, "no guardo el historial", e)
            f.failWrite(salida)
        }
    }

    private fun cargar() = synchronized(trabajos) {
        try {
            JSONArray(String(historial.readFully())).objetos().map(Trabajo::leer).forEach { trabajos[it.id] = it }
        } catch (_: java.io.FileNotFoundException) {
        } catch (e: Exception) {
            Log.w(TAG, "historial ilegible", e)
        }
    }

    /** Fuera del muro lo que hayas borrado desde la galería. */
    private fun quitarBorrados() {
        val listos = synchronized(trabajos) { trabajos.values.filter { it.estado == "listo" } }
        val idos = listos.filter { t -> t.archivos.none { existe(it.second) } }
        if (idos.isEmpty()) return
        synchronized(trabajos) { idos.forEach { trabajos.remove(it.id) } }
        guardar()
    }

    private fun existe(uri: Uri) = try {
        ctx.contentResolver.openFileDescriptor(uri, "r")?.use { true } ?: false
    } catch (e: Exception) {
        false
    }

    // ---------- API para la interfaz ----------

    fun atender(ruta: String, metodo: String, cuerpo: String?): Any? {
        val datos = if (cuerpo.isNullOrEmpty()) JSONObject() else JSONObject(cuerpo)
        return when {
            ruta == "/api/config" -> JSONObject().put("carpeta", "Descargas/Atomic Download").put("android", true)
                .put("version", "${BuildConfig.VERSION_NAME} Android ${android.os.Build.VERSION.RELEASE}")
                .put("motor", YoutubeDL.versionName(ctx) ?: JSONObject.NULL)
            ruta == "/api/buscar" -> buscar(datos.optString("texto"))
            ruta == "/api/info" -> analizar(leerUrl(datos))
            ruta == "/api/trabajos" && metodo == "GET" ->
                synchronized(trabajos) { JSONArray(trabajos.values.map { it.json() }) }
            ruta == "/api/trabajos" -> crear(datos).json()
            ruta == "/api/varios" -> { varios(datos); null }
            ruta.endsWith("/reintentar") -> reintentar(ruta.split('/')[3]).json()
            ruta.endsWith("/borrar") -> { borrar(ruta.split('/')[3]); null }
            ruta.endsWith("/ya") -> { synchronized(trabajos) { trabajos[ruta.split('/')[3]] }?.conDatos = true; despertar(); null }
            ruta == "/api/novedad/buscar" -> Novedad.buscar(estricto = true)
            ruta == "/api/novedad" -> Novedad.buscar()
            ruta == "/api/ajustes" && metodo == "GET" -> Ajustes.json(ctx)
            ruta == "/api/ajustes" -> { Ajustes.guardar(ctx, datos); cambiaRed(); null }
            ruta == "/api/sesiones" -> JSONArray(Sesiones.lista(ctx))
            ruta.startsWith("/api/sesiones/") -> { Sesiones.cerrar(ctx, ruta.substringAfterLast('/')); null }
            ruta.startsWith("/api/trabajos/") && metodo == "DELETE" -> { quitar(ruta.substringAfterLast('/')); null }
            else -> throw ErrorUsuario("Petición incorrecta.")
        }
    }

    fun activos(): List<Trabajo> = synchronized(trabajos) { trabajos.values.filter { it.activo } }

    fun archivo(id: String, n: Int): Uri? = synchronized(trabajos) { trabajos[id] }?.archivos?.getOrNull(n)?.second

    fun archivos(id: String): List<Uri> = synchronized(trabajos) { trabajos[id] }?.archivos.orEmpty().map { it.second }

    // ---------- solo con wifi ----------

    private val semaforo = Object()
    private fun despertar() = synchronized(semaforo) { semaforo.notifyAll() }
    private fun faltaWifi(t: Trabajo) = !t.conDatos && Ajustes.soloWifi(ctx) && !Red.wifi

    private fun cambiaRed() {
        // se ha ido el wifi: parar lo que esté bajando; seguirá por donde iba cuando vuelva
        for (t in activos()) if (t.estado == "bajando" && faltaWifi(t)) {
            t.pausado = true
            YoutubeDL.destroyProcessById(t.id)
        }
        despertar()
    }

    private fun esperarWifi(t: Trabajo) {
        if (!faltaWifi(t)) return
        t.estado = "esperando"
        synchronized(semaforo) { while (faltaWifi(t) && !t.cancelado) semaforo.wait(5000) }
        if (t.cancelado) return
        t.estado = "preparando"
        ServicioDescargas.arrancar(ctx)
    }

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
            .addOption("--plugin-dirs", complementos().absolutePath)
    }

    /** Ejecuta yt-dlp con tus sesiones abiertas, sin dejar las cookies sueltas después. */
    private fun ejecutar(p: YoutubeDLRequest, id: String? = null, linea: ((Float, Long, String) -> Unit)? = null): String {
        val cookies = Sesiones.archivo(ctx)
        try {
            cookies?.let { p.addOption("--cookies", it.absolutePath) }
            return YoutubeDL.execute(p, id, linea).out
        } finally {
            cookies?.delete()
        }
    }

    private fun buscar(escrito: String): JSONArray {
        val texto = escrito.trim().replace(Regex("\\s+"), " ").take(200)
        if (texto.isEmpty()) throw ErrorUsuario("Escribe qué quieres buscar.")
        val info = try {
            val salida = cerrojo.read {
                ejecutar(peticion("ytsearch$MAX_BUSCAR:$texto").addOption("--flat-playlist").addOption("--dump-single-json"))
            }
            JSONObject(salida.lineSequence().first { it.startsWith("{") })
        } catch (e: ErrorUsuario) {
            throw e
        } catch (e: Exception) {
            throw explicar(e, "https://www.youtube.com/")
        }
        return JSONArray(info.optJSONArray("entries")?.objetos().orEmpty().filter { it.optString("id").isNotEmpty() }.map(::resumen))
    }

    /** Lo que se enseña de un vídeo en la búsqueda y en las listas, antes de mirarlo a fondo. */
    private fun resumen(e: JSONObject): JSONObject {
        fun dato(vararg claves: String) = claves.firstOrNull { !e.isNull(it) }?.let { e.get(it) } ?: JSONObject.NULL
        val youtube = e.optString("ie_key") == "Youtube"
        val mini = e.optJSONArray("thumbnails")?.objetos()?.map { it.optString("url") }?.lastOrNull { it.startsWith("http") }
        return JSONObject().put("url", if (youtube) "https://www.youtube.com/watch?v=${e.getString("id")}" else dato("url"))
            .put("titulo", dato("title", "id", "url")).put("autor", dato("channel", "uploader"))
            .put("duracion", dato("duration")).put("visitas", dato("view_count"))
            .put("directo", e.optString("live_status") == "is_live")
            .put("duda", dato("duda"))  // Spotify: el vídeo que ha salido, si no está claro que sea la canción
            .put("miniatura", if (youtube) "https://i.ytimg.com/vi/${e.getString("id")}/mqdefault.jpg" else mini ?: JSONObject.NULL)
    }

    /** Los vídeos de una lista para elegir, o null si no tienen cada uno su enlace (varios en una misma publicación). */
    private fun elegibles(entradas: List<JSONObject>): JSONArray? {
        if (entradas.any { !it.optString("_type").startsWith("url") || !it.optString("url").startsWith("http") }) return null
        val lista = entradas.filter { it.optString("title") !in setOf("[Private video]", "[Deleted video]") }.map(::resumen)
        return if (lista.distinctBy { it.getString("url") }.size > 1) JSONArray(lista) else null
    }

    private fun analizar(url: String): JSONObject {
        val info = try {
            val salida = cerrojo.read {
                ejecutar(peticion(url).addOption("--flat-playlist").addOption("--dump-single-json"))
            }
            JSONObject(salida.lineSequence().first { it.startsWith("{") })
        } catch (e: ErrorUsuario) {
            throw e
        } catch (e: Exception) {
            throw explicar(e, url)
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
                .put("total", info.opt("playlist_count"))
                .put("entradas", elegibles(entradas) ?: JSONObject.NULL)
                .put("musica", info.opt("atomic_musica"))  // solo Spotify
                .put("calidades", JSONArray(CALIDADES_LISTA))
        }
        // La calidad es el lado corto, como la entiende yt-dlp: un vertical de 1080x1920 es 1080p
        fun num(o: JSONObject, k: String) = if (o.isNull(k)) 0.0 else o.optDouble(k, 0.0)
        val duracion = num(info, "duration")
        val formatos = info.optJSONArray("formats")?.objetos().orEmpty().filter { !it.optBoolean("has_drm") }.map { f ->
            val res = listOf(num(f, "width"), num(f, "height")).filter { it > 0 }.minOrNull()?.toInt()
            val bytes = listOf(num(f, "filesize"), num(f, "filesize_approx"), num(f, "tbr") * duracion * 125).firstOrNull { it > 0 }
            JSONObject().put("res", res ?: JSONObject.NULL)
                .put("video", f.opt("vcodec")).put("audio", f.opt("acodec"))
                .put("fps", num(f, "fps")).put("tbr", num(f, "tbr")).put("bytes", bytes ?: JSONObject.NULL)
        }
        val alturas = formatos.filter { it.optString("video") != "none" && !it.isNull("res") }
            .map { it.getInt("res") }.distinct().sortedDescending()
        // la de Spotify ya lleva cuál es en YouTube
        return JSONObject().put("url", texto(info, "webpage_url")?.takeIf { it.startsWith("https://open.spotify.com/") } ?: url)
            .put("titulo", texto(info, "title") ?: url)
            .put("autor", texto(info, "uploader", "extractor_key"))
            .put("miniatura", texto(info, "thumbnail"))
            .put("duracion", if (info.isNull("duration")) null else info.optDouble("duration"))
            .put("cantidad", 1)
            .put("calidades", JSONArray(alturas))
            .put("formatos", JSONArray(formatos))
    }

    private fun JSONArray.objetos() = (0 until length()).mapNotNull { optJSONObject(it) }

    private fun crear(datos: JSONObject): Trabajo {
        val url = leerUrl(datos)
        val calidad = leerCalidad(datos)
        return encolar(Trabajo(url, calidad, datos.optString("titulo").ifEmpty { url }.take(300),
            datos.optString("miniatura").takeIf { it.startsWith("http") }, datos.optBoolean("lista"), trozo = leerTrozo(datos)))
    }

    private fun leerTrozo(datos: JSONObject): Pair<Double, Double>? {
        val a = datos.optJSONArray("trozo") ?: return null
        val desde = a.optDouble(0)
        val hasta = a.optDouble(1)
        if (!(desde >= 0 && hasta - desde >= 0.5 && hasta < 1e6) || datos.optBoolean("lista"))
            throw ErrorUsuario("Ese trozo no vale: tiene que acabar después de empezar.")
        return desde to hasta
    }

    /** 0m30s-1m05s: sin dos puntos, que no valen en los nombres. */
    private fun nombreTrozo(t: Pair<Double, Double>) = t.toList().joinToString("-") {
        String.format(java.util.Locale.ROOT, "%dm%04.1fs", (it / 60).toInt(), it % 60).replace(".0s", "s")
    }

    private fun leerCalidad(datos: JSONObject): String {
        val calidad = datos.optString("calidad", "max")
        if (calidad !in setOf("max", "audio", "discord") && !Regex("\\d{2,4}").matches(calidad))
            throw ErrorUsuario("Calidad no válida.")
        return calidad
    }

    private fun varios(datos: JSONObject) {
        // «videos» son los elegidos de una lista: ya se sabe el título. «urls», enlaces sueltos
        val videos = datos.optJSONArray("videos")?.objetos()
        if (videos != null) {
            if (videos.size > MAX_ENLACES) throw ErrorUsuario("Son demasiados: como mucho $MAX_ENLACES enlaces de una vez.")
            val calidad = leerCalidad(datos)
            for (v in videos) {
                val url = leerUrl(v)
                encolar(Trabajo(url, calidad, (if (v.isNull("titulo")) url else v.getString("titulo")).take(300),
                    v.optString("miniatura").takeIf { it.startsWith("http") }, lista = false,
                    rapida = calidad == "discord"))  // para Discord se mira antes, por si dura demasiado
            }
            return
        }
        val urls = datos.getJSONArray("urls")
        if (urls.length() > MAX_ENLACES) throw ErrorUsuario("Son demasiados: como mucho $MAX_ENLACES enlaces de una vez.")
        val calidad = leerCalidad(datos)
        for (i in 0 until urls.length()) rapida(urls.getString(i), calidad)
    }

    /** Desde «Compartir»: a la cola sin preguntar nada. */
    fun rapida(texto: String, calidad: String) {
        val url = leerUrl(JSONObject().put("url", texto))
        encolar(Trabajo(url, calidad, url, null, lista = false, rapida = true))
    }

    private fun encolar(t: Trabajo): Trabajo {
        synchronized(trabajos) {
            trabajos.values.firstOrNull { it.activo && it.url == t.url && it.calidad == t.calidad && it.trozo == t.trozo }?.let { return it }
            trabajos[t.id] = t
        }
        lanzar(t)
        return t
    }

    private fun identificar(t: Trabajo) {
        val info = analizar(t.url)
        val n = info.getInt("cantidad")
        t.titulo = info.getString("titulo").take(300)
        t.miniatura = info.optString("miniatura").takeIf { it.startsWith("http") }
        if (n > MAX_RAPIDA) throw ErrorUsuario("Es una lista de $n vídeos. Pega solo ese enlace en la app para elegir cuáles.")
        t.lista = n > 1
        if (t.calidad == "discord" && info.optDouble("duracion", 0.0) > MAX_DISCORD)  // mejor saberlo antes de bajarlo
            throw ErrorUsuario("Dura demasiado para Discord: como mucho ${MAX_DISCORD / 60} minutos.")
    }

    private fun lanzar(t: Trabajo) {
        guardar()
        ServicioDescargas.arrancar(ctx)
        pool.execute { descargar(t) }
    }

    private fun reintentar(id: String): Trabajo {
        val t = synchronized(trabajos) {
            val t = trabajos[id] ?: throw ErrorUsuario("Esa descarga ya no está.")
            if (t.estado != "error") return t  // doble toque
            t.apply {
                estado = "en cola"
                error = null; sesion = null; detalle = null; fase = null; porcentaje = null; velocidad = null; restante = null
            }
        }
        lanzar(t)
        return t
    }

    /** Borra los archivos del móvil y los quita del muro. */
    private fun borrar(id: String) {
        val t = synchronized(trabajos) { trabajos[id] }?.takeIf { it.estado == "listo" }
            ?: throw ErrorUsuario("Esa descarga ya no está.")
        for ((_, uri) in t.archivos) try {
            ctx.contentResolver.delete(uri, null, null)
        } catch (e: SecurityException) {  // la app se reinstaló y ya no es suyo
            throw ErrorUsuario("Android no me deja borrarlo. Bórralo desde la galería.")
        }
        quitar(id)
        quitarBorrados()  // el mismo archivo puede estar dos veces
    }

    /** Cancela si está en marcha y lo quita del muro. El archivo ya bajado no se borra. */
    private fun quitar(id: String) {
        val t = synchronized(trabajos) { trabajos.remove(id) } ?: return
        t.cancelado = true
        despertar()
        Avisos.quitar(ctx, id)
        YoutubeDL.destroyProcessById(id)
        guardar()
    }

    private fun descargar(t: Trabajo) {
        if (t.cancelado) return
        val dir = File(temporal(), UUID.randomUUID().toString())
        try {
            t.estado = "preparando"
            var sabido = !t.rapida
            var entero = false
            do {
                t.pausado = false
                esperarWifi(t)
                if (t.cancelado) return
                try {
                    if (!sabido) identificar(t)
                    sabido = true
                    try {
                        bajar(t, dir, entero)
                    } catch (e: Exception) {
                        if (t.trozo == null || entero || t.cancelado || t.pausado || faltaWifi(t) ||
                            !sinTrozo.containsMatchIn(e.message.orEmpty())) throw e
                        Log.w(TAG, "el trozo no se deja bajar suelto", e)  // se baja todo y se recorta
                        entero = true
                        dir.deleteRecursively()
                        bajar(t, dir, true)
                    }
                } catch (e: Exception) {
                    if (t.cancelado || !(t.pausado || faltaWifi(t))) throw e
                    t.pausado = true  // sin wifi: se queda a medias en su carpeta y sigue luego
                }
            } while (t.pausado && !t.cancelado)
            if (t.cancelado) return
            t.estado = "procesando"
            val hechos = terminados(dir).filter { t.calidad != "audio" || it.extension == "mp3" }
            if (hechos.isEmpty()) throw ErrorUsuario("No se ha podido descargar nada de ese enlace.")
            t.archivos = hechos.map { it.name to publicar(it) }
            t.estado = "listo"
            Avisos.terminado(ctx, t)
        } catch (e: Exception) {
            if (!t.cancelado) {
                Log.w(TAG, "falla ${t.id}", e)
                val x = explicar(e, t.url)
                t.error = x.message
                t.detalle = x.detalle
                t.sesion = x.sesion
                t.estado = "error"
                Avisos.terminado(ctx, t)
            }
        } finally {
            dir.deleteRecursively()
            guardar()
        }
    }

    // ffmpeg no ha podido, o la web no deja saltar dentro del archivo y ha salido vacío
    private val sinTrozo = Regex("exited with code|no llega hasta ahí|ffprobe")

    private fun bajar(t: Trabajo, dir: File, entero: Boolean) {
        cerrojo.read {
            if (t.cancelado) return
            dir.mkdirs()
            val p = peticion(t.url)
                .addOption("--paths", dir.absolutePath)
                .addOption("--output", "%(title).150B [%(id).40B]" + (if (t.calidad == "discord") " Discord" else "%(height& {}p|)s") +
                    (t.trozo?.let { " " + nombreTrozo(it) } ?: "") + ".%(ext)s")
                .addOption("--windows-filenames")
                .addOption("--no-mtime")
                .addOption("--newline")
                .addOption("--progress-template", PROGRESO)
                .addOption("--progress-template", "postprocess:@M")
                .addOption("--concurrent-fragments", 4)
            val corte = t.trozo?.let { "${it.first}-${it.second}" }
            if (corte != null && !entero)  // lo baja ffmpeg: que vaya contando cuánto lleva
                p.addOption("--download-sections", "*$corte")
                    .addOption("--downloader-args", "ffmpeg_o:-f mp4 -nostats -progress pipe:1")
            // con «solo un trozo» eliges tú lo que quieres. Va el primero: antes de convertir nada
            if (corte == null && Ajustes.sinPatrocinio(ctx)) 
                p.addOption("--use-postprocessor", if (t.calidad == "audio") "SinPatrocinio:audio=1" else "SinPatrocinio")
            if (t.calidad == "audio") {
                if (t.trozo != null && entero)
                    p.addOption("--postprocessor-args", "ExtractAudio+ffmpeg_i:-ss ${t.trozo.first} -t ${t.trozo.second - t.trozo.first}")
                p.addOption("--format", "ba/b").addOption("--extract-audio")
                    .addOption("--audio-format", "mp3").addOption("--audio-quality", 0)
                    // título, artista y carátula dentro del MP3
                    .addOption("--embed-metadata").addOption("--embed-thumbnail").addOption("--convert-thumbnails", "jpg")
            } else {
                val discord = t.calidad == "discord"
                val res = when { t.calidad == "max" -> "res"; discord -> "res:720"; else -> "res:${t.calidad}" }
                p.addOption("--format", "bv*+ba/b")
                    .addOption("--format-sort", "$res,fps,vcodec:h264,acodec:aac")
                    .addOption("--merge-output-format", if (corte != null) "mp4" else "mp4/mkv")
                    // MP4 con H.264 y AAC, para que Discord y compañía lo enseñen con reproductor
                    .addOption("--use-postprocessor", listOfNotNull("limite=$LIMITE_DISCORD".takeIf { discord }, corte?.let { "corte=$it" })
                        .joinToString(";").let { if (it.isEmpty()) "Compatible" else "Compatible:$it" })
            }
            try {
                ejecutar(p, t.id) { _, _, linea -> progreso(t, linea) }
            } catch (e: Exception) {
                // En una lista puede fallar alguno: nos quedamos con los que sí han bajado.
                // Y si lo que falla es la carátula, mejor la canción sin ella que nada.
                val vale = t.lista || (t.calidad == "audio" && t.estado == "procesando")
                if (t.cancelado || t.pausado || faltaWifi(t) || !vale || terminados(dir).isEmpty()) throw e
            }
        }
    }

    private val aMedias = Regex(".*\\.(part|ytdl|temp|tmp)(-Frag.*)?$|.*\\.(f[\\w-]+|temp)\\.\\w+$")
    private fun terminados(dir: File) =
        dir.listFiles().orEmpty().filter { it.isFile && it.length() > 0 && !aMedias.matches(it.name) }.sortedBy { it.name }

    private fun progreso(t: Trabajo, linea: String) {
        if (linea.startsWith("@M")) {
            t.estado = "procesando"
            t.fase = null
            return
        }
        if (linea.startsWith("@S|")) {
            t.patrocinio = linea.substring(3).trim().toDoubleOrNull()
            return
        }
        if (linea.startsWith("@C|")) {
            t.fase = "conversión"
            t.porcentaje = linea.substring(3).trim().toDoubleOrNull()
            t.estado = "procesando"
            return
        }
        if (linea.startsWith("out_time_us=") && t.trozo != null) {
            val us = linea.substringAfter('=').trim().toDoubleOrNull()
            t.fase = "el trozo"
            t.porcentaje = us?.let { (it / 1e4 / (t.trozo.second - t.trozo.first)).coerceIn(0.0, 100.0) }
            t.velocidad = null; t.restante = null
            t.estado = "bajando"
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

    /** Con el error tal cual al lado, para «Copiar error». */
    private fun explicar(e: Exception, url: String): ErrorUsuario {
        if (e is ErrorUsuario) return e
        val x = traducir(e, url)
        return ErrorUsuario(x.message!!, x.sesion, "${e.javaClass.simpleName}: ${e.message.orEmpty().trim().takeLast(1500)}")
    }

    private fun traducir(e: Exception, url: String): ErrorUsuario {
        val texto = (e.message ?: "").lineSequence().lastOrNull { it.startsWith("ERROR:") }
            ?.removePrefix("ERROR:")?.trim()?.removePrefix("Postprocessing: ")
            ?.replace(Regex("^\\[spotify] \\S+: "), "") ?: (e.message ?: "").trim()
        val t = texto.lowercase()
        if (listOf("sign in", "log in", "login", "logged-in", "authentication", "--cookies").any { it in t } && "drm" !in t) {
            val sitio = Sesiones.sitioDe(url)
            return when (sitio) {
                // Google no deja entrar desde dentro de otras apps
                "youtube.com" -> ErrorUsuario("YouTube pide iniciar sesión para este vídeo. Prueba más tarde o desde el ordenador.")
                null -> ErrorUsuario("La web pide iniciar sesión.")
                in Sesiones.lista(ctx) -> ErrorUsuario("Tu cuenta de $sitio no puede ver este vídeo, o la sesión ha caducado.", sitio)
                else -> ErrorUsuario("Para este vídeo hay que iniciar sesión.", sitio)
            }
        }
        return ErrorUsuario(when {
            "drm" in t -> "Este vídeo tiene protección DRM y no se puede descargar."
            "unsupported url" in t -> "No encuentro ningún vídeo en ese enlace."
            "playlist does not exist" in t -> "Esa lista no existe, o es privada."
            "private" in t -> "El vídeo es privado."
            "no space left" in t || "enospc" in t -> "No queda espacio en el móvil."
            "unable to resolve" in t || "failed to resolve" in t || "no address associated" in t -> "No hay conexión a internet."
            else -> texto.take(300).ifEmpty { "Algo ha fallado." }
        })
    }
}
