package app.atomicdownload

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Typeface
import android.os.Bundle
import android.text.TextUtils
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.webkit.CookieManager
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.LinearLayout
import android.widget.TextView

/** La web de verdad, para que entres en tu cuenta. La app no ve ni guarda la contraseña. */
class SesionActivity : Activity() {
    private lateinit var web: WebView
    private lateinit var direccion: TextView

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(estado: Bundle?) {
        super.onCreate(estado)
        val sitio = intent.getStringExtra(SITIO) ?: return finish()

        direccion = texto("", Color.BLACK, BLANCO).apply {
            isSingleLine = true
            ellipsize = TextUtils.TruncateAt.START
        }
        val cancelar = texto("Cancelar", Color.BLACK, BLANCO).apply { setOnClickListener { finish() } }
        val listo = texto("Ya he entrado", BLANCO, Color.BLACK).apply {
            setOnClickListener {
                Sesiones.anotar(applicationContext, sitio)
                setResult(RESULT_OK)
                finish()
            }
        }
        val barra = LinearLayout(this).apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(direccion, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            addView(cancelar)
            addView(listo)
        }
        web = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            CookieManager.getInstance().setAcceptCookie(true)
            webViewClient = object : WebViewClient() {
                // nada de saltar a otras apps ni a páginas sin cifrar
                override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest) = r.url.scheme != "https"
                override fun onPageStarted(v: WebView, url: String, icono: Bitmap?) = mostrar(url)
                override fun doUpdateVisitedHistory(v: WebView, url: String, recarga: Boolean) = mostrar(url)
            }
        }
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.BLACK)
            addView(barra, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addView(web, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
        })
        web.loadUrl(Sesiones.entrada(sitio))
    }

    private fun mostrar(url: String) {
        direccion.text = android.net.Uri.parse(url).host.orEmpty()
    }

    private fun texto(t: String, fondo: Int, letra: Int) = TextView(this).apply {
        text = t
        textSize = 14f
        typeface = Typeface.MONOSPACE
        setTextColor(letra)
        setBackgroundColor(fondo)
        val p = (14 * resources.displayMetrics.density).toInt()
        setPadding(p, p, p, p)
        textAlignment = View.TEXT_ALIGNMENT_VIEW_START
    }

    @Deprecated("Atrás dentro de la web; si no hay más, se cierra")
    @Suppress("DEPRECATION")
    override fun onBackPressed() {
        if (web.canGoBack()) web.goBack() else super.onBackPressed()
    }

    override fun onDestroy() {
        if (::web.isInitialized) web.destroy()
        super.onDestroy()
    }

    companion object {
        private const val SITIO = "sitio"
        private val BLANCO = Color.rgb(0xED, 0xED, 0xED)
        fun intent(ctx: Context, sitio: String): Intent =
            Intent(ctx, SesionActivity::class.java).putExtra(SITIO, sitio)
    }
}
