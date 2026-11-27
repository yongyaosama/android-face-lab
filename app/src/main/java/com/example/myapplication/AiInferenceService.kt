package com.example.myapplication

import android.app.Service
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.graphics.BitmapFactory
import android.os.*
import android.util.Log
import java.util.concurrent.Executors
import java.util.concurrent.Semaphore

/** Binder Messenger dispatcher runs on service main thread; DNN runs only on ai-inference. */
class AiInferenceService : Service() {
    private val executor=Executors.newSingleThreadExecutor { Thread(it,"ai-inference") }
    private val permits=Semaphore(1)
    private var detector: ScrfdDetector?=null
    private var threads=2
    private var lastMemoryTime=0L
    private var memoryKb=0
    private val messenger=Messenger(Handler(Looper.getMainLooper()) { message ->
        val request=Bundle(message.data)
        val receiver=message.replyTo
        val received=SystemClock.elapsedRealtimeNanos()
        fun reply(bundle: Bundle) {
            bundle.putLong("id",request.getLong("id"))
            bundle.putInt("pid",Process.myPid())
            bundle.putLong("receivedNs",received)
            bundle.putLong("replyNs",SystemClock.elapsedRealtimeNanos())
            try { receiver?.send(Message.obtain(null,AiProtocol.REPLY).apply { data=bundle }) }
            catch(error: RemoteException) { Log.w("FaceLabIPC","reply_client_disconnected") }
        }
        when(message.what) {
            AiProtocol.PING -> reply(Bundle().apply { putBoolean("ok",true) })
            AiProtocol.CRASH -> {
                if(applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0) {
                    Log.w("FaceLabIPC","simulated_ai_process_termination pid=${Process.myPid()}")
                    Process.killProcess(Process.myPid())
                } else reply(Bundle().apply { putString("error","仅调试版允许模拟故障") })
            }
            AiProtocol.FRAME -> {
                val jpeg=request.getByteArray("jpeg")
                if(jpeg==null || jpeg.isEmpty() || jpeg.size>AiProtocol.MAX_JPEG) {
                    reply(Bundle().apply { putString("error","图像大小不符合协议") })
                } else if(!permits.tryAcquire()) {
                    reply(Bundle().apply { putString("error","busy") })
                } else {
                    val cookie=request.getLong("id").toInt()
                    PipelineTrace.counter("FaceLab.ServicePermits",permits.availablePermits().toLong())
                    PipelineTrace.begin("FaceLab.ServiceQueue",cookie)
                    try {
                        executor.execute {
                            PipelineTrace.end("FaceLab.ServiceQueue",cookie)
                            Trace.beginSection("FaceLab.ServiceFrame")
                            val started=SystemClock.elapsedRealtimeNanos()
                            val response=Bundle()
                            try {
                                val requestedThreads=request.getInt("threads",2)
                                require(requestedThreads in listOf(1,2,4))
                                if(detector==null || requestedThreads!=threads) {
                                    detector?.close(); detector=null; threads=requestedThreads
                                    detector=PipelineTrace.section("FaceLab.SCRFDLoad") { ScrfdDetector(this,threads) }
                                }
                                val image=PipelineTrace.section("FaceLab.Decode") { BitmapFactory.decodeByteArray(jpeg,0,jpeg.size) } ?: error("图像解码失败")
                                try { AiProtocol.putDetection(response,PipelineTrace.section("FaceLab.SCRFD") { detector!!.detect(image) }) }
                                finally { image.recycle() }
                                response.putInt("aiTid",Process.myTid())
                                response.putInt("threads",threads)
                                if(SystemClock.elapsedRealtime()-lastMemoryTime>1000) {
                                    memoryKb=Debug.getPss().toInt(); lastMemoryTime=SystemClock.elapsedRealtime()
                                }
                                response.putInt("pssKb",memoryKb)
                            } catch(error: Exception) {
                                response.putString("error",error.message ?: "推理服务异常")
                                Log.e("FaceLabIPC","service_frame_failed id=${request.getLong("id")}",error)
                            } finally {
                                response.putLong("startedNs",started)
                                response.putLong("finishedNs",SystemClock.elapsedRealtimeNanos())
                                permits.release()
                                PipelineTrace.counter("FaceLab.ServicePermits",permits.availablePermits().toLong())
                                try { PipelineTrace.section("FaceLab.BinderReply") { reply(response) } }
                                finally { Trace.endSection() }
                            }
                        }
                    } catch(error: java.util.concurrent.RejectedExecutionException) {
                        PipelineTrace.end("FaceLab.ServiceQueue",cookie)
                        permits.release(); PipelineTrace.counter("FaceLab.ServicePermits",1L)
                        reply(Bundle().apply { putString("error","服务正在关闭") })
                    }
                }
            }
        }
        true
    })
    override fun onBind(intent: Intent?): IBinder = messenger.binder
    override fun onDestroy() {
        executor.execute { detector?.close(); detector=null }
        executor.shutdown()
        super.onDestroy()
    }
}

