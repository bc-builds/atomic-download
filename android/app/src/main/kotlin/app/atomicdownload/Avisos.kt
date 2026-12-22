package app.atomicdownload

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.net.Uri

/** Notificaciones de «listo» y «ha fallado», y los intents para ver y compartir lo bajado. */
object Avisos {
    private const val CANAL = "terminadas"
    /** Con la app delante no hace falta avisar: ya lo estás viendo. */
    @Volatile var appDelante = false

    fun terminado(ctx: Context, t: Trabajo) {
        if (appDelante) return
        val nm = ctx.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CANAL, "Descargas terminadas", NotificationManager.IMPORTANCE_DEFAULT))
        val listo = t.estado == "listo"
        val uris = t.archivos.map { it.second }
        val n = t.id.hashCode()
        val destino = if (listo && uris.size == 1) ver(ctx, uris[0]) else Intent(ctx, MainActivity::class.java)
        val aviso = Notification.Builder(ctx, CANAL)
            .setSmallIcon(R.drawable.aviso)
            .setContentTitle(if (listo) "Listo" else "No se ha podido bajar")
            .setContentText(if (listo) t.titulo else t.error)
            .setAutoCancel(true)
            .setContentIntent(pendiente(ctx, n, destino))
        if (listo) aviso.addAction(Notification.Action.Builder(null, "Compartir",
            pendiente(ctx, n + 1, compartir(ctx, uris))).build())
        nm.notify(n, aviso.build())
    }

    fun quitar(ctx: Context, id: String) = ctx.getSystemService(NotificationManager::class.java).cancel(id.hashCode())

    private fun pendiente(ctx: Context, n: Int, i: Intent) = PendingIntent.getActivity(ctx, n, i,
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    fun ver(ctx: Context, uri: Uri): Intent = Intent(Intent.ACTION_VIEW)
        .setDataAndType(uri, ctx.contentResolver.getType(uri))
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)

    fun compartir(ctx: Context, uris: List<Uri>): Intent {
        val tipos = uris.mapNotNull { ctx.contentResolver.getType(it) }.distinct()
        val i = if (uris.size == 1) Intent(Intent.ACTION_SEND).putExtra(Intent.EXTRA_STREAM, uris[0])
        else Intent(Intent.ACTION_SEND_MULTIPLE).putParcelableArrayListExtra(Intent.EXTRA_STREAM, ArrayList(uris))
        i.type = tipos.singleOrNull() ?: "*/*"
        i.clipData = ClipData.newRawUri(null, uris[0]).apply { uris.drop(1).forEach { addItem(ClipData.Item(it)) } }
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        return Intent.createChooser(i, null).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }
}
