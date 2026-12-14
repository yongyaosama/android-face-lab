import unittest
from performance import percentile, parse_frame, parse_ipc, summarize

class RecorderTest(unittest.TestCase):
    def test_sensor_clock_must_be_comparable(self):
        line='I FaceLabFrame: frame=1 request=2 mode=dual threads=2 begin_ns=1000000 ready_ns=3000000 ui_ns=4000000 detection_ms=1 pad_ms=0.2 recognition_ms=-1 live=0.1 allowed=false faces=1 client_pid=10 ai_pid=20 sensor_ns=500000 sensor_age_ms=0.5'
        unknown=parse_frame(line+' sensor_realtime=false')
        self.assertEqual(unknown['sensor_to_ui_ms'],-1)
        self.assertEqual(unknown['sensor_age_ms'],-1)
        valid=parse_frame(line+' sensor_realtime=true')
        self.assertEqual(valid['sensor_to_ui_ms'],3.5)
    def test_policy_mismatch_is_rejected(self):
        frame={'policy':'block4','epoch':1,'mode':'dual','threads':2,'client_pid':10,'ai_pid':20,'allowed':'true','faces':1,'recognition_ms':3,'callback_to_ui_ms':10,'processing_ms':9,'ui_wait_apply_ms':1,'detection_ms':4,'pad_ms':2,'request':1}
        ipc={'client_pid':10,'id':1,'rtt_ms':5,'service_queue_ms':0}
        result=summarize([frame]*25,[ipc],30,'dual',2,False,'latest')
        self.assertIn('wrong_or_mixed_policy',result['quality_issues'])
    def test_empty_log_has_specific_diagnosis(self):
        result=summarize([],[],30,'dual',4)
        self.assertFalse(result['valid_for_controlled_comparison'])
        self.assertEqual(result['quality_issues'],['no_frame_logs'])
    def test_interpolated_percentiles(self):
        self.assertEqual(percentile([1,2,3,4],.5),2.5)
        self.assertAlmostEqual(percentile(list(range(1,101)),.95),95.05)
    def test_frame_clocks_and_skipped_stages(self):
        line='I FaceLabFrame: frame=1 request=2 mode=dual threads=2 begin_ns=1000000 ready_ns=3000000 ui_ns=4000000 detection_ms=1 pad_ms=0.2 recognition_ms=-1 live=0.1 allowed=false faces=1 client_pid=10 ai_pid=20'
        row=parse_frame(line)
        self.assertEqual(row['callback_to_ui_ms'],3)
        result=summarize([row],[],1,smoke=True)
        self.assertEqual(result['recognition_feature_ms']['n'],0)
        self.assertEqual(result['full_pipeline_ratio'],0)
        self.assertIsNone(parse_frame(line.replace('ui_ns=4000000','ui_ns=2000000')))
    def test_ipc_ordering_and_rtt(self):
        line='I FaceLabIPC: id=1 mode=dual client_pid=10 ai_pid=20 ai_tid=30 sent_ns=1000000 service_received_ns=2000000 started_ns=3000000 finished_ns=9000000 client_received_ns=10000000 bytes=1024 threads=2'
        row=parse_ipc(line)
        self.assertEqual(row['rtt_ms'],9)
        self.assertEqual(row['service_queue_ms'],1)
        self.assertIsNone(parse_ipc(line.replace('finished_ns=9000000','finished_ns=11000000')))
    def test_wrong_config_is_not_validated(self):
        frame={'mode':'single','threads':1,'client_pid':10,'ai_pid':10,'allowed':'true','faces':1,'recognition_ms':3,'callback_to_ui_ms':10,'processing_ms':9,'ui_wait_apply_ms':1,'detection_ms':4,'pad_ms':2,'request':1}
        ipc={'client_pid':10,'id':1,'rtt_ms':5,'service_queue_ms':0}
        result=summarize([frame]*25,[ipc],30,'dual',2)
        self.assertFalse(result['valid_for_controlled_comparison'])
        self.assertIn('wrong_or_mixed_mode',result['quality_issues'])
        self.assertIn('wrong_or_mixed_thread_count',result['quality_issues'])

if __name__=='__main__': unittest.main()

