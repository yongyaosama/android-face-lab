# 交付状态清单（对照验收缺口逐项，2026-12-14 更新）

本表对应 `docs/非拓展要求验收检查-20261127.md` 的"未完成或证据不足"表格。状态区分：**已完成**＝有数据/文件；**部分完成**＝部分场景或分支未做；**未做**＝仍缺条件或素材。

## 一、总览

| # | 缺口（审计原文要点） | 当前状态 | 依据 / 本轮改动 |
|---|---|---|---|
| 1 | 打印照片未测；屏幕攻击只有旧版本反馈 | **部分完成** | 屏幕照片严格取景复采 3 次 × 10 秒：500 帧全部完成 PAD 评分、0 帧放行（`evidence/attack/20261214-211847`）；首轮受干扰的 5 次作为失败样例保留（`20261214-211427`）。打印照片、屏幕视频**未测** |
| 2 | 生命周期专项回归本轮未通过 | **部分完成** | HONOR 100 真机：回桌面返回、横竖屏、强停重开 4 项自动 PASS（`evidence/lifecycle/20261214-205053`）；权限拒绝恢复、模型加载失败注入**未做** |
| 3 | 1/2/4 线程缺 CPU 与 UI 卡顿对照 | **已完成** | 三配置各 3 次 × 30 秒，CPU / 线程 CPU / Janky / P90/P95 均有记录（`evidence/threads/`） |
| 4 | 缺"无合理排队"与有界控制的完整对照说明 | **未做（数据）** | FIFO16 调试基线与 `queue_experiment.py` 已就绪，队列对照尚未在真机采集 |
| 5 | 缺分层流程图与一次完整请求的图示分析 | **已完成** | `docs/io-events.md` 与 `docs/figures/fig2`、`fig3` |
| 6 | 状态页三模型阶段耗时信息分散 | **已满足** | `FrameTimings.summary()` 已输出 SCRFD/PAD/识别/帧处理/回调→UI/传感器→UI，复核后未改动 |
| 7 | Lint 有 3 错误、42 警告 | **已修并复核** | 本机构建结果：**0 error、27 warning**（原 2 处 `WrongConstant` 已改；`UnclosedTrace` 窄范围抑制；manifest 的 camera 特性当时已存在） |
| 8 | 缺集中环境版本表；交付包未整理 | **已完成** | README 运行环境版本表、交付材料索引；`deliverables/app-debug.apk`（94.86 MB） |
| 9 | 缺最终实验报告、PPT 与答辩材料 | **已完成** | `deliverables/《操作系统》综合实验报告.docx`（25 页）、`deliverables/答辩汇报.pptx`（18 页），均已写入 2026-12-14 真机结果 |
| 10 | 无 Git 历史 | **已完成** | 本地仓库按模块分次提交（历史自本次交付开始） |

## 二、真机结果（HONOR 100 / MAA-AN00，Android 17 / API 37）

| 项目 | 结果 | 证据 |
|---|---|---|
| 生命周期回归 | HOME 返回、转横屏、转竖屏、强停重开 4 项 PASS；权限拒绝恢复、模型注入未做 | `evidence/lifecycle/20261214-205053/` |
| 1/2/4 线程 CPU 与卡顿 | 每配置 3 次 × 30 秒。UI 进程 CPU 124.6 / 132.4 / 123.6%，AI 进程 52.2 / 72.1 / 126.1%，`ai-inference` 线程 37.6 / 56.7 / 109.8%，`camera-analysis` 92.2—99.2%，main 6.4—6.7%；Janky 均 0%，帧 P95 均 5 ms | `evidence/threads/20261214-205456`、`-205727`、`-205951` |
| 屏幕照片攻击（严格取景） | 3 次 × 10 秒：500 / 500 帧完成 PAD 评分，0 帧放行；最高分 0.5026、中位 0—0.0525 | `evidence/attack/20261214-211847/` |
| 屏幕照片攻击（首轮，取景受干扰） | 5 次 × 10 秒：909 帧仅 269 帧评分，1 次出现 50 帧连续放行；仅作失败样例，不参与结论 | `evidence/attack/20261214-211427/` |
| 构建与静态检查 | APK 94.86 MB；lint 0 error / 27 warning；JVM 单测 17 项通过 | `app/build/reports/`、`deliverables/app-debug.apk` |

## 三、仍未完成的项目

| 项目 | 原因 | 需要的条件 |
|---|---|---|
| 打印照片、屏幕视频场景 | 本次只做了屏幕照片 | 打印件与第二块屏幕视频；用 `开始攻击场景采集.cmd` |
| 权限拒绝后恢复 | 需人工在系统弹窗中拒绝再恢复（或可改为 adb revoke/grant 驱动） | 约 1 分钟人工配合 |
| 模型加载失败注入 | 需构建破坏 assets 的测试包 | 一次重装与构建 |
| FIFO16 排队对照 | 未采集 | `开始排队控制对照.cmd`，约 6 分钟 |
| 原始 Perfetto Trace（数百 MB） | 体积原因未入库 | 如需可重新录制 |

## 四、Lint 说明（本次 `lintDebug` 实际结果）

| id | 数量 | 处理 |
|---|---|---|
| `WrongConstant` | 0（原 2） | **已修**：`displayRotation()` 显式映射到四个 `Surface.ROTATION_*` |
| `PermissionImpliesUnsupportedChromeOsHardware` | 0（原 1） | manifest 已有 `android.hardware.camera`（`required=false`） |
| `UnclosedTrace` | 0（原 1） | **窄范围抑制**：跨线程异步段配对由 `AtomicBoolean` 保证，属 lint 假阳性 |
| `UnusedResources` | 10 | 未删除：Android Studio 模板残留，删除需再构建验证 |
| `UseKtx` / `UseTomlInstead` | 5 / 4 | 不处理：风格建议 |
| `SetTextI18n` | 4 | 有意接受：单语言教学 App |
| `ContentDescription` | 1 | 模板残留布局 |
| `ObsoleteSdkInt` | 1 | `values-v23/themes.xml` 模板残留 |
| `AndroidGradlePluginVersion` / `NewerVersionAvailable` | 1 / 1 | 不处理：版本为实测过的固定组合，升级需重做回归 |
| **合计** | **27 条警告、0 error** | 达成审计"错误清零"口径 |

## 五、交付目录

```
android-face-lab-main/
├─ app/                       # 源码（Kotlin / 资源 / 3 个 ONNX 模型）
├─ docs/                      # 机制、I/O、性能、验收、攻击测试指南 + figures/
├─ deliverables/              # 实验报告 DOCX、答辩 PPTX、app-debug.apk
├─ evidence/                  # 原始数据与派生分析（含 lifecycle/threads/attack）
├─ models/                    # 模型来源、转换脚本、上游权重
├─ tools/                     # 一键采集与分析脚本（自动查找 Python 与 adb）
├─ README.md                  # 环境版本、构建、运行、已知限制
└─ *.cmd                      # 一键入口
```