# 生命周期回归记录 20261214-205053

- 设备：MAA-AN00
- 基线 epoch：1

| 步骤 | 结果 | 记录 |
|---|---|---|
| 后台返回（HOME → 重新拉起） | PASS | {"frames_resumed": true, "crashed": false, "epoch_increased": true} |
| 旋转到横屏（user_rotation=1） | PASS | {"frames_resumed": true, "crashed": false, "epoch_increased": false} |
| 旋转回竖屏（user_rotation=0） | PASS | {"frames_resumed": true, "crashed": false, "epoch_increased": false} |
| 强制停止后重开（进程重建） | PASS | {"frames_resumed": true, "crashed": false, "new_pid": 2037} |
| 权限拒绝后恢复 | SKIP | "" |
| 模型加载失败注入 | MANUAL | "未执行（需测试包注入，脚本不具备该能力）" |

边界：脚本只能断言"日志中出现新帧、流重新绑定、无 FATAL EXCEPTION"，不能代替人工确认坐标是否错位、界面文字是否正确；模板是否保留需肉眼核对。
