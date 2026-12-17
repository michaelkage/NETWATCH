package com.michaelkage.netwatch

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper

class MonitorDatabase(context: Context) : SQLiteOpenHelper(context, "netwatch-mobile.db", null, 1) {
    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE probe_history (id INTEGER PRIMARY KEY AUTOINCREMENT, host TEXT NOT NULL, timestamp_ms INTEGER NOT NULL, success INTEGER NOT NULL, latency_ms REAL, error TEXT)")
        db.execSQL("CREATE INDEX idx_probe_history_host_time ON probe_history(host, timestamp_ms DESC)")
    }
    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {}

    fun record(host: String, timestamp: Long, success: Boolean, latency: Double?, error: String?) {
        val values = ContentValues().apply {
            put("host", host); put("timestamp_ms", timestamp); put("success", if (success) 1 else 0)
            if (latency == null) putNull("latency_ms") else put("latency_ms", latency)
            if (error == null) putNull("error") else put("error", error.take(500))
        }
        writableDatabase.insert("probe_history", null, values)
    }
    fun sampleCount(): Long = readableDatabase.rawQuery("SELECT COUNT(*) FROM probe_history", null).use {
        if (it.moveToFirst()) it.getLong(0) else 0L
    }
}
