package com.example.myapplication

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import android.os.SystemClock
import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import ai.onnxruntime.TensorInfo
import java.nio.FloatBuffer
import java.security.MessageDigest

class FaceRecognizer(context: Context) : AutoCloseable {
    private val env=OrtEnvironment.getEnvironment()
    private val session: OrtSession
    private val input: String
    data class Feature(val vector: FloatArray,val alignmentMs: Double,val inferenceMs: Double,val rms: Float)
    init {
        val bytes=context.assets.open("w600k_mbf.onnx").use { it.readBytes() }
        val digest=MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it.toInt() and 255) }
        require(digest=="9cc6e4a75f0e2bf0b1aed94578f144d15175f357bdc05e815e5c4a02b319eb4f") { "识别模型校验失败" }
        session=OrtSession.SessionOptions().use { options ->
            options.setIntraOpNumThreads(2); options.setInterOpNumThreads(1)
            env.createSession(bytes,options)
        }
        try {
            require(session.inputNames.size==1 && session.outputNames.size==1)
            input=session.inputNames.first()
            val shape=(session.inputInfo.getValue(input).info as TensorInfo).shape
            require(shape.size==4 && shape[1]==3L && shape[2]==112L && shape[3]==112L)
            val output=(session.outputInfo.values.first().info as TensorInfo).shape
            require(output.last()==512L) { "识别模型必须输出512维特征" }
            // Synthetic repeatability smoke test; this is NOT a face accuracy test.
            val gray=Bitmap.createBitmap(112,112,Bitmap.Config.ARGB_8888)
            try {
                gray.eraseColor(Color.rgb(128,128,128))
                val a=embed(gray); val b=embed(gray)
                val similarity=FaceMath.cosine(a,b)
                require(similarity>0.999f)
                android.util.Log.i("FaceLabRecognition","model_loaded input=${shape.contentToString()} embedding=512 synthetic_repeat_cosine=$similarity")
            } finally { gray.recycle() }
        } catch(error: Exception) { session.close(); throw error }
    }
    fun extract(source: Bitmap,face: Face): Feature {
        val begin=SystemClock.elapsedRealtimeNanos()
        require(face.points.size==5)
        val coordinates=FloatArray(10) { i -> if(i%2==0) face.points[i/2].x else face.points[i/2].y }
        val transform=FaceMath.fit(coordinates)
        require(transform.rms<=7f) { "人脸角度过大，请正对镜头" }
        val aligned=Bitmap.createBitmap(112,112,Bitmap.Config.ARGB_8888)
        try {
            val matrix=Matrix().apply { setValues(transform.matrix) }
            Canvas(aligned).apply {
                drawColor(Color.BLACK)
                drawBitmap(source,matrix,Paint(Paint.FILTER_BITMAP_FLAG))
            }
            val prepared=SystemClock.elapsedRealtimeNanos()
            val vector=embed(aligned)
            val end=SystemClock.elapsedRealtimeNanos()
            return Feature(vector,(prepared-begin)/1e6,(end-prepared)/1e6,transform.rms)
        } finally { aligned.recycle() }
    }
    private fun embed(bitmap: Bitmap): FloatArray {
        val pixels=IntArray(112*112)
        bitmap.getPixels(pixels,0,112,0,0,112,112)
        val plane=pixels.size; val data=FloatArray(plane*3)
        pixels.forEachIndexed { i,color ->
            data[i]=(Color.red(color)-127.5f)/127.5f
            data[plane+i]=(Color.green(color)-127.5f)/127.5f
            data[2*plane+i]=(Color.blue(color)-127.5f)/127.5f
        }
        return OnnxTensor.createTensor(env,FloatBuffer.wrap(data),longArrayOf(1,3,112,112)).use { tensor ->
            session.run(mapOf(input to tensor)).use { result ->
                val buffer=(result[0] as OnnxTensor).floatBuffer
                require(buffer.remaining()==512)
                FaceMath.normalize(FloatArray(512).also { buffer.get(it) })
            }
        }
    }
    override fun close() { session.close() }
}
