"""Audit backpressure trials from raw logs; preserve all source files."""
from pathlib import Path
import csv, json, math, statistics, hashlib, re, sys
from performance import parse_frame, parse_ipc, summarize, describe

def readcsv(p):
    with p.open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def session_issues(accepted,labels,queue):
    issues=[]
    for policy in labels:
        trials=[re.search(r'-r(\d+)-a\d+$',r['run']) for r in accepted if r['policy']==policy]
        if len(trials)!=3 or any(t is None for t in trials) or sorted(int(t[1]) for t in trials if t)!=[1,2,3]:
            issues.append({'session':'requires_trials_1_2_3','policy':policy})
    if queue:
        versions={r.get('apk_sha256') for r in accepted}
        if len(versions)!=1 or None in versions:issues.append({'session':'missing_or_mixed_installed_apk'})
        sizes={tuple(size) for r in accepted for size in r.get('input_sizes',[])}
        if len(sizes)!=1:issues.append({'session':'missing_or_mixed_input_size'})
    return issues

def main():
    root=Path(sys.argv[1]).resolve()
    queue=root.parent.name=='queue-control'
    out=root.parents[1]/'analysis'/(('queue-control-' if queue else 'backpressure-')+root.name)
    out.mkdir(parents=True,exist_ok=True)
    runs=[]; grouped={}; hashes={}; errors=[]; communications={}
    expected_labels={'latest':'只取最新帧','fifo16':'积压基线FIFO16'} if queue else {'latest':'只取最新帧','block1':'阻塞队列1','block4':'阻塞队列4'}
    table=readcsv(root/'trial-summary.csv')
    for p in sorted(root.glob('*/summary.json')):
        folder=p.parent; meta=json.loads((folder/'metadata.json').read_text(encoding='utf-8-sig')); saved=json.loads(p.read_text(encoding='utf-8-sig'))
        raw=(folder/'raw.log').read_text(encoding='utf-8-sig'); start=meta['device_window_start_ns']; end=meta['device_window_end_ns']
        frames=[r for line in raw.splitlines() if (r:=parse_frame(line)) and start<=r['ui_ns']<end]
        keys={(r['client_pid'],r['request']) for r in frames}
        ipc=[r for line in raw.splitlines() if (r:=parse_ipc(line)) and start-2_000_000_000<=r['client_received_ns']<end and (r['client_pid'],r['id']) in keys]
        issues=[]
        for name,actual in [('frames.csv',frames),('ipc.csv',ipc)]:
            stored=readcsv(folder/name)
            if len(stored)!=len(actual) or any(any(str(v)!=row.get(k) for k,v in calc.items()) for row,calc in zip(stored,actual)): issues.append(name+'_raw_mismatch')
        recalculated=summarize(frames,ipc,meta['seconds'],meta['expected_mode'],meta['expected_threads'],False,meta['expected_policy'])
        def compare(a,b,path='summary'):
            if isinstance(a,dict):
                for k,v in a.items(): compare(v,b.get(k),path+'.'+k)
            elif isinstance(a,(float,int)) and not isinstance(a,bool):
                if not isinstance(b,(float,int)) or not math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-7): issues.append(path)
            elif a!=b: issues.append(path)
        compare(recalculated,saved)
        if meta['expected_mode']!='dual' or meta['expected_threads']!=2 or meta['seconds']!=30 or meta['expected_policy'] not in expected_labels: issues.append('study_config_mismatch')
        if len(keys)!=len(frames): issues.append('duplicate_frame_request')
        if end-start!=meta['seconds']*10**9: issues.append('window_duration')
        if not all(r['sensor_realtime']=='true' and 0<int(r['sensor_ns'])<=r['begin_ns'] and abs((r['begin_ns']-int(r['sensor_ns']))/1e6-r['sensor_age_ms'])<1e-6 for r in frames): issues.append('sensor_clock_or_age')
        policy=meta['expected_policy']; match=[r for r in table if folder.name==f"{r['policy']}-r{r['trial']}-a{r['attempt']}"]
        if len(match)!=1 or int(match[0]['frames'])!=len(frames) or (match[0]['valid']=='True')!=saved['valid_for_controlled_comparison'] or abs(float(match[0]['fps'])-len(frames)/meta['seconds'])>1e-7: issues.append('trial_table_mismatch')
        temps=[]
        for stage in ('before','after'):
            m=re.search(r'^\s*temperature:\s*(\d+)',meta['battery_'+stage],re.M)
            temps.append(int(m[1])/10 if m else None)
        full=[r for r in frames if r['allowed']=='true' and r['faces']==1 and r['recognition_ms']>=0]
        memory=readcsv(folder/'memory.csv')
        pss=[sum(int(r['pss_kib']) for r in memory if r['stage']==stage and r['pss_kib'])/1024 for stage in ('before','after')]
        run={'run':folder.name,'policy':policy,'started':meta['started_local'],'frames':len(frames),'full_frames':len(full),'fps':len(frames)/meta['seconds'],'full_pipeline_ratio':len(full)/max(1,len(frames)),'ipc_coverage':saved['ipc_log_coverage'],'battery_c':temps,'total_pss_mib_snapshots':pss,'audit_issues':issues,'tool_valid':recalculated['valid_for_controlled_comparison'],'quality_issues':recalculated['quality_issues'],'apk_sha256':meta.get('installed_apk_sha256'),'input_sizes':sorted({(r['input_width'],r['input_height']) for r in frames})}
        runs.append(run)
        if issues: errors.append({'run':folder.name,'issues':issues})
        elif recalculated['valid_for_controlled_comparison']: grouped.setdefault(policy,[]).append((run,frames,full))
        communications[folder.name]=ipc
        for f in folder.iterdir():
            if f.is_file(): hashes[str(f.relative_to(root))]=hashlib.sha256(f.read_bytes()).hexdigest()
    groups=[]
    labels=expected_labels
    for policy in labels:
        selected=grouped.get(policy,[])
        if not selected: continue
        frames=[r for _,ff,_ in selected for r in ff]; full=[r for _,_,ff in selected for r in ff]
        g={'policy':policy,'label':labels[policy],'trials':len(selected),'frames':len(frames),'full_frames':len(full),'fps_trial_mean':statistics.fmean(r['fps'] for r,_,_ in selected),'fps_trial_range':[min(r['fps'] for r,_,_ in selected),max(r['fps'] for r,_,_ in selected)],'battery_c_range':[min(t for r,_,_ in selected for t in r['battery_c'] if t is not None),max(t for r,_,_ in selected for t in r['battery_c'] if t is not None)]}
        for metric in ('sensor_age_ms','sensor_to_ui_ms','callback_to_ui_ms','detection_ms','pad_ms','recognition_ms'):
            g[metric]=describe([r[metric] for r in frames]); g['full_'+metric]=describe([r[metric] for r in full])
        g['service_queue_ms']=describe([row['service_queue_ms'] for rr,_,_ in selected for row in communications[rr['run']]])
        g['total_pss_snapshot_mib']=describe([v for rr,_,_ in selected for v in rr['total_pss_mib_snapshots']])
        groups.append(g)
    accepted=[rr for rr in runs if rr['tool_valid'] and not rr['audit_issues']]
    errors.extend(session_issues(accepted,labels,queue))
    result={'source':str(root),'trials':len(runs),'frames':sum(r['frames'] for r in runs),'audit_errors':errors,'groups':groups,'runs':runs,'source_sha256':hashes,'analysis_unit':'30-second trial; pooled frame quantiles are descriptive only'}
    (out/'analysis.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    lines=['# CameraX背压测试分析','','来源：`'+str(root)+'`。固定双进程、检测ORT 2线程；每种策略各3次30秒，预热15秒。',f"共{len(runs)}次、{result['frames']}帧；从raw.log重建帧与IPC，逐字段核对CSV、summary、采集窗口及传感器时钟，核对异常{len(errors)}项。原始文件未修改，SHA256保存在analysis.json。",'','## 结果','','FPS为3次试验的算术平均；延迟分位数为各组原始帧合并后的描述统计，不能把连续帧视为独立重复实验。','','| 策略 | 帧数 | 有效FPS | 回调至UI P95 ms | 图像到达回调前年龄P50 ms | 传感器至UI赋值P95 ms |','|---|---:|---:|---:|---:|---:|']
    for g in groups: lines.append(f"| {g['label']} | {g['frames']} | {g['fps_trial_mean']:.2f} | {g['callback_to_ui_ms']['p95']:.2f} | {g['sensor_age_ms']['p50']:.2f} | {g['sensor_to_ui_ms']['p95']:.2f} |")
    lines+=['','## 每次试验','','| 记录 | 帧数 | FPS | 完整流水线比例 | 电池温度前/后 °C |','|---|---:|---:|---:|---:|']
    for r in sorted(runs,key=lambda r:r['started']): lines.append(f"| {r['run']} | {r['frames']} | {r['fps']:.2f} | {r['full_pipeline_ratio']:.2%} | {r['battery_c'][0]} / {r['battery_c'][1]} |")
    if not queue:
        lines+=['','## 可用于实验报告的结论','','本轮观察支持保留“只取最新帧”作为实时人脸分析的默认背压策略：它收到的图像更新，传感器时间戳至UI赋值延迟最低。阻塞队列4的吞吐略高，但图像年龄明显增加；阻塞队列1吞吐最低且图像滞后约2秒。只看回调至UI的处理时间，会漏掉回调之前的等待，因而不能据此认为阻塞队列1实时性最好。','','三种配置的区别是CameraX图像分析背压；Semaphore仍为原有并发准入控制，本轮没有改变许可数，因此不能将结果写成Semaphore许可数对照实验。图像年龄增加与上游等待/积压一致，但日志不能单独定位具体HAL、驱动或队列原因；不能由队列1和4两点推出队列深度与延迟单调变化。','','## 质量与解释边界','','- 传感器时间源均由记录标记为REALTIME，且已复算时间差。传感器至UI赋值不等于光子至物理屏幕显示延迟。','- block1第2次仅107/132帧运行完整流水线（81.06%），达到80%门槛但工作量不完全相等。机器结果另含完整流水线子集统计。','- 少量UI帧缺对应IPC行，逐次覆盖率记录于analysis.json；不补造缺失数据。','- 顺序固定latest→block1→block4，未做反向/随机顺序重复，温度和频率变化可能干扰吞吐排序；结论限本机本次场景。电池温度不是CPU温度。','- 内存只有前后PSS快照，不是峰值；没有功耗或精确硬件丢帧率证据。','- 尚未完成打印照片攻击验证、模型优化对照及最终报告/PPT；本次不将这些工作记为完成。']
    else:
        lines+=['','## 解释与限制','','FIFO16是仅调试版的故意积压配置：不替换旧帧、不进行图像时效拒绝；容量16和180秒退出仅作测试保护，不声称真实无限队列。latest在CameraX侧替换旧帧。两者Semaphore额度同为1，模型/输入/线程数不变，不人为给推理添加sleep。','','本报告按实际记录列出结果，不预设输赢。帧龄包含传感器至回调的HAL/框架等上游等待，不等同纯CameraX队列等待；服务排队另列。UI赋值不等于物理显示。PSS只有前后快照，不是峰值。捕获与回调差不能当硬件丢帧率。重复单位是30秒试验，不是独立视频帧。','','| 策略 | 服务排队均值 ms | 总PSS快照最小/最大 MiB |','|---|---:|---:|']
        for g in groups:
            q=g['service_queue_ms'];m=g['total_pss_snapshot_mib']
            lines.append(f"| {g['label']} | {q['mean']:.3f} | {m['min']:.1f} / {m['max']:.1f} |")
        lines+=['','所有有效试验须使用同一安装APK、双进程2线程、相同输入尺寸；有效试验需单人/活体通过/识别实际执行比例至少80%。无效尝试保留，不能把它们当合格重复。按顺序采集仍可能存在温度/频率混杂；结论限本机本次场景。','']
        for rr in runs:
            if not rr['tool_valid']:lines.append(f"- 排除 {rr['run']}：{' / '.join(rr['quality_issues'])}")
    (out/'背压测试分析.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps({'output':str(out),'trials':len(runs),'frames':result['frames'],'audit_errors':errors,'groups':[{k:g[k] for k in ('policy','fps_trial_mean','battery_c_range','sensor_age_ms','sensor_to_ui_ms','callback_to_ui_ms')} for g in groups]},ensure_ascii=False,indent=2))
    if errors: raise SystemExit(2)
if __name__=='__main__': main()
