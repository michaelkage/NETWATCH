package com.michaelkage.netwatch

import android.Manifest
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.material3.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

private val Background = Color(0xFF0B1016)
private val Panel = Color(0xFF121B24)
private val Accent = Color(0xFF55C4EE)
private val Muted = Color(0xFF91A3B2)
private val Warning = Color(0xFFE6AD68)
private val Border = Color(0xFF293B49)
private val Cyan = Color(0xFF82D5EE)

private data class TargetStatus(val success: Boolean, val latency: Double?, val error: String?, val timestamp: Long)

class MainActivity : ComponentActivity() {
    private var targets by mutableStateOf(listOf("1.1.1.1:443"))
    private val results = mutableStateMapOf<String, TargetStatus>()
    private val historyRows = mutableStateListOf<HistorySample>()
    private val historyExecutor = Executors.newSingleThreadExecutor()
    private val historyLoadPending = AtomicBoolean(false)
    private val mainHandler = Handler(Looper.getMainLooper())
    private var running by mutableStateOf(false)
    private var historyCount by mutableStateOf(0L)
    private var intervalSeconds by mutableIntStateOf(60)
    private var networkValidated by mutableStateOf(false)
    private var failureAlerts by mutableStateOf(true)
    private var latencyAlerts by mutableStateOf(false)
    private var latencyThresholdMs by mutableIntStateOf(500)
    private var status by mutableStateOf("MONITORING STOPPED")

    private val permission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted || Build.VERSION.SDK_INT < 33) startMonitoring()
        else status = "ALLOW NOTIFICATIONS FOR BACKGROUND MONITORING"
    }
    private val exportDocument = registerForActivityResult(ActivityResultContracts.CreateDocument("text/csv")) { uri ->
        if (uri != null) {
            historyExecutor.execute {
                val result = runCatching {
                    val output = contentResolver.openOutputStream(uri) ?: error("Could not open destination")
                    output.bufferedWriter(Charsets.UTF_8).use { writer ->
                        MonitorDatabase(applicationContext).use { database -> database.writeCsv(writer) }
                    }
                }
                mainHandler.post {
                    status = if (result.isSuccess) "CSV EXPORT COMPLETE" else "CSV EXPORT FAILED"
                }
            }
        }
    }
    private val receiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action == MonitorService.ACTION_NETWORK_STATE) {
                networkValidated = intent.getBooleanExtra(MonitorService.EXTRA_NETWORK_VALIDATED, false)
                status = when {
                    !running && networkValidated -> "INTERNET AVAILABLE"
                    !running -> "MONITORING STOPPED"
                    networkValidated -> "INTERNET AVAILABLE • PROBES RESUMED"
                    else -> "INTERNET UNAVAILABLE • PROBES PAUSED"
                }
                return
            }
            if (intent?.action != MonitorService.ACTION_RESULT) return
            val host = intent.getStringExtra(MonitorService.EXTRA_HOST) ?: return
            results[host] = TargetStatus(
                intent.getBooleanExtra(MonitorService.EXTRA_SUCCESS, false),
                if (intent.hasExtra(MonitorService.EXTRA_LATENCY)) intent.getDoubleExtra(MonitorService.EXTRA_LATENCY, -1.0).takeIf { it >= 0 } else null,
                intent.getStringExtra(MonitorService.EXTRA_ERROR),
                intent.getLongExtra(MonitorService.EXTRA_TIMESTAMP, System.currentTimeMillis())
            )
            historyCount = intent.getLongExtra(MonitorService.EXTRA_HISTORY_COUNT, historyCount)
            status = if (!networkValidated) "INTERNET UNAVAILABLE • PROBES PAUSED" else "${results.values.count { it.success }} / ${targets.size} TARGETS RESPONDING"
            loadHistory()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val saved = getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY_TARGETS, null)
        targets = saved?.split("\n")?.mapNotNull { ProbeTarget.parse(it)?.display }
            ?.distinct()?.ifEmpty { listOf("1.1.1.1:443") } ?: listOf("1.1.1.1:443")
        val preferences = getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        intervalSeconds = preferences.getInt(KEY_INTERVAL_SECONDS, 60).coerceIn(10, 60)
        failureAlerts = preferences.getBoolean(KEY_FAILURE_ALERTS, true)
        latencyAlerts = preferences.getBoolean(KEY_LATENCY_ALERTS, false)
        latencyThresholdMs = preferences.getInt(KEY_LATENCY_THRESHOLD_MS, 500).coerceIn(100, 5000)
        val filter = IntentFilter().apply {
            addAction(MonitorService.ACTION_RESULT)
            addAction(MonitorService.ACTION_NETWORK_STATE)
        }
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(receiver, filter, Context.RECEIVER_NOT_EXPORTED)
        else {
            @Suppress("DEPRECATION")
            registerReceiver(receiver, filter)
        }
        loadHistory()

        setContent {
            MaterialTheme(
                colorScheme = darkColorScheme(
                    primary = Accent,
                    secondary = Cyan,
                    background = Background,
                    surface = Panel,
                    onPrimary = Background,
                    onBackground = Color.White,
                    onSurface = Color.White,
                    error = Warning
                )
            ) {
                Surface(Modifier.fillMaxSize(), color = Background) {
                    var input by remember { mutableStateOf("") }
                    var historyFilter by remember { mutableStateOf("ALL") }
                    var selectedSection by remember { mutableStateOf("Home") }
                    var showAdvancedChecks by remember { mutableStateOf(false) }
                    val filteredHistory = historyRows.filter { historyFilter == "ALL" || it.host == historyFilter }
                    val latencyPoints = filteredHistory.filter { it.success && it.latency != null }.take(20).reversed()
                    Column(
                        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(13.dp)
                    ) {
                        Row(
                            Modifier.fillMaxWidth().padding(bottom = 2.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(11.dp)
                        ) {
                            Surface(
                                shape = RoundedCornerShape(12.dp),
                                color = Accent.copy(alpha = 0.12f),
                                border = androidx.compose.foundation.BorderStroke(1.dp, Accent.copy(alpha = 0.35f))
                            ) {
                                Icon(Icons.Rounded.WifiTethering, contentDescription = "NETWATCH", tint = Accent,
                                    modifier = Modifier.padding(9.dp).size(25.dp))
                            }
                            Column(Modifier.weight(1f)) {
                                Text("NETWATCH", color = Color.White, fontSize = 20.sp, fontWeight = FontWeight.ExtraBold, letterSpacing = 2.sp)
                                Text("SIGNAL OBSERVATORY", color = Muted, fontSize = 9.sp, letterSpacing = 1.5.sp)
                            }
                            Surface(shape = RoundedCornerShape(50), color = if (running) Accent.copy(alpha = 0.13f) else Panel) {
                                Text(if (running) "LIVE" else "STANDBY", color = if (running) Accent else Muted,
                                    fontSize = 9.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(horizontal = 11.dp, vertical = 7.dp))
                            }
                        }
                        Row(
                            Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            listOf("Home", "Devices", "History", "Settings").forEach { section ->
                                FilterChip(
                                    selected = selectedSection == section,
                                    onClick = { selectedSection = section },
                                    label = { Text(section) }
                                )
                            }
                        }
                        if (selectedSection == "Home") {
                        Column(Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(24.dp)).border(1.dp, Border, RoundedCornerShape(24.dp)).padding(20.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                            Text(if (running) "LIVE MONITOR" else "STANDBY", color = Muted, fontSize = 11.sp)
                            Spacer(Modifier.height(12.dp))
                            Surface(shape = CircleShape, color = if (running) Accent.copy(alpha = 0.14f) else Panel,
                                border = androidx.compose.foundation.BorderStroke(1.dp, if (running) Accent.copy(alpha = 0.55f) else Border)) {
                                Column(Modifier.padding(horizontal = 35.dp, vertical = 25.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                                    Text(if (!running) "STANDBY" else if (!networkValidated) "NO INTERNET" else if (results.values.any { it.success }) "ONLINE" else "CHECKING",
                                        color = if (running && networkValidated && results.values.any { it.success }) Accent else Warning, fontSize = 17.sp, fontWeight = FontWeight.Bold)
                                    Text("${results.values.count { it.success }} / ${targets.size}", color = Color.White, fontSize = 28.sp, fontWeight = FontWeight.Bold)
                                    Text("CHECKS RESPONDING", color = Muted, fontSize = 9.sp)
                                }
                            }
                            Spacer(Modifier.height(10.dp))
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Icon(if (networkValidated) Icons.Rounded.CheckCircle else Icons.Rounded.CloudOff,
                                    contentDescription = null, tint = if (networkValidated) Accent else Warning, modifier = Modifier.size(14.dp))
                                Text(status, color = if (running && !networkValidated) Warning else Muted, fontSize = 10.sp)
                            }
                        }

                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            Button(onClick = { requestStart() }, enabled = !running && targets.isNotEmpty(), modifier = Modifier.weight(1f),
                                colors = ButtonDefaults.buttonColors(containerColor = Accent)) {
                                Icon(Icons.Rounded.PlayArrow, contentDescription = null, tint = Background, modifier = Modifier.size(18.dp))
                                Text("START MONITOR", color = Background, fontWeight = FontWeight.Bold)
                            }
                            OutlinedButton(onClick = { stopMonitoring() }, enabled = running, modifier = Modifier.weight(1f)) {
                                Icon(Icons.Rounded.Stop, contentDescription = null, modifier = Modifier.size(17.dp))
                                Spacer(Modifier.width(5.dp))
                                Text("STOP")
                            }
                        }

                        Row(Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(16.dp)).padding(15.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                            Metric("CHECKS", targets.mapNotNull { ProbeTarget.parse(it)?.protocol }.distinct().joinToString(" / ").ifEmpty { "NONE" })
                            Metric("CHECK RATE", "${intervalSeconds}s")
                            Metric("POWER MODE", when { intervalSeconds >= 60 -> "ECO"; intervalSeconds >= 30 -> "BALANCED"; else -> "FAST" })
                        }
                        Row(
                            Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(14.dp)).padding(12.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(7.dp)
                        ) {
                            Column(Modifier.weight(1f)) {
                                Text("CHECK FREQUENCY", color = Muted, fontSize = 9.sp, fontWeight = FontWeight.Bold)
                                Text("Slower checks use less battery and data.", color = Muted, fontSize = 9.sp)
                            }
                            listOf(10, 30, 60).forEach { seconds ->
                                FilterChip(
                                    selected = intervalSeconds == seconds,
                                    onClick = {
                                        intervalSeconds = seconds
                                        getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                                            .putInt(KEY_INTERVAL_SECONDS, seconds).apply()
                                        if (running) updateServiceTargets()
                                    },
                                    label = { Text(when (seconds) { 10 -> "FAST"; 30 -> "30s"; else -> "ECO" }, fontSize = 9.sp) }
                                )
                            }
                        }
                        Row(
                            Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(16.dp))
                                .border(1.dp, Border, RoundedCornerShape(16.dp)).padding(14.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(12.dp)
                        ) {
                            Icon(Icons.Rounded.BatterySaver, contentDescription = null, tint = Accent, modifier = Modifier.size(27.dp))
                            Column(Modifier.weight(1f)) {
                                Text("BATTERY-FRIENDLY BY DEFAULT", color = Accent, fontSize = 10.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.6.sp)
                                Text("60-second ECO checks. When the screen is off or Android Battery Saver is on, checks automatically stretch to 120 seconds. Only two probes run at once.",
                                    color = Muted, fontSize = 10.sp, lineHeight = 15.sp)
                                Text("When Android reports no validated internet, active probes pause instead of retrying over and over.",
                                    color = Muted, fontSize = 10.sp, lineHeight = 15.sp)
                            }
                        }
                        }
                        if (selectedSection == "Settings") {
                        Column(
                            Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(16.dp)).padding(14.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                                Icon(Icons.Rounded.NotificationsActive, contentDescription = null, tint = Accent, modifier = Modifier.size(17.dp))
                                Text("ALERT RULES", color = Accent, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                            }
                            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                                Column(Modifier.weight(1f)) {
                                    Text("Target failure alerts", color = Color.White, fontSize = 12.sp)
                                    Text("Notify when a target first becomes unreachable", color = Muted, fontSize = 9.sp)
                                }
                                Switch(checked = failureAlerts, onCheckedChange = {
                                    failureAlerts = it
                                    getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean(KEY_FAILURE_ALERTS, it).apply()
                                })
                            }
                            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                                Column(Modifier.weight(1f)) {
                                    Text("High latency alerts", color = Color.White, fontSize = 12.sp)
                                    Text("Notify when successful probe latency crosses the threshold", color = Muted, fontSize = 9.sp)
                                }
                                Switch(checked = latencyAlerts, onCheckedChange = {
                                    latencyAlerts = it
                                    getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean(KEY_LATENCY_ALERTS, it).apply()
                                })
                            }
                            if (latencyAlerts) {
                                Text("LATENCY THRESHOLD • $latencyThresholdMs ms", color = Muted, fontSize = 10.sp)
                                Slider(
                                    value = latencyThresholdMs.toFloat(),
                                    onValueChange = { latencyThresholdMs = it.toInt() },
                                    onValueChangeFinished = {
                                        getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                                            .putInt(KEY_LATENCY_THRESHOLD_MS, latencyThresholdMs).apply()
                                    },
                                    valueRange = 100f..5000f,
                                    steps = 48
                                )
                            }
                            Text("Alerts fire on threshold transitions, not on every probe round.", color = Muted, fontSize = 9.sp)
                        }
                        OutlinedButton(onClick = { showAdvancedChecks = !showAdvancedChecks }, modifier = Modifier.fillMaxWidth()) {
                            Icon(Icons.Rounded.Tune, contentDescription = null, modifier = Modifier.size(17.dp))
                            Spacer(Modifier.width(8.dp))
                            Text(if (showAdvancedChecks) "Hide advanced checks" else "Advanced checks and servers")
                        }
                        Text("Optional controls. NETWATCH works with its built-in checks without changing anything here.", color = Muted, fontSize = 10.sp)
                        if (showAdvancedChecks) {
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedTextField(input, { input = it }, Modifier.weight(1f), label = { Text("TCP host[:port] • dns://host • https://URL") }, singleLine = true,
                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
                            Button(onClick = {
                                val host = input.trim()
                                when {
                                    ProbeTarget.parse(host) == null -> status = "USE HOST[:PORT], dns://HOST OR https://URL"
                                    targets.any { it.equals(host, true) } -> status = "TARGET ALREADY EXISTS"
                                    else -> {
                                        targets = targets + ProbeTarget.parse(host)!!.display
                                        saveTargets()
                                        if (running) updateServiceTargets()
                                        input = ""
                                    }
                                }
                            }, colors = ButtonDefaults.buttonColors(containerColor = Accent), contentPadding = PaddingValues(horizontal = 14.dp, vertical = 14.dp)) {
                                Icon(Icons.Rounded.Add, contentDescription = null, tint = Background, modifier = Modifier.size(17.dp))
                                Text("ADD", color = Background, fontWeight = FontWeight.Bold)
                            }
                        }
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                            Text("MONITORED TARGETS", color = Accent, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                            Text("${targets.size} CONFIGURED", color = Muted, fontSize = 9.sp)
                        }
                        targets.forEach { host ->
                            val sample = results[host]
                            Row(Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(14.dp)).padding(13.dp),
                                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Column(Modifier.weight(1f)) {
                                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                                        Icon(
                                            when (ProbeTarget.parse(host)?.protocol) {
                                                ProbeProtocol.DNS -> Icons.Rounded.Dns
                                                ProbeProtocol.HTTPS -> Icons.Rounded.Language
                                                else -> Icons.Rounded.NetworkCheck
                                            },
                                            contentDescription = null, tint = Cyan, modifier = Modifier.size(16.dp)
                                        )
                                        Text(host, color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                                    }
                                    val line = when {
                                        sample == null -> "WAITING FOR FIRST PROBE"
                                        sample.success -> "ONLINE • " + String.format(Locale.US, "%.1f ms", sample.latency)
                                        else -> "OFFLINE • " + (sample.error ?: "Connection failed")
                                    }
                                    Text(line, color = if (sample?.success == true) Accent else if (sample == null) Muted else Warning, fontSize = 10.sp, maxLines = 2)
                                    if (sample != null) {
                                        Text("LAST CHECK • ${SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(Date(sample.timestamp))}",
                                            color = Muted, fontSize = 9.sp)
                                    }
                                }
                                TextButton(onClick = {
                                    targets = targets.filterNot { it == host }
                                    results.remove(host)
                                    saveTargets()
                                    if (running) updateServiceTargets()
                                }) {
                                    Icon(Icons.Rounded.DeleteOutline, contentDescription = "Remove target", tint = Warning, modifier = Modifier.size(17.dp))
                                }
                            }
                        }
                        }

                        }
                        if (selectedSection == "History") {
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                                Icon(Icons.Rounded.History, contentDescription = null, tint = Accent, modifier = Modifier.size(17.dp))
                                Text("RECENT CHECKS", color = Accent, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                            }
                            OutlinedButton(
                                onClick = { exportDocument.launch("netwatch-history-${System.currentTimeMillis()}.csv") },
                                enabled = historyCount > 0,
                                contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp)
                            ) {
                                Icon(Icons.Rounded.FileDownload, contentDescription = null, modifier = Modifier.size(15.dp), tint = Accent)
                                Spacer(Modifier.width(4.dp))
                                Text("EXPORT CSV", fontSize = 9.sp, color = Accent)
                            }
                        }
                        Text("${filteredHistory.size} / ${historyRows.size} recent samples shown • export includes full history", color = Muted, fontSize = 9.sp)
                        if (historyRows.isNotEmpty()) {
                            Row(
                                Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                                horizontalArrangement = Arrangement.spacedBy(8.dp)
                            ) {
                                FilterChip(selected = historyFilter == "ALL", onClick = { historyFilter = "ALL" }, label = { Text("ALL") })
                                targets.forEach { host ->
                                    FilterChip(selected = historyFilter == host, onClick = { historyFilter = host }, label = { Text(host) })
                                }
                            }
                            if (latencyPoints.size >= 2) {
                                val minLatency = latencyPoints.minOf { it.latency!! }
                                val maxLatency = latencyPoints.maxOf { it.latency!! }
                                Column(Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(14.dp)).padding(12.dp)) {
                                    Text("LATENCY TREND • ${latencyPoints.size} SUCCESSFUL PROBES", color = Muted, fontSize = 9.sp)
                                    Canvas(Modifier.fillMaxWidth().height(76.dp)) {
                                        val range = (maxLatency - minLatency).coerceAtLeast(1.0)
                                        val points = latencyPoints.mapIndexed { index, sample ->
                                            Offset(
                                                x = if (latencyPoints.size == 1) 0f else size.width * index / (latencyPoints.size - 1),
                                                y = size.height - (((sample.latency!! - minLatency) / range).toFloat() * (size.height - 8f)) - 4f
                                            )
                                        }
                                        points.zipWithNext().forEach { (start, end) ->
                                            drawLine(Accent, start, end, strokeWidth = 3f, cap = StrokeCap.Round)
                                        }
                                    }
                                    Text("${String.format(Locale.US, "%.1f", minLatency)}–${String.format(Locale.US, "%.1f", maxLatency)} ms • oldest → newest",
                                        color = Muted, fontSize = 9.sp)
                                }
                            }
                        }
                        if (filteredHistory.isEmpty()) {
                            Text(if (historyRows.isEmpty()) "No probe samples yet. Start monitoring to build your local history." else "No samples for this target yet.",
                                color = Muted, fontSize = 11.sp)
                        } else {
                            filteredHistory.forEach { sample ->
                                Row(
                                    Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(12.dp)).padding(horizontal = 12.dp, vertical = 10.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                                ) {
                                    Column(Modifier.weight(1f)) {
                                        Text(sample.host, color = Color.White, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                                        Text(
                                            SimpleDateFormat("MMM d • HH:mm:ss", Locale.getDefault()).format(Date(sample.timestamp)),
                                            color = Muted, fontSize = 9.sp
                                        )
                                    }
                                    Column(horizontalAlignment = Alignment.End) {
                                        Text(if (sample.success) "ONLINE" else "FAILED",
                                            color = if (sample.success) Accent else Warning, fontSize = 10.sp, fontWeight = FontWeight.Bold)
                                        Text(sample.latency?.let { String.format(Locale.US, "%.1f ms", it) } ?: (sample.error ?: "No response"),
                                            color = Muted, fontSize = 9.sp, maxLines = 1)
                                    }
                                }
                            }
                        }
                        Text("History is stored locally on this device (latest 50 samples shown).", color = Muted, fontSize = 10.sp)
                        }
                        if (selectedSection == "Devices") {
                            Column(
                                Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(18.dp))
                                    .border(1.dp, Border, RoundedCornerShape(18.dp)).padding(18.dp),
                                verticalArrangement = Arrangement.spacedBy(10.dp)
                            ) {
                                Icon(Icons.Rounded.Wifi, contentDescription = null, tint = Accent, modifier = Modifier.size(25.dp))
                                Text("YOUR NETWORK", color = Color.White, fontSize = 16.sp, fontWeight = FontWeight.Bold)
                                Text(
                                    if (networkValidated) "Android confirms that this network has internet access."
                                    else "Android has not confirmed an active internet connection.",
                                    color = if (networkValidated) Accent else Warning,
                                    fontSize = 12.sp
                                )
                                Text(
                                    "A complete list of devices connected to your router is not exposed by Android to ordinary apps. NETWATCH will not pretend to know which devices are online or run a hidden network scan. Router-backed discovery is a separate capability still being developed.",
                                    color = Muted, fontSize = 11.sp, lineHeight = 17.sp
                                )
                            }
                        }
                        Text("ANDROID • EARLY ACCESS", color = Muted, fontSize = 9.sp)
                    }
                }
            }
        }
    }

    private fun loadHistory() {
        if (historyExecutor.isShutdown || !historyLoadPending.compareAndSet(false, true)) return
        historyExecutor.execute {
            try {
                val snapshot = runCatching {
                    MonitorDatabase(applicationContext).use { database ->
                        database.recentSamples(50) to database.sampleCount()
                    }
                }.getOrNull()
                if (snapshot != null) {
                    mainHandler.post {
                        historyRows.clear()
                        historyRows.addAll(snapshot.first)
                        historyCount = snapshot.second
                    }
                }
            } finally {
                historyLoadPending.set(false)
            }
        }
    }

    @Composable private fun Metric(label: String, value: String) {
        Column { Text(label, color = Muted, fontSize = 9.sp); Text(value, color = Color.White, fontSize = 12.sp, fontWeight = FontWeight.SemiBold) }
    }

    private fun validHost(host: String) = ProbeTarget.parse(host) != null
    private fun saveTargets() {
        getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(KEY_TARGETS, targets.joinToString("\n")).apply()
    }
    private fun requestStart() {
        if (targets.isEmpty()) { status = "ADD AT LEAST ONE TARGET"; return }
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            permission.launch(Manifest.permission.POST_NOTIFICATIONS)
        else startMonitoring()
    }
    private fun startMonitoring() {
        val intent = Intent(this, MonitorService::class.java).apply {
            action = MonitorService.ACTION_START
            putStringArrayListExtra(MonitorService.EXTRA_TARGETS, ArrayList(targets))
            putExtra(MonitorService.EXTRA_INTERVAL_SECONDS, intervalSeconds)
        }
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(intent) else startService(intent)
        running = true
        status = "STARTING MONITOR"
    }
    private fun updateServiceTargets() {
        startService(Intent(this, MonitorService::class.java).apply {
            action = MonitorService.ACTION_UPDATE
            putStringArrayListExtra(MonitorService.EXTRA_TARGETS, ArrayList(targets))
            putExtra(MonitorService.EXTRA_INTERVAL_SECONDS, intervalSeconds)
        })
    }
    private fun stopMonitoring() {
        stopService(Intent(this, MonitorService::class.java))
        running = false
        results.clear()
        status = "MONITORING STOPPED"
    }
    override fun onDestroy() {
        unregisterReceiver(receiver)
        historyExecutor.shutdownNow()
        mainHandler.removeCallbacksAndMessages(null)
        super.onDestroy()
    }

    companion object {
        private const val PREFS = "netwatch_settings"
        private const val KEY_TARGETS = "targets"
        private const val KEY_INTERVAL_SECONDS = "interval_seconds"
        private const val KEY_FAILURE_ALERTS = "failure_alerts"
        private const val KEY_LATENCY_ALERTS = "latency_alerts"
        private const val KEY_LATENCY_THRESHOLD_MS = "latency_threshold_ms"
    }
}
