package com.michaelkage.netwatch

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ProbeTargetTest {
    @Test fun hostOnlyDefaultsTo443() {
        assertEquals(ProbeTarget("example.com", 443), ProbeTarget.parse("example.com"))
    }

    @Test fun trimsOuterWhitespaceAndNormalizesDisplay() {
        val target = ProbeTarget.parse("  example.com:8443  ")
        assertEquals(ProbeTarget("example.com", 8443), target)
        assertEquals("example.com:8443", target?.display)
    }

    @Test fun acceptsIpv4AndCustomPort() {
        assertEquals(ProbeTarget("192.0.2.10", 53), ProbeTarget.parse("192.0.2.10:53"))
    }

    @Test fun acceptsBracketedIpv6AndPreservesBracketsInDisplay() {
        val target = ProbeTarget.parse("[2001:db8::1]:443")
        assertEquals(ProbeTarget("2001:db8::1", 443), target)
        assertEquals("[2001:db8::1]:443", target?.display)
    }

    @Test fun rejectsUnbracketedIpv6() {
        assertNull(ProbeTarget.parse("2001:db8::1"))
    }

    @Test fun rejectsMissingOrMalformedBrackets() {
        assertNull(ProbeTarget.parse("[2001:db8::1]"))
        assertNull(ProbeTarget.parse("[2001:db8::1:443"))
        assertNull(ProbeTarget.parse("2001:db8::1]:443"))
    }

    @Test fun rejectsInvalidPorts() {
        listOf("host:0", "host:65536", "host:-1", "host:abc", "host:").forEach {
            assertNull("Should reject $it", ProbeTarget.parse(it))
        }
    }

    @Test fun rejectsInvalidHostsAndWhitespaceInsideEndpoint() {
        listOf("", "   ", "bad host:443", "host/path:443", "host..:443").forEach {
            assertNull("Should reject $it", ProbeTarget.parse(it))
        }
    }

    @Test fun rejectsOverlongIpv6Literal() {
        assertNull(ProbeTarget.parse("[aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa::1]:443"))
    }
}
