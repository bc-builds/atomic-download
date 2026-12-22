package app.atomicdownload

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.widget.Toast

/** Recibe el enlace compartido y te deja donde estabas (o abre la app, si prefieres elegir calidad). */
class CompartirActivity : Activity() {
    override fun onCreate(estado: Bundle?) {
        super.onCreate(estado)
        val texto = intent.getStringExtra(Intent.EXTRA_TEXT).orEmpty()
        val calidad = Ajustes.rapida(this)
        if (calidad.isEmpty()) {
            startActivity(Intent(this, MainActivity::class.java).setAction(Intent.ACTION_SEND)
                .putExtra(Intent.EXTRA_TEXT, texto).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } else {
            val aviso = try {
                Motor.rapida(texto, calidad)
                "Bajando con Atomic Download"
            } catch (e: ErrorUsuario) {
                e.message
            }
            Toast.makeText(applicationContext, aviso, Toast.LENGTH_SHORT).show()
        }
        finish()
    }
}
