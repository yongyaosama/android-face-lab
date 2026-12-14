package com.example.myapplication

import android.content.Context
import android.graphics.Bitmap
import android.os.SystemClock
import java.util.Locale

class LivenessEngine(context: Context) : AutoCloseable {
    private val model=PadDetector(context)
    private val gate=PadGate()
    data class Result(val allowed: Boolean,val text: String,val live: Float?,val inferenceMs: Double?,val stableFrames: Int)
    fun reset() { gate.reset() }
    fun process(bitmap: Bitmap,faces: List<Face>): Result {
        if(faces.size!=1) {
            reset()
            return Result(false,if(faces.isEmpty()) "活体：等待人脸" else "活体：多人入镜，暂停判定",null,null,0)
        }
        val face=faces.single()
        if(face.score<0.65f || face.box.width()<80 || face.box.height()<80) {
            reset(); return Result(false,"活体：请靠近并保持人脸清晰",null,null,0)
        }
        return try {
            val output=model.predict(bitmap,face)
            val box=face.box
            val live=output.probabilities[1]
            val state=gate.update(live,floatArrayOf(box.left,box.top,box.right,box.bottom),SystemClock.elapsedRealtime())
            val text=String.format(Locale.US,"%s %d/5 | 真人分数 %.3f\nMiniFASNetV2 | 预处理 %.1f / 推理 %.1f ms",state.label,state.count,live,output.preprocessMs,output.inferenceMs)
            Result(state.allowed,text,live,output.inferenceMs,state.count)
        } catch(error: Exception) {
            reset()
            android.util.Log.e("FaceLabPAD","PAD inference failed",error)
            Result(false,"活体检测失败：${error.message}",null,null,0)
        }
    }
    override fun close() { model.close() }
}
