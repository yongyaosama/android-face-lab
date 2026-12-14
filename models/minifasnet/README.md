# MiniFASNetV2 模型导出与许可

来源：https://github.com/minivision-ai/Silent-Face-Anti-Spoofing
固定 revision：b6d5f04ad78778917853b25c778acef6d5626d15
权重：resources/anti_spoof_models/2.7_80x80_MiniFASNetV2.pth
权重 SHA256：a5eb02e1843f19b5386b953cc4c9f011c3f985d0ee2bb9819eea9a142099bec0
上游代码及 LICENSE 保留于 upstream/。模型导出文件及元数据在 app/src/main/assets/。
导出改变表示格式，不修改训练权重。保留原 Apache-2.0 许可于 APK assets/licenses/。

使用已有 PyTorch 2.6.0 环境。转换工具依赖安装于 models/export_deps，未安装到系统/原有环境。
命令：python -m pip install --target models/export_deps onnx==1.19.1 onnxruntime==1.23.2 sympy==1.13.1
命令：python models/minifasnet/export_model.py
导出 opset17，固定输入1×3×80×80，原始 logits 输出1×3；Android 端自行稳定 softmax。

预处理依据上游实际代码：OpenCV BGR；ToTensor 对 numpy 不除以255，保留0—255浮点值。
按检测框向周围扩展2.7倍，触边时平移并限制大小，缩放到80×80；不做 ArcFace 五点对齐。
第1类是 live，第0/2类合为攻击。未擅自为第0/2类命名攻击子类别。
原官方示例融合多个模型，本工程当前仅部署所要求的 MiniFASNetV2 单模型。

数值验证见 evidence/minifasnet-export-parity-2026-10-28.json 和 pad-android-parity-2026-10-28.txt。
验证同一80×80合成 patch 的输出；不证明摄像头全链路像素与 OpenCV 裁剪/插值逐像素一致，也不证明活体准确性。
活体阈值0.8、连续5次判断规则为自写应用层稳定策略，非官方训练出的阈值或性能保证。
