package com.example.myapplication

import org.junit.Assert.*
import org.junit.Test
import java.util.Locale

class SystemStatusTest {
    @Test fun skippedStagesRemainUnavailableAndUnitsAreExplicit() {
        val text=FrameTimings(request=7,detectionMs=12.5,processingMs=25.0).summary()
        assertTrue(text.contains("SCRFD推理 12.5 ms"))
        assertTrue(text.contains("PAD推理 未执行/不可用"))
        assertTrue(text.contains("UI赋值不等于物理屏幕呈现"))
    }
    @Test fun statusDecimalFormatDoesNotDependOnDeviceLocale() {
        val previous=Locale.getDefault()
        try {
            Locale.setDefault(Locale.FRANCE)
            assertTrue(FrameTimings(callbackUiMs=12.25).summary().contains("12.3 ms"))
        } finally { Locale.setDefault(previous) }
    }
    @Test fun releaseChoicesExcludeTheProtectedBacklogBaseline() {
        assertFalse(FramePolicy.choices(false).any { it.debugOnly })
        assertTrue(FramePolicy.choices(true).contains(FramePolicy.FIFO_BASELINE))
        assertEquals(16,FramePolicy.FIFO_BASELINE.queueDepth)
        assertEquals(180_000L,FramePolicy.BASELINE_LIMIT_MS)
    }
}
