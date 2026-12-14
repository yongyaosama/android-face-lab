package com.example.myapplication

import android.content.Intent
import android.os.Process
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.espresso.Espresso.onView
import androidx.test.espresso.action.ViewActions.click
import androidx.test.espresso.matcher.ViewMatchers.withText
import org.junit.Assert.*
import org.junit.Test
import java.io.FileInputStream

class BackpressureSmokeTest {
    @Test fun allCameraPoliciesContinueProducingFrames() {
        val instrumentation=InstrumentationRegistry.getInstrumentation()
        val context=instrumentation.targetContext
        val activity=instrumentation.startActivitySync(Intent(context,MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK))
        try {
            Thread.sleep(2500)
            for(policy in listOf(FramePolicy.LATEST,FramePolicy.BLOCK_ONE,FramePolicy.BLOCK_FOUR,FramePolicy.LATEST)) {
                onView(withText("设置 / 取消注册")).perform(click())
                onView(withText("摄像头背压策略")).perform(click())
                onView(withText(policy.label)).perform(click())
                Thread.sleep(1800)
                val descriptor=instrumentation.uiAutomation.executeShellCommand("logcat -d --pid=${Process.myPid()} -t 200 -s FaceLabFrame:I")
                val log=descriptor.use { FileInputStream(it.fileDescriptor).bufferedReader().use { reader -> reader.readText() } }
                val last=log.lineSequence().filter { it.contains("FaceLabFrame") && it.contains("ui_ns=") }.lastOrNull()
                assertNotNull("No processed frame after policy ${policy.key}",last)
                assertTrue("Wrong policy in frame: $last",last!!.contains("policy=${policy.key} "))
            }
        } finally { instrumentation.runOnMainSync { activity.finish() } }
    }
}
