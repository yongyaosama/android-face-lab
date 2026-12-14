package com.example.myapplication

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Matrix
import android.net.Uri
import android.os.Bundle
import android.os.Process
import android.os.SystemClock
import android.provider.Settings
import android.util.Log
import android.widget.CheckBox
import android.widget.EditText
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.core.UseCaseGroup
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import java.util.Locale
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {
    private lateinit var previewView: PreviewView
    private lateinit var overlay: FaceOverlay
    private lateinit var status: TextView
    private lateinit var identityStatus: TextView
    private lateinit var padStatus: TextView
    private var liveness: LivenessEngine? = null // worker thread only
    private var padAttempted = false
    private var padError: String? = null
    private var identity: IdentityEngine? = null // worker thread only
    private var identityAttempted = false
    private var identityError: String? = null
    private val cameraExecutor = Executors.newSingleThreadExecutor { Thread(it, "camera-analysis-pad") }
    private var provider: ProcessCameraProvider? = null
    private lateinit var gateway: DetectorGateway
    @Volatile private var cameraTid = 0
    private var framePolicy=FramePolicy.LATEST
    @Volatile var frameSnapshot=FrameTimings(); private set
    @Volatile private var pipelineState="等待摄像头"
    private val policyHandler=android.os.Handler(android.os.Looper.getMainLooper())
    private var baselineDeadlineMs=0L
    private val baselineExpiry=Runnable {
        if(!closing && framePolicy.debugOnly) {
            chooseFramePolicy(FramePolicy.LATEST)
            notifyUser("积压实验已到3分钟保护时限，恢复只取最新帧")
        }
    }
    private val streamEpoch=java.util.concurrent.atomic.AtomicLong()
    private val traceSequence=java.util.concurrent.atomic.AtomicInteger()
    private val captureEvents=java.util.concurrent.atomic.AtomicLong()
    private val callbackEvents=java.util.concurrent.atomic.AtomicLong()
    @Volatile private var realtimeSensorClock=false
    @Volatile private var lastSensorAgeMs: Double?=null
    private var bindingCamera = false
    private var bound = false
    @Volatile private var closing = false
    private var frames = 0L
    private var windowFrames = 0L
    private var windowStart = 0L
    private val permissionRequest = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) previewView.post { startCamera() }
        else status.text = "摄像头权限未授予，请重新授权或打开应用权限设置。"
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        gateway=DetectorGateway(this) { notifyUser(it) }
        enableEdgeToEdge()
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        ViewCompat.setOnApplyWindowInsetsListener(root) { view, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            view.setPadding(bars.left+20,bars.top+12,bars.right+20,bars.bottom+12); insets
        }
        root.addView(TextView(this).apply { text="端侧人脸分析 · 检测 / 活体 / 识别"; textSize=21f })
        root.addView(TextView(this).apply { text="三个模型离线运行；活体通过后注册与识别，结果仅供课程实验。"; textSize=13f })
        previewView = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            scaleType = PreviewView.ScaleType.FILL_CENTER
        }
        overlay = FaceOverlay(this)
        val cameraPanel = FrameLayout(this)
        cameraPanel.addView(previewView,FrameLayout.LayoutParams(-1,-1))
        cameraPanel.addView(overlay,FrameLayout.LayoutParams(-1,-1))
        root.addView(cameraPanel,LinearLayout.LayoutParams(-1,0,1f))
        status = TextView(this).apply { text="等待摄像头与模型加载"; textSize=13f }
        status.textSize=12f
        root.addView(status)
        padStatus=TextView(this).apply { text="活体模型等待加载"; textSize=14f }
        root.addView(padStatus)
        identityStatus=TextView(this).apply { text="识别模型等待加载"; textSize=14f }
        root.addView(identityStatus)
        fun buttons(vararg actions: Pair<String,()->Unit>) {
            val row=LinearLayout(this)
            actions.forEach { (label,action) ->
                row.addView(Button(this).apply { text=label; setOnClickListener { action() } },LinearLayout.LayoutParams(0,-2,1f))
            }
            root.addView(row)
        }
        buttons("注册身份" to { showRegistration() }, "管理模板" to { showTemplates() })
        buttons("系统状态" to { showSystemStatus() }, "设置 / 取消注册" to { showSettings() })
        setContentView(root)
        if (!hasPermission()) permissionRequest.launch(Manifest.permission.CAMERA)
    }
    private fun hasPermission() = ContextCompat.checkSelfPermission(this,Manifest.permission.CAMERA)==PackageManager.PERMISSION_GRANTED
    override fun onStart() { super.onStart(); gateway.start() }
    override fun onResume() {
        super.onResume()
        if (hasPermission()) previewView.post { startCamera() }
    }
    @androidx.annotation.OptIn(markerClass=[androidx.camera.camera2.interop.ExperimentalCamera2Interop::class])
    @SuppressLint("UnclosedTrace")
    private fun startCamera() {
        if (bindingCamera || bound || closing || !hasPermission()) return
        val viewport = previewView.viewPort
        if (viewport == null) { status.text="预览区域尚未就绪，请点击重试"; return }
        bindingCamera = true
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            try {
                if (closing) return@addListener
                val p = future.get(); provider=p
                if (!p.hasCamera(CameraSelector.DEFAULT_FRONT_CAMERA)) { status.text="没有可用前置摄像头"; return@addListener }
                val rotation=displayRotation()
                val preview=Preview.Builder().setTargetRotation(rotation).build()
                preview.setSurfaceProvider(previewView.surfaceProvider)
                val epoch=streamEpoch.incrementAndGet()
                val selectedPolicy=framePolicy
                val builder=ImageAnalysis.Builder().setTargetRotation(rotation)
                    .setBackpressureStrategy(if(selectedPolicy==FramePolicy.LATEST) ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST else ImageAnalysis.STRATEGY_BLOCK_PRODUCER)
                if(selectedPolicy!=FramePolicy.LATEST) builder.setImageQueueDepth(selectedPolicy.queueDepth)
                androidx.camera.camera2.interop.Camera2Interop.Extender(builder)
                    .setSessionCaptureCallback(object: android.hardware.camera2.CameraCaptureSession.CaptureCallback() {
                        override fun onCaptureCompleted(session: android.hardware.camera2.CameraCaptureSession,request: android.hardware.camera2.CaptureRequest,result: android.hardware.camera2.TotalCaptureResult) {
                            if(closing || epoch!=streamEpoch.get()) return
                            PipelineTrace.section("FaceLab.CaptureCompleted") {
                                val count=captureEvents.incrementAndGet()
                                PipelineTrace.counter("FaceLab.CaptureEvents",count)
                                Log.i("FaceLabCamera","epoch=$epoch capture=$count sensor_frame=${result.frameNumber} sensor_ns=${result[android.hardware.camera2.CaptureResult.SENSOR_TIMESTAMP] ?: -1L} callback_ns=${SystemClock.elapsedRealtimeNanos()}")
                            }
                        }
                    })
                val analysis=builder.build()
                analysis.setAnalyzer(cameraExecutor) { image ->
                    val start=SystemClock.elapsedRealtimeNanos()
                    PipelineTrace.section("FaceLab.AnalyzerCallback") {
                    val cookie=traceSequence.incrementAndGet()
                    PipelineTrace.begin("FaceLab.CallbackToUI",cookie)
                    val traceEnded=java.util.concurrent.atomic.AtomicBoolean(false)
                    fun finishFrameTrace() { if(traceEnded.compareAndSet(false,true)) PipelineTrace.end("FaceLab.CallbackToUI",cookie) }
                    var uiPosted=false
                    val received=callbackEvents.incrementAndGet()
                    val sensorNs=image.imageInfo.timestamp
                    val realtime=realtimeSensorClock
                    val sensorAge=FrameClock.ageMillis(sensorNs,start,realtime)
                    lastSensorAgeMs=sensorAge
                    PipelineTrace.counter("FaceLab.AnalyzerCallbacks",received)
                    PipelineTrace.counter("FaceLab.SensorAgeUs",sensorAge?.let { (it*1000).toLong() } ?: -1L)
                    var raw: Bitmap?=null
                    var crop: Bitmap?=null
                    var upright: Bitmap?=null
                    try {
                        if (closing || epoch!=streamEpoch.get()) return@setAnalyzer
                        cameraTid=Process.myTid()
                        if(windowStart==0L) windowStart=SystemClock.elapsedRealtime()
                        PipelineTrace.section("FaceLab.ImageConvert") {
                            val rawFrame=image.toBitmap(); raw=rawFrame
                            val r=image.cropRect
                            val cropped=Bitmap.createBitmap(rawFrame,r.left,r.top,r.width(),r.height()); crop=cropped
                            val matrix=Matrix().apply { postRotate(image.imageInfo.rotationDegrees.toFloat()) }
                            upright=Bitmap.createBitmap(cropped,0,0,cropped.width,cropped.height,matrix,true)
                        }
                        val frameBitmap=requireNotNull(upright)
                        pipelineState="检测请求 / 等待AI回复"
                        val result=PipelineTrace.section("FaceLab.DetectRequest") { gateway.detect(frameBitmap) }
                        if(!identityAttempted) {
                            identityAttempted=true
                            try { identity=PipelineTrace.section("FaceLab.RecognitionLoad") { IdentityEngine(this) { message -> notifyUser(message) } } }
                            catch(error: Exception) {
                                identityError=error.message ?: "识别模块初始化失败"
                                Log.e("FaceLabRecognition","Recognition initialization failed",error)
                            }
                        }
                        if(!padAttempted) {
                            padAttempted=true
                            try { liveness=PipelineTrace.section("FaceLab.PADLoad") { LivenessEngine(this) } }
                            catch(error: Exception) {
                                padError=error.message ?: "活体模块初始化失败"
                                Log.e("FaceLabPAD","PAD initialization failed",error)
                            }
                        }
                        pipelineState="活体推理"
                        val liveResult=PipelineTrace.section("FaceLab.PAD") {
                            liveness?.process(frameBitmap,result.faces)
                                ?: LivenessEngine.Result(false,"活体暂不可用：$padError",null,null,0)
                        }
                        pipelineState="身份特征与匹配"
                        var recognitionMs: Double?=null
                        val identityText=try {
                            PipelineTrace.section("FaceLab.Identity") { (identity?.process(frameBitmap,result.faces,liveResult.allowed) ?: "识别暂不可用：$identityError").also { recognitionMs=identity?.lastFeatureMs } }
                        } catch(error: Exception) {
                            Log.e("FaceLabRecognition","Recognition frame failed",error)
                            "识别处理失败：${error.message}"
                        }
                        frames++; windowFrames++
                        val now=SystemClock.elapsedRealtime()
                        val readyNs=SystemClock.elapsedRealtimeNanos()
                        val total=(readyNs-start)/1e6
                        val fps=windowFrames*1000.0/(now-windowStart).coerceAtLeast(1)
                        val w=frameBitmap.width; val h=frameBitmap.height
                        val info=String.format(Locale.US,
                            "%s\n人脸 %d | 已分析 %d帧 | 有效分析 %.1f FPS\n预处理 %.1f / 推理 %.1f / 后处理 %.1f ms\n三模型帧处理 %.1f ms（不含显示与排队）\nPID %d | 分析及推理 TID %d",
                            "SCRFD-500M | 模式见系统状态",result.faces.size,frames,fps,result.preprocessMs,result.inferenceMs,
                            result.postprocessMs,total,Process.myPid(),Process.myTid())
                        val compact=String.format(Locale.US,"有效分析 %.1f FPS | 检测 %.1f ms | 本帧 %.1f ms\nPID %d | 后台 TID %d",fps,result.inferenceMs,total,Process.myPid(),Process.myTid())
                        val frameMetrics="frame=$frames request=${gateway.lastRequestId} mode=${if(gateway.dual) "dual" else "single"} threads=${gateway.threadCount} begin_ns=$start ready_ns=$readyNs detection_ms=${result.inferenceMs} pad_ms=${liveResult.inferenceMs ?: -1.0} recognition_ms=${recognitionMs ?: -1.0} live=${liveResult.live ?: -1.0} allowed=${liveResult.allowed} faces=${result.faces.size} client_pid=${Process.myPid()} ai_pid=${gateway.modelPid} policy=${selectedPolicy.key} epoch=$epoch sensor_ns=$sensorNs sensor_realtime=$realtime sensor_age_ms=${sensorAge ?: -1.0} captures=${captureEvents.get()} callbacks=$received input_width=$w input_height=$h"
                        pipelineState="等待下一帧 / UI派发"
                        uiPosted=true
                        runOnUiThread {
                            try {
                                if(!closing && epoch==streamEpoch.get()) PipelineTrace.section("FaceLab.UIApply") {
                                    overlay.update(result.faces,w,h); status.text=compact
                                    padStatus.text=liveResult.text; identityStatus.text=identityText
                                    val uiNs=SystemClock.elapsedRealtimeNanos()
                                    frameSnapshot=FrameTimings(gateway.lastRequestId,selectedPolicy.key,epoch,
                                        result.inferenceMs,result.preprocessMs,result.postprocessMs,
                                        liveResult.inferenceMs,recognitionMs,total,(uiNs-start)/1e6,
                                        if(realtime && sensorNs>0L && sensorNs<=start) (uiNs-sensorNs)/1e6 else null,fps,frames)
                                    Log.i("FaceLabFrame","$frameMetrics ui_ns=$uiNs")
                                }
                            } finally { finishFrameTrace() }
                        }
                        if (now-windowStart>=1000) {
                            Log.i("FaceLabDetection","t_ms=$now $info")
                            Log.i("FaceLabPAD","t_ms=$now live=${liveResult.live} allowed=${liveResult.allowed} stable=${liveResult.stableFrames} inference_ms=${liveResult.inferenceMs}")
                            windowStart=now; windowFrames=0
                        }
                    } catch (error: Exception) {
                        pipelineState="异常：${error.message}"
                        liveness?.reset(); identity?.pauseSampling()
                        Log.e("FaceLabDetection","Detection failed",error)
                        runOnUiThread { if (!closing && epoch==streamEpoch.get()) { overlay.update(emptyList(),1,1); status.text="检测失败：${error.message}"; padStatus.text="活体：等待有效图像"; identityStatus.text="识别暂停" } }
                    } finally {
                        val bitmaps=listOfNotNull(upright,crop,raw).distinct()
                        bitmaps.forEach { if (!it.isRecycled) it.recycle() }
                        try { image.close() } finally {
                            if(!uiPosted) finishFrameTrace()
    
                        }
                    }
                }
                }
                p.unbindAll()
                val group=UseCaseGroup.Builder().setViewPort(viewport).addUseCase(preview).addUseCase(analysis).build()
                val camera=p.bindToLifecycle(this,CameraSelector.DEFAULT_FRONT_CAMERA,group)
                realtimeSensorClock=androidx.camera.camera2.interop.Camera2CameraInfo.from(camera.cameraInfo)
                    .getCameraCharacteristic(android.hardware.camera2.CameraCharacteristics.SENSOR_INFO_TIMESTAMP_SOURCE)==android.hardware.camera2.CameraCharacteristics.SENSOR_INFO_TIMESTAMP_SOURCE_REALTIME
                Log.i("FaceLabCamera","stream_bound epoch=$epoch policy=${selectedPolicy.key} sensor_realtime=$realtimeSensorClock")
                bound=true
                status.text="摄像头已就绪，等待首帧与模型加载…"
            } catch (error: Exception) {
                status.text="摄像头启动失败：${error.message}"
                Log.e("FaceLabDetection","Camera failed",error)
            } finally { bindingCamera=false }
        },ContextCompat.getMainExecutor(this))
    }
    /** 把屏幕旋转角映射为 Surface 常量。Display.getRotation() 在平台侧带 @Surface.Rotation，
     *  但 Kotlin 经由可空平台类型取值后注解丢失，lint 无法证明取值落在允许集合内；
     *  这里做一次显式映射，抑制范围只限于该假阳性，用 gradlew.bat lintDebug 复核。 */
    @SuppressLint("WrongConstant")
    private fun displayRotation(): Int=when(previewView.display?.rotation) {
        android.view.Surface.ROTATION_90 -> android.view.Surface.ROTATION_90
        android.view.Surface.ROTATION_180 -> android.view.Surface.ROTATION_180
        android.view.Surface.ROTATION_270 -> android.view.Surface.ROTATION_270
        else -> android.view.Surface.ROTATION_0
    }
    private fun notifyUser(message: String) {
        runOnUiThread { if(!closing) Toast.makeText(this,message,Toast.LENGTH_LONG).show() }
    }
    private fun worker(action: (IdentityEngine)->Unit) {
        if(closing) return
        cameraExecutor.execute {
            try { val engine=identity ?: throw IllegalStateException("识别模块尚未就绪，请先允许摄像头并等待加载")
                action(engine)
            } catch(error: Exception) { notifyUser(error.message ?: "操作失败") }
        }
    }
    private fun showRegistration() {
        val layout=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL; setPadding(32,8,32,8) }
        val name=EditText(this).apply { hint="身份名称（1—40字符）"; isSingleLine=true; filters=arrayOf(android.text.InputFilter.LengthFilter(40)) }
        val consent=CheckBox(this).apply {
            text="我已取得被注册者同意，将人脸特征保存在此手机，用于课程演示；可随时删除。"
        }
        layout.addView(name); layout.addView(consent)
        layout.addView(TextView(this).apply { text="不保存照片。开始后15秒内采集3帧；须单人入镜并通过活体模型判断。活体模型可能误判。" })
        val dialog=AlertDialog.Builder(this).setTitle("注册本地身份").setView(layout)
            .setNegativeButton("取消",null).setPositiveButton("同意并开始",null).create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                val value=name.text.toString().trim()
                when {
                    value.isBlank() -> name.error="请输入身份名称"
                    !consent.isChecked -> notifyUser("请先确认已取得被注册者同意")
                    else -> { worker { it.begin(value) }; dialog.dismiss() }
                }
            }
        }
        dialog.show()
    }
    private fun showTemplates() {
        worker { engine ->
            val names=engine.names()
            runOnUiThread {
                if(!closing && !isFinishing) {
                    if(names.isEmpty()) notifyUser("暂无本地身份模板")
                    else AlertDialog.Builder(this).setTitle("本地模板：点击删除")
                        .setItems(names.toTypedArray()) { _,index ->
                            AlertDialog.Builder(this).setTitle("删除所选模板？")
                                .setMessage("删除后该身份需要重新注册。")
                                .setNegativeButton("取消",null)
                                .setPositiveButton("删除") { _,_ -> worker { it.delete(names[index]) } }.show()
                        }.setNegativeButton("关闭",null).show()
                }
            }
        }
    }
    private fun showProcessMode() {
        AlertDialog.Builder(this).setTitle("检测模型运行模式")
            .setSingleChoiceItems(arrayOf("双进程 Binder/Messenger","单进程后台执行器"),if(gateway.dual) 0 else 1) { dialog,index ->
                gateway.setMode(index==0)
                cameraExecutor.execute { identity?.cancel(); liveness?.reset() }
                dialog.dismiss()
            }.setNegativeButton("关闭",null).show()
    }
    private fun showThreadCount() {
        val values=intArrayOf(1,2,4)
        AlertDialog.Builder(this).setTitle("检测模型 ORT 内部线程数")
            .setSingleChoiceItems(arrayOf("1线程","2线程","4线程"),values.indexOf(gateway.threadCount)) { dialog,index ->
                gateway.setThreads(values[index])
                cameraExecutor.execute { identity?.cancel(); liveness?.reset() }
                notifyUser("检测模型将在后续帧使用${values[index]}个推理线程")
                dialog.dismiss()
            }.setNegativeButton("关闭",null).show()
    }
    private fun showSystemStatus() {
        val text=TextView(this).apply { textSize=14f; setPadding(28,12,28,12) }
        val scroll=android.widget.ScrollView(this).apply { addView(text) }
        val dialog=AlertDialog.Builder(this).setTitle("系统运行状态（实时）").setView(scroll)
            .setPositiveButton("关闭",null)
            .setNeutralButton("模拟AI服务终止") { _,_ ->
                AlertDialog.Builder(this).setTitle("模拟推理进程故障")
                    .setMessage("仅终止独立检测服务进程，用于验证界面存活、断连提示和自动重连。已保存模板保留。请先使用双进程模式。")
                    .setNegativeButton("取消",null).setPositiveButton("开始测试") { _,_ ->
                        try { gateway.simulateCrash() } catch(error: Exception) { notifyUser(error.message ?: "无法执行故障测试") }
                    }.show()
            }.create()
        val handler=android.os.Handler(android.os.Looper.getMainLooper())
        val update=object: Runnable {
            override fun run() {
                if(!closing && dialog.isShowing) { text.text=systemStatusText(); handler.postDelayed(this,500) }
            }
        }
        dialog.setOnDismissListener { handler.removeCallbacks(update) }
        dialog.show(); handler.post(update)
    }
    fun systemStatusText(): String {
        val age=lastSensorAgeMs?.let { String.format(Locale.US,"%.1f ms",it) } ?: "时间源不可比"
        val safety=if(framePolicy.debugOnly) "\n积压实验保护剩余 ${((baselineDeadlineMs-SystemClock.elapsedRealtime()).coerceAtLeast(0)+999)/1000} 秒" else ""
        return gateway.summary(cameraTid)+"\n\n线程角色：main(UI) / camera-analysis-pad(分析、PAD、识别) / "+
            (if(gateway.dual) "ai-inference(检测)" else "detector-local(检测)")+"\n任务：$pipelineState\n"+
            frameSnapshot.summary()+"\n背压：${framePolicy.label}\n"+
            (if(framePolicy==FramePolicy.LATEST) "CameraX替换旧帧，优先最新图像" else "CameraX FIFO深度 ${framePolicy.queueDepth}（配置值，非实时队长）")+
            safety+"\n捕获完成事件 ${captureEvents.get()} / 分析回调 ${callbackEvents.get()}\n"+
            "传感器到回调帧龄：$age\n帧龄包含上游等待，不是纯队列时间；捕获与回调差不是硬件丢帧数"
    }
    fun chooseFramePolicy(policy: FramePolicy) {
        check(!policy.debugOnly || applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE!=0) { "积压基线仅调试版可用" }
        check(!closing) { "界面已关闭" }
        policyHandler.removeCallbacks(baselineExpiry)
        framePolicy=policy
        baselineDeadlineMs=if(policy.debugOnly) SystemClock.elapsedRealtime()+FramePolicy.BASELINE_LIMIT_MS else 0L
        if(policy.debugOnly) policyHandler.postDelayed(baselineExpiry,FramePolicy.BASELINE_LIMIT_MS)
        streamEpoch.incrementAndGet(); provider?.unbindAll(); bound=false
        frameSnapshot=FrameTimings(policy=policy.key); lastSensorAgeMs=null
        windowFrames=0; windowStart=0
        cameraExecutor.execute { identity?.cancel(); liveness?.reset() }
        previewView.post { startCamera() }
    }
    private fun showFramePolicy() {
        val debug=applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE!=0
        val choices=FramePolicy.choices(debug)
        AlertDialog.Builder(this).setTitle("摄像头背压策略")
            .setSingleChoiceItems(choices.map { it.label }.toTypedArray(),choices.indexOf(framePolicy)) { dialog,index ->
                chooseFramePolicy(choices[index]); dialog.dismiss()
            }.setNegativeButton("关闭",null).show()
    }
    private fun showSettings() {
        AlertDialog.Builder(this).setTitle("设置与恢复")
            .setItems(arrayOf("调整匹配阈值（实验参数）","重试摄像头与模型","打开系统权限设置","系统运行状态","单进程 / 双进程","检测推理线程数","取消注册","摄像头背压策略")) { _,index ->
                when(index) {
                    0 -> worker { engine ->
                        val current=engine.threshold
                        runOnUiThread {
                            if(!closing && !isFinishing) {
                                val field=EditText(this).apply {
                                    inputType=android.text.InputType.TYPE_CLASS_NUMBER or android.text.InputType.TYPE_NUMBER_FLAG_DECIMAL
                                    setText(current.toString()); hint="0.10—0.95"
                                }
                                AlertDialog.Builder(this).setTitle("余弦相似度阈值（未标定）")
                                    .setMessage("越高越严格。当前需同一测试集统计误接受与误拒绝，不能直接作为安全标准。")
                                    .setView(field).setNegativeButton("取消",null)
                                    .setPositiveButton("应用") { _,_ ->
                                        val value=field.text.toString().toFloatOrNull()
                                        if(value==null || !value.isFinite() || value !in 0.1f..0.95f) notifyUser("请输入0.10—0.95的数值")
                                        else worker { it.cancel(); it.setThreshold(value); notifyUser("匹配阈值已更新") }
                                    }.show()
                            }
                        }
                    }
                    1 -> {
                        cameraExecutor.execute { identity?.cancel(); liveness?.reset(); if(identity==null) { identityAttempted=false; identityError=null }; if(liveness==null) { padAttempted=false; padError=null } }
                        if(hasPermission()) { bound=false; previewView.post { startCamera() } }
                        else permissionRequest.launch(Manifest.permission.CAMERA)
                    }
                    2 -> startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,Uri.parse("package:$packageName")))
                    3 -> showSystemStatus()
                    4 -> showProcessMode()
                    5 -> showThreadCount()
                    6 -> worker { it.cancel() }
                    7 -> showFramePolicy()
                }
            }.setNegativeButton("关闭",null).show()
    }
    override fun onStop() {
        policyHandler.removeCallbacks(baselineExpiry)
        if(framePolicy.debugOnly) { framePolicy=FramePolicy.LATEST; baselineDeadlineMs=0L }
        pipelineState="界面已暂停"; frameSnapshot=FrameTimings(policy=framePolicy.key)
        streamEpoch.incrementAndGet(); provider?.unbindAll(); bound=false
        gateway.stop()
        if(!closing) cameraExecutor.execute { identity?.cancel(); liveness?.reset() }
        super.onStop()
    }
    override fun onDestroy() {
        closing=true
        policyHandler.removeCallbacks(baselineExpiry)
        provider?.unbindAll()
        gateway.close()
        cameraExecutor.execute { try { identity?.close() } finally { try { liveness?.close() } finally { identity=null; liveness=null } } }
        cameraExecutor.shutdown()
        super.onDestroy()
    }
}





