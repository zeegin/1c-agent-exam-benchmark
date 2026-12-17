import os
import tempfile
from unittest.mock import patch
import unittest
from pathlib import Path

from exam_bench.common import tree_manifest, write_json
from tools import readiness
from tools.prepare_native_harnesses import catalogue, target


class StarterExport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_setup_only_restores_and_exports_the_starter(self):
        from tools.community_setup import setup
        from tools.demo_runner import prerequisites
        from tools.readiness import STARTER
        from exam_bench.common import digest
        folder = self.root / STARTER
        folder.mkdir(parents=True)
        dt = folder / 'new_carcass_8_3_25_1445.dt'
        dt.write_bytes(b'dt')
        binary = str(Path(__file__).resolve())
        request = dict(platform=binary, version='8.3.27.2074', isolation='dedicated-host')
        pick = dict(platform=dict(path=binary, version=request['version']), isolation=request['isolation'])

        def export(ib, dest):
            dest.mkdir()
            (dest / 'Configuration.xml').write_bytes(b'<Configuration/>')

        with patch.dict(os.environ), patch('exam_bench.platform.OneC') as adapter, \
                patch('exam_bench.runtime.require_execution_mode'), \
                patch('exam_bench.grader.grade', side_effect=AssertionError('unexpected grading')):
            adapter.return_value.export.side_effect = export
            setup(request, self.root)
            self.assertEqual([call[0] for call in adapter.return_value.method_calls], ['restore', 'export'])
            cfg = prerequisites(self.root)
            self.assertEqual(cfg['starter_dt_sha256'], digest(dt))
            self.assertTrue(readiness.starter_ready(self.root, pick))
            self.assertFalse(readiness.starter_ready(self.root, dict(pick, isolation='bubblewrap')))
            dt.write_bytes(b'changed')
            self.assertFalse(readiness.starter_ready(self.root, pick))
            with self.assertRaisesRegex(ValueError, 'Starter DT changed'):
                prerequisites(self.root)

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
