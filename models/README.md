# 模型来源与预处理

来源包：https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_sc.zip
官方项目：https://github.com/deepinsight/insightface
预训练权重限非商业研究用途，源码 MIT 许可不等于权重商业许可。
本课程为非商业教学研究；再分发时须另行核对权重条件。

## 检测 det_500m.onnx
2524817 bytes
SHA256 5e4447f50245bbd7966bd6c0fa52938c61474a04ec7def48753668a9d8b4ea3a
SCRFD-500M，动态输入采用320×320；RGB NCHW，(pixel-127.5)/128。
等比缩放，右侧/底部补黑；stride 8/16/32，两个anchor，九个输出。

## 识别 w600k_mbf.onnx
13616099 bytes
SHA256 9cc6e4a75f0e2bf0b1aed94578f144d15175f357bdc05e815e5c4a02b319eb4f
MobileFaceNet 主干，WebFace600K 训练的官方模型；属于作业允许的轻量识别替代方案。
RGB NCHW，112×112，(pixel-127.5)/127.5，输出512维再做 L2 归一化。
五点对齐参考 ArcFace 标准点；自写最小二乘相似变换，不依赖 OpenCV Android。
参考：https://github.com/deepinsight/insightface/blob/v0.7/python-package/insightface/model_zoo/arcface_onnx.py
参考：https://github.com/deepinsight/insightface/blob/v0.7/python-package/insightface/utils/face_align.py

## 获取与复现
从上述官方链接下载 buffalo_sc.zip，保存为 models/buffalo_sc.zip。
运行 python models/extract_models.py；脚本验证哈希后只提取这两个 ONNX 文件。
运行时不联网，模型随 APK 放入 assets。尚未进行 Android/Python 同图数值一致性比对。
更换模型或预处理后不得复用旧特征模板；FaceTemplateStore 会验证模型/预处理版本标记。
