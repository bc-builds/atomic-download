package app.atomicdownload

import android.content.Context
import org.json.JSONObject

object Ajustes {
    private val RAPIDAS = setOf("", "max", "1080", "720", "480", "discord", "audio")
    private fun prefs(ctx: Context) = ctx.getSharedPreferences("ajustes", Context.MODE_PRIVATE)

    /** Calidad con la que se baja al compartir; vacío = abrir la app y preguntar. */
    fun rapida(ctx: Context): String = prefs(ctx).getString("rapida", "1080")!!
    fun soloWifi(ctx: Context) = prefs(ctx).getBoolean("soloWifi", false)

    fun sinPatrocinio(ctx: Context) = prefs(ctx).getBoolean("sinPatrocinio", false)

    fun json(ctx: Context): JSONObject = JSONObject().put("rapida", rapida(ctx)).put("soloWifi", soloWifi(ctx))
        .put("sinPatrocinio", sinPatrocinio(ctx))

    fun guardar(ctx: Context, o: JSONObject) {
        val rapida = o.optString("rapida")
        if (rapida !in RAPIDAS) throw ErrorUsuario("Calidad no válida.")
        prefs(ctx).edit().putString("rapida", rapida).putBoolean("soloWifi", o.optBoolean("soloWifi"))
            .putBoolean("sinPatrocinio", o.optBoolean("sinPatrocinio")).apply()
    }
}
