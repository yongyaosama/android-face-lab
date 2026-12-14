"""线程配置对照：进程/线程 CPU 占用与 UI 卡顿。

补的是验收清单里"有 1/2/4 线程时延/FPS 对照，但缺同条件 CPU 使用率和 UI 卡顿对照"这一项。
CPU 用 /proc/<pid>/stat 的 utime+stime 差值除以设备 uptime 得到；UI 卡顿用
`dumpsys gfxinfo <包名> reset` 之后的一次快照（Total frames / Janky / P50 / P90 / P95 / P99）。
用法：
    python tools/cpu_jank.py --trials 3 --seconds 30
"""
from pathlib import Path
import argparse, json, re, time
from datetime import datetime

from performance import Device, PACKAGE, write_csv

ROOT = Path(__file__).resolve().parent.parent
LIMITS = ('CPU 百分比按 USER_HZ=100 与设备 uptime 估算，多核可超过 100%；不是 CPU 频率证明，也不能直接归因热降频。'
          'Janky 与分位数来自系统 gfxinfo，只覆盖该包的主线程渲染；不含 SurfaceFlinger 合成与屏幕呈现。')


def ask(prompt):
    """非交互运行时自动继续（读取不到 stdin 时不中断采集）。"""
    try:
        return input(prompt)
    except EOFError:
        print()
        print('（未检测到交互输入，自动继续）')
        return ''


def uptime(device):
    return float(device.run('shell', 'cat', '/proc/uptime').split()[0])


def pid_of(device, name):
    try:
        pid = device.run('shell', 'pidof', name).strip()
        return int(pid.split()[0]) if pid else None
    except RuntimeError:
        return None


def ticks(device, pid):
    """返回 (uptime, 该进程 utime+stime, {线程名: ticks})。"""
    up = uptime(device)
    stat = device.run('shell', 'cat', f'/proc/{pid}/stat').strip()
    comm = stat[stat.index('(') + 1:stat.rindex(')')]
    body = stat[stat.rindex(')') + 2:].split()
    total = int(body[11]) + int(body[12])
    threads = {}
    try:
        dump = device.run('shell', 'cat', f'/proc/{pid}/task/*/stat')
    except RuntimeError:
        dump = ''
    for line in dump.splitlines():
        try:
            end = line.rindex(')')
            name = line[line.index('(') + 1:end]
            fields = line[end + 2:].split()
            threads[name] = threads.get(name, 0) + int(fields[11]) + int(fields[12])
        except (ValueError, IndexError):
            continue
    if comm in threads:
        threads['main'] = threads[comm]  # 主线程 comm 是进程名（截断 15 字符），补 main 别名
    return up, total, threads


def gfx(device, package):
    text = device.run('shell', 'dumpsys', 'gfxinfo', package)
    out = {}
    patterns = {
        'frames': (r'Total frames rendered:\s*(\d+)', int),
        'janky': (r'Janky frames:\s*(\d+)', int),
        'janky_pct': (r'Janky frames:\s*\d+\s*\(([\d.]+)%\)', float),
        'p50': (r'50th percentile:\s*(\d+)ms', int),
        'p90': (r'90th percentile:\s*(\d+)ms', int),
        'p95': (r'95th percentile:\s*(\d+)ms', int),
        'p99': (r'99th percentile:\s*(\d+)ms', int),
        'missed_vsync': (r'Number Missed Vsync:\s*(\d+)', int),
        'slow_ui': (r'Number Slow UI thread:\s*(\d+)', int),
        'deadline': (r'Number Frame deadline missed:\s*(\d+)', int),
    }
    for key, (pattern, cast) in patterns.items():
        match = re.search(pattern, text)
        out[key] = cast(match.group(1)) if match else None
    return out


def cpu_percent(delta_ticks, delta_seconds):
    if delta_seconds <= 0:
        return None
    return round(delta_ticks / 100.0 / delta_seconds * 100.0, 2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--trials', type=int, default=3)
    parser.add_argument('--seconds', type=int, default=30)
    parser.add_argument('--configs', default='single2,dual2,dual1,dual4')
    args = parser.parse_args()

    configs = []
    for item in args.configs.split(','):
        match = re.fullmatch(r'(single|dual)([124])', item.strip())
        if not match:
            raise SystemExit(f'配置写法应为 single2 / dual1 / dual4，收到：{item}')
        configs.append((match.group(1), int(match.group(2))))

    print('=' * 74)
    print('线程配置对照：每配置每次采集 CPU 与 UI 卡顿，不改变模型、输入与人脸条件。')
    print(f'配置 {configs}，每种 {args.trials} 次 × {args.seconds} 秒。')
    print('全程保持单人正对镜头、活体通过、身份显示；关闭状态弹窗。')
    print('=' * 74)
    device = Device()
    device.prepare_interactive()

    root = ROOT / 'evidence/threads' / datetime.now().strftime('%Y%m%d-%H%M%S')
    root.mkdir(parents=True, exist_ok=False)
    (root / 'protocol.json').write_text(json.dumps({
        'configs': [f'{mode}{threads}' for mode, threads in configs],
        'trials': args.trials, 'seconds': args.seconds,
        'model': device.run('shell', 'getprop', 'ro.product.model').strip(),
        'android': device.run('shell', 'getprop', 'ro.build.version.release').strip(),
        'cpu_clock_source': '/proc/<pid>/stat utime+stime with /proc/uptime, USER_HZ assumed 100',
        'ui_source': 'dumpsys gfxinfo <pkg> after reset; main-thread rendering only',
        'limits': LIMITS, 'started': datetime.now().astimezone().isoformat(),
    }, ensure_ascii=False, indent=2), encoding='utf-8')

    rows = []
    for mode, threads in configs:
        label = f'{mode}{threads}'
        print(f'\n--- 配置 {label}：请在手机上设为'
              f'{"双进程" if mode == "dual" else "单进程"}、检测 {threads} 线程 ---')
        ask('设好后返回预览、等活体和身份稳定，按回车预热 15 秒：')
        time.sleep(15)
        for trial in range(1, args.trials + 1):
            ui_pid = pid_of(device, PACKAGE)
            ai_pid = pid_of(device, PACKAGE + ':ai') if mode == 'dual' else None
            if not ui_pid:
                raise RuntimeError('没有找到应用进程：请确认 App 在前台运行。')
            device.run('shell', 'dumpsys', 'gfxinfo', PACKAGE, 'reset')
            up_a, ui_a, th_a = ticks(device, ui_pid)
            ai_a, ai_th_a = (ticks(device, ai_pid)[1:] if ai_pid else (None, {}))
            time.sleep(args.seconds)
            up_b, ui_b, th_b = ticks(device, ui_pid)
            ai_b, ai_th_b = (ticks(device, ai_pid)[1:] if ai_pid else (None, {}))
            span = up_b - up_a
            perf = gfx(device, PACKAGE)

            def thread_pct(before, after):
                return {name: cpu_percent(after.get(name, 0) - before.get(name, 0), span)
                        for name in sorted(set(before) | set(after))}

            ui_threads = thread_pct(th_a, th_b)
            ai_threads = thread_pct(ai_th_a, ai_th_b)
            row = {
                'config': label, 'mode': mode, 'threads': threads, 'trial': trial,
                'seconds': args.seconds, 'ui_pid': ui_pid, 'ai_pid': ai_pid,
                'ui_proc_cpu_pct': cpu_percent(ui_b - ui_a, span),
                'ai_proc_cpu_pct': cpu_percent(ai_b - ai_a, span) if (ai_a is not None and ai_b is not None) else None,
                'main_thread_cpu_pct': ui_threads.get('main'),
                'camera_thread_cpu_pct': next((v for k, v in ui_threads.items()
                                               if k.startswith('camera-analys')), None),
                'ai_inference_thread_cpu_pct': ai_threads.get('ai-inference'),
                'frames': perf['frames'], 'janky': perf['janky'], 'janky_pct': perf['janky_pct'],
                'frame_p50_ms': perf['p50'], 'frame_p90_ms': perf['p90'],
                'frame_p95_ms': perf['p95'], 'frame_p99_ms': perf['p99'],
                'missed_vsync': perf['missed_vsync'], 'slow_ui_thread': perf['slow_ui'],
            }
            rows.append(row)
            write_csv(root / 'thread-summary.csv', rows)
            (root / f'{label}-r{trial}.json').write_text(json.dumps(
                {'row': row, 'ui_threads': ui_threads, 'ai_threads': ai_threads},
                ensure_ascii=False, indent=2), encoding='utf-8')
            print(f'    UI进程 CPU {row["ui_proc_cpu_pct"]}% / AI进程 {row["ai_proc_cpu_pct"]}%'
                  f' / 帧 {row["frames"]} / Janky {row["janky_pct"]}%'
                  f' / P95 {row["frame_p95_ms"]}ms')
            if trial < args.trials:
                time.sleep(10)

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
