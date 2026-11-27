package com.example.myapplication

import android.os.Bundle
import android.graphics.PointF
import android.graphics.RectF

object AiProtocol {
    const val FRAME=1
    const val PING=2
    const val CRASH=3
    const val REPLY=100
    const val MAX_JPEG=192*1024
    fun putDetection(bundle: Bundle,detection: Detection) {
        val faces=detection.faces.take(20)
        val data=FloatArray(faces.size*15)
        faces.forEachIndexed { index,face ->
            val offset=index*15
            data[offset]=face.box.left; data[offset+1]=face.box.top
            data[offset+2]=face.box.right; data[offset+3]=face.box.bottom; data[offset+4]=face.score
            face.points.forEachIndexed { point,value -> data[offset+5+point*2]=value.x; data[offset+6+point*2]=value.y }
        }
        bundle.putFloatArray("faces",data)
        bundle.putDouble("preMs",detection.preprocessMs)
        bundle.putDouble("inferMs",detection.inferenceMs)
        bundle.putDouble("postMs",detection.postprocessMs)
    }
    fun getDetection(bundle: Bundle): Detection {
        val data=bundle.getFloatArray("faces") ?: throw IllegalArgumentException("缺少检测输出")
        require(data.size%15==0 && data.size<=300 && data.all { it.isFinite() })
        val faces=(data.indices step 15).map { offset ->
            Face(RectF(data[offset],data[offset+1],data[offset+2],data[offset+3]),
                (0 until 5).map { point -> PointF(data[offset+5+point*2],data[offset+6+point*2]) },data[offset+4])
        }
        return Detection(faces,bundle.getDouble("preMs"),bundle.getDouble("inferMs"),bundle.getDouble("postMs"))
    }
}
