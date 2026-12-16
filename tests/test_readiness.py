import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from types import SimpleNamespace
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from tools import readiness
from tools.serve_result_site import StaticHandler

ROOT = Path(__file__).resolve().parents[1]


def stand(td):
    root = Path(td)
    shutil.copytree(ROOT / readiness.STARTER, root / readiness.STARTER)
    return root


class Readiness(unittest.TestCase):
    @unittest.skipIf(os.name == 'nt', 'Uses macOS paths')
    def test_discovers_chatgpt_codex_and_prefers_newer_version(self):
        old = '/opt/test/codex'
        app = '/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex'
        versions = {old: (0, 150, 1, None), app: (0, 164, 0, 'alpha.11.1')}
        with patch('tools.installers.npm_codex', return_value=[]), \
             patch('shutil.which', side_effect=lambda name: old if name == 'codex' else None), \
             patch.object(Path, 'is_file', lambda p: str(p) in versions), \
             patch.object(Path, 'resolve', lambda p: p), \
             patch.object(readiness, 'codex_version', side_effect=lambda p: versions.get(str(p))), \
             patch.object(readiness.sys, 'platform', 'darwin'):
            self.assertEqual(readiness.discover_codex(), [app, old])

    def test_codex_version_preference_and_explicit_selection(self):
        self.assertGreater(readiness._version_order((0, 164, 0, 'alpha.11.1')),
                           readiness._version_order((0, 150, 1, None)))
        self.assertGreater(readiness._version_order((0, 164, 0, None)),
                           readiness._version_order((0, 164, 0, 'alpha.11.1')))
        with tempfile.TemporaryDirectory() as td, \
             patch.object(readiness, 'discover_platforms', return_value=[]), \
             patch.object(readiness, 'discover_codex', return_value=['/new/codex', '/old/codex']), \
             patch.object(readiness, 'isolation_mode', return_value=('macos', True)), \
             patch('tools.installers.find', return_value=None):
            root = Path(td)
            self.assertEqual(readiness.selection(root)['codex'], '/new/codex')
            readiness.write(root / '.local/community/settings.json', {'codex': '/old/codex'})
            self.assertEqual(readiness.selection(root)['codex'], '/old/codex')
            readiness.write(root / '.local/community/settings.json', {'codex': '/missing/codex'})
            self.assertEqual(readiness.selection(root)['codex'], '/new/codex')

    def test_version_cache_refreshes_when_binary_changes(self):
        with tempfile.TemporaryDirectory() as td:
            binary = Path(td) / 'codex'
            binary.write_text('one')
            responses = [SimpleNamespace(stdout='codex-cli 0.150.1\n'),
                         SimpleNamespace(stdout='codex-cli 0.164.0-alpha.11.1\n')]
            with patch.object(readiness.subprocess, 'run', side_effect=responses) as run:
                self.assertEqual(readiness.codex_version(binary), (0, 150, 1, None))
                self.assertEqual(readiness.codex_version(binary), (0, 150, 1, None))
                self.assertEqual(run.call_count, 1)
                binary.write_text('updated-binary')
                self.assertEqual(readiness.codex_version(binary), (0, 164, 0, 'alpha.11.1'))
                self.assertEqual(run.call_count, 2)

    def test_agent_step_exposes_versions_without_claiming_unknown_version(self):
        pick = {'agent': 'codex', 'codex': '/new/codex', 'codex_candidates': ['/new/codex', '/unknown/codex']}
        versions = {'/new/codex': (0, 164, 0, 'alpha.11.1'), '/unknown/codex': None}
        with patch.object(readiness, 'codex_version', side_effect=lambda p: versions[p]), \
             patch.object(readiness, 'codex_logged_in', return_value=True):
            step = readiness.agent_step(ROOT, pick, None, None)
        self.assertEqual(step['codex_selected'], '/new/codex')
        self.assertIn('0.164.0-alpha.11.1', step['codex_options'][0]['label'])
        self.assertIn('версия не определена', step['codex_options'][1]['label'])

    @unittest.skipUnless(shutil.which('node'), 'Node.js is needed for wizard version selection tests')
    def test_harness_version_choices(self):
        result = subprocess.run(['node', '--test', 'tests/test_harness_versions.mjs'],
                                cwd=ROOT, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_steps_in_order_and_not_ready_without_calibration(self):
        with tempfile.TemporaryDirectory() as td:
            root = stand(td)
            state = readiness.snapshot(root)
            self.assertEqual([s['id'] for s in state['steps']],
                             ['github', 'platform', 'protection', 'agent', 'isolation', 'starter', 'calibration', 'harnesses'])
            self.assertFalse(state['ready'])
            self.assertEqual(next(s for s in state['steps'] if s['id'] == 'starter')['state'], 'ok')
            self.assertIn(next(s for s in state['steps'] if s['id'] == 'calibration')['state'], ('missing', 'blocked'))

    def test_only_discovered_programs_can_be_selected(self):
        with tempfile.TemporaryDirectory() as td:
            root = stand(td)
            with self.assertRaises(ValueError):
                readiness.act('select', {'platform': '/tmp/not-1cv8'}, root)
            with self.assertRaises(ValueError):
                readiness.act('select', {'path': '/bin/sh'}, root)
            self.assertFalse((root / '.local/community/settings.json').exists())

    def test_harness_cannot_be_prepared_without_starter_or_package(self):
        with tempfile.TemporaryDirectory() as td:
            root = stand(td)
            items = next(s for s in readiness.snapshot(root)['steps'] if s['id'] == 'harnesses')['items']
            self.assertTrue(items and all(h['action'] is None for h in items))
            with patch('tools.community_service.start') as start:
                for data in ({'id': items[0]['id']}, {'id': 'missing'}):
                    with self.assertRaises(ValueError):
                        readiness.act('prepare-harness', data, root)
                start.assert_not_called()

    def test_interrupted_harness_preparation_is_offered_again(self):
        from tools import prepare_native_harnesses as prepare
        name, doc = next(iter(prepare.catalogue().items()))
        with tempfile.TemporaryDirectory() as td, patch.object(prepare, 'target', return_value=next(iter(doc['targets']))):
            base = Path(td) / '.local/harnesses' / name
            (base / 'package').mkdir(parents=True)  # left by a download that timed out
            item = next(h for h in readiness.harness_steps(Path(td), {}, True) if h['id'] == name)
            self.assertEqual((item['state'], item['action']['id']), ('absent', 'prepare-harness'))
            (base / 'package-manifest.json').write_text('{}')  # an installation of the earlier format
            item = next(h for h in readiness.harness_steps(Path(td), {}, True) if h['id'] == name)
            self.assertEqual((item['state'], item['action']), ('failed', None))

    def test_toolkit_failure_shows_only_recognised_cause_from_latest_session(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            reason = '1C MCP Toolkit did not start: signal None'
            (folder / 'probe-1').mkdir()
            (folder / 'probe-1/mcp-toolkit.platform.log').write_text(
                'Не найдена лицензия. PRIVATE', encoding='utf-8-sig')
            self.assertEqual(readiness.toolkit_failure(folder, reason),
                             'для отдельного сеанса 1С не найдена лицензия')
            (folder / 'probe-2').mkdir()
            self.assertNotIn('лицензия', readiness.toolkit_failure(folder, reason))
            self.assertEqual(readiness.toolkit_failure(folder, 'other'), 'other')

    def test_models_are_offered_per_agent_from_the_shipped_list(self):
        for model in ('gpt-6.3-astra', 'gpt-6.2-astra', 'gpt-6.2-sol'):
            self.assertTrue(readiness.model_allowed('codex', model))
        self.assertTrue(readiness.model_allowed('claude', 'claude-fable-5-2'))
        self.assertTrue(readiness.model_allowed('codex', readiness.agents()['codex']['default_model']))
        self.assertIn({'id': 'gpt-6.1-terra', 'label': 'GPT-6.1 Terra'}, readiness.agents()['codex']['models'])
        self.assertTrue(readiness.model_allowed('codex', 'gpt-6.1-terra'))
        self.assertTrue(readiness.model_allowed('claude', 'claude-opus-5-5'))
        self.assertFalse(readiness.model_allowed('codex', 'claude-opus-5-5'))
        self.assertFalse(readiness.model_allowed('codex', '--dangerously-bypass'))
        for agent in readiness.agents().values():
            self.assertIn(agent['default_model'], [m['id'] for m in agent['models']])

    @unittest.skipIf(os.name == 'nt', 'Builds POSIX paths; Windows cannot instantiate PosixPath')
    def test_version_comes_from_path_and_exam_platform_is_preferred(self):
        found = [Path('/opt/1cv8/8.5.4.1878/1cv8'), Path('/opt/1cv8/8.3.27.2074/1cv8')]
        with patch.object(Path, 'glob', lambda self, pattern: found if pattern == '*/1cv8' else []), \
             patch.object(Path, 'is_file', lambda self: True), patch.object(Path, 'resolve', lambda self: self), \
             patch('shutil.which', return_value=None), patch('os.name', 'posix'):
            result = readiness.discover_platforms()
        self.assertEqual([c['version'] for c in result], ['8.3.27.2074', '8.5.4.1878'])


class ReadinessHTTP(unittest.TestCase):
    def test_actions_need_token_and_local_origin(self):
        handler = type('ReadinessTestHandler', (StaticHandler,), {'controller': None, 'community_token': 'test-csrf', 'log_message': lambda *a: None})
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f'http://127.0.0.1:{server.server_port}/api/readiness/calibrate'
            with patch('tools.readiness.act') as act:
                for headers in ({}, {'X-Demo-Token': 'test-csrf', 'Origin': 'https://unrelated.example'}):
                    request = urllib.request.Request(url, data=b'{}', headers={'Content-Type': 'application/json', **headers})
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        urllib.request.urlopen(request)
                    self.assertEqual(error.exception.code, 403)
                act.assert_not_called()
                act.return_value = {'started': True}
                request = urllib.request.Request(url, data=b'{}', headers={'Content-Type': 'application/json', 'X-Demo-Token': 'test-csrf'})
                self.assertEqual(json.load(urllib.request.urlopen(request)), {'started': True})
                act.assert_called_once()
        finally:
            server.shutdown(); server.server_close()



class ParticipantStand(unittest.TestCase):
    def test_site_starts_without_an_owner_baseline(self):
        from tools.serve_result_site import watch_signature
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for name in ('site', 'tasks', 'rules', 'starters', 'docs'):
                shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns('dist', '.dist-staging', '*.dt'))
            readiness.write(root / '.local/demo/config.json', {'baseline_evaluation': '.local/community/no-baseline.json'})
            watch_signature(root, catalogue_only=True)

class ClientCompatibility(unittest.TestCase):
    def test_selected_client_cannot_bypass_start_guard(self):
        for agent in ('codex', 'claude'):
            with patch.object(readiness, 'selection', return_value={'agent':agent,agent:'/test/client'}), \
                    patch.object(readiness, 'client_issue', return_value='Обновите клиент'):
                with self.assertRaisesRegex(ValueError,'Обновите'):
                    readiness.agent_client()

    def test_claude_warning_on_selected_model_in_wizard_and_direct_start(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from exam_bench.cli import checked_start
        model = readiness.agents()['claude']['models'][1]['id']
        with tempfile.TemporaryDirectory() as td, patch.object(readiness, 'client_capabilities', return_value=(None, None)):
            token = Path(td) / readiness.CLAUDE_TOKEN
            token.parent.mkdir(parents=True)
            token.touch()
            step = readiness.agent_step(Path(td), {'agent': 'claude', 'claude': __file__}, None, None)
            self.assertEqual(step['state'], 'ok')
            warning = next(m for m in step['models'] if m['id'] == model)['warning']
            self.assertIn(model, warning)
            self.assertIn('не подтверждена', warning)
            stream = StringIO()
            with redirect_stderr(stream):
                start = checked_start({'client': 'claude', 'model': model}, __file__)
            self.assertIn(warning, stream.getvalue())
            self.assertEqual(start.__module__, 'exam_bench.claude')

    def test_selected_codex_model_and_effort_checked_before_start(self):
        from exam_bench.cli import checked_start
        models = readiness.agents()['codex']['models']
        supported = models[1]['id']
        with patch.object(readiness, 'client_capabilities', return_value=(None, {supported: {'medium'}})), \
                patch.object(readiness, 'codex_logged_in', return_value=True):
            step = readiness.agent_step(ROOT, {'agent': 'codex', 'codex': __file__}, None, None)
            self.assertEqual(step['state'], 'ok')
            self.assertTrue(step['models'][0]['issue'])
            self.assertIsNone(step['models'][1]['issue'])
            self.assertEqual(checked_start({'model': supported}, __file__).__module__, 'exam_bench.codex')
            for plan in [{'model': models[0]['id']}, {'model': supported, 'reasoning_effort': 'high'}]:
                with self.assertRaisesRegex(SystemExit, 'Обновите'):
                    checked_start(plan, __file__)

    def test_check_actual_flags_versions_and_bundled_models(self):
        from exam_bench.codex import FEATURES
        for agent, version in (('codex','codex-cli 0.177.4'),('claude','2.1.290 (Claude Code)')):
            model=readiness.agents()[agent]['default_model']
            output={'--version':version,'--help':' '.join(readiness.REQUIRED_FLAGS[agent]),
                    'features list':'\n'.join(f+' stable false' for f in FEATURES),
                    'debug models --bundled':json.dumps({'models':[{'slug':model,'supported_reasoning_levels':[{'effort':'medium'}]}]})}
            def check(args,**kwargs):
                return SimpleNamespace(stdout=output['--help' if '--help' in args else ' '.join(args[1:])])
            with patch.object(readiness.subprocess,'run',side_effect=check):
                def issue():
                    readiness.client_capabilities.cache_clear()
                    return readiness.client_issue(agent,__file__,model)
                self.assertIsNone(issue())
                if agent=='codex':
                    output['debug models --bundled']='{"models":[]}'
                    self.assertIn(model,issue())
                output['--help']='--model'
                self.assertIn('параметр',issue())
                output['--version']='unknown'
                self.assertIn('верси',issue())
                self.assertIn('claude update' if agent == 'claude' else 'npm install -g @openai/codex', issue())


if __name__ == '__main__':
    unittest.main()
