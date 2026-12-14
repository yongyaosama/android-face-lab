package com.example.myapplication

import kotlin.math.sqrt

/** Pure numeric code: no camera, disk or Android dependencies. */
object FaceMath {
    val target = floatArrayOf(38.2946f,51.6963f,73.5318f,51.5014f,56.0252f,71.7366f,41.5493f,92.3655f,70.7299f,92.2041f)
    data class Transform(val matrix: FloatArray, val rms: Float)
    fun fit(source: FloatArray, destination: FloatArray = target): Transform {
        require(source.size == 10 && destination.size == 10)
        require(source.all { it.isFinite() } && destination.all { it.isFinite() })
        val sx=(0 until 5).sumOf { source[it*2].toDouble() }/5
        val sy=(0 until 5).sumOf { source[it*2+1].toDouble() }/5
        val dx=(0 until 5).sumOf { destination[it*2].toDouble() }/5
        val dy=(0 until 5).sumOf { destination[it*2+1].toDouble() }/5
        var denominator=0.0; var real=0.0; var imaginary=0.0
        for (i in 0 until 5) {
            val x=source[i*2]-sx; val y=source[i*2+1]-sy
            val u=destination[i*2]-dx; val v=destination[i*2+1]-dy
            denominator+=x*x+y*y; real+=x*u+y*v; imaginary+=x*v-y*u
        }
        require(denominator>1e-6) { "关键点退化，请正对摄像头" }
        val a=real/denominator; val b=imaginary/denominator
        require(a*a+b*b>1e-8) { "无法对齐人脸" }
        val tx=dx-a*sx+b*sy; val ty=dy-b*sx-a*sy
        var squared=0.0
        for(i in 0 until 5) {
            val x=source[i*2]; val y=source[i*2+1]
            val ex=a*x-b*y+tx-destination[i*2]
            val ey=b*x+a*y+ty-destination[i*2+1]
            squared+=ex*ex+ey*ey
        }
        return Transform(floatArrayOf(a.toFloat(),-b.toFloat(),tx.toFloat(),b.toFloat(),a.toFloat(),ty.toFloat(),0f,0f,1f),sqrt(squared/5).toFloat())
    }
    fun normalize(values: FloatArray): FloatArray {
        require(values.isNotEmpty() && values.all { it.isFinite() }) { "无效特征" }
        val norm=sqrt(values.sumOf { it.toDouble()*it })
        require(norm>1e-9) { "空特征向量" }
        return FloatArray(values.size) { (values[it]/norm).toFloat() }
    }
    fun cosine(a: FloatArray,b: FloatArray): Float {
        require(a.size==b.size && a.isNotEmpty())
        // Callers provide L2-normalized vectors.
        return a.indices.sumOf { a[it].toDouble()*b[it] }.toFloat().coerceIn(-1f,1f)
    }
    fun accepts(best: Float, runnerUp: Float?, threshold: Float, margin: Float=0.05f): Boolean =
        best.isFinite() && best>=threshold && (runnerUp==null || best-runnerUp>=margin)
}
