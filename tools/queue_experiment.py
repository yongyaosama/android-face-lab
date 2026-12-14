"""Controlled queue-policy study. No automatic pose, policy, or accuracy claims."""
from datetime import datetime
import argparse,hashlib,json,subprocess,sys,time
from performance import ROOT,Device,capture,write_csv

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--reverse',action='store_true')
    args=parser.parse_args()
    print('固定双进程、检测2线程、同一注册真人；仅比较latest与调试积压基线FIFO16。',flush=True)
    print('每种3次30秒，预热15秒，间隔10秒；FIFO16有180秒保护。不是无限队列。',flush=True)
    input('手机连接、已打开App后按回车：')
    device=Device();device.prepare_interactive()
    root=ROOT/'evidence/queue-control'/datetime.now().strftime('%Y%m%d-%H%M%S');root.mkdir(parents=True)
    configs=[('latest','只取最新帧'),('fifo16','积压基线 FIFO16（调试）')]
    if args.reverse:configs.reverse()
    table=[]
    (root/'protocol.json').write_text(json.dumps({'policies':configs,'mode':'dual','threads':2,'seconds':30,'repeats':3,'warmup_seconds':15,'backlog_safety_limit':16,'backlog_timeout_seconds':180,'input_and_models':'unchanged; no artificial inference sleep','scene':'instructed_registered_live_person_not_independently_verified'},ensure_ascii=False,indent=2),encoding='utf-8')
    for policy,label in configs:
        print('\n手机设为双进程、检测2线程，选择“'+label+'”，返回预览等活体及识别稳定。',flush=True)
        input('准备好后按回车预热15秒：');time.sleep(15)
        for trial in range(1,4):
            attempt=0
            while True:
                attempt+=1
                summary=capture(device,root/f'{policy}-r{trial}-a{attempt}',30,'dual',2,False,policy)
                table.append({'policy':policy,'trial':trial,'attempt':attempt,'valid':summary['valid_for_controlled_comparison'],'frames':summary['sample_count'],'fps':summary['effective_ui_updates_fps'],'issues':'|'.join(summary['quality_issues'])})
                write_csv(root/'trial-summary.csv',table)
                if summary['valid_for_controlled_comparison']:break
                print('如FIFO16已到保护时限或切后台，请重新选择该策略。',flush=True)
                if input('重新设好后回车重测；输入s跳过：').strip().lower()=='s':break
            if trial<3:time.sleep(10)
    print('保存：'+str(root),flush=True)
    print('手机请恢复只取最新帧。',flush=True)
    if sum(r['valid'] for r in table)==6:
        subprocess.run([sys.executable,str(ROOT/'tools/analyze_backpressure.py'),str(root)],check=True)
    else:print('存在跳过或无效记录，不能宣布正式对照完成。',flush=True)
    input('按回车关闭窗口。')
if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('已停止。')
    except Exception as e:print('错误：'+str(e));raise SystemExit(1)
