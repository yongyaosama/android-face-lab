"""攻击场景采集：真人 / 打印照片 / 另一屏幕照片 / 另一屏幕视频。

只读取应用日志里已有的 PAD 结果（FaceLabFrame 行的 live 与 allowed），
不修改 App、不保存照片、不做任何准确率推断。

用法：
    python tools/attack_test.py                 # 交互式，4 个场景各 3 次
    python tools/attack_test.py --seconds 15 --trials 5
"""
from pathlib import Path
import argparse, csv, json, re, statistics, subprocess, time
from datetime import datetime

from performance import ADB, FLAGS, Device, PACKAGE, parse_frame, write_csv

ROOT = Path(__file__).resolve().parent.parent
SCENARIOS = ['真人', '打印照片', '屏幕照片', '屏幕视频']
LIMITS = ('本工具只统计应用日志中的 allowed 标志（0.8 阈值 + 连续 5 帧门控），'
          '不等于攻击分类准确率；样本量小、场景由操作者自述，只作教学观察，不能当作安全指标。')


def record(device, seconds):
    """采集一段 logcat，返回原始文本。与 performance.capture 相同的时间窗与结束方式。"""
    process = subprocess.Popen(
        [str(ADB), '-s', device.serial, 'logcat', '-v', 'epoch', '-T', '1',
         '-s', 'FaceLabFrame:I', 'FaceLabPAD:I', 'FaceLabDetection:I', 'AndroidRuntime:E'],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=FLAGS)
    try:
        raw, errors = process.communicate(timeout=seconds + .5)
    except subprocess.TimeoutExpired:
        process.terminate()
        raw, errors = process.communicate(timeout=5)
    finally:
        if process.poll() is None:
            process.kill(); process.wait()
    text = raw.decode('utf-8', 'replace')
    if 'FATAL EXCEPTION' in text:
        raise RuntimeError('采集期间应用崩溃，本次记录作废：' + (errors.decode('utf-8', 'replace') or text[-400:]))
    return text


def stats_of(frames):
    lives = [f['live'] for f in frames if isinstance(f.get('live'), float) and f['live'] >= 0]
    allowed = [f for f in frames if f.get('allowed') == 'true']
    issues = []
    if not frames:
        issues.append('no_frame_logs')
    face_counts = {f.get('faces', -1) for f in frames}
    if 0 in face_counts and len(face_counts) > 1:
        issues.append('人脸时有时无')
    if any(f.get('faces', 0) > 1 for f in frames):
        issues.append('出现多脸，场景不可比')
    return {
        'frames': len(frames),
        'pad_scored_frames': len(lives),
        'allowed_frames': len(allowed),
        'allowed_ratio': round(len(allowed) / len(frames), 4) if frames else None,
        'live_min': round(min(lives), 4) if lives else None,
        'live_p50': round(statistics.median(lives), 4) if lives else None,
        'live_max': round(max(lives), 4) if lives else None,
        'live_mean': round(statistics.fmean(lives), 4) if lives else None,
        'issues': '|'.join(issues),
    }


def ask(prompt, fallback=''):
    """非交互运行/无输入时返回回退值，避免采集中断。"""
    try:
        return input(prompt)
    except EOFError:
        print()
        return fallback


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--seconds', type=int, default=10)
    parser.add_argument('--trials', type=int, default=3)
    parser.add_argument('--scenarios', default='', help='逗号分隔的子集，例如 屏幕照片')
    parser.add_argument('--delay', type=int, default=4, help='每次开始前的准备倒计时秒数')
    args = parser.parse_args()
    scenarios = ([s.strip() for s in args.scenarios.split(',') if s.strip()]
                 or SCENARIOS)
    unknown = [s for s in scenarios if s not in SCENARIOS]
    if unknown:
        raise SystemExit('未知场景：' + ','.join(unknown) + '；可选：' + ','.join(SCENARIOS))

    print('=' * 74)
    print('攻击场景采集。请准备：①本人（真人） ②本人打印照片 ③另一块屏幕显示本人照片')
    print('                ④另一块屏幕播放本人视频。全部为可控、经同意的场景。')
    print(f'每个场景 {args.trials} 次、每次 {args.seconds} 秒；距离/光照/姿势尽量一致。')
    print('每次开始前把该场景正对前摄，按回车后立即开始采集。')
    print('=' * 74)
    device = Device()
    device.prepare_interactive()

    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    root = ROOT / 'evidence/attack' / stamp
    root.mkdir(parents=True, exist_ok=False)
    protocol = {'scenarios': scenarios, 'seconds': args.seconds, 'trials': args.trials,
                'installed_apk_sha256': None, 'scene': 'operator_declared_not_independently_verified',
                'app_policy': 'live>=0.8 连续5帧，任一低分立即收回', 'limits': LIMITS,
                'started': datetime.now().astimezone().isoformat()}
    try:
        package_path = device.run('shell', 'pm', 'path', '--user', '0', PACKAGE).strip().splitlines()[0]
        protocol['installed_apk_sha256'] = device.run('shell', 'sha256sum', package_path.split('package:')[-1]).split()[0]
    except Exception as error:  # 记录不到也不阻断采集
        protocol['apk_hash_error'] = str(error)
    (root / 'protocol.json').write_text(json.dumps(protocol, ensure_ascii=False, indent=2), encoding='utf-8')

    rows = []
    for scenario in scenarios:
        print(f'\n--- 场景：{scenario} ---')
        for trial in range(1, args.trials + 1):
            answer = ask(f'把「{scenario}」正对前摄，按回车开始第 {trial}/{args.trials} 次（输入 s 跳过）：')
            if args.delay:
                for left in range(args.delay, 0, -1):
                    print(f'\r    准备：{left} 秒后开始采集…  ', end='', flush=True)
                    time.sleep(1)
                print('\r    开始采集                    ')
            if answer.strip().lower() == 's':
                rows.append({'scenario': scenario, 'trial': trial, 'skipped': True})
                write_csv(root / 'attack-summary.csv', rows)
                continue
            if not device.has_recent_frames():
                raise RuntimeError('没有近期逐帧日志：请先打开 App、允许摄像头并让画面正常推理。')
            text = record(device, args.seconds)
            frames = [frame for frame in (parse_frame(line) for line in text.splitlines()) if frame]
            out = root / f'{scenario}-r{trial}'
            out.mkdir(exist_ok=True)
            (out / 'raw.log').write_text(text, encoding='utf-8')
            row = {'scenario': scenario, 'trial': trial, 'seconds': args.seconds}
            row.update(stats_of(frames))
            rows.append(row)
            write_csv(root / 'attack-summary.csv', rows)
            print(f'    帧 {row["frames"]} / 放行 {row["allowed_frames"]}'
                  f'（{row["allowed_ratio"]}）/ 最低分 {row["live_min"]}'
                  f'{("  ! " + row["issues"]) if row["issues"] else ""}')

    valid = [r for r in rows if not r.get('skipped') and r.get('frames')]
    summary = {'records': len(valid), 'seconds': args.seconds, 'limits': LIMITS}
    for scenario in scenarios:
        group = [r for r in valid if r['scenario'] == scenario]
        ratios = [r['allowed_ratio'] for r in group if r['allowed_ratio'] is not None]
        summary[scenario] = {'trials': len(group),
                             'frames': sum(r['frames'] for r in group),
                             'allowed_ratio_mean': round(statistics.fmean(ratios), 4) if ratios else None}
    (root / 'attack-summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')

    print('\n汇总（放行比例越高越接近"被骗过"）：')
    for scenario in scenarios:
        value = summary[scenario]['allowed_ratio_mean']
        print(f'  {scenario:<8} 试验 {summary[scenario]["trials"]} 次，'
              f'平均放行比例 {value if value is not None else "无数据"}')
    print('\n结果目录：' + str(root))
    print('提醒：' + LIMITS)
    ask('按回车关闭窗口。')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('已停止。')
    except Exception as error:
        print('错误：' + str(error))
        raise SystemExit(1)
