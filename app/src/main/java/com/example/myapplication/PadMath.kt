package com.example.myapplication

import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min

object PadMath {
    fun softmax(logits: FloatArray): FloatArray {
        require(logits.size==3 && logits.all { it.isFinite() })
        val highest=logits.max()
        val values=DoubleArray(3) { exp((logits[it]-highest).toDouble()) }
        val sum=values.sum()
        return FloatArray(3) { (values[it]/sum).toFloat() }
    }
    /** Inclusive crop edges, matching upstream CropImage's boundary-shift convention. */
    fun crop(width: Int,height: Int,box: FloatArray): IntArray {
        require(width>1 && height>1 && box.size==4 && box.all { it.isFinite() })
        val x=box[0].toInt().coerceIn(0,width-1)
        val y=box[1].toInt().coerceIn(0,height-1)
        val w=(box[2].toInt().coerceIn(x,width-1)-x+1).toFloat()
        val h=(box[3].toInt().coerceIn(y,height-1)-y+1).toFloat()
        val scale=min(2.7f,min((width-1)/w,(height-1)/h))
        val expandedW=w*scale; val expandedH=h*scale
        val cx=x+w/2; val cy=y+h/2
        var left=cx-expandedW/2; var right=cx+expandedW/2
        var top=cy-expandedH/2; var bottom=cy+expandedH/2
        if(left<0) { right-=left; left=0f }
        if(top<0) { bottom-=top; top=0f }
        if(right>width-1) { left-=right-width+1; right=(width-1).toFloat() }
        if(bottom>height-1) { top-=bottom-height+1; bottom=(height-1).toFloat() }
        return intArrayOf(left.toInt().coerceIn(0,width-1),top.toInt().coerceIn(0,height-1),right.toInt().coerceIn(0,width-1),bottom.toInt().coerceIn(0,height-1))
    }
    fun iou(a: FloatArray,b: FloatArray): Float {
        val intersection=max(0f,min(a[2],b[2])-max(a[0],b[0]))*max(0f,min(a[3],b[3])-max(a[1],b[1]))
        val union=(a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-intersection
        return if(union>0) intersection/union else 0f
    }
}

/** Evidence accumulation, not identity tracking or a calibrated probability estimator. */
class PadGate {
    data class State(val allowed: Boolean,val count: Int,val mean: Float,val label: String)
    private var lastBox: FloatArray?=null
    private var lastFrame: Long?=null
    private var lastSample: Long?=null
    private val scores=ArrayDeque<Float>()
    fun reset() { lastBox=null; lastFrame=null; lastSample=null; scores.clear() }
    fun update(live: Float,box: FloatArray,now: Long): State {
        require(live.isFinite() && live in 0f..1f && box.size==4)
        if(lastFrame?.let { now-it>700 || now<it }==true || lastBox?.let { PadMath.iou(it,box)<0.3f }==true) reset()
        lastFrame=now; lastBox=box.copyOf()
        if(live<0.8f) {
            scores.clear(); lastSample=null
            return State(false,0,live,if(live<=0.2f) "疑似攻击" else "结果不确定")
        }
        if(lastSample==null || now-lastSample!!>=100) {
            scores.addLast(live); if(scores.size>5) scores.removeFirst(); lastSample=now
        }
        val mean=scores.average().toFloat()
        val passed=scores.size>=5
        return State(passed,scores.size,mean,if(passed) "活体通过（模型判断）" else "等待连续帧确认")
    }
}
