import unittest
from analyze_backpressure import session_issues

class QueueAuditTest(unittest.TestCase):
    def records(self):
        return [{'run':f'{p}-r{n}-a1','policy':p,'apk_sha256':'abc','input_sizes':[(450,640)]} for p in ('latest','fifo16') for n in (1,2,3)]
    def test_repeated_attempt_cannot_replace_missing_trial(self):
        rows=self.records();rows[2]['run']='latest-r2-a2'
        self.assertTrue(session_issues(rows,('latest','fifo16'),True))
    def test_version_and_input_changes_cannot_pass_comparison(self):
        rows=self.records();self.assertEqual([],session_issues(rows,('latest','fifo16'),True))
        rows[-1]['apk_sha256']='def';rows[-1]['input_sizes']=[(640,450)]
        issues=str(session_issues(rows,('latest','fifo16'),True))
        self.assertIn('mixed_installed_apk',issues);self.assertIn('mixed_input_size',issues)
if __name__=='__main__':unittest.main()
