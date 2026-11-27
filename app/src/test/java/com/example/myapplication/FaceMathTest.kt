package com.example.myapplication

import org.junit.Assert.*
import org.junit.Test
import kotlin.math.cos
import kotlin.math.sin

class FaceMathTest {
    @Test fun similarityFitRecoversRotationScaleAndTranslation() {
        val angle=0.31; val a=(2*cos(angle)).toFloat(); val b=(2*sin(angle)).toFloat()
        val source=FloatArray(10)
        for(i in 0 until 5) {
            val x=FaceMath.target[2*i]; val y=FaceMath.target[2*i+1]
            source[2*i]=a*x-b*y+37; source[2*i+1]=b*x+a*y-19
        }
        val result=FaceMath.fit(source)
        assertTrue(result.rms<0.001f)
        val m=result.matrix
        for(i in 0 until 5) {
            assertEquals(FaceMath.target[2*i],m[0]*source[2*i]+m[1]*source[2*i+1]+m[2],0.001f)
            assertEquals(FaceMath.target[2*i+1],m[3]*source[2*i]+m[4]*source[2*i+1]+m[5],0.001f)
        }
    }
    @Test(expected=IllegalArgumentException::class) fun degenerateLandmarksAreRejected() { FaceMath.fit(FloatArray(10)) }
    @Test(expected=IllegalArgumentException::class) fun invalidEmbeddingIsRejected() { FaceMath.normalize(floatArrayOf(Float.NaN,1f)) }
    @Test fun normalizedCosineSeparatesDirections() {
        val a=FaceMath.normalize(floatArrayOf(3f,4f))
        assertEquals(1f,FaceMath.cosine(a,a),0.00001f)
        assertEquals(0f,FaceMath.cosine(a,FaceMath.normalize(floatArrayOf(-4f,3f))),0.00001f)
        assertEquals(-1f,FaceMath.cosine(a,FaceMath.normalize(floatArrayOf(-3f,-4f))),0.00001f)
    }
    @Test fun ambiguousAndBelowThresholdMatchesAreRejected() {
        assertFalse(FaceMath.accepts(0.44f,null,0.45f))
        assertTrue(FaceMath.accepts(0.65f,0.4f,0.45f))
        assertFalse(FaceMath.accepts(0.65f,0.64f,0.45f))
        assertTrue(FaceMath.accepts(0.8f,null,0.45f))
    }
}
