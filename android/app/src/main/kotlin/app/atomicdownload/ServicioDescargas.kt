package app.atomicdownload

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.util.Log

/** Mantiene viva la app mientras hay descargas, aunque cambies a otra o apagues la pantalla. */
class ServicioDescargas : Service() {
    private val reloj = Handler(Looper.getMainLooper())
    private var despierto: PowerManager.WakeLock? = null
    private val avisos get() = getSystemService(NotificationManager::class.java)

    override fun onBind(intent: Intent?) = null

    override fun onCreate() {
        super.onCreate()
        avisos.createNotificationChannel(
            NotificationChannel(CANAL, "Descargas en marcha", NotificationManager.IMPORTANCE_LOW))
        despierto = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "atomicdownload:descarga")
            .apply { setReferenceCounted(false) }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startForeground(1, aviso(Motor.activos()))
        despierto?.acquire(6 * 3600_000L)
        reloj.removeCallbacksAndMessages(null)
        reloj.postDelayed(::latido, 1000)
        return START_NOT_STICKY
    }

    private fun latido() {
        val activos = Motor.activos()
        if (activos.isEmpty()) {
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            return
        }
        avisos.notify(1, aviso(activos))
        // esperando al wifi no hay por qué gastar batería; al volver, Motor llama otra vez a arrancar()
        if (activos.none { it.estado != "esperando" && it.estado != "en cola" }) despierto?.release()
        reloj.postDelayed(::latido, 1000)
    }

    private fun aviso(activos: List<Trabajo>): Notification {
        val t = activos.firstOrNull { it.estado != "en cola" } ?: activos.firstOrNull()
        val espera = activos.isNotEmpty() && activos.all { it.estado == "esperando" || it.estado == "en cola" } &&
            activos.any { it.estado == "esperando" }
        val pct = t?.takeIf { it.estado == "bajando" }?.porcentaje
        val abrir = PendingIntent.getActivity(this, 0,
            Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        return Notification.Builder(this, CANAL)
            .setSmallIcon(R.drawable.aviso)
            .setContentTitle(if (espera) "Esperando al wifi" else if (activos.size > 1) "Bajando ${activos.size} vídeos" else "Bajando")
            .setContentText(t?.titulo ?: "Preparando…")
            .apply { if (!espera) setProgress(100, pct?.toInt() ?: 0, pct == null) }
            .setContentIntent(abrir)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .build()
    }

    override fun onDestroy() {
        reloj.removeCallbacksAndMessages(null)
        despierto?.release()
        super.onDestroy()
    }

    companion object {
        private const val CANAL = "descargas"
        fun arrancar(ctx: Context) {
            try {
                ctx.startForegroundService(Intent(ctx, ServicioDescargas::class.java))
            } catch (e: IllegalStateException) {
                Log.w("Atomic Download", "sin servicio en primer plano", e)  // baja igual con la app abierta
            }
        }
    }
}
