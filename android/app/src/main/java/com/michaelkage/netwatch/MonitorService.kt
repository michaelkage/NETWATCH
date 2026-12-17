package com.michaelkage.netwatch

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import java.net.InetSocketAddress
import java.net.Socket
import java.util.Locale
import java.util.concurrent.Executors

class MonitorService : Service() {
    private val worker = Executors.newSingleThreadExecutor()
    private val handler = Handler(Looper.getMainLooper())
    private var host = "1.1.1.1"
    private var active = false

    private val probe = object : Runnable {
        override fun run() {
            if (!active) return
            val destination = host
            worker.execute {
                val started = System.nanoTime()
                val result = runCatching {
                    Socket().use { it.connect(InetSocketAddress(destination, 443), CONNECT_TIMEOUT_MS) }
                    (System.nanoTime() - started) / 1_000_000.0
                }
                val success = result.isSuccess
                val elapsed = result.getOrNull()
                val message = if (success) "TCP connection established"
                    else (result.exceptionOrNull()?.message ?: "Connection failed")
                sendBroadcast(Intent(ACTION_RESULT).apply {
                    setPackage(packageName)
                    putExtra(EXTRA_SUCCESS, success)
                    putExtra(EXTRA_LATENCY, elapsed?.let { String.format(Locale.US, "%.1f ms", it) } ?: "—")
                    putExtra(EXTRA_MESSAGE, message)
                })
                handler.post {
                    if (active) {
                        val note = if (success) String.format(Locale.US, "Online • %.1f ms", elapsed)
                            else "Target unreachable"
                        updateNotification(note)
                    }
                }
            }
            handler.postDelayed(this, PROBE_INTERVAL_MS)
        }
    }

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_START) {
            host = intent.getStringExtra(EXTRA_HOST)?.takeIf { it.isNotBlank() } ?: host
            active = true
            val notification = buildNotification("Starting • $host")
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
            } else startForeground(NOTIFICATION_ID, notification)
            handler.removeCallbacks(probe)
            handler.post(probe)
        }
        return START_NOT_STICKY
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            val channel = NotificationChannel(CHANNEL_ID, "NETWATCH monitoring", NotificationManager.IMPORTANCE_LOW)
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }

    private fun buildNotification(message: String): Notification {
        val builder = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, CHANNEL_ID)
            else @Suppress("DEPRECATION") Notification.Builder(this)
        return builder.setContentTitle("NETWATCH • $host").setContentText(message)
            .setSmallIcon(android.R.drawable.stat_notify_sync).setOngoing(true).build()
    }

    private fun updateNotification(message: String) {
        getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, buildNotification(message))
    }

    override fun onDestroy() {
        active = false
        handler.removeCallbacksAndMessages(null)
        worker.shutdownNow()
        stopForeground(STOP_FOREGROUND_REMOVE)
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    companion object {
        const val ACTION_START = "com.michaelkage.netwatch.START"
        const val ACTION_RESULT = "com.michaelkage.netwatch.RESULT"
        const val EXTRA_HOST = "host"
        const val EXTRA_SUCCESS = "success"
        const val EXTRA_LATENCY = "latency"
        const val EXTRA_MESSAGE = "message"
        private const val CHANNEL_ID = "netwatch_monitor"
        private const val NOTIFICATION_ID = 7301
        private const val CONNECT_TIMEOUT_MS = 1800
        private const val PROBE_INTERVAL_MS = 5000L
    }
}
