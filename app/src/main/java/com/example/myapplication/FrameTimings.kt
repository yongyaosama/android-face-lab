package com.example.myapplication

import java.util.Locale

/** Immutable last completed frame; publish atomically instead of reading worker-owned models. */
data class FrameTimings(
    val request: Long=0,val policy: String="latest",val epoch: Long=0,
    val detectionMs: Double?=null,val detectionPreMs: Double?=null,val detectionPostMs: Double?=null,
    val padMs: Double?=null,val recognitionMs: Double?=null,
    val processingMs: Double?=null,val callbackUiMs: Double?=null,val sensorUiMs: Double?=null,
    val fps: Double?=null,val completedFrames: Long=0
) {
    private fun number(value: Double?)=value?.takeIf { it.isFinite() && it>=0 }?.let { String.format(Locale.US,"%.1f",it) } ?: "未执行/不可用"
    fun summary()="最近完成请求 $request / 策略 $policy / 流 $epoch\n"+
        "SCRFD推理 ${number(detectionMs)} ms（前处理 ${number(detectionPreMs)} / 后处理 ${number(detectionPostMs)} ms）\n"+
        "PAD推理 ${number(padMs)} ms / 识别特征处理 ${number(recognitionMs)} ms\n"+
        "帧处理 ${number(processingMs)} ms / 回调至UI赋值 ${number(callbackUiMs)} ms\n"+
        "传感器至UI赋值 ${number(sensorUiMs)} ms\n"+
        "有效分析 ${number(fps)} FPS / 已处理 $completedFrames 帧\n"+
        "跳过阶段不填0；UI赋值不等于物理屏幕呈现"
}
