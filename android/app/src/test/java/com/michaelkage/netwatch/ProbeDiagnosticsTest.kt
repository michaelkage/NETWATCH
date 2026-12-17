package com.michaelkage.netwatch

import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import javax.net.ssl.SSLHandshakeException
import org.junit.Assert.assertEquals
import org.junit.Test

class ProbeDiagnosticsTest {
    @Test fun tcpTimeoutIsSpecific() {
        assertEquals("TCP_TIMEOUT", ProbeDiagnostics.describe(ProbeProtocol.TCP, SocketTimeoutException()).code)
    }

    @Test fun dnsResolutionFailureIsSpecificAcrossProtocols() {
        assertEquals("DNS_LOOKUP_FAILED", ProbeDiagnostics.describe(ProbeProtocol.DNS, UnknownHostException()).code)
        assertEquals("DNS_LOOKUP_FAILED", ProbeDiagnostics.describe(ProbeProtocol.HTTPS, UnknownHostException()).code)
    }

    @Test fun httpsTlsFailureIsSpecific() {
        assertEquals("TLS_HANDSHAKE_FAILED", ProbeDiagnostics.describe(ProbeProtocol.HTTPS, SSLHandshakeException("bad cert")).code)
    }

    @Test fun httpStatusIsPreserved() {
        val result = ProbeDiagnostics.describe(ProbeProtocol.HTTPS, HttpStatusException(503))
        assertEquals("HTTP_STATUS", result.code)
        assertEquals("Server returned HTTP 503", result.message)
    }

    @Test fun refusedConnectionIsSpecific() {
        assertEquals("CONNECTION_REFUSED", ProbeDiagnostics.describe(ProbeProtocol.TCP, ConnectException("Connection refused")).code)
    }
}
