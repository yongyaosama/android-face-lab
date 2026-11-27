package com.example.myapplication

import org.junit.Assert.*
import org.junit.Test

class FrameClockTest {
    @Test fun realtimeClockHasComparableAge() {
        assertEquals(45.0,FrameClock.ageMillis(1_000_000_000,1_045_000_000,true)!!,0.0001)
    }
    @Test fun unknownOrInvalidClockDoesNotInventLatency() {
        assertNull(FrameClock.ageMillis(1_000_000,2_000_000,false))
        assertNull(FrameClock.ageMillis(0,2_000_000,true))
        assertNull(FrameClock.ageMillis(2_000_000,1_000_000,true))
    }
}
