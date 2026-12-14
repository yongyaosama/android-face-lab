package com.example.myapplication

import org.junit.Assert.*
import org.junit.Test

class PadMathTest {
    private val box=floatArrayOf(100f,100f,200f,240f)
    @Test fun stableSoftmaxPreservesLiveIndex() {
        val scores=PadMath.softmax(floatArrayOf(1000f,1002f,999f))
        assertEquals(1f,scores.sum(),0.00001f)
        assertTrue(scores[1]>0.8f)
    }
    @Test fun passageRequiresFiveSeparatedSamplesAndAttackRevokesImmediately() {
        val gate=PadGate()
        for(i in 0..3) assertFalse(gate.update(0.95f,box,i*100L).allowed)
        assertTrue(gate.update(0.95f,box,400).allowed)
        assertFalse(gate.update(0.05f,box,401).allowed)
        assertEquals(1,gate.update(0.95f,box,402).count)
    }
    @Test fun rapidFramesCannotBypassObservationWindow() {
        val gate=PadGate()
        repeat(30) { assertFalse(gate.update(0.95f,box,it.toLong()).allowed) }
    }
    @Test fun movementAndCameraGapResetEvidence() {
        val gate=PadGate()
        repeat(5) { gate.update(0.95f,box,it*100L) }
        assertFalse(gate.update(0.95f,floatArrayOf(400f,100f,500f,240f),500).allowed)
        repeat(5) { gate.update(0.95f,box,1000+it*100L) }
        assertFalse(gate.update(0.95f,box,2400).allowed)
    }
    @Test fun edgeCropShiftsInsteadOfDiscardingContext() {
        val result=PadMath.crop(640,480,floatArrayOf(0f,0f,99f,99f))
        assertArrayEquals(intArrayOf(0,0,270,270),result)
        val large=PadMath.crop(640,480,floatArrayOf(0f,0f,639f,479f))
        assertTrue(large[0]>=0 && large[1]>=0 && large[2]<640 && large[3]<480)
    }
    @Test(expected=IllegalArgumentException::class) fun invalidScoresAreRejected() { PadMath.softmax(floatArrayOf(Float.NaN,0f,0f)) }
}
