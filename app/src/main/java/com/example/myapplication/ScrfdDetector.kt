package com.example.myapplication

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.PointF
import android.graphics.RectF
import android.os.SystemClock
import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import ai.onnxruntime.TensorInfo
import java.nio.FloatBuffer
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

data class Face(val box: RectF, val points: List<PointF>, val score: Float)
data class Detection(val faces: List<Face>, val preprocessMs: Double, val inferenceMs: Double, val postprocessMs: Double)

/** SCRFD three strides, two anchors per cell, RGB NCHW, top-left letterbox. */
class ScrfdDetector(context: Context, threads: Int = 2) : AutoCloseable {
    private val environment = OrtEnvironment.getEnvironment()
    private val session: OrtSession
    private val inputName: String
    private val width: Int
    private val height: Int
    val description: String
    init {
        val bytes = context.assets.open("det_500m.onnx").use { it.readBytes() }
        session = OrtSession.SessionOptions().use { options ->
            options.setIntraOpNumThreads(threads)
            options.setInterOpNumThreads(1)
            environment.createSession(bytes, options)
        }
        inputName = session.inputNames.first()
        val shape = (session.inputInfo.getValue(inputName).info as TensorInfo).shape
        width = if (shape[3] > 0) shape[3].toInt() else 320
        height = if (shape[2] > 0) shape[2].toInt() else 320
        require(session.outputNames.size == 9) { "SCRFD requires 9 outputs including landmarks" }
        description = "SCRFD-500M | ${width}×${height} | CPU ${threads}线程"
        android.util.Log.i("FaceLabModel", "$description input=${shape.contentToString()} outputs=${session.outputInfo}")
    }

    fun detect(bitmap: Bitmap): Detection {
        val start = SystemClock.elapsedRealtimeNanos()
        val scale = min(width.toFloat() / bitmap.width, height.toFloat() / bitmap.height)
        val resizedW = (bitmap.width * scale).roundToInt().coerceIn(1, width)
        val resizedH = (bitmap.height * scale).roundToInt().coerceIn(1, height)
        // Keep independent actual scales to avoid integer resize drift.
        val sx = resizedW.toFloat() / bitmap.width
        val sy = resizedH.toFloat() / bitmap.height
        val input = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(input)
        canvas.drawColor(Color.BLACK)
        canvas.drawBitmap(bitmap, null, RectF(0f, 0f, resizedW.toFloat(), resizedH.toFloat()), Paint(Paint.FILTER_BITMAP_FLAG))
        val pixels = IntArray(width * height)
        input.getPixels(pixels, 0, width, 0, 0, width, height)
        input.recycle()
        val plane = width * height
        val data = FloatArray(plane * 3)
        pixels.forEachIndexed { i, color ->
            data[i] = (Color.red(color) - 127.5f) / 128f
            data[plane + i] = (Color.green(color) - 127.5f) / 128f
            data[2 * plane + i] = (Color.blue(color) - 127.5f) / 128f
        }
        val prepared = SystemClock.elapsedRealtimeNanos()
        val candidates = ArrayList<Face>()
        var inferred = prepared
        OnnxTensor.createTensor(environment, FloatBuffer.wrap(data), longArrayOf(1, 3, height.toLong(), width.toLong())).use { tensor ->
            session.run(mapOf(inputName to tensor)).use { outputs ->
                inferred = SystemClock.elapsedRealtimeNanos()
                val heads = (0 until 9).map { i ->
                    val buffer = (outputs[i] as OnnxTensor).floatBuffer
                    FloatArray(buffer.remaining()).also { buffer.get(it) }
                }
                intArrayOf(8, 16, 32).forEachIndexed { level, stride ->
                    val scores = heads[level]
                    val boxes = heads[level + 3]
                    val landmarks = heads[level + 6]
                    val cols = width / stride
                    val expected = cols * (height / stride) * 2
                    require(scores.size == expected && boxes.size == expected * 4 && landmarks.size == expected * 10) {
                        "Unexpected SCRFD output shapes at stride $stride"
                    }
                    for (index in scores.indices) {
                        if (scores[index] < 0.5f) continue
                        val cell = index / 2
                        val cx = (cell % cols * stride).toFloat()
                        val cy = (cell / cols * stride).toFloat()
                        val b = index * 4
                        val box = RectF(
                            ((cx - boxes[b] * stride) / sx).coerceIn(0f, bitmap.width.toFloat()),
                            ((cy - boxes[b + 1] * stride) / sy).coerceIn(0f, bitmap.height.toFloat()),
                            ((cx + boxes[b + 2] * stride) / sx).coerceIn(0f, bitmap.width.toFloat()),
                            ((cy + boxes[b + 3] * stride) / sy).coerceIn(0f, bitmap.height.toFloat()))
                        if (box.width() <= 0 || box.height() <= 0) continue
                        val points = (0 until 5).map { point ->
                            val k = index * 10 + point * 2
                            PointF((cx + landmarks[k] * stride) / sx, (cy + landmarks[k + 1] * stride) / sy)
                        }
                        candidates.add(Face(box, points, scores[index]))
                    }
                }
            }
        }
        val kept = ArrayList<Face>()
        for (candidate in candidates.sortedByDescending { it.score }) {
            if (kept.none { iou(it.box, candidate.box) > 0.4f }) kept.add(candidate)
        }
        val done = SystemClock.elapsedRealtimeNanos()
        return Detection(kept, (prepared-start)/1e6, (inferred-prepared)/1e6, (done-inferred)/1e6)
    }

    private fun iou(a: RectF, b: RectF): Float {
        val intersection = max(0f, min(a.right,b.right)-max(a.left,b.left)) *
            max(0f, min(a.bottom,b.bottom)-max(a.top,b.top))
        val union = a.width()*a.height()+b.width()*b.height()-intersection
        return if (union > 0) intersection/union else 0f
    }
    override fun close() { session.close() }
}

