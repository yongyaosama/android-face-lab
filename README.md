# 端侧人脸分析课程实验

## 当前阶段：检测 + 深度学习活体 + 本地注册与识别
- CameraX 前摄预览、权限处理、生命周期绑定、后台 camera-analysis-pad 线程。
- SCRFD-500M：人脸框、五点关键点、置信度、预处理与推理耗时。
- MobileFaceNet（w600k_mbf.onnx）：五点相似变换对齐、112×112 RGB 输入、512维 L2 归一化特征、余弦匹配。
- 取得同意后注册，采集3帧一致特征；同名拒绝覆盖，高相似度人脸拒绝重复注册；单个模板删除。
- 无人脸、多张脸、脸过小或对齐质量不足时暂停注册与匹配；注册超时15秒，后台切换取消待完成注册。
- 识别模板持久化到应用私有 noBackupFilesDir；不保存照片、不上传姓名或特征、不记录特征向量日志。
- MiniFASNetV2 真实 PAD：80×80 BGR、2.7倍扩框，显示真人分数和活体前处理/推理耗时。
- 默认真人分数至少0.8，间隔至少100ms的连续5次判断后才允许注册与识别；任何低分立即收回放行。无人脸、多脸、明显位置变化、间断超过700ms、切后台或异常时重置连续帧。
- 已加入独立检测服务进程、Binder/Messenger、检测推理线程和线程级 Semaphore；具体架构与验证范围见 docs/os-mechanisms.md。

## 使用
Android Studio 打开本文件夹，必要时 Sync Now，选择手机并 Run。
1. 正对前摄，点击“注册身份”，填写名称并确认已取得被注册者同意。
2. 点击“同意并开始”，保持单人、清晰、正对镜头，先等活体确认5/5，再等注册采样3/3和成功提示。
3. 注册完成后自动识别，显示身份和余弦相似度；身份匹配与活体判定分别显示，不把余弦分数当活体分数。
4. “管理模板”列出已注册名称，点击后确认删除。
5. “设置 / 重试”可调整临时匹配阈值、恢复摄像头或打开权限设置。

## 构建与测试
使用 Android Studio 自带 JBR，SDK 来自 local.properties。
构建：gradlew.bat assembleDebug
数学测试：gradlew.bat testDebugUnitTest
真机模板测试：TemplatePersistenceTest（合成向量、独立测试文件，不操作用户模板）。
安装包：app/build/outputs/apk/debug/app-debug.apk
## 运行环境与版本（本工程实际使用）
| 项 | 版本 / 取值 | 位置或说明 |
|---|---|---|
| 开发工具 | Android Studio（自带 JBR） | Gradle daemon 工具链由 `gradle/gradle-daemon-jvm.properties` 指定为 25，缺失时自动下载 |
| Gradle | 9.6.0（wrapper，含 distributionSha256Sum） | `gradle/wrapper/gradle-wrapper.properties` |
| Android Gradle Plugin | 9.4.1 | `gradle/libs.versions.toml` |
| compileSdk / targetSdk | 37 | `app/build.gradle.kts` |
| minSdk | 24（Android 7.0+） | 同上 |
| Java 兼容级别 | 11（source/target） | 同上 |
| Kotlin | 由 AGP 内置支持（工程未单独声明 kotlin-android 插件版本） | 同上 |
| 推理运行时 | ONNX Runtime Android 1.22.0（CPU EP，无 NNAPI） | 同上 |
| CameraX | 1.5.3（camera2 / lifecycle / view） | 同上 |
| 检测模型 | SCRFD-500M-KPS，2,524,817 B，SHA256 `5e4447f5…ea3a`，动态输入取 320×320，9 个输出头 | `models/README.md` |
| 识别模型 | MobileFaceNet（w600k_mbf），13,616,099 B，SHA256 `9cc6e4a7…eb4f`，112×112，512 维 | 同上 |
| 活体模型 | MiniFASNetV2，1,743,534 B，80×80 BGR，2.7 倍扩框（Apache-2.0） | `models/minifasnet/` |
| 采集工具 Python | 3.9+，只用标准库（脚本自动查找解释器） | `tools/run_python.cmd` |
| ADB | platform-tools（自动从 `local.properties` / `ANDROID_HOME` / PATH 查找） | `tools/performance.py` |
| 测试设备 | 实体 Android 手机，模拟器不能替代 | 每份 `evidence/*/metadata.json` 记录型号与系统版本 |

2026-10-28 验证：编译成功；FaceMathTest 的5项测试全部通过；真机模板写入/重载/同名拒绝/删除测试通过。
真机识别日志确认输入 [-1,3,112,112]、输出512维；同一合成灰色输入重复推理余弦1.0。
日志出现真实注册成功记录（仅记录模板数量）；实际身份识别准确性仍需用户和测试集验证。
原始记录保存在 evidence；这些验证不代表识别准确率或活体安全性。

## 阈值与指标边界
默认匹配阈值0.45，第一名与第二名余弦差至少0.05；不足则显示未知身份/匹配不足。
重复人脸判断及注册帧一致性阈值0.65，均为初始教学参数，尚未标定；不能当作识别概率或安全指标。
匹配阈值只在本次 Activity 生命周期内生效，重建后回到默认值。
检测置信度阈值0.5、NMS IoU 0.4；识别质量门槛为检测置信度0.65、脸框至少80×80、对齐 RMS 不超过7像素。
质量门槛是启发式过滤，不是完整姿态或清晰度模型。
有效分析 FPS 表示完成检测及当前识别分支的速率；帧处理耗时不含 UI 显示与排队。
识别“特征处理”计时包含112×112图像归一化、输入张量、推理和特征归一化。
KEEP_ONLY_LATEST 是 CameraX 背压，不是 Semaphore 实现。
已接入单模型 PAD，但真人、打印照片及屏幕攻击的正确率尚未完成实测。默认0.8阈值和连续帧规则均为未标定教学参数；可能误拒真人或放过攻击，不用于真实身份认证。

## 后续验收
- 注册后重启 App，确认模板保留且可识别同一人。
- 测试同名注册、同脸换名注册、他人拒识、多脸暂停、模板删除后未知身份。
- 使用同一组教学样本标定阈值并统计误接受/误拒绝，保存原始数据。
- 后续：I/O埋点与系统Trace、正式进程/线程/背压对照、模型侧优化，以及报告/PPT。

模型来源、参数和许可见 models/README.md；模型文件不要未经许可重新分发。

## 活体模型验证（2026-10-28）
- 官方权重来自 minivision-ai/Silent-Face-Anti-Spoofing，固定上游版本转换 ONNX，保留 Apache-2.0 许可证。
- PyTorch 与 ONNX Runtime 对4组合成输入一致性检查通过，最大绝对 logit 误差约1.32e-5。
- Android 与 Python 对黑色、灰色、渐变图3组合成输入 softmax 输出一致性测试通过（容差2e-4）。
- PadMathTest 的6项测试通过：softmax、连续帧门控、快速帧去重、移动/间断重置、边界扩框与无效分数。
- 真机日志确认摄像头帧上的模型实际推理及连续帧放行，短时推理约2—4ms；不是重复性能实验。
- 合成输入验证仅检查转换和接口数值一致性，不用于评价真人/攻击分类准确率。
- 当前使用单个 MiniFASNetV2，不等同于官方示例的多模型分数融合。摄像头、检测器、环境和裁剪视野不同，需要本机实测。
- 测试步骤及空白原始记录表见 evidence/pad-test-guide.md 和 evidence/pad-manual-check-template.csv。

## 系统运行状态与进程对照
“系统状态”打开实时进程/线程/通信/信号量/内存指标。
“设置 / 取消注册”可切换单/双进程，调整检测ORT线程数1/2/4，以及取消注册。
默认双进程：SCRFD在 :ai 进程；PAD和身份识别在主进程后台线程。
状态页可模拟AI进程终止，断连后自动重连；模板保留，活体确认需重新累积。
单/双进程功能和故障恢复真机测试通过，记录在 evidence/ipc-contract-2026-10-28.txt 和 ipc-mode-recovery-2026-10-28.txt。
打印照片攻击仍待测；屏幕展示不放行是用户对前一版的功能反馈，样本量未知，需在进程拆分版回归，不宣称准确率。

## 文件与依赖位置
官方检测/识别包：models/buffalo_sc.zip；活体权重和源码：models/minifasnet/upstream/。
转换依赖：models/export_deps/（工程内虚拟环境，与系统 Python 隔离）。
App模型：app/src/main/assets/；APK：app/build/outputs/apk/debug/app-debug.apk。
模型导出需要 PyTorch、ONNX 与 onnxruntime，建议装在工程内虚拟环境：
python -m venv models/export_deps，再执行 models/export_deps/Scripts/pip install torch onnx onnxruntime。
本次IPC与系统状态实现使用Android/Java标准接口，没有新增第三方库。

## 换机器后如何运行（工程内不写死任何绝对路径）
工程文件、脚本和测试工具都用相对路径定位工程根目录，换电脑、换盘符、换用户名都不需要改代码；
只需要让工具找到 Python 和 ADB。
1. 先双击“环境检查.cmd”。它打印 Python 版本、解析到的 ADB、APK 与模型文件状态，并给出缺失项的设置方法。
2. Python 3.9+：tools\run_python.cmd 依次尝试 FACELAB_PYTHON → Windows py 启动器 →
   PATH 上的 python3.exe / python.exe，每个候选都会真实执行一次探测，因此会跳过应用商店的
   WindowsApps 占位程序。需要指定时在同一窗口执行 set FACELAB_PYTHON=D:\Python312\python.exe。
3. ADB：tools/performance.py 依次尝试 FACELAB_ADB → local.properties 的 sdk.dir →
   ANDROID_SDK_ROOT / ANDROID_HOME → PATH 上的 adb → 常见 SDK 安装位置。
   用 Android Studio 打开工程会自动生成 local.properties，构建过一次后通常无需再设置。
4. 五个一键脚本只调用 tools\run_python.cmd，不再指向某个用户名下的解释器；整个文件夹可以复制到任意路径使用。
5. 采集数据写入本工程 evidence/ 下；Gradle 缓存、pip 缓存属于工具自身（由 GRADLE_USER_HOME 与
   虚拟环境位置决定），不影响工程可移植性。


## 自动性能记录
双击工程根目录的“开始性能测试.cmd”，按窗口提示完成4组配置、每组3次30秒采集。
详细步骤和指标边界见 docs/performance-test-guide.md。结果保存在 evidence/experiments/。
2026-10-28已完成5秒工具检查（86帧），明确不计正式实验；正式数据仍待用户固定场景采集。

## 攻击场景 / 生命周期 / CPU 卡顿采集（新增）
验收清单里"打印照片与屏幕攻击未测""生命周期专项回归未通过""1/2/4 线程缺 CPU 与 UI 卡顿对照"三项都需要真机数据，本轮补齐了可直接运行的工具（本机无 SDK/手机，未代跑）：
- **攻击场景**：双击“开始攻击场景采集.cmd”，依次采集真人、打印照片、屏幕照片、屏幕视频；结果为 `evidence/attack/` 下的 `attack-summary.csv`。流程与判读见 `docs/attack-test-guide.md`。
- **生命周期回归**：双击“开始生命周期回归.cmd”，脚本自动做 HOME 返回、横竖屏、强停重开，并断言日志出现新帧、流重新绑定、无 FATAL EXCEPTION；结果写入 `evidence/lifecycle/`。
- **线程 CPU 与卡顿**：双击“开始线程对照采集.cmd”，按单/双进程 × 1/2/4 线程采集进程与线程 CPU（`/proc/<pid>/stat` 差值）和 UI 卡顿（`dumpsys gfxinfo` 的 Janky 与 P50/P90/P95/P99）；结果写入 `evidence/threads/`。
三个工具都复用 `tools/performance.py` 的 adb 查找与设备校验，不会写死任何机器路径；找不到设备时会给出可操作的报错。


## Trace 与背压测试入口

2026-11-27已增加三种CameraX背压配置、摄像头捕获回调和各阶段Trace。新版本已安装，三种策略的真机切换检查通过。
正式测试：双击“开始背压测试.cmd”，按提示固定双进程、检测2线程，分别选择只取最新帧、阻塞队列1、阻塞队列4；每组3次30秒。
系统诊断：双击“记录系统Trace.cmd”，采集并在本地解析Perfetto；需人工核对质量标记，不能将存在丢弃的Trace称为无损。
详细说明与当前证据范围见docs/os-mechanisms.md。正式背压结果保存到evidence/backpressure/，不覆盖此前性能实验。
Perfetto官方分析程序放在tools/perfetto/；工具二进制较大未随源码提交，缺失时脚本跳过本地解析，Trace原始文件仍保留在工程目录。

2026-11-27正式背压首轮已完成：9次30秒、2746帧，原始日志与CSV/汇总复算无不一致。只取最新帧实时性最好，保留默认配置；详细结果和边界见evidence/analysis/backpressure-20261127-093323/背压测试分析.md。

## 交付材料索引
| 材料 | 位置 | 说明 |
|---|---|---|
| 实验报告 | `deliverables/《操作系统》综合实验报告.docx` | 按指导书二（一）（二）、四（1）（2）组织，含架构、三模型、IPC、线程与信号量、I/O、实验结果与局限 |
| 答辩 PPT | `deliverables/答辩汇报.pptx` | 覆盖指导书四（2）的 9 项要点，8—10 分钟口径 |
| 插图 | `docs/figures/` | 架构与数据流、I/O 分层、单请求时序、背压对照 |
| 验收状态总表 | `docs/delivery-checklist.md` | 逐项交代"已补齐 / 待真机 / 无法完成" |
| I/O 事件链分析 | `docs/io-events.md` | 分层流程图、一次完整请求时序、埋点清单、回调与中断的区别 |
| 攻击场景指南 | `docs/attack-test-guide.md` | 四类场景流程、记录字段、判读方法与局限 |
| 空白记录表 | `evidence/attack-test-template.csv` | 纸质/Excel 记录用 |

## 已知限制（交付时如实说明）
1. APK 已构建并放入 `deliverables/app-debug.apk`（94.86 MB，已在 HONOR 100 上安装运行）；本机复核结果：`lintDebug` 0 error / 27 warning，`testDebugUnitTest` 17 项通过。
2. 2026-12-14 已在 HONOR 100（Android 17）真机补做：生命周期回归 4 项自动通过、1/2/4 线程 CPU 与 UI 卡顿各 3 次 × 30 秒、屏幕照片 3 次 × 10 秒 0 帧放行（500 帧全部评分）。仍未做：打印照片、屏幕视频、权限拒绝恢复、模型加载失败注入、FIFO16 排队对照。
3. 工程保留了 Android Studio 模板残留资源（`activity_main`、`content_main`、`nav_graph`、`menu_main`、`fragment_first/second` 等）。它们不参与运行路径，删除需重新构建验证，故本轮未删。
4. 原始 Perfetto Trace（数百 MB）与 `models/buffalo_sc.zip` 未随工程打包，只保留派生结果与转换脚本；大型二进制请从官方来源重新下载。
5. 本地 Git 历史自本次交付开始；压缩包之前的过程无法追溯，首次提交为当前工程快照。