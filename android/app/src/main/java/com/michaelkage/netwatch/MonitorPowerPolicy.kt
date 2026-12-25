package com.michaelkage.netwatch

/**
 * Keeps background monitoring predictable on older and battery-constrained devices.
 * Android's own power and display state can slow probes without changing the user's
 * saved preference.
 */
internal object MonitorPowerPolicy {
    const val BACKGROUND_INTERVAL_SECONDS = 120

    fun effectiveIntervalSeconds(
        requestedSeconds: Int,
        powerSaveMode: Boolean,
        screenInteractive: Boolean
    ): Int {
        val requested = requestedSeconds.coerceIn(10, 60)
        return if (powerSaveMode || !screenInteractive) {
            maxOf(requested, BACKGROUND_INTERVAL_SECONDS)
        } else {
            requested
        }
    }
}
