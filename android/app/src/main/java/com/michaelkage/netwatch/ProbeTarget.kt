package com.michaelkage.netwatch

import java.net.URI

enum class ProbeProtocol { TCP, DNS, HTTPS }

/** A validated monitoring destination. Legacy host-only targets remain TCP on port 443. */
data class ProbeTarget(
    val protocol: ProbeProtocol,
    val host: String,
    val port: Int,
    val url: String? = null
) {
    val display: String
        get() = when (protocol) {
            ProbeProtocol.TCP -> if (host.contains(':')) "[$host]:$port" else "$host:$port"
            ProbeProtocol.DNS -> "dns://$host"
            ProbeProtocol.HTTPS -> url ?: "https://$host"
        }

    companion object {
        fun parse(input: String): ProbeTarget? {
            val value = input.trim()
            if (value.isEmpty() || value.any(Char::isWhitespace)) return null

            if (value.startsWith("dns://", ignoreCase = true)) {
                val host = value.substringAfter("://")
                if (!isValidHostname(host)) return null
                return ProbeTarget(ProbeProtocol.DNS, host.lowercase(), 53)
            }

            if (value.startsWith("https://", ignoreCase = true)) {
                val uri = runCatching { URI(value) }.getOrNull() ?: return null
                val host = uri.host ?: return null
                if (uri.scheme?.equals("https", ignoreCase = true) != true ||
                    uri.rawUserInfo != null || uri.rawFragment != null ||
                    uri.port !in -1..65535 || (uri.port == 0)
                ) return null
                if (!isValidNetworkHost(host)) return null
                val normalized = URI(
                    "https", null, host.lowercase(), uri.port,
                    uri.rawPath.ifEmpty { "/" }, uri.rawQuery, null
                ).toASCIIString()
                return ProbeTarget(ProbeProtocol.HTTPS, host.lowercase(), uri.port.takeIf { it > 0 } ?: 443, normalized)
            }

            val tcpValue = if (value.startsWith("tcp://", ignoreCase = true)) value.substringAfter("://") else value
            val endpoint = parseTcp(tcpValue) ?: return null
            return endpoint
        }

        private fun parseTcp(value: String): ProbeTarget? {
            if (value.isEmpty() || value.any(Char::isWhitespace)) return null
            val host: String
            val port: Int
            if (value.startsWith("[")) {
                val close = value.indexOf(']')
                if (close <= 1 || close + 1 >= value.length || value[close + 1] != ':') return null
                host = value.substring(1, close)
                if (host.length > 45 || !host.contains(':') ||
                    !host.matches(Regex("[0-9A-Fa-f:.]+"))
                ) return null
                port = value.substring(close + 2).toIntOrNull() ?: return null
            } else {
                val separator = value.lastIndexOf(':')
                if (separator >= 0) {
                    if (value.indexOf(':') != separator) return null
                    host = value.substring(0, separator)
                    port = value.substring(separator + 1).toIntOrNull() ?: return null
                } else {
                    host = value
                    port = DEFAULT_TCP_PORT
                }
                if (!isValidHostname(host)) return null
            }
            if (port !in 1..65535) return null
            return ProbeTarget(ProbeProtocol.TCP, host, port)
        }

        private fun isValidNetworkHost(host: String): Boolean =
            if (host.contains(':')) host.length <= 45 && host.matches(Regex("[0-9A-Fa-f:.]+"))
            else isValidHostname(host)

        private fun isValidHostname(host: String): Boolean {
            if (host.isEmpty() || host.length > 253) return false
            return host.split('.').all { label ->
                label.isNotEmpty() && label.length <= 63 &&
                    label.first() != '-' && label.last() != '-' &&
                    label.all { it.isLetterOrDigit() || it == '-' }
            }
        }

        private const val DEFAULT_TCP_PORT = 443
    }
}
