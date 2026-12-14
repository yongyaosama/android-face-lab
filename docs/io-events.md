# 摄像头 I/O 事件链：分层路径、单次请求时序与可观测边界

## 0. 本文补的是什么

`docs/非拓展要求验收检查-20261127.md` 第 31 行记录：事件埋点与 Trace 已存在，但**缺正式的分层流程图与一次完整请求的图示分析**（优先级 2）。实验指导书二（二）4 要求"绘制硬件/驱动 → HAL/系统服务 → CameraX/Camera2 → 应用回调 → AI 任务调度 → UI 更新的分层流程图"，并"对回调、帧到达、任务投递、推理开始/结束、结果显示添加时间戳，分析各环节等待"。

本文补齐该缺口。所有数值均取自已有记录（`evidence/analysis/io-20261127-090359`、`evidence/backpressure/20261127-093323`），**没有新增任何测量，也没有补造缺失数据**。

## 1. 分层流程图

![摄像头 I/O 分层流程](figures/fig2-io-layers.png)

| 层 | 真实组件 | 本工程可见证据 | 不可见部分 |
|---|---|---|---|
| 硬件 / 驱动 | 图像传感器、CSI-2、ISP | 无 | 曝光时刻、IRQ 时刻、驱动队列 |
| Camera HAL / cameraserver | HAL3、系统相机服务 | 无 | 请求下发、缓冲区入队 |
| Camera2 / CameraX | CaptureSession、ImageAnalysis 背压 | sensor 时间戳、帧龄 | 框架内部队列长度 |
| 应用回调 | `onCaptureCompleted`、`Analyzer` | `FaceLab.CaptureCompleted`、`FaceLab.AnalyzerCallback` | 框架到回调的派发细节 |
| AI 任务调度 | DetectorGateway、JPEG、Binder、SCRFD | `FaceLab.JpegEncode`、`WaitDetection`、`ServiceQueue`、`SCRFD` | Binder 内核侧耗时（只有合计） |
| 结果与显示 | PAD、身份、UI 赋值、SurfaceFlinger | `FaceLab.PAD`、`Identity`、`UIApply` | 合成与物理屏幕呈现 |

要点：**捕获完成回调与分析回调是两个并行入口**，本工程不对它们的先后顺序作任何假设（同一次 `sensor_ns` 可以同时匹配到两者）。

## 2. 事件埋点清单

`PipelineTrace` 统一封装：同步区间用 `Trace.beginSection/endSection`（同线程配对），跨线程的"回调 → UI 赋值"用 `beginAsyncSection/endAsyncSection` 加请求序号 cookie。

| 标记 | 代码位置 | 语义 |
|---|---|---|
| `FaceLab.CaptureCompleted` | MainActivity.kt:152 | Camera2 捕获完成回调，记录 sensor 帧号与回调时刻 |
| `FaceLab.AnalyzerCallback` | MainActivity.kt:162 | 分析回调进入（camera-analysis-pad 线程） |
| `FaceLab.CallbackToUI` | MainActivity.kt:164（异步） | 从分析回调到 UI 赋值的整段跨度 |
| `FaceLab.ImageConvert` | MainActivity.kt:182 | toBitmap、裁剪、旋转 |
| `FaceLab.DetectRequest` | MainActivity.kt:191 | 一次检测请求（含等待回复） |
| `FaceLab.JpegEncode` | DetectorGateway.kt:118 | JPEG 质量 90 编码 |
| `FaceLab.WaitDetection` | DetectorGateway.kt:160 | 等待 Binder 回复（最长 8 秒） |
| `FaceLab.Decode` / `SCRFD` | AiInferenceService.kt:63/64 | 服务端解码与 SCRFD 推理 |
| `FaceLab.ServiceQueue` | AiInferenceService.kt:49 | 服务接收到任务开始 |
| `FaceLab.BinderReply` | AiInferenceService.kt:80 | 服务回发回复 |
| `FaceLab.PAD` / `Identity` | MainActivity.kt:209/216 | 活体推理、身份特征与匹配 |
| `FaceLab.UIApply` | MainActivity.kt:237 | UI 文本与框数据赋值完成 |
| 计数器 | `CaptureEvents`、`AnalyzerCallbacks`、`SensorAgeUs`、`ClientPermits`、`ServicePermits` | 捕获/回调计数、帧龄、两侧许可数 |

时间基准统一为 `SystemClock.elapsedRealtimeNanos()`（设备单调时钟），因此可以与摄像头 `SENSOR_TIMESTAMP`（REALTIME 源）直接相减；若设备时间源不可比，代码会显示"时间源不可比"而不是伪造帧龄。

## 3. 一次完整请求的实测时序

![一次完整请求时序](figures/fig3-request-timeline.png)

请求 812（双进程、检测 2 线程、UI PID 23791、AI PID 23846、检测 TID 24372）。这是**一次真实案例**，不是新的重复性能实验。

| 事件 | 相对传感器 (ms) |
|---|---:|
| 传感器时间戳 | 0.000 |
| 捕获完成回调 | 101.433 |
| 分析回调进入 | 109.152 |
| 客户端发送检测 | 117.095 |
| 服务接收请求 | 117.645 |
| 服务任务开始 | 117.824 |
| 服务任务结束 | 148.421 |
| 客户端拿到回复 | 149.555 |
| 三模型帧处理结束 | 183.298 |
| UI 赋值结束 | 184.522 |

三个可以直接用于报告的观察：

1. **帧龄占大头**：传感器到分析回调 109.152 ms，占全链 184.522 ms 的 59%。这段发生在 HAL/系统服务/CameraX 内部，应用侧无法进一步细分。
2. **Binder 本体很便宜**：发送到服务接收仅 0.549 ms，服务排队 0.179 ms，回复 1.134 ms。也就是说本例中"跨进程"本身不是瓶颈，真正昂贵的是上游帧龄与两端推理（30.597 + 33.743 ms）。
3. **UI 赋值只占 1.224 ms**：说明界面更新不是延迟来源；但它**不等于**物理屏幕呈现，后者无法从应用侧测量。

## 4. 从系统 Trace 能看出什么，看不出什么

已有 Perfetto Trace（`evidence/traces/20261127-090359`，**原始 trace 因体积未随工程打包**，本项目只保留派生结果）：

- 263 249 条调度记录、1991 个应用标记，调度跨度 9.961 秒；
- 采集过程有 **2 个 chunk 丢弃**，因此保留质量标记，**不能称为无损采集**；
- 检测回复等待区间（`WaitDetection`）内线程状态约 99.7% 为 `S`（睡眠），说明后台分析线程在该区间主要是阻塞等待，而不是忙等；
- 该结论**只针对这一等待区间**，不代表整条流水线睡眠占比，也不等于 CPU 总占用；
- 首次使用 32 MB 缓冲区时提前写满，失败的 Trace 保存在 `20261127-090025` 作为排错记录，后续改用 64 MB 并保存丢弃统计。

## 5. 为什么"摄像头回调"不等于"中断"

现场答辩要求能解释这一点（指导书第六部分）：

- **中断**由硬件在帧就绪/传输完成时触发，进入内核态由驱动处理，随后唤醒等待中的系统服务进程；普通 App 既不能注册、也不能观测这段 ISR。
- **应用回调**是 HAL/系统服务经 Binder 与 Handler 派发到应用线程的用户态消息。它必然经历"唤醒 → 排队 → 线程调度 → 执行"，因此天然带有毫秒级延迟。
- 因此本文把 109 ms 的帧龄明确标注为"上游等待合计"，**不把它归因于某个中断服务程序**，也不声称读取了 IRQ 轨迹（`evidence/audit/20261127` 与本工程文档均未如此声称）。
- 反过来说，也不能因为观测不到就否认中断存在：硬件→驱动→内核链路必然存在，只是本工程的可观测边界止于 Android 框架层。

## 6. 与其他实验结论的关系

- **帧龄 ≠ 队列长度**：背压实验里阻塞队列1 的传感器→UI P95 达 2169.84 ms，主要是回调之前的上游积压；只看"回调至 UI"的处理时间（87.90 ms）会得出"它实时性最好"的错误结论。
- **IPC 开销 ≠ 端到端差异**：单/双进程的差距主要来自模型加载、内存与调度，而非 Binder 往返（本例 0.549 ms）。
- 上述口径与 `docs/os-mechanisms.md` 的指标定义一致，未新增统计方式。

## 7. 证据索引

| 内容 | 路径 |
|---|---|
| 分层图与时序图源文件 | `docs/figures/fig2-io-layers.png`、`docs/figures/fig3-request-timeline.png` |
| 单次请求派生数据 | `evidence/analysis/io-20261127-090359/request-timeline.json`、`.svg`、`I-O时序分析.md` |
| 背压原始与汇总 | `evidence/backpressure/20261127-093323/`、`evidence/analysis/backpressure-20261127-093323/` |
| 系统机制说明 | `docs/os-mechanisms.md` |
