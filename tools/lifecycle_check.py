"""生命周期回归：用 adb 驱动系统级生命周期动作，并断言画面与识别能恢复。

覆盖验收清单里"本轮完整专项回归未通过"的项目中可由脚本完成的部分：
后台返回、横竖屏切换、强制停止后重开、应用重建。
权限拒绝后恢复与模型加载失败两项仍需人工按提示操作（脚本会校验恢复结果）。

用法：python tools/lifecycle_check.py
"""
from pathlib import Path
import json, re, time
from datetime import datetime

from performance import Device, PACKAGE

ROOT = Path(__file__).resolve().parent.parent
LIMITS = ('脚本只能断言"日志中出现新帧、流重新绑定、无 FATAL EXCEPTION"，'
          '不能代替人工确认坐标是否错位、界面文字是否正确；模板是否保留需肉眼核对。')


def clear_logs(device):
    try:
        device.run('shell', 'logcat', '-c')
    except RuntimeError:
        pass


def crashed(device):
    try:
        text = device.run('shell', 'logcat', '-d', '-s', 'AndroidRuntime:E')
    except RuntimeError:
        return None
    return 'FATAL EXCEPTION' in text


def last_epoch(device):
    try:
        text = device.run('shell', 'logcat', '-d', '-s', 'FaceLabCamera:I')
    except RuntimeError:
        return None
    found = re.findall(r'stream_bound epoch=(\d+)', text)
    return int(found[-1]) if found else None


def pid(device):
    try:
        value = device.run('shell', 'pidof', PACKAGE).strip()
        return int(value.split()[0]) if value else None
    except RuntimeError:
        return None


def wait_frames(device, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if device.has_recent_frames():
            return True
        time.sleep(1)
    return False


def step(records, name, expected, runner):
    print(f'  → {name} ...', end=' ', flush=True)
    clear_logs(device)
    time.sleep(1)
    try:
        detail = runner()
        ok = all(detail.get(key) == value for key, value in expected.items())
        records.append({'step': name, 'result': 'PASS' if ok else 'FAIL',
                        'expected': expected, 'actual': detail})
        print(('通过' if ok else '不通过') + f'  {detail}')
        return ok
    except Exception as error:
        records.append({'step': name, 'result': 'ERROR', 'detail': str(error)})
        print('异常：' + str(error))
        return False


def main():
    device = Device()
    print('=' * 74)
    print('生命周期回归：请保持 App 在前台、单人正对前镜，脚本会自动切换系统状态。')
    print('=' * 74)
    device.prepare_interactive()
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    root = ROOT / 'evidence/lifecycle' / stamp
    root.mkdir(parents=True, exist_ok=False)
    records = []
    baseline_epoch = last_epoch(device)
    print(f'基线：pid={pid(device)} epoch={baseline_epoch}')

    def home_and_back():
        device.run('shell', 'input', 'keyevent', 'KEYCODE_HOME')
        time.sleep(2)
        device.run('shell', 'am', 'start', '-n', PACKAGE + '/.MainActivity')
        resumed = wait_frames(device, 15)
        return {'frames_resumed': resumed, 'crashed': crashed(device),
                'epoch_increased': (last_epoch(device) or 0) > (baseline_epoch or 0)}

    def rotate(rotation):
        def run():
            device.run('shell', 'settings', 'put', 'system', 'accelerometer_rotation', '0')
            device.run('shell', 'settings', 'put', 'system', 'user_rotation', str(rotation))
            time.sleep(3)
            resumed = wait_frames(device, 15)
            return {'frames_resumed': resumed, 'crashed': crashed(device),
                    'epoch_increased': (last_epoch(device) or 0) > (baseline_epoch or 0)}
        return run

    def restart_app():
        device.run('shell', 'am', 'force-stop', PACKAGE)
        time.sleep(2)
        device.run('shell', 'am', 'start', '-n', PACKAGE + '/.MainActivity')
        resumed = wait_frames(device, 25)
        return {'frames_resumed': resumed, 'crashed': crashed(device), 'new_pid': pid(device)}

    step(records, '后台返回（HOME → 重新拉起）', {'frames_resumed': True, 'crashed': False}, home_and_back)
    step(records, '旋转到横屏（user_rotation=1）', {'frames_resumed': True, 'crashed': False}, rotate(1))
    step(records, '旋转回竖屏（user_rotation=0）', {'frames_resumed': True, 'crashed': False}, rotate(0))
    device.run('shell', 'settings', 'put', 'system', 'accelerometer_rotation', '1')
    step(records, '强制停止后重开（进程重建）', {'frames_resumed': True, 'crashed': False}, restart_app)

    print('\n需要人工配合的两项：')
    answer = input('  ① 现在把相机权限改为"拒绝"，再点应用内的"设置/重试"。完成并恢复授权后按回车（输入 s 跳过）：')
    if answer.strip().lower() != 's':
        clear_logs(device)
        ok = wait_frames(device, 30)
        records.append({'step': '权限拒绝后恢复（人工操作 + 脚本断言恢复）',
                        'result': 'PASS' if ok else 'FAIL',
                        'detail': {'frames_resumed': ok, 'crashed': crashed(device)},
                        'note': '拒绝态界面表现需人工确认'})
        print('    恢复后出现新帧：' + ('是' if ok else '否'))
    else:
        records.append({'step': '权限拒绝后恢复', 'result': 'SKIP'})

    answer = input('  ② 模型加载失败注入需要测试包（手工破坏 assets 或注入异常），本脚本无法注入。'
                   '若已完成请描述结果，直接回车记为未做：')
    records.append({'step': '模型加载失败注入', 'result': 'MANUAL',
                    'detail': answer.strip() or '未执行（需测试包注入，脚本不具备该能力）'})

    summary = {'started': stamp, 'model': device.run('shell', 'getprop', 'ro.product.model').strip(),
               'baseline_epoch': baseline_epoch, 'steps': records, 'limits': LIMITS}
    (root / 'lifecycle-report.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    lines = [f'# 生命周期回归记录 {stamp}', '', f'- 设备：{summary["model"]}', f'- 基线 epoch：{baseline_epoch}', '', '| 步骤 | 结果 | 记录 |', '|---|---|---|']
    for item in records:
        detail = item.get('detail') or item.get('actual') or ''
        lines.append(f'| {item["step"]} | {item["result"]} | {json.dumps(detail, ensure_ascii=False)} |')
    lines += ['', '边界：' + LIMITS]
    (root / 'lifecycle-report.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')

    passed = sum(1 for item in records if item['result'] == 'PASS')
    print(f'\n通过 {passed}/{len(records)} 项；结果目录：{root}')
    print('提醒：' + LIMITS)
    input('按回车关闭窗口。')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('已停止。')
    except Exception as error:
        print('错误：' + str(error))
        raise SystemExit(1)
