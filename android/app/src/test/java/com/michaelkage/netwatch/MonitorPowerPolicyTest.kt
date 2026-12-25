package com.michaelkage.netwatch

import org.junit.Assert.assertEquals
import org.junit.Test

class MonitorPowerPolicyTest {
    @Test fun keepsRequestedRateWhileScreenIsOnAndBatterySaverIsOff() {
        assertEquals(10, MonitorPowerPolicy.effectiveIntervalSeconds(10, false, true))
        assertEquals(30, MonitorPowerPolicy.effectiveIntervalSeconds(30, false, true))
        assertEquals(60, MonitorPowerPolicy.effectiveIntervalSeconds(60, false, true))
    }

    @Test fun stretchesChecksToTwoMinutesWhenScreenIsOff() {
        assertEquals(120, MonitorPowerPolicy.effectiveIntervalSeconds(10, false, false))
        assertEquals(120, MonitorPowerPolicy.effectiveIntervalSeconds(60, false, false))
    }

    @Test fun stretchesChecksToTwoMinutesWhenAndroidBatterySaverIsEnabled() {
        assertEquals(120, MonitorPowerPolicy.effectiveIntervalSeconds(10, true, true))
    }

    @Test fun clampsInvalidIntervals() {
        assertEquals(10, MonitorPowerPolicy.effectiveIntervalSeconds(0, false, true))
        assertEquals(60, MonitorPowerPolicy.effectiveIntervalSeconds(300, false, true))
    }
}
