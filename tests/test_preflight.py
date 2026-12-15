import copy,json,unittest
from pathlib import Path
from exam_bench.preflight import validate_plan
class PlanTest(unittest.TestCase):
    def setUp(self):self.p=json.loads(Path('profiles/codex-probe-plan.json').read_text())
    def test_explicit_model_and_limits(self):self.assertTrue(validate_plan(self.p))
    def test_missing_model(self):
        del self.p['model']
        with self.assertRaisesRegex(ValueError,'model'):validate_plan(self.p)
    def test_bad_time(self):
        self.p['solve_timeout_seconds']=True
        with self.assertRaises(ValueError):validate_plan(self.p)
    def test_no_silent_profile_switch(self):
        self.p['harness']='unica'
        with self.assertRaises(ValueError):validate_plan(self.p)
    def test_exact_supported_unica_version(self):
        self.p['harness']='unica-0.13.0'
        self.assertTrue(validate_plan(self.p))
        self.p['harness']='unica-0.13.0-rc.7'
        with self.assertRaises(ValueError):validate_plan(self.p)

    def test_codex_local_compatibility_and_pinned_probe_are_independent(self):
        from unittest.mock import patch
        from exam_bench.preflight import verify_plan_client
        model = self.p['model']
        with patch('tools.readiness.client_capabilities', return_value=(None, {model: {'medium'}})):
            with self.assertRaisesRegex(ValueError, 'live probe'):
                verify_plan_client(self.p, __file__, {'models_probed': []})
            self.assertIsNone(verify_plan_client(self.p, __file__, {'models_probed': [model]}))
        with patch('tools.readiness.client_capabilities', return_value=(None, {})):
            with self.assertRaisesRegex(ValueError, 'Обновите'):
                verify_plan_client(self.p, __file__, {'models_probed': [model]})

    def test_claude_without_catalogue_does_not_need_a_model_call(self):
        from unittest.mock import patch
        from exam_bench.preflight import verify_plan_client
        from tools.readiness import agents
        plan = dict(self.p, client='claude', model=agents()['claude']['default_model'])
        with patch('tools.readiness.client_capabilities', return_value=(None, None)), \
                patch('exam_bench.preflight.verify_model_probe') as probe:
            self.assertIn('не подтверждена', verify_plan_client(plan, __file__))
            probe.assert_not_called()
            with self.assertRaisesRegex(ValueError, 'Harness'):
                verify_plan_client(dict(plan, harness='unica-0.13.0'), __file__)
            probe.side_effect = ValueError('invalid receipt')
            with self.assertRaisesRegex(ValueError, 'invalid receipt'):
                verify_plan_client(dict(plan, model_probe_ref='invalid'), __file__)
            with self.assertRaisesRegex(ValueError, 'профил'):
                verify_plan_client(dict(plan, model='claude-unknown'), __file__)

    def test_create_claude_plan_checks_flags_and_warns_without_contacting_model(self):
        import sys
        import tempfile
        from io import StringIO
        from types import SimpleNamespace
        from unittest.mock import patch
        from tools import create_run_plan as create, readiness
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'plan.json'
            receipt = Path(td) / 'receipt.json'
            receipt.write_text('{"profile_id":"test", "models_probed":[]}')
            model = readiness.agents()['claude']['default_model']
            argv = ['create_run_plan', '--client', __file__, '--model', model, '--reasoning', 'medium',
                    '--series', 'fast', '--channel', 'subscription', '--run-id', 'test-claude',
                    '--calibration', str(receipt), '--starter-dt', __file__, '--output', str(out)]
            def metadata(cmd, **kwargs):
                self.assertEqual(cmd[0], __file__)
                value = {'--version': '2.1.290 (Claude Code)', '--help': ' '.join(readiness.REQUIRED_FLAGS['claude'])}
                self.assertEqual(len(cmd), 2)
                return SimpleNamespace(stdout=value[cmd[1]])
            readiness.client_capabilities.cache_clear()
            self.addCleanup(readiness.client_capabilities.cache_clear)
            with (patch.object(sys, 'argv', argv), patch.object(sys, 'stderr', new_callable=StringIO) as stderr,
                  patch.object(sys, 'stdout', new_callable=StringIO), patch.object(create, 'require_execution_mode'),
                  patch.object(create, 'verify_calibration'), patch.object(create, 'machine_identity', return_value={}),
                  patch.object(create.subprocess, 'run', side_effect=metadata)):
                create.main()
            plan = json.loads(out.read_text(encoding='utf-8'))
            self.assertEqual((plan['client'], plan['client_version'], plan['model']), ('claude', '2.1.290', model))
            self.assertIn('не подтверждена', stderr.getvalue())

class IntegrationBoundaryTest(unittest.TestCase):
    def test_dependency_change_invalidates_calibration(self):
        from exam_bench.preflight import verify_calibration
        from exam_bench.common import grading_fingerprint,digest
        from exam_bench import grader
        c={'accepted':True,'readonly_sources_verified':True,'grader_sha256':digest(grader.__file__),'implementation_files':grading_fingerprint()}
        verify_calibration(c)
        c['implementation_files']['observer.py']='different'
        with self.assertRaisesRegex(ValueError,'stale'):verify_calibration(c)

    def test_worker_receives_no_private_acceptance_plan(self):
        from exam_bench.codex import public_plan_values
        p={'run_id':'test','model':'gpt-5.6-sol','acceptance_profile':'private-scope',
           'purpose':'grade BU only','grader_sha256':'private-hash',
           'implementation_files':{'grader.py':'private-hash'}}
        self.assertEqual(public_plan_values(p),{'run_id':'test','model':'gpt-5.6-sol'})

    def test_repeated_run_id_reserves_once(self):
        import tempfile
        from exam_bench.codex import prepare
        p=json.loads(Path('profiles/codex-probe-plan.json').read_text())
        with tempfile.TemporaryDirectory() as td:
            run=Path(td)/'already-reserved';run.mkdir()
            with self.assertRaises(FileExistsError):prepare(p,run,Path('/unavailable'),Path('/unavailable'),Path('/unavailable'),Path('/unavailable'))
