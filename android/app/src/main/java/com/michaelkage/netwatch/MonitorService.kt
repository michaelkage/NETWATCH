package com.michaelkage.netwatch

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.net.URL
import javax.net.ssl.HttpsURLConnection
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit
import java.util.concurrent.ConcurrentHashMap

class MonitorService : Service() {
    private val scheduler = Executors.newScheduledThreadPool(MAX_CONCURRENT_PROBES)
    private val scheduledProbes = ConcurrentHashMap<String, ScheduledFuture<*>>()
    private val inFlight = ConcurrentHashMap.newKeySet<String>()
    private var scheduledIntervalSeconds = DEFAULT_INTERVAL_SECONDS
    private val database by lazy { MonitorDatabase(applicationContext) }
    @Volatile private var targets: List<String> = listOf(DEFAULT_TARGET)
    @Volatile private var intervalSeconds = DEFAULT_INTERVAL_SECONDS
    @Volatile private var active = false
    private val previousFailure = ConcurrentHashMap<String, Boolean>()
    private val previousSlow = ConcurrentHashMap<String, Boolean>()

    private fun scheduleTargets() {
        val endpoints = targets.mapNotNull { ProbeTarget.parse(it) }
        val desired = endpoints.map { it.display }.toSet()

        scheduledProbes.entries.toList().forEach { (host, future) ->
            if (host !in desired && scheduledProbes.remove(host, future)) future.cancel(false)
        }

        if (scheduledIntervalSeconds != intervalSeconds) {
            scheduledProbes.values.forEach { it.cancel(false) }
            scheduledProbes.clear()
            scheduledIntervalSeconds = intervalSeconds
        }

        endpoints.forEach { endpoint ->
            scheduledProbes.computeIfAbsent(endpoint.display) {
                scheduler.scheduleWithFixedDelay({
                    // A slow target never overlaps its own probe, while other targets
                    // continue on their own cadence using the remaining bounded workers.
                    if (active && inFlight.add(endpoint.display)) {
                        try {
                            // Keep the periodic schedule alive even if persistence or
                            // notification delivery fails for an individual sample.
                            runCatching { executeProbe(endpoint) }
                        } finally {
                            inFlight.remove(endpoint.display)
                        }
                    }
                }, 0L, intervalSeconds.toLong(), TimeUnit.SECONDS)
            }
        }
        updateNotification("Monitoring ${endpoints.size} targets • independent ${intervalSeconds}s cadence")
    }

    private fun executeProbe(endpoint: ProbeTarget) {
        val result = runCatching { runProbe(endpoint) }
        val success = result.isSuccess
        val latency = result.getOrNull()
        val diagnostic = result.exceptionOrNull()?.let {
            ProbeDiagnostics.describe(endpoint.protocol, it)
        }
        val error = diagnostic?.let { "${it.code}: ${it.message}" }
        val timestamp = System.currentTimeMillis()
        database.record(endpoint.display, timestamp, success, latency, error)

        // A target removed while its probe was running may still be journaled, but it
        // must not emit a stale UI update or notification after removal.
        if (active && targets.contains(endpoint.display)) {
            evaluateAlerts(endpoint.display, success, latency, error)
            sendBroadcast(Intent(ACTION_RESULT).apply {
                setPackage(packageName)
                putExtra(EXTRA_HOST, endpoint.display)
                putExtra(EXTRA_SUCCESS, success)
                if (latency != null) putExtra(EXTRA_LATENCY, latency)
                putExtra(EXTRA_ERROR, error)
                putExtra(EXTRA_DIAGNOSTIC_CODE, diagnostic?.code)
                putExtra(EXTRA_TIMESTAMP, timestamp)
                putExtra(EXTRA_HISTORY_COUNT, database.sampleCount())
            })
        }
    }

    private fun runProbe(target: ProbeTarget): Double {
        val started = System.nanoTime()
        when (target.protocol) {
            ProbeProtocol.TCP -> Socket().use {
                it.connect(InetSocketAddress(target.host, target.port), CONNECT_TIMEOUT_MS)
            }
            ProbeProtocol.DNS -> {
                val addresses = InetAddress.getAllByName(target.host)
                check(addresses.isNotEmpty()) { "DNS returned no addresses" }
            }
            ProbeProtocol.HTTPS -> {
                val connection = (URL(target.url ?: error("Missing HTTPS URL")).openConnection() as HttpsURLConnection)
                try {
                    connection.connectTimeout = CONNECT_TIMEOUT_MS
                    connection.readTimeout = READ_TIMEOUT_MS
                    connection.requestMethod = "HEAD"
                    connection.instanceFollowRedirects = true
                    val code = connection.responseCode
                    if (code !in 200..399) throw HttpStatusException(code)
                } finally {
                    connection.disconnect()
                }
            }
        }
        return (System.nanoTime() - started) / 1_000_000.0
    }

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_START -> {
                targets = sanitize(intent.getStringArrayListExtra(EXTRA_TARGETS))
                intervalSeconds = sanitizeInterval(intent.getIntExtra(EXTRA_INTERVAL_SECONDS, DEFAULT_INTERVAL_SECONDS))
                active = true
                val note = buildNotification("Starting • ${targets.size} targets")
                if (Build.VERSION.SDK_INT >= 34) startForeground(NOTIFICATION_ID, note, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
                else startForeground(NOTIFICATION_ID, note)
                scheduleTargets()
            }
            ACTION_UPDATE -> {
                targets = sanitize(intent.getStringArrayListExtra(EXTRA_TARGETS))
                intervalSeconds = sanitizeInterval(intent.getIntExtra(EXTRA_INTERVAL_SECONDS, intervalSeconds))
                if (targets.isEmpty()) stopSelf() else scheduleTargets()
            }
            ACTION_STOP -> stopSelf()
        }
        return START_NOT_STICKY
    }

    private fun sanitize(values: ArrayList<String>?): List<String> =
        values.orEmpty().mapNotNull { ProbeTarget.parse(it)?.display }.distinct()

    private fun sanitizeInterval(seconds: Int): Int = seconds.coerceIn(5, 60)

    private fun createNotificationChannel() {
        val manager = getSystemService(NotificationManager::class.java)
        val channel = NotificationChannel(CHANNEL_ID, "NETWATCH monitoring", NotificationManager.IMPORTANCE_LOW)
        val alerts = NotificationChannel(ALERT_CHANNEL_ID, "NETWATCH alerts", NotificationManager.IMPORTANCE_DEFAULT).apply {
            description = "Target outage and latency threshold alerts"
        }
        manager.createNotificationChannel(channel)
        manager.createNotificationChannel(alerts)
    }

    private fun buildNotification(message: String): Notification =
        Notification.Builder(this, CHANNEL_ID).setContentTitle("NETWATCH • ${targets.size} targets")
            .setContentText(message).setSmallIcon(android.R.drawable.stat_notify_sync).setOngoing(true).build()

    private fun evaluateAlerts(host: String, success: Boolean, latency: Double?, error: String?) {
        val preferences = getSharedPreferences(PREFS, MODE_PRIVATE)
        val failureEnabled = preferences.getBoolean(KEY_FAILURE_ALERTS, true)
        val latencyThreshold = preferences.getInt(KEY_LATENCY_THRESHOLD_MS, DEFAULT_LATENCY_THRESHOLD_MS).coerceIn(100, 5000)
        val failedBefore = previousFailure.put(host, !success) ?: false
        if (failureEnabled && !success && !failedBefore) {
            postAlert(host, "TARGET UNREACHABLE", error ?: "Probe failed", ALERT_ID_BASE + (host.hashCode().and(0x1fffffff) * 2))
        }
        val slowNow = success && latency != null && latency >= latencyThreshold
        val slowBefore = previousSlow.put(host, slowNow) ?: false
        if (preferences.getBoolean(KEY_LATENCY_ALERTS, false) && slowNow && !slowBefore) {
            postAlert(host, "LATENCY ABOVE ${latencyThreshold} ms", String.format(java.util.Locale.US, "%.1f ms response time", latency),
                ALERT_ID_BASE + (host.hashCode().and(0x1fffffff) * 2) + 1)
        }
    }

    private fun postAlert(host: String, title: String, message: String, id: Int) {
        val notification = Notification.Builder(this, ALERT_CHANNEL_ID)
            .setContentTitle("NETWATCH • $title")
            .setContentText("$host — $message")
            .setStyle(Notification.BigTextStyle().bigText("$host\\n$message"))
            .setSmallIcon(android.R.drawable.stat_notify_error)
            .setAutoCancel(true)
            .build()
        getSystemService(NotificationManager::class.java).notify(id, notification)
    }

    private fun updateNotification(message: String) {
        getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, buildNotification(message))
    }

    override fun onDestroy() {
        active = false
        scheduledProbes.values.forEach { it.cancel(true) }
        scheduledProbes.clear()
        scheduler.shutdownNow()
        database.close()
        stopForeground(STOP_FOREGROUND_REMOVE)
        super.onDestroy()
    }
    override fun onBind(intent: Intent?): IBinder? = null

    companion object {
        const val ACTION_START = "com.michaelkage.netwatch.START"
        const val ACTION_UPDATE = "com.michaelkage.netwatch.UPDATE"
        const val ACTION_STOP = "com.michaelkage.netwatch.STOP"
        const val ACTION_RESULT = "com.michaelkage.netwatch.RESULT"
        const val EXTRA_TARGETS = "targets"
        const val EXTRA_INTERVAL_SECONDS = "interval_seconds"
        const val EXTRA_HOST = "host"
        const val EXTRA_SUCCESS = "success"
        const val EXTRA_LATENCY = "latency"
        const val EXTRA_ERROR = "error"
        const val EXTRA_DIAGNOSTIC_CODE = "diagnostic_code"
        const val EXTRA_TIMESTAMP = "timestamp"
        const val EXTRA_HISTORY_COUNT = "history_count"
        private const val DEFAULT_TARGET = "1.1.1.1:443"
        private const val CHANNEL_ID = "netwatch_monitor"
        private const val ALERT_CHANNEL_ID = "netwatch_alerts"
        private const val PREFS = "netwatch_settings"
        private const val KEY_FAILURE_ALERTS = "failure_alerts"
        private const val KEY_LATENCY_ALERTS = "latency_alerts"
        private const val KEY_LATENCY_THRESHOLD_MS = "latency_threshold_ms"
        private const val DEFAULT_LATENCY_THRESHOLD_MS = 500
        private const val ALERT_ID_BASE = 7400
        private const val NOTIFICATION_ID = 7301
        private const val CONNECT_TIMEOUT_MS = 1800
        private const val READ_TIMEOUT_MS = 2500
        private const val DEFAULT_INTERVAL_SECONDS = 5
        private const val MAX_CONCURRENT_PROBES = 4
    }
}
