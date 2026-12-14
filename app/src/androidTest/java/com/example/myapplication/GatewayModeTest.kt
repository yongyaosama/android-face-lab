package com.example.myapplication

import android.graphics.Bitmap
import android.os.Process
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test

class GatewayModeTest {
    @Test fun singleDualModesAndServiceCrashRecovery() {
        val instrumentation=InstrumentationRegistry.getInstrumentation()
        val context=instrumentation.targetContext
        lateinit var gateway: DetectorGateway
        instrumentation.runOnMainSync { gateway=DetectorGateway(context) { }; gateway.start() }
        val bitmap=Bitmap.createBitmap(320,320,Bitmap.Config.ARGB_8888)
        fun awaitDetection(): Detection {
            var last: Exception?=null
            repeat(30) {
                try { return gateway.detect(bitmap) } catch(error: Exception) { last=error; Thread.sleep(100) }
            }
            throw IllegalStateException("Gateway not ready",last)
        }
        try {
            val remote=awaitDetection()
            val firstPid=gateway.modelPid
            assertNotEquals(Process.myPid(),firstPid)
            assertTrue(firstPid>0)
            instrumentation.runOnMainSync { gateway.simulateCrash() }
            Thread.sleep(1200)
            awaitDetection()
            assertTrue(gateway.modelPid>0)
            assertNotEquals("Service must restart with a new PID",firstPid,gateway.modelPid)
            instrumentation.runOnMainSync { gateway.setMode(false) }
            val local=awaitDetection()
            assertEquals(Process.myPid(),gateway.modelPid)
            assertEquals(remote.faces.size,local.faces.size)
            assertEquals(0L,gateway.timeouts.get())
        } finally {
            instrumentation.runOnMainSync { gateway.close() }
            bitmap.recycle()
        }
    }
}
