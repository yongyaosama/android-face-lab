package com.example.myapplication

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.*
import android.util.Log
import java.io.ByteArrayOutputStream
import java.util.Locale
import java.util.concurrent.CompletableFuture
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicLong

/** UI-process semaphore is thread-level only. Binder coordinates the independent service. */
class DetectorGateway(context: Context,private val notice: (String)->Unit) : AutoCloseable {
    private val context=context.applicationContext
    private val main=Handler(Looper.getMainLooper())
    private val permits=Semaphore(1)
    private val pending=ConcurrentHashMap<Long,CompletableFuture<Bundle>>()
    private val sequence=AtomicLong()
    private val localExecutor=Executors.newSingleThreadExecutor { Thread(it,"detector-local") }
    private var localDetector: ScrfdDetector?=null // localExecutor only
    private var localThreads=2
    private var bound=false // main thread only
    @Volatile private var active=false
    @Volatile private var closed=false
    @Volatile private var remote: Messenger?=null
    @Volatile var dual=true; private set
    @Volatile var threadCount=2; private set
    @Volatile var connectionState="未连接"; private set
    @Volatile var modelPid=0; private set
    @Volatile var aiTid=0; private set
    @Volatile var servicePssKb=0; private set
    @Volatile var lastRequestId=0L; private set
    @Volatile var lastRttMs=0.0; private set
    @Volatile var lastTransportMs=0.0; private set
    @Volatile var lastQueueMs=0.0; private set
    @Volatile var lastEncodeMs=0.0; private set
    @Volatile var lastBytes=0; private set
    val sent=AtomicLong(); val completed=AtomicLong(); val rejected=AtomicLong(); val timeouts=AtomicLong()
    private val reconnect=Runnable { if(active && dual && !closed) { unbind(); bind() } }
    private val responses=Messenger(Handler(Looper.getMainLooper()) { message ->
        if(message.what==AiProtocol.REPLY) {
            val bundle=message.data
            if(bundle.getLong("id")==0L) {
                modelPid=bundle.getInt("pid")
            } else pending.remove(bundle.getLong("id"))?.complete(bundle)
        }
        true
    })
    private val connection=object: ServiceConnection {
        override fun onServiceConnected(name: ComponentName,binder: IBinder) {
            if(!active || !dual || closed) return
            remote=Messenger(binder); connectionState="已连接"
            main.removeCallbacks(reconnect)
            try { remote!!.send(Message.obtain(null,AiProtocol.PING).apply { replyTo=responses }) }
            catch(error: RemoteException) { disconnected("握手失败") }
            Log.i("FaceLabIPC","connected client_pid=${Process.myPid()}")
        }
        override fun onServiceDisconnected(name: ComponentName) { disconnected("服务断连，正在重连") }
        override fun onBindingDied(name: ComponentName) { disconnected("绑定失效，正在重连") }
        override fun onNullBinding(name: ComponentName) { disconnected("服务未提供接口") }
    }
    private fun disconnected(reason: String) {
        remote=null; modelPid=0; connectionState=reason
        failPending(reason)
        if(active && dual && !closed) {
            notice(reason); main.removeCallbacks(reconnect); main.postDelayed(reconnect,800)
        }
        Log.w("FaceLabIPC","disconnected reason=$reason")
    }
    private fun failPending(reason: String) {
        pending.values.forEach { it.completeExceptionally(IllegalStateException(reason)) }
        pending.clear()
    }
    private fun bind() {
        if(bound || !active || !dual || closed) return
        try {
            connectionState="连接中"
            bound=context.bindService(Intent(context,AiInferenceService::class.java),connection,Context.BIND_AUTO_CREATE)
            if(!bound) disconnected("服务绑定失败")
        } catch(error: Exception) { disconnected(error.message ?: "服务绑定失败") }
    }
    private fun unbind() {
        remote=null
        if(bound) { try { context.unbindService(connection) } catch(_: IllegalArgumentException) { }; bound=false }
    }
    fun start() { active=true; if(dual) bind() else connectionState="单进程本地推理" }
    fun stop() {
        active=false; main.removeCallbacks(reconnect); failPending("界面已停止")
        unbind(); connectionState="已暂停"; modelPid=0
    }
    fun setMode(useDual: Boolean) {
        if(dual==useDual) return
        stop(); dual=useDual
        localExecutor.execute { localDetector?.close(); localDetector=null }
        start()
        Log.i("FaceLabIPC","mode=${if(dual) "dual" else "single"}")
    }
    fun setThreads(value: Int) { require(value in listOf(1,2,4)); threadCount=value }
    fun simulateCrash() {
        check(dual && remote!=null) { "请先连接双进程服务" }
        remote!!.send(Message.obtain(null,AiProtocol.CRASH).apply { replyTo=responses })
    }
    fun detect(source: Bitmap): Detection {
        check(active && !closed) { "推理已暂停" }
        if(!permits.tryAcquire()) { rejected.incrementAndGet(); error("在途任务已满，丢弃本帧") }
        val id=sequence.incrementAndGet()
        try {
            PipelineTrace.counter("FaceLab.ClientPermits",permits.availablePermits().toLong())
            val begin=SystemClock.elapsedRealtimeNanos()
            val jpeg=PipelineTrace.section("FaceLab.JpegEncode") { ByteArrayOutputStream().use { buffer ->
                check(source.compress(Bitmap.CompressFormat.JPEG,90,buffer))
                buffer.toByteArray()
            } }
            lastEncodeMs=(SystemClock.elapsedRealtimeNanos()-begin)/1e6
            lastBytes=jpeg.size
            if(jpeg.size>AiProtocol.MAX_JPEG) { rejected.incrementAndGet(); error("图像超过192KiB传输上限，本帧已丢弃") }
            check(active && !closed) { "推理已暂停" }
            val remoteMode=dual
            val threads=threadCount
            val sentNs=SystemClock.elapsedRealtimeNanos()
            val future=CompletableFuture<Bundle>()
            pending[id]=future
            sent.incrementAndGet()
            if(remoteMode) {
                val service=remote ?: error("AI服务连接中，请稍候")
                service.send(Message.obtain(null,AiProtocol.FRAME).apply {
                    replyTo=responses
                    data=Bundle().apply {
                        putLong("id",id); putLong("sentNs",sentNs); putInt("clientPid",Process.myPid())
                        putByteArray("jpeg",jpeg); putInt("threads",threads)
                    }
                })
            } else {
                localExecutor.execute {
                    val received=SystemClock.elapsedRealtimeNanos()
                    val bundle=Bundle()
                    try {
                        if(localDetector==null || localThreads!=threads) {
                            localDetector?.close(); localDetector=null; localThreads=threads
                            localDetector=PipelineTrace.section("FaceLab.SCRFDLoad") { ScrfdDetector(context,threads) }
                        }
                        val image=PipelineTrace.section("FaceLab.Decode") { BitmapFactory.decodeByteArray(jpeg,0,jpeg.size) } ?: error("图像解码失败")
                        try { AiProtocol.putDetection(bundle,PipelineTrace.section("FaceLab.SCRFD") { localDetector!!.detect(image) }) } finally { image.recycle() }
                        bundle.putInt("pid",Process.myPid()); bundle.putInt("aiTid",Process.myTid())
                        bundle.putLong("receivedNs",received); bundle.putLong("startedNs",received)
                        bundle.putLong("finishedNs",SystemClock.elapsedRealtimeNanos())
                        bundle.putLong("replyNs",SystemClock.elapsedRealtimeNanos())
                    } catch(error: Exception) { bundle.putString("error",error.message ?: "本地推理失败") }
                    pending.remove(id)?.complete(bundle)
                }
            }
            val reply=try { PipelineTrace.section("FaceLab.WaitDetection") { future.get(8,TimeUnit.SECONDS) } }
            catch(error: java.util.concurrent.TimeoutException) { timeouts.incrementAndGet(); error("推理超时8秒，许可已释放，可重试") }
            val receivedNs=SystemClock.elapsedRealtimeNanos()
            reply.getString("error")?.let { error(it) }
            check(active && remoteMode==dual) { "运行配置已变化，忽略过期结果" }
            modelPid=reply.getInt("pid"); aiTid=reply.getInt("aiTid"); servicePssKb=reply.getInt("pssKb")
            lastRttMs=(receivedNs-sentNs)/1e6
            lastQueueMs=(reply.getLong("startedNs")-reply.getLong("receivedNs"))/1e6
            lastTransportMs=if(remoteMode) ((reply.getLong("receivedNs")-sentNs)+(receivedNs-reply.getLong("replyNs")))/1e6 else 0.0
            lastRequestId=id
            completed.incrementAndGet()
            Log.i("FaceLabIPC","id=$id mode=${if(remoteMode) "dual" else "single"} client_pid=${Process.myPid()} ai_pid=$modelPid ai_tid=$aiTid sent_ns=$sentNs service_received_ns=${reply.getLong("receivedNs")} started_ns=${reply.getLong("startedNs")} finished_ns=${reply.getLong("finishedNs")} client_received_ns=$receivedNs reply_ns=${reply.getLong("replyNs")} bytes=${jpeg.size} threads=$threads")
            return AiProtocol.getDetection(reply)
        } finally {
            pending.remove(id); permits.release()
            PipelineTrace.counter("FaceLab.ClientPermits",permits.availablePermits().toLong())
        }
    }
    fun summary(cameraTid: Int): String = String.format(Locale.US,
        "模式：%s\n服务：%s\nUI PID %d / 主线程 TID %d\n摄像头分析 TID %d\n检测模型 PID %d / 推理 TID %d\nPAD与识别：UI进程后台分析线程\n检测ORT推理线程数 %d\n请求 %d / 完成 %d / 拒绝 %d / 超时 %d\n信号量许可 %d / 在途 %d（线程级）\nJPEG %.1f KiB / 编码 %.1f ms\n请求往返 %.1f ms / 服务队列 %.1f ms\n传输与回调派发估算 %.1f ms\nUI进程 PSS %.1f MiB / AI进程PSS %s\n拒绝数不等于摄像头硬件丢帧数；往返含模型执行。",
        if(dual) "双进程 Binder/Messenger" else "单进程 Executor",connectionState,
        Process.myPid(),Process.myTid(),cameraTid,modelPid,aiTid,threadCount,
        sent.get(),completed.get(),rejected.get(),timeouts.get(),permits.availablePermits(),1-permits.availablePermits(),
        lastBytes/1024.0,lastEncodeMs,lastRttMs,lastQueueMs,lastTransportMs,Debug.getPss()/1024.0,if(dual) String.format(Locale.US,"%.1f MiB",servicePssKb/1024.0) else "未采集（可能仍有缓存进程）")
    override fun close() {
        closed=true; stop()
        localExecutor.execute { localDetector?.close(); localDetector=null }; localExecutor.shutdown()
    }
}


