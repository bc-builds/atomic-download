package app.atomicdownload

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities

/** Sabe si estamos en wifi y avisa cuando cambia. */
object Red {
    @Volatile var wifi = false
        private set

    fun vigilar(ctx: Context, alCambiar: () -> Unit) {
        val cm = ctx.getSystemService(ConnectivityManager::class.java)
        wifi = esWifi(cm.getNetworkCapabilities(cm.activeNetwork))
        cm.registerDefaultNetworkCallback(object : ConnectivityManager.NetworkCallback() {
            override fun onCapabilitiesChanged(red: Network, c: NetworkCapabilities) = poner(esWifi(c))
            override fun onLost(red: Network) = poner(false)
            private fun poner(v: Boolean) {
                if (v == wifi) return
                wifi = v
                alCambiar()
            }
        })
    }

    private fun esWifi(c: NetworkCapabilities?) = c != null &&
        (c.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || c.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET))
}
