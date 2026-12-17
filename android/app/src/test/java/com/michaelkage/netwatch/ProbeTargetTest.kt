package com.michaelkage.netwatch

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ProbeTargetTest {
    @Test fun hostOnlyDefaultsToLegacyTcp443() {
        assertEquals(ProbeTarget(ProbeProtocol.TCP, "example.com", 443), ProbeTarget.parse("example.com"))
    }

    @Test fun acceptsLegacyCustomTcpPortAndExplicitTcpScheme() {
        assertEquals("example.com:8443", ProbeTarget.parse("example.com:8443")?.display)
        assertEquals("example.com:8443", ProbeTarget.parse("tcp://example.com:8443")?.display)
    }

    @Test fun acceptsIpv4AndBracketedIpv6TcpTargets() {
        assertEquals(ProbeTarget(ProbeProtocol.TCP, "192.0.2.10", 53), ProbeTarget.parse("192.0.2.10:53"))
        assertEquals("[2001:db8::1]:443", ProbeTarget.parse("[2001:db8::1]:443")?.display)
    }

    @Test fun parsesDnsTargets() {
        val target = ProbeTarget.parse("dns://Example.com")
        assertEquals(ProbeProtocol.DNS, target?.protocol)
        assertEquals("dns://example.com", target?.display)
        assertNull(ProbeTarget.parse("dns://bad..host"))
        assertNull(ProbeTarget.parse("dns://example.com:53"))
    }

    @Test fun parsesHttpsUrlAndNormalizesDefaultPath() {
        val target = ProbeTarget.parse("https://Example.com")
        assertEquals(ProbeProtocol.HTTPS, target?.protocol)
        assertEquals("https://example.com/", target?.display)
        assertEquals("https://example.com/health?full=1",
            ProbeTarget.parse("https://example.com/health?full=1")?.display)
    }

    @Test fun rejectsUnsafeOrMalformedHttpsUrls() {
        listOf("http://example.com", "https://user@example.com", "https://example.com/#fragment",
            "https://", "https://example.com:0").forEach {
            assertNull("Should reject $it", ProbeTarget.parse(it))
        }
    }

    @Test fun rejectsMalformedTcpTargets() {
        listOf("2001:db8::1", "[2001:db8::1]", "[2001:db8::1:443", "host:0", "host:65536",
            "host:-1", "host:abc", "bad host:443", "host/path:443", "host..:443",
            "[aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa::1]:443").forEach {
            assertNull("Should reject $it", ProbeTarget.parse(it))
        }
    }
}
