"""Capture a local Perfetto trace or a controlled CameraX backpressure study."""
from pathlib import Path
import argparse,json,subprocess,time,csv
from datetime import datetime
from performance import ROOT,ADB,FLAGS,Device,capture,write_csv
PACKAGE='com.example.myapplication'


def record_trace(device,seconds=15,out=None):
    device.enable_project_logs()
    if not device.has_recent_frames(): raise RuntimeError('请先打开新版本App，确认预览和逐帧记录正常。')
    stamp=datetime.now().strftime('%Y%m%d-%H%M%S')
    out=out or ROOT/'evidence/traces'/stamp
    out.mkdir(parents=True,exist_ok=False)
    categories=device.run('shell','atrace','--list_categories')
    available=[]
    for category in ('sched','freq','idle','camera','view','gfx','binder_driver'):
        if any(line.strip().startswith(category+' ') for line in categories.splitlines()): available.append(category)
    config='duration_ms: %d\nbuffers { size_kb: 65536 fill_policy: DISCARD }\n'% (seconds*1000)
    config+='data_sources { config { name: "linux.ftrace" ftrace_config {\n'
    for event in ('sched/sched_switch','sched/sched_waking','sched/sched_wakeup','power/cpu_frequency','power/cpu_idle','binder/binder_transaction','binder/binder_transaction_received'):
        config+='ftrace_events: "%s"\n'%event
    for category in available: config+='atrace_categories: "%s"\n'%category
    config+='atrace_apps: "'+PACKAGE+'"\natrace_apps: "'+PACKAGE+':ai"\n} } }\n'
    config+='data_sources { config { name: "linux.process_stats" process_stats_config { scan_all_processes_on_start: true proc_stats_poll_ms: 1000 } } }\n'
    (out/'config.pbtxt').write_text(config,encoding='utf-8')
    remote='/data/misc/perfetto-traces/facelab-'+stamp+'.pftrace'
    metadata={'started':datetime.now().astimezone().isoformat(),'seconds':seconds,'serial':device.serial,'model':device.run('shell','getprop','ro.product.model').strip(),'categories':available,'purpose':'diagnostic_trace_not_formal_performance_trial','trace_file_on_phone':remote}
    print(f'正在记录{seconds}秒系统Trace，请保持单人预览，暂不更改设置。',flush=True)
    log_stream=(out/'raw.log').open('wb')
    error_stream=(out/'logger-stderr.txt').open('wb')
    logger=subprocess.Popen([str(ADB),'-s',device.serial,'logcat','-v','epoch','-T','1','-s','FaceLabFrame:I','FaceLabIPC:I','FaceLabCamera:I','FaceLabPAD:I'],stdout=log_stream,stderr=error_stream,creationflags=FLAGS)
    try:
        result=subprocess.run([str(ADB),'-s',device.serial,'shell','perfetto','--txt','-c','-','-o',remote],input=config,text=True,encoding='utf-8',errors='replace',capture_output=True,creationflags=FLAGS,timeout=seconds+30)
    finally:
        if logger.poll() is None: logger.terminate()
        logger.wait(timeout=5); log_stream.close(); error_stream.close()
    (out/'recorder-output.txt').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
    if result.returncode: raise RuntimeError('Perfetto录制失败，详情保存在 '+str(out/'recorder-output.txt'))
    target=out/'trace.pftrace'
    device.run('pull',remote,str(target),timeout=30)
    if not target.exists() or target.stat().st_size<1000: raise RuntimeError('Trace文件缺失或过小，不能认定采集成功。')
    metadata['trace_bytes']=target.stat().st_size
    binary=ROOT/'tools/perfetto/trace_processor_shell.exe'
    if binary.exists():
        queries={
            'event-counts':"SELECT 'sched_rows' AS metric,count(*) AS value FROM sched UNION ALL SELECT 'app_sections',count(*) FROM slice WHERE name GLOB 'FaceLab.*' UNION ALL SELECT 'sched_span_ms',CAST((max(ts+dur)-min(ts))/1e6 AS INT) FROM sched WHERE dur>0;",
            'app-stages':"SELECT name,count(*) AS samples,round(avg(dur)/1e6,3) AS mean_ms,round(max(dur)/1e6,3) AS max_ms FROM slice WHERE name GLOB 'FaceLab.*' AND dur>=0 GROUP BY name ORDER BY name;",
            'detection-wait-states':"WITH w AS (SELECT tt.utid,s.ts,s.dur FROM slice s JOIN thread_track tt ON s.track_id=tt.id WHERE s.name='FaceLab.WaitDetection' AND s.dur>0) SELECT t.state,round(sum(min(t.ts+t.dur,w.ts+w.dur)-max(t.ts,w.ts))/1e6,3) AS overlap_ms FROM thread_state t JOIN w ON t.utid=w.utid AND t.ts<w.ts+w.dur AND t.ts+t.dur>w.ts WHERE t.dur>0 GROUP BY t.state ORDER BY overlap_ms DESC;",
            'app-cpu':"SELECT p.name AS process,t.name AS thread,t.tid,count(*) AS slices,round(sum(s.dur)/1e6,3) AS running_ms FROM sched s JOIN thread t USING(utid) JOIN process p USING(upid) WHERE p.name GLOB 'com.example.myapplication*' AND s.dur>0 GROUP BY p.upid,t.utid ORDER BY running_ms DESC;",
            'app-thread-states':"SELECT p.name AS process,t.name AS thread,t.tid,ts.state,round(sum(ts.dur)/1e6,3) AS duration_ms FROM thread_state ts JOIN thread t USING(utid) JOIN process p USING(upid) WHERE p.name GLOB 'com.example.myapplication*' AND ts.dur>0 GROUP BY p.upid,t.utid,ts.state ORDER BY process,thread,duration_ms DESC;",
            'data-loss':"SELECT name,value,severity FROM stats WHERE value>0 AND (name GLOB '*discard*' OR name GLOB '*lost*' OR name GLOB '*overrun*' OR name GLOB '*overwrit*' OR name GLOB '*patches_failed*');",
            'trace-errors':"SELECT name,value,severity FROM stats WHERE severity='error' AND value>0 ORDER BY name;",
            'cpu-frequency':"SELECT ct.name,count(*) AS samples,round(min(c.value),1) AS min_value,round(max(c.value),1) AS max_value FROM counter c JOIN counter_track ct ON c.track_id=ct.id WHERE ct.name GLOB '*freq*' GROUP BY ct.id;"
        }
        checks={}
        for name,sql in queries.items():
            answer=subprocess.run([str(binary),'query','--format','csv',str(target),sql],capture_output=True,text=True,encoding='utf-8',errors='replace',creationflags=FLAGS,timeout=45)
            (out/(name+'.csv')).write_text(answer.stdout,encoding='utf-8-sig')
            (out/(name+'-stderr.txt')).write_text(answer.stderr,encoding='utf-8')
            checks[name]={'exit_code':answer.returncode}
        metadata['analysis_queries']=checks
        counts={}
        if checks['event-counts']['exit_code']==0:
            with (out/'event-counts.csv').open(encoding='utf-8-sig') as stream:
                counts={row['metric']:int(row['value']) for row in csv.DictReader(stream)}
        metadata['event_counts']=counts
        loss_rows=[]
        if checks['data-loss']['exit_code']==0:
            with (out/'data-loss.csv').open(encoding='utf-8-sig') as stream: loss_rows=list(csv.DictReader(stream))
        metadata['data_loss_stats']=loss_rows
        metadata['sched_coverage_fraction']=counts.get('sched_span_ms',0)/(seconds*1000)
        metadata['full_buffer_discard_count']=sum(int(r['value']) for r in loss_rows if r['name']=='traced_buf_chunks_discarded')
        metadata['complete_enough_for_diagnostic']=not loss_rows and counts.get('sched_span_ms',0)>=seconds*900 and all(r['exit_code']==0 for r in checks.values())
        metadata['app_events_and_scheduler_present']=counts.get('app_sections',0)>0 and counts.get('sched_rows',0)>0
        metadata['validation']='Presence verified only; review trace-errors.csv and per-process samples before interpreting performance.' 
    else:
        metadata['validation']='Recorded file only; trace processor not installed. No claim about sched/event availability.'
    (out/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Trace及日志已保存：'+str(out),flush=True)
    return out


def backpressure():
    print('本轮固定双进程、检测2线程，仅更改摄像头背压策略。',flush=True)
    print('同一已注册真人单独入镜，保持光照、距离、电源模式。',flush=True)
    input('连接手机并打开App后按回车：')
    device=Device(); device.prepare_interactive()
    root=ROOT/'evidence/backpressure'/datetime.now().strftime('%Y%m%d-%H%M%S')
    root.mkdir(parents=True,exist_ok=False)
    results=[]
    for policy,label in [('latest','只取最新帧'),('block1','阻塞队列1'),('block4','阻塞队列4')]:
        print('\n手机：设为双进程、检测2线程；背压策略选择“'+label+'”。',flush=True)
        print('回到预览，等活体通过、身份显示稳定。不要让手机过热。',flush=True)
        input('准备好后按回车预热15秒：'); time.sleep(15)
        for trial in range(1,4):
            attempt=0
            while True:
                attempt+=1
                print(f'{label} 第{trial}/3次，记录30秒…',flush=True)
                summary=capture(device,root/f'{policy}-r{trial}-a{attempt}',30,'dual',2,False,policy)
                results.append({'policy':policy,'trial':trial,'attempt':attempt,'valid':summary['valid_for_controlled_comparison'],'frames':summary['sample_count'],'fps':summary['effective_ui_updates_fps'],'callback_ui_p50_ms':summary['callback_to_ui_ms']['p50'],'callback_ui_p95_ms':summary['callback_to_ui_ms']['p95'],'sensor_age_samples':summary['sensor_age_ms']['n'],'sensor_age_p50_ms':summary['sensor_age_ms']['p50'],'sensor_age_p95_ms':summary['sensor_age_ms']['p95'],'sensor_ui_p95_ms':summary['sensor_to_ui_ms']['p95'],'issues':'|'.join(summary['quality_issues'])})
                write_csv(root/'trial-summary.csv',results)
                if summary['valid_for_controlled_comparison']: break
                if input('调整后回车重测；输入s跳过：').strip().lower()=='s': break
            if trial<3: time.sleep(10)
    print('背压测试完成：'+str(root),flush=True)
    input('按回车关闭窗口。')


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--backpressure',action='store_true'); parser.add_argument('--seconds',type=int,default=15); parser.add_argument('--interactive',action='store_true')
    args=parser.parse_args()
    if args.backpressure: backpressure(); return
    if not 3<=args.seconds<=30: parser.error('seconds must be 3..30')
    if args.interactive: input('连接手机并打开App、回到单人预览后按回车：')
    device=Device()
    if args.interactive: device.prepare_interactive()
    record_trace(device,args.seconds)
    if args.interactive: input('记录完成，按回车关闭窗口。')

if __name__=='__main__':
    try: main()
    except KeyboardInterrupt: print('已停止。')
    except Exception as error: print('工具错误：'+str(error)); raise SystemExit(1)
