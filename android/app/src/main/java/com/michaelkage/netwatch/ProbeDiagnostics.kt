package com.michaelkage.netwatch

import java.io.IOException
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import javax.net.ssl.SSLException

data class ProbeDiagnostic(val code: String, val message: String)

class HttpStatusException(val statusCode: Int) : IOException("HTTP status " + statusCode)

/** Converts low-level failures into stable, protocol-specific diagnostics for UI and history. */
object ProbeDiagnostics {
    fun describe(protocol: ProbeProtocol, throwable: Throwable): ProbeDiagnostic {
        val chain = generateSequence(throwable) { it.cause }.take(8).toList()
        val cause = chain.firstOrNull { it is HttpStatusException || it is UnknownHostException ||
            it is SocketTimeoutException || it is SSLException || it is ConnectException ||
            it is SecurityException } ?: chain.lastOrNull() ?: throwable
        return when {
            cause is HttpStatusException ->
                ProbeDiagnostic("HTTP_STATUS", "Server returned HTTP " + cause.statusCode)
            cause is UnknownHostException ->
                ProbeDiagnostic("DNS_LOOKUP_FAILED", "Hostname could not be resolved")
            cause is SocketTimeoutException -> when (protocol) {
                ProbeProtocol.TCP -> ProbeDiagnostic("TCP_TIMEOUT", "TCP connection timed out")
                ProbeProtocol.DNS -> ProbeDiagnostic("DNS_TIMEOUT", "DNS lookup timed out")
                ProbeProtocol.HTTPS -> ProbeDiagnostic("HTTPS_TIMEOUT", "HTTPS request timed out")
            }
            cause is SSLException ->
                ProbeDiagnostic("TLS_HANDSHAKE_FAILED", "TLS certificate or handshake validation failed")
            cause is ConnectException -> {
                val detail = cause.message.orEmpty().lowercase()
                if ("refused" in detail) ProbeDiagnostic("CONNECTION_REFUSED", "Remote host refused the connection")
                else if ("unreachable" in detail) ProbeDiagnostic("NETWORK_UNREACHABLE", "The network or route is unreachable")
                else ProbeDiagnostic("CONNECTION_FAILED", "Could not establish a connection")
            }
            cause is SecurityException ->
                ProbeDiagnostic("PERMISSION_DENIED", "Android denied the network operation")
            protocol == ProbeProtocol.DNS ->
                ProbeDiagnostic("DNS_LOOKUP_FAILED", "DNS lookup failed: " + (cause.message ?: "unknown resolver error"))
            protocol == ProbeProtocol.HTTPS ->
                ProbeDiagnostic("HTTPS_REQUEST_FAILED", "HTTPS request failed: " + (cause.message ?: "unknown I/O error"))
            else ->
                ProbeDiagnostic("TCP_CONNECTION_FAILED", "TCP connection failed: " + (cause.message ?: "unknown I/O error"))
        }
    }
}
