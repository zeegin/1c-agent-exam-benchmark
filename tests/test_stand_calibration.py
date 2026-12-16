import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from exam_bench import grader
from exam_bench.common import digest, grading_fingerprint, runtime_fingerprint, tree_manifest, write_json
from tools import readiness, stand_calibration as stand
from tools.prepare_native_harnesses import catalogue, target


class StandCalibration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / '.local/calibration/full-test/evidence'
        self.folder.mkdir(parents=True)
        self.status = self.folder.parent / 'status.json'
        self.running = dict(started_at='2026-12-16', state='running', calibration_pid=os.getpid())
        write_json(self.status, self.running)

    def test_external_run_updates_during_first_grade_and_blocks_second_setup(self):
        self.assertEqual(stand.active(self.root), self.folder)
        source = self.folder / 'one/grade-1' / next(iter(grader.CASES))
        source.mkdir(parents=True)
        write_json(source / 'observations.json', {})
        current = stand.progress(self.folder)
        self.assertEqual(current['value'], 1)
        self.assertIn('1 из 8', current['title'])
        with patch.object(readiness, 'snapshot', return_value={'calibration_progress': current}):
            with self.assertRaisesRegex(ValueError, 'Уже идёт'):
                readiness.act('calibrate', {}, self.root)
        write_json(self.folder / 'progress.json', {'positives': [{}]})
        self.assertEqual(stand.progress(self.folder)['value'], 0)
        self.assertIn('2 из 8', stand.progress(self.folder)['title'])

    def test_mutations_and_controls_are_separate_phases(self):
        write_json(self.folder / 'progress.json', {'positives': [{}] * 8,
                   'negatives': [{'target_verdict': 'fail', 'runtime_observations_available': True}, {}]})
        current = stand.progress(self.folder)
        self.assertEqual((current['value'], current['total']), (2, 65))
        self.assertTrue(current['title'].endswith('1'))
        path = self.folder / 'query-parameter'
        path.mkdir()
        self.assertEqual(stand.progress(self.folder)['value'], 0)
        write_json(path / 'summary.json', {})
        self.assertEqual(stand.progress(self.folder)['value'], 1)

    def test_dead_supervisor_receipt_does_not_block_stand(self):
        with patch.object(stand, 'alive', return_value=False):
            self.assertIsNone(stand.active(self.root))
        write_json(self.status, dict(self.running, state='failed'))
        self.assertIsNone(stand.active(self.root))

    def test_full_report_matches_machine_starter_and_grader_without_rewriting_config(self):
        cfg = {'starter_dt_sha256': 'dt', 'calibration': 'smoke.json'}
        machine = {'platform_version': 'test'}
        report = dict(machine=machine, accepted=True, readonly_sources_verified=True, fingerprint_version=2,
                      implementation_files=grading_fingerprint(), runtime_implementation_files=runtime_fingerprint(),
                      grader_sha256=digest(Path(grader.__file__)))
        write_json(self.root / 'smoke.json', dict(report, mode='smoke'))
        path = self.folder / 'summary.json'
        write_json(path, report)
        verified = dict(self.running, state='verified', accepted=True, machine=machine, starter_sha256='dt',
                        summary_sha256=digest(path))
        write_json(self.status, verified)
        selected, data = stand.resolve(self.root, cfg, machine)
        self.assertEqual(self.root / selected['calibration'], path)
        self.assertEqual(data, report)
        self.assertEqual(cfg['calibration'], 'smoke.json')
        for change in ({'machine': {}}, {'starter_sha256': 'other'}, {'summary_sha256': 'other'}, {'accepted': False}):
            write_json(self.status, dict(verified, **change))
            self.assertEqual(stand.resolve(self.root, cfg, machine)[1]['mode'], 'smoke')
        write_json(path, dict(report, implementation_files={}))
        write_json(self.status, dict(verified, summary_sha256=digest(path)))
        self.assertEqual(stand.resolve(self.root, cfg, machine)[1]['mode'], 'smoke')

    def test_starter_integrity_allows_portable_probes_independent_of_grader(self):
        name = 'unica-0.18.0'
        if target() not in catalogue()[name]['targets']:
            self.skipTest('No native package for this platform')
        src = self.root / 'starter'
        src.mkdir()
        xml = src / 'Configuration.xml'
        xml.write_bytes(b'fixture')
        write_json(self.root / 'machine.json', {})
        write_json(self.root / 'manifest.json', tree_manifest(src))
        write_json(self.root / '.local/demo/config.json', {'starter_source': 'starter',
                   'machine_config': 'machine.json', 'starter_source_manifest': 'manifest.json'})

        def action():
            return next(h['action'] for h in readiness.harness_steps(self.root, {}, False) if h['id'] == name)
        self.assertEqual(action()['id'], 'prepare-harness')
        xml.write_bytes(b'changed')
        self.assertIsNone(action())
