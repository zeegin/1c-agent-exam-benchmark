import json
import os
import tempfile
import unittest
from pathlib import Path

from tests.controls import recordings as replay

SOURCE = Path(os.environ.get('EXAM_RECORDED_TESTS', ''))


class ReplayGuards(unittest.TestCase):
    def test_stored_platform_is_restored_after_replay(self):
        original = replay.grader.OneC, replay.grader.case_workspace, replay.grader.inject
        with replay.stored_platform({}):
            self.assertIsNot(replay.grader.OneC, original[0])
        self.assertEqual((replay.grader.OneC, replay.grader.case_workspace, replay.grader.inject), original)


@unittest.skipUnless(os.environ.get('EXAM_RECORDED_TESTS') and (SOURCE / 'summary.json').is_file(), 'requires recorded test cases')
class ReplayStoredControl(unittest.TestCase):
    def test_current_grader_accepts_positives_and_catches_every_mutant(self):
        summary = json.loads((SOURCE / 'summary.json').read_text())
        with tempfile.TemporaryDirectory() as td:
            for p in summary['positives']:
                g, _ = replay.replay_run(SOURCE, p['grade_ref'], p['variant'], Path(td) / p['variant'] / str(p['repetition']))
                self.assertEqual(g['status'], 'partial_pass')
            for n in summary['negatives']:
                g, _ = replay.replay_run(SOURCE, n['grade_ref'], n['mutation'], Path(td) / n['mutation'])
                self.assertEqual(next(r['verdict'] for r in g['rules'] if r['id'] == n['rule']), 'fail', n['mutation'])


if __name__ == '__main__':
    unittest.main()
