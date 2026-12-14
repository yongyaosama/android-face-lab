package com.example.myapplication

import android.content.Context
import android.graphics.Bitmap
import android.os.SystemClock
import java.util.Locale

/** All methods run on the same camera-inference executor; no shared mutable template access. */
class IdentityEngine(context: Context,private val notice: (String)->Unit) : AutoCloseable {
    private val store=FaceTemplateStore(context)
    private val recognizer=FaceRecognizer(context)
    private data class Enrollment(val name: String,val deadline: Long,val samples: MutableList<FloatArray> = mutableListOf(),var lastSample: Long=0)
    private var enrollment: Enrollment?=null
    var lastFeatureMs: Double? = null; private set
    var threshold=0.45f
        private set
    fun setThreshold(value: Float) { require(value.isFinite() && value in 0.1f..0.95f); threshold=value }
    fun names()=store.all().map { it.name }
    fun delete(name: String) { cancel(); store.delete(name); notice("已删除所选身份模板") }
    fun begin(name: String) {
        require(name.isNotBlank() && name.length<=40 && name.none { it.isISOControl() }) { "姓名需为1—40个正常字符" }
        require(store.all().none { it.name.equals(name,ignoreCase=true) }) { "该姓名已注册；如需重新注册，请先删除旧模板" }
        enrollment=Enrollment(name,SystemClock.elapsedRealtime()+15_000)
        notice("开始注册：请正对镜头并等待活体通过，保持单人入镜")
    }
    fun pauseSampling() { enrollment?.samples?.clear() }
    fun cancel() { if(enrollment!=null) { enrollment=null; notice("注册已取消") } }
    fun process(bitmap: Bitmap,faces: List<Face>,liveAllowed: Boolean): String {
        lastFeatureMs=null
        val now=SystemClock.elapsedRealtime()
        enrollment?.let { if(now>it.deadline) { enrollment=null; notice("注册超时，请调整姿态后重试") } }
        val prefix="本地模板 ${store.all().size} | 阈值 %.2f（未标定）".format(Locale.US,threshold)
        if(faces.size!=1) {
            enrollment?.samples?.clear()
            return prefix+"\n"+if(faces.isEmpty()) "未检测到人脸" else "多张人脸：暂停注册与识别"
        }
        if(!liveAllowed) {
            enrollment?.samples?.clear()
            return "$prefix\n等待活体通过，注册采样与身份识别暂停"
        }
        val face=faces.single()
        if(face.score<0.65f || face.box.width()<80 || face.box.height()<80) {
            enrollment?.samples?.clear()
            return "$prefix\n请靠近镜头并保持人脸清晰"
        }
        val feature=try { recognizer.extract(bitmap,face) } catch(error: IllegalArgumentException) {
            enrollment?.samples?.clear()
            return "$prefix\n${error.message}"
        }
        lastFeatureMs=feature.inferenceMs
        val ranked=store.all().map { it to FaceMath.cosine(feature.vector,it.embedding) }.sortedByDescending { it.second }
        var state=when {
            ranked.isEmpty() -> "尚无注册身份，请先注册"
            FaceMath.accepts(ranked[0].second,ranked.getOrNull(1)?.second,threshold) -> "身份：${ranked[0].first.name} | 余弦 %.3f".format(Locale.US,ranked[0].second)
            else -> "未知身份 / 匹配不足 | 最高余弦 %.3f".format(Locale.US,ranked[0].second)
        }
        enrollment?.let { request ->
            if(ranked.firstOrNull()?.second?.let { it>=0.65f }==true) {
                enrollment=null; notice("该人脸与已有模板高度相似，已拒绝重复注册")
            } else if(now-request.lastSample>=200) {
                if(request.samples.isNotEmpty() && request.samples.any { FaceMath.cosine(it,feature.vector)<0.65f }) {
                    request.samples.clear()
                }
                request.samples.add(feature.vector); request.lastSample=now
                state="注册采样 ${request.samples.size}/3，请保持姿态"
                if(request.samples.size==3) {
                    val mean=FloatArray(512) { dimension -> request.samples.sumOf { it[dimension].toDouble() }.toFloat()/3 }
                    enrollment=null
                    store.add(request.name,FaceMath.normalize(mean))
                    notice("注册成功，已保存本地特征模板")
                    state="注册成功：${request.name}"
                    android.util.Log.i("FaceLabRecognition","enrollment_saved template_count=${store.all().size}")
                }
            }
        }
        return "$prefix\n$state\n对齐 %.1f ms | 特征处理 %.1f ms | 对齐残差 %.2f px".format(Locale.US,feature.alignmentMs,feature.inferenceMs,feature.rms)
    }
    override fun close() { recognizer.close() }
}



