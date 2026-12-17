package com.michaelkage.netwatch

import android.Manifest
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat

private val Background = Color(0xFF07110E)
private val Panel = Color(0xFF101D18)
private val Accent = Color(0xFF00E69A)
private val Muted = Color(0xFF8AA99A)

class MainActivity : ComponentActivity() {
    private var online by mutableStateOf(false)
    private var latency by mutableStateOf("—")
    private var status by mutableStateOf("MONITORING STOPPED")
    private var target by mutableStateOf("1.1.1.1")
    private var running by mutableStateOf(false)

    private val notificationPermission = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted || Build.VERSION.SDK_INT < 33) startMonitoring()
        else status = "ALLOW NOTIFICATIONS FOR BACKGROUND MONITORING"
    }

    private val updates = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action != MonitorService.ACTION_RESULT) return
            online = intent.getBooleanExtra(MonitorService.EXTRA_SUCCESS, false)
            latency = intent.getStringExtra(MonitorService.EXTRA_LATENCY) ?: "—"
            status = intent.getStringExtra(MonitorService.EXTRA_MESSAGE) ?: "Monitoring"
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val filter = IntentFilter(MonitorService.ACTION_RESULT)
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(updates, filter, Context.RECEIVER_NOT_EXPORTED)
        else {
            @Suppress("DEPRECATION")
            registerReceiver(updates, filter)
        }
        setContent {
            MaterialTheme {
                Surface(Modifier.fillMaxSize(), color = Background) {
                    Column(
                        Modifier.fillMaxSize().padding(22.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(18.dp)
                    ) {
                        Text("N E T W A T C H", color = Accent, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                        Text("NETWORK COMMAND CENTRE", color = Muted, fontSize = 11.sp)
                        Spacer(Modifier.height(8.dp))
                        Column(
                            Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(24.dp)).padding(22.dp),
                            horizontalAlignment = Alignment.CenterHorizontally
                        ) {
                            Text(if (running) "LIVE MONITOR" else "STANDBY", color = Muted, fontSize = 12.sp)
                            Spacer(Modifier.height(14.dp))
                            Surface(
                                shape = CircleShape,
                                color = if (running) Color(0xFF103B2D) else Color(0xFF1B2923)
                            ) {
                                Column(
                                    Modifier.padding(horizontal = 38.dp, vertical = 34.dp),
                                    horizontalAlignment = Alignment.CenterHorizontally
                                ) {
                                    Text(
                                        if (online) "ONLINE" else if (running) "CHECKING" else "OFFLINE",
                                        color = if (online) Accent else Color(0xFFFFB86B),
                                        fontSize = 18.sp, fontWeight = FontWeight.Bold
                                    )
                                    Text(latency, color = Color.White, fontSize = 28.sp, fontWeight = FontWeight.Bold)
                                }
                            }
                            Spacer(Modifier.height(14.dp))
                            Text(status, color = Muted, fontSize = 10.sp)
                        }
                        OutlinedTextField(
                            value = target, onValueChange = { target = it },
                            modifier = Modifier.fillMaxWidth(), label = { Text("Probe host") },
                            singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri)
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            Button(onClick = { requestAndStart() }, enabled = !running,
                                colors = ButtonDefaults.buttonColors(containerColor = Accent)) {
                                Text("START", color = Background, fontWeight = FontWeight.Bold)
                            }
                            Button(onClick = { stopMonitoring() }, enabled = running,
                                colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF33443C))) {
                                Text("STOP")
                            }
                        }
                        Row(
                            Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(16.dp)).padding(16.dp),
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Metric("PROBE", "TCP :443")
                            Metric("INTERVAL", "5 seconds")
                            Metric("SERVICE", "Foreground")
                        }
                        Spacer(Modifier.weight(1f))
                        Text("ANDROID • EARLY ACCESS", color = Muted, fontSize = 10.sp)
                    }
                }
            }
        }
    }

    @Composable
    private fun Metric(label: String, value: String) {
        Column {
            Text(label, color = Muted, fontSize = 9.sp)
            Text(value, color = Color.White, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
        }
    }

    private fun requestAndStart() {
        val host = target.trim()
        if (host.isBlank() || host.any { it.isWhitespace() }) {
            status = "ENTER A VALID HOSTNAME OR IP ADDRESS"
            return
        }
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) notificationPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
        else startMonitoring()
    }

    private fun startMonitoring() {
        val intent = Intent(this, MonitorService::class.java).apply {
            action = MonitorService.ACTION_START
            putExtra(MonitorService.EXTRA_HOST, target.trim())
        }
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(intent) else startService(intent)
        running = true
        status = "STARTING MONITOR"
    }

    private fun stopMonitoring() {
        stopService(Intent(this, MonitorService::class.java))
        running = false
        online = false
        latency = "—"
        status = "MONITORING STOPPED"
    }

    override fun onDestroy() {
        unregisterReceiver(updates)
        super.onDestroy()
    }
}
