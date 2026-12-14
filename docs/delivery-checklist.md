# 交付状态清单（对照验收缺口逐项）

本表对应 `docs/非拓展要求验收检查-20261127.md` 的"未完成或证据不足"表格，逐项给出当前状态、补了什么、以及**由谁、怎样验证**。

状态用语严格区分：**已补齐**＝文件/代码已在工程内；**待真机**＝工具与流程就绪但数据必须由本人在手机上跑出来；**无法完成**＝当前机器不具备条件（无 JDK / Android SDK / adb / 实体手机）。

## 一、总览

| # | 缺口（审计原文要点） | 当前状态 | 本轮改动 |
|---|---|---|---|
| 1 | 打印照片未测；屏幕攻击只有旧版本反馈 | **待真机** | 新增 `tools/attack_test.py`、`docs/attack-test-guide.md`、`evidence/attack-test-template.csv` |
| 2 | 生命周期专项回归本轮未通过 | **待真机** | 新增 `tools/lifecycle_check.py`（自动驱动 HOME/旋转/重启并断言恢复） |
| 3 | 1/2/4 线程缺 CPU 与 UI 卡顿对照 | **待真机** | 新增 `tools/cpu_jank.py`（进程/线程 CPU + gfxinfo 卡顿） |
| 4 | 缺"无合理排队"与有界控制的完整对照说明 | **已补齐（说明）+ 待真机（数据）** | `docs/os-mechanisms.md` 已说明口径，`tools/queue_experiment.py` 已有 FIFO16 调试基线；数据仍待跑 |
| 5 | 缺分层流程图与一次完整请求的图示分析 | **已补齐** | 新增 `docs/io-events.md` 与 `docs/figures/fig2`、`fig3` |
| 6 | 状态页三模型阶段耗时信息分散 | **已满足（复核后无需改动）** | `FrameTimings.summary()` 已在状态页输出 SCRFD/PAD/识别/帧处理/回调→UI/传感器→UI |
| 7 | Lint 有 3 错误、42 警告 | **已修（待本机复核）** | `MainActivity` 两处 `WrongConstant` 改为显式映射；`UnclosedTrace` 为异步段假阳性，加窄范围抑制；manifest 的 camera 特性当时已存在 |
| 8 | 缺集中环境版本表；交付包未整理 | **已补齐** | README 新增"运行环境与版本"表、"交付材料索引"；本清单 |
| 9 | 缺最终实验报告、PPT 与答辩材料 | **已补齐** | `deliverables/《操作系统》综合实验报告.docx`、`deliverables/答辩汇报.pptx` |
| 10 | 无 Git 历史 | **已补齐** | 初始化仓库并按模块分次提交（历史自本次交付开始，无法追溯压缩包之前的过程） |

## 二、需要真机才能完成的四项（工具已就绪）

| 项目 | 一键入口 | 产物 | 完成判据 |
|---|---|---|---|
| 攻击场景（真人/打印/屏幕） | `开始攻击场景采集.cmd` | `evidence/attack/<时间>/attack-summary.csv` + 逐次 `raw.log` | 四类场景各有记录；给出放行比例、极值与失败样例；如实写局限 |
| 生命周期回归 | `开始生命周期回归.cmd` | `evidence/lifecycle/<时间>/lifecycle-report.md` | 后台返回、横竖屏、强停重开均出现新帧且无 FATAL；权限拒绝路径人工确认 |
| 线程 CPU 与卡顿 | `开始线程对照采集.cmd` | `evidence/threads/<时间>/thread-summary.csv` | 至少两种线程配置各有 3 次；给出 CPU%、Janky%、P90/P95 与解释 |
| 排队控制对照 | `开始排队控制对照.cmd`（已有） | `evidence/queue-control/<时间>/` | latest 与 FIFO16 各 3 次，说明停转保护与积压判据 |

跑完后把 `evidence/<对应目录>` 交回，即可把本表第 1—4 项改为"已完成"，并替换报告中标注"待真机"的章节。

## 三、当前机器无法完成的两项

| 项目 | 原因 | 需要的最小条件 |
|---|---|---|
| 构建 `app-debug.apk`、`gradlew lintDebug`、`gradlew testDebugUnitTest` | 本机无 JDK、无 Android SDK（`java`、`sdk` 均不存在） | 安装 Android Studio（自带 JBR）并打开工程一次，生成 `local.properties` |
| 真机证据（截图、Trace、任何 measured 数据） | 无 adb、无实体手机 | 安装 platform-tools + 连接手机并授权调试 |

因此**报告与 PPT 中所有性能数字都来自工程内既有 `evidence/` 记录**，没有新增任何测量；新增的两项（lint、状态页）属于代码与文档整理，不产生性能结论。

## 四、Lint 说明（按 id 逐项交代）

| id | 数量 | 处理 |
|---|---|---|
| `WrongConstant` | 2 | **已修**：`displayRotation()` 显式映射到四个 `Surface.ROTATION_*` 常量 |
| `PermissionImpliesUnsupportedChromeOsHardware` | 1 | **已满足**：manifest 已有 `android.hardware.camera`（`required=false`）声明 |
| `UnclosedTrace` | 1 | **窄范围抑制**：`Trace.beginAsyncSection` 在分析线程开始、UI 线程结束，配对由 `AtomicBoolean` 保证，lint 的线程内配对检查看不到包装方法，属假阳性 |
| `GradleDependency` / `NewerVersionAvailable` / `AndroidGradlePluginVersion` | 13 | **不处理**：版本为实测过的固定组合，升级需重新做性能与精度回归 |
| `SetTextI18n` | 6 | **不处理（有意接受）**：单语言教学 App，界面文本直接写中文；改为资源文件会改动 40 余处且无功能收益 |
| `UnusedResources` / `ContentDescription` | 11 | **未删除**：均为 Android Studio 模板残留（`activity_main`、`nav_graph`、`menu_main` 等）；删除需重新构建验证，本机无 SDK，故保留并在报告"已知限制"中列出 |
| `UseKtx` / `UseTomlInstead` | 9 | **不处理**：风格建议，不影响功能与验收指标 |
| `ObsoleteSdkInt` | 1 | **不处理**：`values-v23/themes.xml` 为模板残留，删除同理需构建验证 |

达成审计要求的口径：**错误清零**（2 项修复 + 1 项已满足），警告逐项分类说明，不以整体屏蔽代替修复。

## 五、交付目录

```
android-face-lab-main/
├─ app/                       # 源码（Kotlin / 资源 / 3 个 ONNX 模型）
├─ docs/                      # 机制、I/O、性能、验收、攻击测试指南 + figures/
├─ deliverables/              # 实验报告 DOCX、答辩 PPTX
├─ evidence/                  # 原始数据与派生分析（只读证据）
├─ models/                    # 模型来源、转换脚本、上游权重
├─ tools/                     # 一键采集与分析脚本（本机自动查找 Python 与 adb）
├─ README.md                  # 环境版本、构建、运行、已知限制
└─ *.cmd                      # 一键入口（含新增的采集脚本）
```
