package com.example.myapplication

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.view.View
import java.util.Locale
import kotlin.math.max

class FaceOverlay(context: Context) : View(context) {
    private var faces: List<Face> = emptyList()
    private var sourceWidth = 1
    private var sourceHeight = 1
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.GREEN; strokeWidth = 3f; style = Paint.Style.STROKE
    }
    private val dot = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.YELLOW }
    private val text = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.GREEN; textSize = 36f }
    fun update(value: List<Face>, width: Int, height: Int) {
        faces = value; sourceWidth = width; sourceHeight = height; invalidate()
    }
    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        // UseCaseGroup shares the preview viewport. Input is cropped, rotated, unmirrored.
        val scale = max(width.toFloat()/sourceWidth, height.toFloat()/sourceHeight)
        val dx = (width-sourceWidth*scale)/2f
        val dy = (height-sourceHeight*scale)/2f
        fun x(value: Float) = width-(value*scale+dx) // front preview is mirrored
        fun y(value: Float) = value*scale+dy
        faces.forEach { face ->
            val box = face.box
            canvas.drawRect(x(box.right),y(box.top),x(box.left),y(box.bottom),line)
            face.points.forEach { point -> canvas.drawCircle(x(point.x),y(point.y),5f,dot) }
            canvas.drawText(String.format(Locale.US,"%.2f",face.score),x(box.right),max(36f,y(box.top)-8f),text)
        }
    }
}
