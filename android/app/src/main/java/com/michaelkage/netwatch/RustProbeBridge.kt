package com.michaelkage.netwatch

import java.io.IOException

/** Optional JNI adapter. Android retains native connectivity, power and system-DNS APIs. */
internal object RustProbeBridge {
    private val loaded: Boolean = runCatching {
        System.loadLibrary("netwatch_android")
        true
    }.getOrDefault(false)

    @JvmStatic
    external fun nativeProbe(target: String, timeoutMillis: Long): String

    fun probe(target: ProbeTarget, timeoutMillis: Int): Double? {
        if (!loaded || target.protocol == ProbeProtocol.DNS) return null
        val response = try {
            nativeProbe(target.display, timeoutMillis.toLong())
        } catch (_: UnsatisfiedLinkError) {
            return null
        } catch (error: RuntimeException) {
            throw IOException("Rust probe failed: ${error.message ?: "native error"}", error)
        }
        if (response.startsWith("ERR:")) {
            throw IOException(response.removePrefix("ERR:").ifBlank { "Rust probe failed" })
        }
        if (!response.startsWith("OK:")) throw IOException("Rust probe returned an invalid response")
        return response.removePrefix("OK:").toDoubleOrNull()
            ?: throw IOException("Rust probe returned an invalid response time")
    }
}