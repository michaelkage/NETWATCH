package com.michaelkage.netwatch

/** A validated TCP destination. Host-only input retains the historical port-443 default. */
data class ProbeTarget(val host: String, val port: Int) {
    val display: String
        get() = if (host.contains(':')) "[$host]:$port" else "$host:$port"

    companion object {
        fun parse(input: String): ProbeTarget? {
            val value = input.trim()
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
                    if (value.indexOf(':') != separator) return null // IPv6 must be bracketed.
                    host = value.substring(0, separator)
                    port = value.substring(separator + 1).toIntOrNull() ?: return null
                } else {
                    host = value
                    port = DEFAULT_PORT
                }
                if (!isValidHostname(host)) return null
            }
            if (port !in 1..65535) return null
            return ProbeTarget(host, port)
        }

        private fun isValidHostname(host: String): Boolean {
            if (host.isEmpty() || host.length > 253) return false
            return host.split('.').all { label ->
                label.isNotEmpty() && label.length <= 63 &&
                    label.first() != '-' && label.last() != '-' &&
                    label.all { it.isLetterOrDigit() || it == '-' }
            }
        }

        private const val DEFAULT_PORT = 443
    }
}
