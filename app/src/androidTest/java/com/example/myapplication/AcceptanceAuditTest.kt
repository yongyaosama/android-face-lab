package com.example.myapplication

import android.content.Intent
import android.graphics.Bitmap
import android.os.*
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.core.app.ActivityScenario
import androidx.lifecycle.Lifecycle
import org.junit.Assert.*
import org.junit.Test
import java.util.concurrent.Semaphore

/** Audit-only checks: no user templates, images or production settings are modified. */
class AcceptanceAuditTest {
    @Test fun timeoutReleasesClientPermitAndNextRequestSucceeds() {
        val i=InstrumentationRegistry.getInstrumentation()
        lateinit var gateway: DetectorGateway
        i.runOnMainSync { gateway=DetectorGateway(i.targetContext) {}; gateway.start() }
        val bitmap=Bitmap.createBitmap(320,320,Bitmap.Config.ARGB_8888)
        val sink=HandlerThread("audit-no-reply").apply { start() }
        fun ready() {
            var failure: Exception?=null
            repeat(40) {
                try { gateway.detect(bitmap); return } catch(e: Exception) { failure=e; Thread.sleep(100) }
            }
            throw IllegalStateException("Gateway unavailable",failure)
        }
        val remote=DetectorGateway::class.java.getDeclaredField("remote").apply { isAccessible=true }
        val permits=DetectorGateway::class.java.getDeclaredField("permits").apply { isAccessible=true }
        try {
            ready()
            val original=remote.get(gateway)
            try {
                remote.set(gateway,Messenger(Handler(sink.looper) { true }))
                val start=SystemClock.elapsedRealtime()
                try { gateway.detect(bitmap); fail("Missing reply must time out") }
                catch(expected: IllegalStateException) { assertTrue(expected.message.orEmpty().contains("超时8秒")) }
                assertTrue(SystemClock.elapsedRealtime()-start>=7800)
                assertEquals(1L,gateway.timeouts.get())
                assertEquals(1,(permits.get(gateway) as Semaphore).availablePermits())
            } finally { remote.set(gateway,original) }
            ready()
            assertEquals(1,(permits.get(gateway) as Semaphore).availablePermits())
        } finally {
            i.runOnMainSync { gateway.close() }
            sink.quitSafely(); bitmap.recycle()
        }
    }

    @Test fun lifecycleResumeRecreateAndRotationProduceFreshFrames() {
        val i=InstrumentationRegistry.getInstrumentation()
        fun awaitFrame(after: Long) {
            val deadline=SystemClock.elapsedRealtime()+15000
            var previousActivity: MainActivity?=null
            var previousCount=-1L
            val counter=MainActivity::class.java.getDeclaredField("frames").apply { isAccessible=true }
            while(SystemClock.elapsedRealtime()<deadline) {
                var activity: MainActivity?=null
                var count=-1L
                i.runOnMainSync {
                    activity=androidx.test.runner.lifecycle.ActivityLifecycleMonitorRegistry.getInstance()
                        .getActivitiesInStage(androidx.test.runner.lifecycle.Stage.RESUMED).filterIsInstance<MainActivity>().firstOrNull()
                    activity?.let { count=counter.getLong(it) }
                }
                if(activity!=null && activity===previousActivity && count>previousCount && previousCount>=0 && SystemClock.elapsedRealtimeNanos()>after) return
                previousActivity=activity; previousCount=count
                Thread.sleep(250)
            }
            fail("Completed-frame counter did not advance after lifecycle transition")
        }
        val start=SystemClock.elapsedRealtimeNanos()
        ActivityScenario.launch<MainActivity>(Intent(i.targetContext,MainActivity::class.java)).use { scenario ->
            awaitFrame(start)
            scenario.moveToState(Lifecycle.State.CREATED)
            val resume=SystemClock.elapsedRealtimeNanos()
            scenario.moveToState(Lifecycle.State.RESUMED); awaitFrame(resume)
            val recreate=SystemClock.elapsedRealtimeNanos()
            scenario.recreate(); awaitFrame(recreate)
            for(orientation in listOf(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE,android.content.pm.ActivityInfo.SCREEN_ORIENTATION_PORTRAIT)) {
                val rotate=SystemClock.elapsedRealtimeNanos()
                scenario.onActivity { it.requestedOrientation=orientation }
                Thread.sleep(1800); awaitFrame(rotate)
                scenario.onActivity {
                    assertEquals(if(orientation==android.content.pm.ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE) android.content.res.Configuration.ORIENTATION_LANDSCAPE else android.content.res.Configuration.ORIENTATION_PORTRAIT,it.resources.configuration.orientation)
                }
            }
        }
    }
}
