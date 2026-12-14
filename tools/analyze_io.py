"""Correlate one real request's sensor, callback, Binder and UI timestamps."""
from pathlib import Path
import argparse,hashlib,json,math
from html import escape
from performance import parse_frame,parse_ipc,tokens

def select_request(lines):
    frames=[f for line in lines if (f:=parse_frame(line)) and f['sensor_realtime']=='true' and f['sensor_to_ui_ms']>=0 and f['allowed']=='true' and f['recognition_ms']>=0]
    ipc={(r['client_pid'],r['id']):r for line in lines if (r:=parse_ipc(line))}
    cameras={int(c['sensor_ns']):c for line in lines if (c:=tokens(line,'FaceLabCamera')) and 'sensor_ns' in c and 'callback_ns' in c}
    valid=[]
    for f in frames:
        r=ipc.get((f['client_pid'],f['request']))
        if r is None:continue
        points=[int(f['sensor_ns']),f['begin_ns'],r['sent_ns'],r['service_received_ns'],r['started_ns'],r['finished_ns'],r['client_received_ns'],f['ready_ns'],f['ui_ns']]
        if all(a<=b for a,b in zip(points,points[1:])):valid.append((f,r,cameras.get(int(f['sensor_ns']))))
    if not valid:raise ValueError('No complete full-pipeline request with comparable clocks')
    valid.sort(key=lambda value:value[0]['callback_to_ui_ms'])
    return valid[len(valid)//2],len(valid)

def events_for(f,r):
    return [('传感器时间戳',int(f['sensor_ns'])),('分析回调进入',f['begin_ns']),('客户端发送检测',r['sent_ns']),('服务接收',r['service_received_ns']),('服务推理任务开始',r['started_ns']),('服务任务结束',r['finished_ns']),('客户端拿到回复',r['client_received_ns']),('三模型帧处理结束',f['ready_ns']),('UI赋值结束',f['ui_ns'])]

def main():
    ap=argparse.ArgumentParser();ap.add_argument('source');ap.add_argument('--out');args=ap.parse_args()
    source=Path(args.source).resolve();raw=source/'raw.log'
    (f,r,c),count=select_request(raw.read_text(encoding='utf-8-sig').splitlines())
    out=Path(args.out).resolve() if args.out else source.parents[1]/'analysis'/('io-'+source.name)
    out.mkdir(parents=True,exist_ok=True)
    events=events_for(f,r);origin=events[0][1]
    phases=[{'label':a[0]+' → '+b[0],'begin_ms':(a[1]-origin)/1e6,'duration_ms':(b[1]-a[1])/1e6} for a,b in zip(events,events[1:])]
    total=(events[-1][1]-origin)/1e6
    assert math.isclose(sum(p['duration_ms'] for p in phases),total,abs_tol=1e-7)
    result={'source':str(source),'source_raw_sha256':hashlib.sha256(raw.read_bytes()).hexdigest(),'selection':'middle callback-to-UI duration among complete, correctly ordered requests; illustrative case, not an independent replicate','eligible_requests':count,'client_pid':f['client_pid'],'ai_pid':r['ai_pid'],'ai_tid':r['ai_tid'],'request':f['request'],'mode':f['mode'],'threads':f['threads'],'policy':f['policy'],'events':[{'event':label,'ns':ns,'relative_ms':(ns-origin)/1e6} for label,ns in events],'phases':phases,'sensor_to_ui_ms':total,'callback_to_ui_ms':f['callback_to_ui_ms'],'matching_capture_callback':c,'limits':['sensor timestamp to UI assignment, not physical display latency','sensor age includes HAL/framework buffering; not pure application queue waiting','capture-completion callback is an independent event, not assumed to precede analysis callback','service work includes preprocessing/postprocessing and sampled PSS; not SCRFD inference alone']}
    metadata=source/'metadata.json'
    if metadata.exists():result['trace_data_loss_stats']=json.loads(metadata.read_text(encoding='utf-8-sig')).get('data_loss_stats',[])
    (out/'request-timeline.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    height=190+len(phases)*60
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1180" height="{height}" viewBox="0 0 1180 {height}">','<rect width="1180" height="100%" fill="#f8fafc"/>','<g font-family="Microsoft YaHei, Noto Sans CJK SC, sans-serif" fill="#0f172a">',f'<text x="30" y="40" font-size="24">真实请求时序：request {f["request"]}，传感器至 UI 赋值 {total:.3f} ms</text>','<text x="30" y="72" font-size="15">各行条形共用同一比例尺；起点为传感器时间戳，终点为应用 UI 赋值。</text>']
    for i,phase in enumerate(phases):
        y=110+i*60;x=560+phase['begin_ms']/total*540;width=phase['duration_ms']/total*540
        svg.extend([f'<text x="30" y="{y+15}" font-size="15">{escape(phase["label"])}</text>',f'<text x="425" y="{y+15}" font-size="15">{phase["duration_ms"]:.3f} ms</text>',f'<rect x="560" y="{y}" width="540" height="20" fill="#e2e8f0"/>',f'<rect x="{x:.4f}" y="{y}" width="{width:.4f}" height="20" fill="{["#2563eb","#0891b2","#7c3aed","#c026d3"][i%4]}"/>'])
    svg+=['<text x="30" y="'+str(height-35)+'" font-size="14">此为一个可追溯案例；硬件中断、真实屏幕呈现及各队列独占等待未直接测得。</text>','</g></svg>']
    (out/'request-timeline.svg').write_text(''.join(svg),encoding='utf-8')
    lines=['# 摄像头 I/O 与一次完整请求时序','','来源：`'+str(source)+'`；raw.log SHA256见request-timeline.json。',f'从{count}个同请求关联完整、时间顺序正确的全流水线帧中，选取回调至UI耗时排序的中间案例。请求{f["request"]}，UI PID {f["client_pid"]}，AI PID {r["ai_pid"]}，检测TID {r["ai_tid"]}，模式{f["mode"]}，检测线程{f["threads"]}。','这是一条真实案例，不是新的重复性能实验。','','![请求时序](request-timeline.svg)','','| 事件 | 设备单调时间 ns | 相对传感器时间 ms |','|---|---:|---:|']
    for label,ns in events:lines.append(f'| {label} | {ns} | {(ns-origin)/1e6:.3f} |')
    lines+=['','| 相邻事件区间 | 耗时 ms |','|---|---:|']
    for phase in phases:lines.append(f'| {phase["label"]} | {phase["duration_ms"]:.3f} |')
    if c:
        lines+=['',f'另匹配到相同sensor_ns的CaptureCompleted回调，时间{c["callback_ns"]} ns，相对传感器{(int(c["callback_ns"])-origin)/1e6:.3f} ms。它是并行观测入口，不强行串入上表。']
    lines+=['','## 解释与边界','','传感器至回调的帧龄包含硬件/系统/HAL/框架路径等待，不能只归因CameraX队列。服务接收到任务开始才是本埋点口径的服务队列时间。服务执行区间包含模型前后处理和可能的PSS采样；模型纯推理另由SCRFD阶段计时。客户端收到检测后仍执行PAD/身份及其他处理。UI赋值后还存在系统合成与显示，本埋点未覆盖。','','旧Trace中有2个chunk丢弃，保留原质量标记，不能称为无损。已有线程状态关联结果表明WaitDetection区间约99.7%为S睡眠，仅指该等待区间，非全程CPU占用。分层图见工程docs/io-events.md；不声称读取了硬件IRQ。']
    (out/'I-O时序分析.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps({'output':str(out),'request':f['request'],'eligible':count,'sensor_to_ui_ms':total,'callback_to_ui_ms':f['callback_to_ui_ms'],'capture_callback_matched':bool(c)},ensure_ascii=False))
if __name__=='__main__':main()
