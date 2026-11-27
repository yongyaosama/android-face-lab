package com.example.myapplication

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import android.os.SystemClock
import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import ai.onnxruntime.TensorInfo
import org.json.JSONObject
import java.nio.FloatBuffer
import java.security.MessageDigest

class PadDetector(context: Context) : AutoCloseable {
    private val env=OrtEnvironment.getEnvironment()
    private val session: OrtSession
    private val input: String
    data class Output(val probabilities: FloatArray,val preprocessMs: Double,val inferenceMs: Double)
    init {
        val metadata=JSONObject(context.assets.open("minifasnet_v2.json").bufferedReader().use { it.readText() })
        val bytes=context.assets.open("minifasnet_v2.onnx").use { it.readBytes() }
        val hash=MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it.toInt() and 255) }
        require(hash==metadata.getString("sha256")) { "活体模型校验失败" }
        require(metadata.getString("channel_order")=="BGR" && metadata.getInt("live_class_index")==1)
        session=OrtSession.SessionOptions().use { options ->
            options.setIntraOpNumThreads(2); options.setInterOpNumThreads(1)
            env.createSession(bytes,options)
        }
        try {
            input=session.inputNames.single()
            val shape=(session.inputInfo.getValue(input).info as TensorInfo).shape
            require(shape.contentEquals(longArrayOf(1,3,80,80)))
            require(session.outputNames.size==1)
            require((session.outputInfo.values.first().info as TensorInfo).shape.contentEquals(longArrayOf(1,3)))
            android.util.Log.i("FaceLabPAD","model_loaded MiniFASNetV2 input=1x3x80x80 BGR raw_0_255 live_index=1")
        } catch(error: Exception) { session.close(); throw error }
    }
    fun predict(source: Bitmap,face: Face): Output {
        val begin=SystemClock.elapsedRealtimeNanos()
        val b=face.box
        val edges=PadMath.crop(source.width,source.height,floatArrayOf(b.left,b.top,b.right,b.bottom))
        val patch=Bitmap.createBitmap(source,edges[0],edges[1],edges[2]-edges[0]+1,edges[3]-edges[1]+1)
        val scaled=Bitmap.createScaledBitmap(patch,80,80,true)
        try { return predictPatch(scaled,begin) }
        finally { if(scaled!==source && scaled!==patch) scaled.recycle(); if(patch!==source) patch.recycle() }
    }
    /** Public to permit device parity testing against a known synthetic patch. */
    fun predictPatch(patch: Bitmap,begin: Long=SystemClock.elapsedRealtimeNanos()): Output {
        require(patch.width==80 && patch.height==80)
        val pixels=IntArray(80*80)
        patch.getPixels(pixels,0,80,0,0,80,80)
        val plane=pixels.size; val data=FloatArray(plane*3)
        pixels.forEachIndexed { i,color ->
            // Official numpy ToTensor leaves values in 0..255 and retains OpenCV BGR.
            data[i]=Color.blue(color).toFloat()
            data[plane+i]=Color.green(color).toFloat()
            data[2*plane+i]=Color.red(color).toFloat()
        }
        val prepared=SystemClock.elapsedRealtimeNanos()
        val probabilities=OnnxTensor.createTensor(env,FloatBuffer.wrap(data),longArrayOf(1,3,80,80)).use { tensor ->
            session.run(mapOf(input to tensor)).use { result ->
                val buffer=(result[0] as OnnxTensor).floatBuffer
                require(buffer.remaining()==3)
                PadMath.softmax(FloatArray(3).also { buffer.get(it) })
            }
        }
        val done=SystemClock.elapsedRealtimeNanos()
        return Output(probabilities,(prepared-begin)/1e6,(done-prepared)/1e6)
    }
    override fun close() { session.close() }
}
