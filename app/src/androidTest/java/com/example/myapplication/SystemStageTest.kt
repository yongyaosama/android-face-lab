package com.example.myapplication

import android.content.Intent
import android.os.SystemClock
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test

/** Direct instrumentation only: never Gradle connected tests that uninstall the target. */
class SystemStageTest {
    @Test fun protectedFifoAndLatestProduceFramesAndStatusShowsEveryStage() {
        val i=InstrumentationRegistry.getInstrumentation()
        val activity=i.startActivitySync(Intent(i.targetContext,MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)) as MainActivity
        try {
            for(policy in listOf(FramePolicy.LATEST,FramePolicy.FIFO_BASELINE,FramePolicy.LATEST)) {
                i.runOnMainSync { activity.chooseFramePolicy(policy) }
                val deadline=SystemClock.elapsedRealtime()+15000
                while(SystemClock.elapsedRealtime()<deadline && !(activity.frameSnapshot.policy==policy.key && activity.frameSnapshot.request>0)) Thread.sleep(100)
                val frame=activity.frameSnapshot
                assertEquals("New completed frame must use selected policy",policy.key,frame.policy)
                assertTrue("No completed frame",frame.request>0)
                assertNotNull(frame.detectionMs)
                assertNotNull(frame.callbackUiMs)
                var status=""
                i.runOnMainSync { status=activity.systemStatusText() }
                for(label in listOf("SCRFD推理","PAD推理","识别特征处理","已处理","信号量许可","在途","camera-analysis-pad","PSS")) assertTrue("Missing status: $label",status.contains(label))
                if(policy.debugOnly) assertTrue(status.contains("保护剩余"))
            }
        } finally {
            i.runOnMainSync { activity.chooseFramePolicy(FramePolicy.LATEST); activity.finish() }
        }
    }
}
