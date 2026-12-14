"""Audit existing performance trials without changing source records; emit Markdown/JSON."""
from pathlib import Path
import csv,json,statistics,math,re,sys,hashlib

def rows(path):
 with path.open(encoding='utf-8-sig',newline='') as stream: return list(csv.DictReader(stream))
def percentile(values,q):
 values=sorted(values); p=(len(values)-1)*q
 return values[math.floor(p)]+(values[math.ceil(p)]-values[math.floor(p)])*(p-math.floor(p))
def stats(values):
 return {'n':len(values),'mean':statistics.fmean(values),'p50':percentile(values,.5),'p95':percentile(values,.95)} if values else {'n':0,'mean':None,'p50':None,'p95':None}
def temp(metadata,key):
 match=re.search(r'\btemperature:\s*(\d+)',metadata.get(key,'')); return int(match[1])/10 if match else None

def main():
 root=Path(sys.argv[1]).resolve()
 out=root.parents[1]/'analysis'/root.name
 out.mkdir(parents=True,exist_ok=True)
 groups={}; runs=[]; audit=[]; mismatches=[]
 for path in sorted(root.glob('*/summary.json')):
  summary=json.loads(path.read_text(encoding='utf-8-sig'))
  meta=json.loads((path.parent/'metadata.json').read_text(encoding='utf-8-sig'))
  frames=rows(path.parent/'frames.csv'); ipc=rows(path.parent/'ipc.csv'); memory=rows(path.parent/'memory.csv')
  expected=(meta['expected_mode'],meta['expected_threads'])
  issues=[]
  if len(frames)!=summary['sample_count']: issues.append('frame_count_mismatch')
  if len({(r['client_pid'],r['request']) for r in frames})!=len(frames): issues.append('duplicate_request')
  if any(r['mode']!=expected[0] or int(r['threads'])!=expected[1] for r in frames): issues.append('config_mismatch')
  if any(not int(r['begin_ns'])<=int(r['ready_ns'])<=int(r['ui_ns']) for r in frames): issues.append('clock_order')
  for metric,field in [('callback_to_ui_ms','callback_to_ui_ms'),('processing_ms','processing_ms'),('detection_ms','detection_ms'),('pad_ms','pad_ms'),('recognition_feature_ms','recognition_ms')]:
   values=[float(r[field]) for r in frames if float(r[field])>=0]
   calculated=stats(values)
   for item in ('n','mean','p50','p95'):
    if calculated[item] is None:
     if summary[metric][item] is not None: issues.append(metric+'_'+item)
    elif abs(calculated[item]-summary[metric][item])>1e-7: issues.append(metric+'_'+item)
  ipcstats=stats([float(r['rtt_ms']) for r in ipc])
  for item in ('n','mean','p50','p95'):
   if abs(ipcstats[item]-summary['request_rtt_ms'][item])>1e-7: issues.append('rtt_'+item)
  raw=(path.parent/'raw.log').read_text(encoding='utf-8-sig')
  rawkeys=set()
  for line in raw.splitlines():
   if re.search(r'FaceLabFrame\s*:',line):
    data=dict(re.findall(r'(\w+)=([^\s]+)',line))
    if all(k in data for k in ('client_pid','request','ui_ns')): rawkeys.add((data['client_pid'],data['request'],data['ui_ns']))
  if any((r['client_pid'],r['request'],r['ui_ns']) not in rawkeys for r in frames): issues.append('raw_frame_not_found')
  full=[r for r in frames if r['allowed']=='true' and int(r['faces'])==1 and float(r['recognition_ms'])>=0]
  fullstats=stats([float(r['callback_to_ui_ms']) for r in full])
  snapshots=[]
  for stage in ('before','after'):
   entries=[r for r in memory if r['stage']==stage and r['pss_kib']]
   snapshots.append({'stage':stage,'total_pss_mib':sum(int(r['pss_kib']) for r in entries)/1024,
                     'ai_pss_mib':sum(int(r['pss_kib']) for r in entries if r['process'].endswith(':ai'))/1024})
  info={'run':path.parent.name,'mode':expected[0],'threads':expected[1],'started':meta['started_local'],'device':meta['model'],'android':meta['android'],'frames':len(frames),'full_frames':len(full),'fps':len(frames)/summary['duration_seconds'],'all_ui_ms':stats([float(r['callback_to_ui_ms']) for r in frames]),'full_ui_ms':fullstats,'battery_temp_before':temp(meta,'battery_before'),'battery_temp_after':temp(meta,'battery_after'),'memory_snapshots':snapshots,'tool_valid':summary['valid_for_controlled_comparison'],'audit_issues':issues,'ipc_n':len(ipc),'source':str(path.parent)}
  runs.append(info)
  audit.append({'run':info['run'],'verified_csv_summary_and_raw':not issues,'issues':issues})
  if issues: mismatches.append(info['run'])
  if summary['valid_for_controlled_comparison'] and not issues:
   groups.setdefault(expected,[]).append({'info':info,'frames':frames,'ipc':ipc})
 aggregate=[]
 order=[('single',2),('dual',2),('dual',1),('dual',4)]
 labels={('single',2):'单进程2线程',('dual',2):'双进程2线程',('dual',1):'双进程1线程',('dual',4):'双进程4线程'}
 for key in order:
  selected=groups.get(key,[])
  if not selected: continue
  frames=[r for run in selected for r in run['frames']]
  full=[r for r in frames if r['allowed']=='true' and int(r['faces'])==1 and float(r['recognition_ms'])>=0]
  ipc=[r for run in selected for r in run['ipc']]
  temperatures=[value for run in selected for value in (run['info']['battery_temp_before'],run['info']['battery_temp_after']) if value is not None]
  memory=[s['total_pss_mib'] for run in selected for s in run['info']['memory_snapshots']]
  aggregate.append({'label':labels[key],'mode':key[0],'threads':key[1],'trials':len(selected),'frames':len(frames),'full_frames':len(full),'fps_mean':statistics.fmean(run['info']['fps'] for run in selected),'fps_sample_sd':statistics.stdev(run['info']['fps'] for run in selected) if len(selected)>1 else None,'all_ui_ms':stats([float(r['callback_to_ui_ms']) for r in frames]),'full_ui_ms':stats([float(r['callback_to_ui_ms']) for r in full]),'detection_ms':stats([float(r['detection_ms']) for r in frames]),'pad_ms':stats([float(r['pad_ms']) for r in frames if float(r['pad_ms'])>=0]),'recognition_ms':stats([float(r['recognition_ms']) for r in frames if float(r['recognition_ms'])>=0]),'rtt_ms':stats([float(r['rtt_ms']) for r in ipc]),'temperature_range_c':[min(temperatures),max(temperatures)],'memory_snapshot_total_pss_mib':{'mean':statistics.fmean(memory),'min':min(memory),'max':max(memory)}})
 result={'session':str(root),'trials':len(runs),'frames':sum(r['frames'] for r in runs),'audit':audit,'aggregates':aggregate,'runs':runs,'mismatches':mismatches,'method':'Per-config latency quantiles recomputed from pooled frames. FPS mean over equally long 30-second runs. Full-only subgroup is secondary. PSS sums all recorded package processes, including :ai if present in single mode.'}
 (out/'analysis.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
 valid_runs=sum(r['tool_valid'] for r in runs)
 temperatures=[v for r in runs for v in (r['battery_temp_before'],r['battery_temp_after']) if v is not None]
 sequence=[]
 for r in sorted(runs,key=lambda r:r['started']):
  label=labels[(r['mode'],r['threads'])]
  if not sequence or sequence[-1]!=label: sequence.append(label)
 incomplete=[r for r in runs if r['full_frames']<r['frames']]
 missing_ipc=[r for r in runs if r['ipc_n']<r['frames']]
 best=max(aggregate,key=lambda g:g['fps_mean'])
 lines=['# 性能实验逐帧复核','',f'数据目录：`{root.name}`。设备 V2408A，Android 16。共 {len(runs)} 次30秒记录，总计 {result["frames"]:,} 帧；未纳入工具检查和空日志记录。','',
 '## 数据核对','',f'原始逐帧CSV、通信CSV与summary中的样本数/均值/P50/P95逐项复算，误差阈值1e-7；核对逐帧记录能在raw.log中找到。不一致轮次：{len(mismatches)}。原工具检查通过：{valid_runs}/{len(runs)}。',
 '检查通过表示采集完整性和预设门槛达到要求，不证明温度、调度和实际工作量完全等价。','',
 '## 四组结果','', '延迟为分析回调开始到UI赋值完成，不是曝光到物理屏幕呈现。每组延迟分位数由三次原始帧合并计算；FPS为三次30秒记录的平均。','',
 '| 配置 | 次数 | 帧数 | 有效FPS | 回调至UI均值 ms | P50 ms | P95 ms |','|---|---:|---:|---:|---:|---:|---:|']
 for g in aggregate:
  d=g['all_ui_ms']; lines.append(f'| {g["label"]} | {g["trials"]} | {g["frames"]} | {g["fps_mean"]:.2f} | {d["mean"]:.2f} | {d["p50"]:.2f} | {d["p95"]:.2f} |')
 lines+=['','## 完整流水线帧','',f'{len(incomplete)}轮存在部分帧未执行完整识别流程。次级分析只保留单人、活体通过并实际执行识别的帧；不替代上面的原始全帧结果。该比例不是活体准确率。','','| 配置 | 完整帧 / 全部帧 | 完整帧均值 ms | 完整帧P95 ms |','|---|---:|---:|---:|']
 for g in aggregate: lines.append(f'| {g["label"]} | {g["full_frames"]} / {g["frames"]} | {g["full_ui_ms"]["mean"]:.2f} | {g["full_ui_ms"]["p95"]:.2f} |')
 for r in incomplete: lines.append(f'- {r["run"]}：完整{r["full_frames"]}/{r["frames"]}帧。')
 lines+=['','## 模型阶段与环境','','各阶段计时口径见项目README，只统计实际执行的阶段，不将跳过阶段填0。','','| 配置 | 检测均值 ms | PAD均值 ms | 识别特征均值 ms | 电池温度范围 °C | 总PSS快照范围 MiB |','|---|---:|---:|---:|---:|---:|']
 for g in aggregate:
  t=g['temperature_range_c']; m=g['memory_snapshot_total_pss_mib']
  lines.append(f'| {g["label"]} | {g["detection_ms"]["mean"]:.2f} | {g["pad_ms"]["mean"]:.2f} | {g["recognition_ms"]["mean"]:.2f} | {t[0]:.1f}–{t[1]:.1f} | {m["min"]:.1f}–{m["max"]:.1f} |')
 lines+=['','总PSS将记录到的主进程及:ai进程快照相加，包含单进程模式下仍存在的:ai进程；不能将状态页0占位值当作系统没有此进程。只有前后快照，不能视为峰值内存。','',
 '## 结论边界','',f'本轮最高有效FPS是{best["label"]}，为{best["fps_mean"]:.2f} FPS。这仅是本轮观察，不构成始终最优的结论。',
 '顺序：'+' → '.join(sequence)+'。',f'电池温度范围{min(temperatures):.1f}–{max(temperatures):.1f}°C；它不是CPU温度，不能确认或排除热降频。',
 '只改变检测模型ORT线程数，PAD与识别仍固定各2线程；其他阶段的变化也可能影响整体结果。',
 '重复单位是每配置3次记录，不能把连续视频帧当作独立重复实验。',
 f'有{len(missing_ipc)}轮存在少量UI帧缺少对应通信记录，通信分位数按实际记录计算，不补造缺失值。']
 for r in missing_ipc: lines.append(f'- {r["run"]}：UI {r["frames"]}帧，通信{r["ipc_n"]}条，覆盖率{r["ipc_n"]/r["frames"]:.2%}。')
 lines+=['','## 每次记录','','| 记录 | 帧数 | 完整比例 | FPS | 回调至UI均值 ms | 电池温度前/后 °C |','|---|---:|---:|---:|---:|---:|']
 for r in sorted(runs,key=lambda r:r['started']):
  lines.append(f'| {r["run"]} | {r["frames"]} | {r["full_frames"]/r["frames"]:.2%} | {r["fps"]:.2f} | {r["all_ui_ms"]["mean"]:.2f} | {r["battery_temp_before"]:.1f} / {r["battery_temp_after"]:.1f} |')
 lines+=['','## 来源','',f'原始目录：`{root}`。原始frames.csv、ipc.csv、memory.csv、metadata.json、raw.log和trial-summary.csv未修改。机器可读复算结果与逐轮核对项见本目录analysis.json。']
 (out/'性能测试分析.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
 print(json.dumps({'output':str(out),'trials':len(runs),'frames':result['frames'],'audit_mismatches':mismatches,'groups':[{'label':g['label'],'fps':g['fps_mean'],'mean_ms':g['all_ui_ms']['mean'],'p95_ms':g['all_ui_ms']['p95']} for g in aggregate]},ensure_ascii=False,indent=2))
 if mismatches: raise SystemExit(2)

if __name__=='__main__': main()

