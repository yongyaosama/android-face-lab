"""ADB performance recorder. Standard library only; no photos, names or embeddings."""
from pathlib import Path
import argparse, csv, hashlib, json, math, os, re, shutil, statistics, subprocess, time
from datetime import datetime

ROOT=Path(__file__).resolve().parent.parent

def _unescape(text):
    """Java .properties escapes backslashes and colons; undo that for sdk.dir."""
    out=[]; escaped=False
    for char in text:
        if escaped: out.append(char); escaped=False
        elif char=='\\': escaped=True
        else: out.append(char)
    return ''.join(out)

def _property(path,key):
    """Read one key from a .properties file, or None."""
    try: text=Path(path).read_text(encoding='utf-8',errors='replace')
    except OSError: return None
    for line in text.splitlines():
        entry=line.strip()
        if not entry or entry[0] in '#!': continue
        if '=' in entry: name,value=entry.split('=',1)
        elif ':' in entry: name,value=entry.split(':',1)
        else: continue
        if name.strip()==key: return _unescape(value.strip())
    return None

def _find_adb():
    """Locate adb without a machine-specific path.

    Order: FACELAB_ADB -> local.properties sdk.dir -> ANDROID_SDK_ROOT / ANDROID_HOME
    -> adb on PATH -> common SDK locations. Nothing found returns Path('adb'), so callers
    fail with an actionable message instead of silently using another machine's path.
    """
    override=os.environ.get('FACELAB_ADB')
    if override and Path(override).is_file(): return Path(override)
    sdks=[]
    configured=_property(ROOT/'local.properties','sdk.dir')
    if configured: sdks.append(Path(configured))
    for name in ('ANDROID_SDK_ROOT','ANDROID_HOME'):
        value=os.environ.get(name)
        if value: sdks.append(Path(value))
    for sdk in sdks:
        for exe in ('adb.exe','adb'):
            candidate=sdk/'platform-tools'/exe
            if candidate.is_file(): return candidate
    found=shutil.which('adb')
    if found: return Path(found)
    for base in (Path.home()/'AppData/Local/Android/Sdk',Path('C:/Android/Sdk'),
                 Path('/usr/local/share/android-sdk'),Path('/opt/android-sdk')):
        for exe in ('adb.exe','adb'):
            candidate=base/'platform-tools'/exe
            if candidate.is_file(): return candidate
    return Path('adb')

ADB=_find_adb()
PACKAGE='com.example.myapplication'
FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)
ISSUE_LABELS={
'camera_stream_restarted':'记录中摄像头重新绑定，请不要旋转或切后台',
'wrong_or_mixed_policy':'背压策略与要求不符，请确认安装了新版本并选择正确策略',
'no_frame_logs':'没有逐帧日志，请先检查日志开关和App运行状态',
'fewer_than_20_frames':'有效帧太少，请检查App是否在预览并正常推理',
'wrong_or_mixed_mode':'进程模式不正确或记录中切换了模式',
'wrong_or_mixed_thread_count':'检测线程数不正确或记录中进行了更改',
'ui_process_changed':'记录期间App进程发生变化',
'model_process_changed':'记录期间检测进程发生变化，请不要模拟故障',
'pid_mode_mismatch':'实际PID与所选模式不一致',
'full_pipeline_ratio_below_80_percent':'至少80%的帧需要单人、活体通过且运行识别，请保持正脸和合适距离',
'ipc_log_coverage_below_95_percent':'通信日志不完整，请检查USB连接',
'request_counter_reset_or_duplicate':'请求计数重置或重复，请不要旋转或重启App',
'user_interrupted':'用户中断了本次记录',
'logcat_stopped_early':'日志采集提前停止',
'app_not_foreground_at_start':'开始时App不在前台',
'runtime_crash_in_capture':'采集期间出现运行时崩溃'}

def percentile(values,q):
    ordered=sorted(values)
    if not ordered: return None
    position=(len(ordered)-1)*q
    left=math.floor(position); right=math.ceil(position)
    return ordered[left]+(ordered[right]-ordered[left])*(position-left)

def describe(values):
    values=[v for v in values if v is not None and math.isfinite(v) and v>=0]
    return {'n':len(values),'mean':statistics.fmean(values) if values else None,
            'p50':percentile(values,.5),'p95':percentile(values,.95),
            'min':min(values) if values else None,'max':max(values) if values else None}

def tokens(line,tag):
    if not re.search(re.escape(tag)+r'\s*:',line): return None
    return dict(re.findall(r'(\w+)=([^\s]+)',line))

def parse_frame(line):
    data=tokens(line,'FaceLabFrame')
    if not data or not all(k in data for k in ('begin_ns','ready_ns','ui_ns','request','mode','threads','recognition_ms')): return None
    try:
        for key in ('frame','request','threads','begin_ns','ready_ns','ui_ns','faces','client_pid','ai_pid'): data[key]=int(data[key])
        for key in ('detection_ms','pad_ms','recognition_ms','live'): data[key]=float(data[key])
        if not data['begin_ns']<=data['ready_ns']<=data['ui_ns']: return None
        data['policy']=data.get('policy','legacy')
        data['sensor_age_ms']=float(data.get('sensor_age_ms',-1)) if data.get('sensor_realtime')=='true' else -1.0
        sensor_ns=int(data.get('sensor_ns',-1))
        data['sensor_to_ui_ms']=(data['ui_ns']-sensor_ns)/1e6 if data.get('sensor_realtime')=='true' and 0<sensor_ns<=data['begin_ns'] else -1.0
        for field in ('epoch','captures','callbacks','input_width','input_height'): data[field]=int(data.get(field,-1))
        data['processing_ms']=(data['ready_ns']-data['begin_ns'])/1e6
        data['callback_to_ui_ms']=(data['ui_ns']-data['begin_ns'])/1e6
        data['ui_wait_apply_ms']=(data['ui_ns']-data['ready_ns'])/1e6
        return data
    except (KeyError,ValueError): return None

def parse_ipc(line):
    data=tokens(line,'FaceLabIPC')
    if not data or 'client_received_ns' not in data: return None
    try:
        for key in ('id','client_pid','ai_pid','ai_tid','sent_ns','service_received_ns','started_ns','finished_ns','client_received_ns','bytes','threads'): data[key]=int(data[key])
        if not data['sent_ns']<=data['service_received_ns']<=data['started_ns']<=data['finished_ns']<=data['client_received_ns']: return None
        data['rtt_ms']=(data['client_received_ns']-data['sent_ns'])/1e6
        data['service_queue_ms']=(data['started_ns']-data['service_received_ns'])/1e6
        data['service_work_ms']=(data['finished_ns']-data['started_ns'])/1e6
        return data
    except (KeyError,ValueError): return None

def summarize(frames,ipc,duration,mode=None,threads=None,smoke=False,policy=None):
    issues=[]
    policies=sorted({r.get('policy','legacy') for r in frames})
    if frames and policies!=['legacy'] and len({r.get('epoch',-1) for r in frames})>1: issues.append('camera_stream_restarted')
    if frames and policy and policies!=[policy]: issues.append('wrong_or_mixed_policy')
    if not frames: issues.append('no_frame_logs')
    elif len(frames)<20: issues.append('fewer_than_20_frames')
    modes=sorted({r['mode'] for r in frames}); thread_counts=sorted({r['threads'] for r in frames})
    if frames and (len(modes)!=1 or (mode and modes!=[mode])): issues.append('wrong_or_mixed_mode')
    if frames and (len(thread_counts)!=1 or (threads and thread_counts!=[threads])): issues.append('wrong_or_mixed_thread_count')
    if frames and len({r['client_pid'] for r in frames})!=1: issues.append('ui_process_changed')
    if frames and len({r['ai_pid'] for r in frames})!=1: issues.append('model_process_changed')
    valid_pids=all((r['client_pid']!=r['ai_pid']) if r['mode']=='dual' else (r['client_pid']==r['ai_pid']) for r in frames)
    if not valid_pids: issues.append('pid_mode_mismatch')
    ratio=sum(r['allowed']=='true' and r['faces']==1 and r['recognition_ms']>=0 for r in frames)/max(1,len(frames))
    if frames and not smoke and ratio<.8: issues.append('full_pipeline_ratio_below_80_percent')
    if any(b['request']<=a['request'] for a,b in zip(frames,frames[1:])): issues.append('request_counter_reset_or_duplicate')
    ipc_keys={(r['client_pid'],r['id']) for r in ipc}
    coverage=sum((r['client_pid'],r['request']) in ipc_keys for r in frames)/max(1,len(frames))
    if frames and coverage<.95: issues.append('ipc_log_coverage_below_95_percent')
    return {'sample_count':len(frames),'duration_seconds':duration,'effective_ui_updates_fps':len(frames)/duration,
            'observed_policies':policies,'sensor_age_ms':describe([r.get('sensor_age_ms',-1) for r in frames]),'sensor_to_ui_ms':describe([r.get('sensor_to_ui_ms',-1) for r in frames]),
            'observed_modes':modes,'observed_threads':thread_counts,'full_pipeline_ratio':ratio,'ipc_log_coverage':coverage,
            'callback_to_ui_ms':describe([r['callback_to_ui_ms'] for r in frames]),
            'processing_ms':describe([r['processing_ms'] for r in frames]),
            'ui_wait_apply_ms':describe([r['ui_wait_apply_ms'] for r in frames]),
            'detection_ms':describe([r['detection_ms'] for r in frames]),
            'pad_ms':describe([r['pad_ms'] for r in frames]),
            'recognition_feature_ms':describe([r['recognition_ms'] for r in frames]),
            'request_rtt_ms':describe([r['rtt_ms'] for r in ipc]),
            'service_queue_ms':describe([r['service_queue_ms'] for r in ipc]),
            'quality_issues':issues,'valid_for_controlled_comparison':not smoke and not issues,
            'purpose':'uncontrolled_tool_smoke' if smoke else 'user_controlled_trial',
            'limits':'Callback-to-UI is not sensor-to-display latency. UI assignment is not physical screen presentation. Recognition timing includes preprocessing. Skipped stages are excluded, never filled with zero.'}

def write_csv(path,rows):
    if not rows: path.write_text('',encoding='utf-8-sig'); return
    fields=list(dict.fromkeys(key for row in rows for key in row))
    with path.open('w',newline='',encoding='utf-8-sig') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields); writer.writeheader(); writer.writerows(rows)

class Device:
    def __init__(self):
        if str(ADB)=='adb':
            raise RuntimeError('未找到 adb：请安装 Android SDK platform-tools 并加入 PATH，'
                               '或设置 ANDROID_HOME / ANDROID_SDK_ROOT / FACELAB_ADB；'
                               '用 Android Studio 打开本工程会自动生成 local.properties（含 sdk.dir）。')
        result=subprocess.run([str(ADB),'devices'],capture_output=True,text=True,creationflags=FLAGS,timeout=10)
        devices=[line.split()[0] for line in result.stdout.splitlines() if line.endswith('\tdevice')]
        if len(devices)!=1: raise RuntimeError('请保持且仅保持一台已授权手机连接电脑。')
        self.serial=devices[0]
        self.log_settings={}
    def run(self,*args,timeout=15):
        result=subprocess.run([str(ADB),'-s',self.serial,*args],capture_output=True,text=True,encoding='utf-8',errors='replace',creationflags=FLAGS,timeout=timeout)
        if result.returncode: raise RuntimeError(result.stderr.strip() or 'ADB命令失败')
        return result.stdout
    def enable_project_logs(self):
        # Only app-specific tags. Do not alter global log.tag or other apps.
        for tag in ('FaceLabFrame','FaceLabIPC','FaceLabPAD','FaceLabDetection','FaceLabCamera'):
            key='log.tag.'+tag
            previous=self.run('shell','getprop',key).strip()
            if key not in self.log_settings: self.log_settings[key]={'before':previous,'requested':'I'}
            if previous!='I': self.run('shell','setprop',key,'I')
    def has_recent_frames(self):
        try:
            pid=self.run('shell','pidof',PACKAGE).strip()
            if not pid.isdigit(): return False
            now=int(float(self.run('shell','cat','/proc/uptime').split()[0])*1e9)
            output=self.run('logcat','-d','--pid='+pid,'-s','FaceLabFrame:I')
            for line in output.splitlines():
                frame=parse_frame(line)
                if frame and now-3_000_000_000<=frame['ui_ns']<=now+1_000_000_000: return True
            return False
        except RuntimeError: return False
    def prepare_interactive(self):
        self.enable_project_logs()
        if self.has_recent_frames():
            print('逐帧日志检查通过。',flush=True); return
        print('当前没有近期逐帧日志。手机可能过滤了运行日志，或App未处理画面。',flush=True)
        answer=input('按回车重新打开App以刷新日志（模板保留，未完成注册取消）；输入q退出：')
        if answer.strip().lower()=='q': raise KeyboardInterrupt
        self.run('shell','am','force-stop',PACKAGE)
        self.run('shell','am','start','-n',PACKAGE+'/.MainActivity')
        time.sleep(2)
        if not self.has_recent_frames():
            raise RuntimeError('重开后仍无逐帧日志。请检查前摄预览、权限和屏幕常亮后再试；本次不录制空数据。')
        print('逐帧日志已恢复。重开App后模式/线程为默认值，请按后续提示重新选择配置。',flush=True)
    def memory(self):
        entries=[]
        for name in (PACKAGE,PACKAGE+':ai'):
            pid=self.run('shell','pidof',name).strip() if name==PACKAGE else ''
            if name!=PACKAGE:
                try: pid=self.run('shell','pidof',name).strip()
                except RuntimeError: pass
            if not pid.isdigit(): continue
            output=self.run('shell','dumpsys','meminfo',pid)
            match=re.search(r'TOTAL PSS:\s*(\d+)',output)
            if not match:
                match=re.search(r'^\s*TOTAL\s+(\d+)',output,re.M)
            entries.append({'process':name,'pid':int(pid),'pss_kib':int(match.group(1)) if match else None})
        return entries

def capture(device,out,seconds=30,mode=None,threads=None,smoke=False,policy=None):
    device.enable_project_logs()
    if not device.has_recent_frames(): raise RuntimeError('录制前没有近期逐帧日志，请重新打开App并检查预览；已停止本次空录。')
    out.mkdir(parents=True,exist_ok=False)
    metadata={'started_local':datetime.now().astimezone().isoformat(),'serial':device.serial,'expected_mode':mode,'expected_threads':threads,'seconds':seconds,'scene':'uncontrolled' if smoke else 'single_registered_live_user_instructed_not_independently_verified'}
    metadata['expected_policy']=policy
    package_path=device.run('shell','pm','path','--user','0',PACKAGE).strip().splitlines()[0].removeprefix('package:')
    metadata['installed_apk_sha256']=device.run('shell','sha256sum',package_path).split()[0]
    workspace_apk=ROOT/'app/build/outputs/apk/debug/app-debug.apk'
    metadata['workspace_apk_sha256']=hashlib.sha256(workspace_apk.read_bytes()).hexdigest() if workspace_apk.exists() else None
    metadata['app_log_settings']=device.log_settings
    metadata['model']=device.run('shell','getprop','ro.product.model').strip()
    metadata['android']=device.run('shell','getprop','ro.build.version.release').strip()
    metadata['build_fingerprint']=device.run('shell','getprop','ro.build.fingerprint').strip()
    metadata['battery_before']=device.run('shell','dumpsys','battery')
    metadata['memory_before']=device.memory()
    active=device.run('shell','dumpsys','activity','activities')
    metadata['foreground_before']=[line.strip() for line in active.splitlines() if 'topResumedActivity' in line or 'mResumedActivity' in line]
    start_ns=int(float(device.run('shell','cat','/proc/uptime').split()[0])*1e9)
    process=subprocess.Popen([str(ADB),'-s',device.serial,'logcat','-v','epoch','-T','1','-s','FaceLabFrame:I','FaceLabIPC:I','FaceLabPAD:I','AndroidRuntime:E'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=FLAGS)
    interrupted=False; stopped_early=False; raw=b''
    try:
        raw,errors=process.communicate(timeout=seconds+.4)
        stopped_early=True
        if process.returncode: raise RuntimeError(errors.decode('utf-8','replace'))
    except subprocess.TimeoutExpired:
        process.terminate(); raw,errors=process.communicate(timeout=5)
    except KeyboardInterrupt:
        interrupted=True; process.terminate(); raw,errors=process.communicate(timeout=5)
    finally:
        if process.poll() is None: process.kill(); process.wait()
    text=raw.decode('utf-8','replace')
    (out/'raw.log').write_text(text,encoding='utf-8')
    end_ns=start_ns+int(seconds*1e9)
    frames=[]; ipc=[]
    for line in text.splitlines():
        row=parse_frame(line)
        if row and start_ns<=row['ui_ns']<end_ns: frames.append(row)
        row=parse_ipc(line)
        if row and start_ns-2_000_000_000<=row['client_received_ns']<end_ns: ipc.append(row)
    keys={(row['client_pid'],row['request']) for row in frames}
    ipc=[row for row in ipc if (row['client_pid'],row['id']) in keys]
    metadata['battery_after']=device.run('shell','dumpsys','battery')
    metadata['memory_after']=device.memory()
    metadata['memory_note']='Before/after snapshots outside timed capture; not peak or continuous memory measurement.'
    metadata['device_window_start_ns']=start_ns; metadata['device_window_end_ns']=end_ns
    write_csv(out/'frames.csv',frames); write_csv(out/'ipc.csv',ipc)
    write_csv(out/'memory.csv',[dict(stage=stage,**row) for stage in ('before','after') for row in metadata['memory_'+stage]])
    summary=summarize(frames,ipc,seconds,mode,threads,smoke,policy)
    if interrupted: summary['quality_issues'].append('user_interrupted'); summary['valid_for_controlled_comparison']=False
    if stopped_early: summary['quality_issues'].append('logcat_stopped_early'); summary['valid_for_controlled_comparison']=False
    if metadata['foreground_before'] and not any(PACKAGE+'/' in s for s in metadata['foreground_before']):
        summary['quality_issues'].append('app_not_foreground_at_start'); summary['valid_for_controlled_comparison']=False
    if 'FATAL EXCEPTION' in text: summary['quality_issues'].append('runtime_crash_in_capture'); summary['valid_for_controlled_comparison']=False
    for name,value in (('metadata.json',metadata),('summary.json',summary)):
        (out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f"已保存 {len(frames)} 帧：{out}",flush=True)
    print('质量检查：'+('通过' if summary['valid_for_controlled_comparison'] else '；'.join(ISSUE_LABELS.get(issue,issue) for issue in summary['quality_issues']) or '工具冒烟检查，不计正式实验'),flush=True)
    return summary

def interactive(reverse=False):
    print('本工具不操作手机设置，不保存照片、姓名或特征。只采集性能日志。',flush=True)
    print('请固定手机、保持光照和距离，单人正对前摄；应已注册且活体通过。',flush=True)
    print('每组配置预热15秒，再记录3次，每次30秒；记录期间不操作手机。',flush=True)
    input('准备好后按回车检查连接：')
    device=Device()
    device.prepare_interactive()
    session=ROOT/'evidence/experiments'/datetime.now().strftime('%Y%m%d-%H%M%S')
    session.mkdir(parents=True,exist_ok=False)
    apk=ROOT/'app/build/outputs/apk/debug/app-debug.apk'
    if apk.exists(): (session/'workspace-apk-sha256.txt').write_text(hashlib.sha256(apk.read_bytes()).hexdigest(),encoding='ascii')
    results=[]
    configs=[('single',2,'单进程，检测2线程'),('dual',2,'双进程，检测2线程'),('dual',1,'双进程，检测1线程'),('dual',4,'双进程，检测4线程')]
    if reverse: configs=list(reversed(configs))
    reference_temp=None
    for mode,threads,label in configs:
        battery=device.run('shell','dumpsys','battery')
        match=re.search(r'\btemperature:\s*(\d+)',battery)
        if match:
            current_temp=int(match[1])/10
            if reference_temp is None: reference_temp=current_temp
            print(f'当前电池温度 {current_temp:.1f}°C；本轮首组参考 {reference_temp:.1f}°C。',flush=True)
            print('尽量在各组温度接近时测量。发热明显可先等待；电池温度不能代表CPU温度。',flush=True)
        print('\n请在手机设置中切换到：'+label,flush=True)
        print('关闭设置和系统状态弹窗，回到预览，确认活体通过并显示身份。',flush=True)
        input('准备好后按回车，开始15秒预热：')
        for remaining in (15,10,5): print(f'预热剩余 {remaining} 秒…',flush=True); time.sleep(5)
        for trial in range(1,4):
            attempt=0
            while True:
                attempt+=1
                print(f'正在记录：{label}，第{trial}/3次，30秒；请保持姿态。',flush=True)
                summary=capture(device,session/f'{mode}-t{threads}-r{trial}-a{attempt}',30,mode,threads)
                results.append({'mode':mode,'threads':threads,'trial':trial,'attempt':attempt,'valid':summary['valid_for_controlled_comparison'],'frames':summary['sample_count'],'fps':summary['effective_ui_updates_fps'],'processing_mean_ms':summary['processing_ms']['mean'],'callback_ui_p50_ms':summary['callback_to_ui_ms']['p50'],'callback_ui_p95_ms':summary['callback_to_ui_ms']['p95'],'rtt_p50_ms':summary['request_rtt_ms']['p50'],'rtt_p95_ms':summary['request_rtt_ms']['p95'],'full_pipeline_ratio':summary['full_pipeline_ratio'],'quality_issues':'|'.join(summary['quality_issues'])})
                write_csv(session/'trial-summary.csv',results)
                if summary['valid_for_controlled_comparison']: break
                choice=input('本次不满足条件，原始数据已保留。调整好后按回车重测本轮；输入s并回车跳过：')
                if choice.strip().lower()=='s': break
            if trial<3: print('记录间隔10秒，继续保持条件不变。',flush=True); time.sleep(10)
    print('\n本轮完成，结果位于：'+str(session),flush=True)
    print('请把这个文件夹路径发回聊天，随后检查无效记录并生成对照表。',flush=True)
    input('按回车关闭窗口。')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--interactive',action='store_true'); parser.add_argument('--smoke',action='store_true')
    parser.add_argument('--reverse',action='store_true')
    parser.add_argument('--seconds',type=int,default=30); parser.add_argument('--mode',choices=['single','dual'])
    parser.add_argument('--threads',type=int,choices=[1,2,4]); parser.add_argument('--out',type=Path)
    args=parser.parse_args()
    if args.interactive: interactive(args.reverse); return
    if not 1<=args.seconds<=60: parser.error('seconds must be 1..60')
    if not args.smoke and (not args.mode or not args.threads): parser.error('formal capture requires --mode and --threads')
    target=args.out or ROOT/'evidence/experiments'/datetime.now().strftime('smoke-%Y%m%d-%H%M%S')
    capture(Device(),target,args.seconds,args.mode,args.threads,args.smoke)

if __name__=='__main__':
    try: main()
    except KeyboardInterrupt: print('\n已停止，已完成的记录会保留。')
    except Exception as error: print('测试工具错误：'+str(error)); raise SystemExit(1)




