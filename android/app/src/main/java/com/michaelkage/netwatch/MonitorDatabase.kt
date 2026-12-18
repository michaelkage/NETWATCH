package com.michaelkage.netwatch

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import java.io.Writer

data class HistorySample(
    val host: String,
    val timestamp: Long,
    val success: Boolean,
    val latency: Double?,
    val error: String?
)

class MonitorDatabase(context: Context) : SQLiteOpenHelper(context, "netwatch-mobile.db", null, 1) {
    private var writesSincePrune = 0

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE probe_history (id INTEGER PRIMARY KEY AUTOINCREMENT, host TEXT NOT NULL, timestamp_ms INTEGER NOT NULL, success INTEGER NOT NULL, latency_ms REAL, error TEXT)")
        db.execSQL("CREATE INDEX idx_probe_history_host_time ON probe_history(host, timestamp_ms DESC)")
    }
    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {}

    @Synchronized
    fun record(host: String, timestamp: Long, success: Boolean, latency: Double?, error: String?) {
        val db = writableDatabase
        val values = ContentValues().apply {
            put("host", host); put("timestamp_ms", timestamp); put("success", if (success) 1 else 0)
            if (latency == null) putNull("latency_ms") else put("latency_ms", latency)
            if (error == null) putNull("error") else put("error", error.take(500))
        }
        if (db.insert("probe_history", null, values) != -1L) {
            writesSincePrune += 1
            if (writesSincePrune >= PRUNE_EVERY_WRITES) {
                // Keep the newest samples globally so history storage cannot grow forever.
                db.execSQL(
                    "DELETE FROM probe_history WHERE id IN (" +
                        "SELECT id FROM probe_history ORDER BY timestamp_ms DESC, id DESC " +
                        "LIMIT -1 OFFSET $MAX_HISTORY_ROWS)"
                )
                writesSincePrune = 0
            }
        }
    }

    fun recentSamples(limit: Int = 50): List<HistorySample> {
        val safeLimit = limit.coerceIn(1, 500)
        return readableDatabase.rawQuery(
            "SELECT host, timestamp_ms, success, latency_ms, error FROM probe_history ORDER BY timestamp_ms DESC, id DESC LIMIT ?",
            arrayOf(safeLimit.toString())
        ).use { cursor ->
            buildList {
                while (cursor.moveToNext()) {
                    val latencyIndex = cursor.getColumnIndexOrThrow("latency_ms")
                    val errorIndex = cursor.getColumnIndexOrThrow("error")
                    add(
                        HistorySample(
                            host = cursor.getString(cursor.getColumnIndexOrThrow("host")),
                            timestamp = cursor.getLong(cursor.getColumnIndexOrThrow("timestamp_ms")),
                            success = cursor.getInt(cursor.getColumnIndexOrThrow("success")) == 1,
                            latency = if (cursor.isNull(latencyIndex)) null else cursor.getDouble(latencyIndex),
                            error = if (cursor.isNull(errorIndex)) null else cursor.getString(errorIndex)
                        )
                    )
                }
            }
        }
    }

    fun sampleCount(): Long = readableDatabase.rawQuery("SELECT COUNT(*) FROM probe_history", null).use {
        if (it.moveToFirst()) it.getLong(0) else 0L
    }

    fun writeCsv(writer: Writer) {
        writer.appendLine("host,timestamp_ms,success,latency_ms,error")
        readableDatabase.rawQuery(
            "SELECT host, timestamp_ms, success, latency_ms, error FROM probe_history ORDER BY timestamp_ms ASC, id ASC",
            null
        ).use { cursor ->
            val hostIndex = cursor.getColumnIndexOrThrow("host")
            val timeIndex = cursor.getColumnIndexOrThrow("timestamp_ms")
            val successIndex = cursor.getColumnIndexOrThrow("success")
            val latencyIndex = cursor.getColumnIndexOrThrow("latency_ms")
            val errorIndex = cursor.getColumnIndexOrThrow("error")
            while (cursor.moveToNext()) {
                val host = csvField(cursor.getString(hostIndex))
                val timestamp = cursor.getLong(timeIndex).toString()
                val success = if (cursor.getInt(successIndex) == 1) "true" else "false"
                val latency = if (cursor.isNull(latencyIndex)) "" else cursor.getDouble(latencyIndex).toString()
                val error = if (cursor.isNull(errorIndex)) "" else csvField(cursor.getString(errorIndex))
                writer.appendLine("$host,$timestamp,$success,$latency,$error")
            }
        }
    }

    private fun csvField(value: String): String = "\"" + value.replace("\"", "\"\"") + "\""

    companion object {
        const val MAX_HISTORY_ROWS = 100_000
        private const val PRUNE_EVERY_WRITES = 500
    }
}
