import json
import os
import stat
import subprocess
import tempfile
import unittest
import threading
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from exam_bench.common import tree_manifest
from tools.community_results import operator, validate_bundle, export_public, make_pr, write, command, long_path, remove_copy
from tools.serve_result_site import StaticHandler


def fixture(root, name='demo-test'):
    f = root / 'community/results' / name
    (f / 'src').mkdir(parents=True)
    (f / 'src/Configuration.xml').write_text('<Configuration/>')
    (f / 'solution.dt').write_bytes(b'fixture, not a platform DT')
    (f / 'README.txt').write_text('test fixture')
    for file in ('binding.json', 'assessment.json', 'grading-implementation.json'):
        write(f / file, {})
    write(f / 'measurement.json', {'operator': {'name': 'Test author', 'github': 'tester'},
          'environment': {'capture_timing': 'before_run', 'hardware': {'cpu': 'Test CPU'}, 'os': {'system': 'TestOS'}}})
    write(f / 'run.json', {'model': 'gpt-test'})
    write(f / 'evaluation.json', {'run_id': name, 'score': None, 'score_upper_bound': '0.5'})
    write(f / 'manifest.json', {'schema_version': 1, 'submission_id': name, 'run_id': name,
          'verification': 'contributor_reported', 'files': tree_manifest(f)})
    return f


class CommunityBundle(unittest.TestCase):
    def test_modified_evaluation_blocks_export_before_1c(self):
        from tools.community_results import _prepare_bundle
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ):
            root = Path(td)
            job = root / '.local/demo/jobs/demo-test'
            write(root / '.local/demo/config.json', {'machine_config': 'machine.json'})
            write(job / 'evaluation.json', {'run_id': 'demo-test'})
            write(job / 'status.json', {'evaluation_sha256': 'wrong'})
            with self.assertRaisesRegex(ValueError, 'Evaluation changed'):
                _prepare_bundle('demo-test', root)

    def test_new_bundle_needs_no_extra_attachments(self):
        with tempfile.TemporaryDirectory() as td:
            folder = fixture(Path(td))
            data = validate_bundle(folder)
            write(folder / 'extra.json', {})
            files = tree_manifest(folder)
            files.pop('manifest.json')
            write(folder / 'manifest.json', dict(data, files=files))
            with self.assertRaisesRegex(ValueError, 'Unsupported artifact'):
                validate_bundle(folder)

    def test_pr_is_one_new_submission_or_code_only(self):
        from tools import validate_community_pr as pr
        with tempfile.TemporaryDirectory() as td, patch.object(pr,'ROOT',Path(td)):
            def git(*args):
                return subprocess.check_output(['git',*args],cwd=td).decode().strip()
            def commit():
                git('add','.')
                git('-c','user.name=Fixture','-c','user.email=fixture@example.org','commit','-qm','fixture')
                return git('rev-parse','HEAD')
            git('init','-q')
            old=fixture(Path(td),'original')
            base=commit()
            (Path(td)/'code').write_text('ok')
            commit()
            pr.check(base)
            fixture(Path(td),'first')
            commit()
            pr.check(base)
            fixture(Path(td),'second')
            last=commit()
            with self.assertRaises(ValueError):pr.check(base)
            (old/'extra').write_text('new')
            commit()
            with self.assertRaises(ValueError):pr.check(last)

    def test_requires_complete_immutable_bundle(self):
        with tempfile.TemporaryDirectory() as td:
            f = fixture(Path(td))
            validate_bundle(f)
            (f / 'solution.dt').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'checksum'):
                validate_bundle(f)

    def test_missing_dt_cannot_be_hidden_by_rehashing(self):
        with tempfile.TemporaryDirectory() as td:
            f = fixture(Path(td))
            (f / 'solution.dt').unlink()
            m = json.loads((f / 'manifest.json').read_text())
            m['files'].pop('solution.dt')
            write(f / 'manifest.json', m)
            with self.assertRaisesRegex(ValueError, 'missing'):
                validate_bundle(f)

    def test_private_files_not_permitted_even_with_valid_hash(self):
        with tempfile.TemporaryDirectory() as td:
            f = fixture(Path(td))
            (f / 'auth.json').write_text('{"secret":"fixture"}')
            m = json.loads((f / 'manifest.json').read_text())
            m['files'] = tree_manifest(f); m['files'].pop('manifest.json')
            write(f / 'manifest.json', m)
            with self.assertRaisesRegex(ValueError, 'Unsupported artifact'):
                validate_bundle(f)

    def test_export_retains_upper_bound_and_attribution(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); fixture(root)
            export_public(root, root / 'dist')
            d = json.loads((root / 'dist/community.json').read_text())['results'][0]
            self.assertIsNone(d['result']['score'])
            self.assertEqual(d['result']['score_upper_bound'], '0.5')
            self.assertEqual(d['measurement']['operator']['github'], 'tester')
            self.assertTrue((root / 'dist' / d['download']).is_file())

    def test_result_of_an_earlier_grader_is_published_marked_for_regrade(self):
        from exam_bench.common import grading_fingerprint
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); f = fixture(root)
            old = dict(grading_fingerprint(), **{'grader.py': '0' * 64})
            write(f / 'grading-implementation.json', old); write(f / 'run.json', {'model': 'gpt-test', 'original_submission_valid': False})
            m = json.loads((f / 'manifest.json').read_text()); m['files'] = tree_manifest(f); m['files'].pop('manifest.json')
            write(f / 'manifest.json', m)
            export_public(root, root / 'dist')
            reasons = json.loads((root / 'dist/community.json').read_text())['results'][0]['regrade_required']
            self.assertEqual(reasons, [{'id': 'grader_changed', 'files': ['grader.py']}, {'id': 'original_submission_refused'}])

    def test_result_of_the_current_grader_needs_no_regrade(self):
        from exam_bench.common import grading_fingerprint
        from tools.community_results import regrade_reasons
        with tempfile.TemporaryDirectory() as td:
            f = fixture(Path(td)); write(f / 'grading-implementation.json', grading_fingerprint())
            self.assertEqual(regrade_reasons(f), [])

    def test_only_the_attested_telemetry_change_is_compatible(self):
        from exam_bench.common import grading_fingerprint
        from test_grading_compatibility import OLD, NEW
        from tools.community_results import regrade_reasons
        with tempfile.TemporaryDirectory() as td:
            f = fixture(Path(td))
            # The telemetry exception covers only this historical pair. The current delivery code has changed.
            live = grading_fingerprint()
            current = {**live, 'claude.py': NEW}
            previous = {**current, 'claude.py': OLD}
            write(f / 'grading-implementation.json', previous)
            self.assertEqual(regrade_reasons(f, current), [])
            self.assertEqual(regrade_reasons(f, live), [{'id':'grader_changed','files':['claude.py']}])
            self.assertEqual(regrade_reasons(f, {**current, 'grader.py': 'changed'}),
                             [{'id': 'grader_changed', 'files': ['grader.py']}])

    def test_unclamped_negative_bound_is_not_rewritten(self):
        with tempfile.TemporaryDirectory() as td:
            f = fixture(Path(td))
            result = json.loads((f / 'evaluation.json').read_text()); result['score_upper_bound'] = '-2.0'
            write(f / 'evaluation.json', result)
            m = json.loads((f / 'manifest.json').read_text()); m['files'] = tree_manifest(f); m['files'].pop('manifest.json')
            write(f / 'manifest.json', m)
            validate_bundle(f)

    def test_pr_retry_returns_existing_without_pushing(self):
        for state in ('open', 'closed'):
            with self.subTest(state=state), tempfile.TemporaryDirectory() as td:
                root = Path(td); f = fixture(root)
                dest = root / '.local/community/prepared/demo-test'; dest.parent.mkdir(parents=True)
                f.rename(dest)
                url = 'https://github.com/zeegin/1c-agent-exam-benchmark/pull/123'
                response = json.dumps([{'html_url': url, 'state': state,
                    'head': {'ref': 'result/demo-test', 'user': {'login': 'tester'}}}])
                with patch('tools.community_results.executable', side_effect=lambda x: x), patch('tools.community_results.command', side_effect=['tester', response]) as cmd:
                    self.assertEqual(make_pr('demo-test', root), url)
                    self.assertEqual(cmd.call_count, 2)
                    self.assertIn('head=tester:result/demo-test', cmd.call_args_list[1].args[0])

    def test_pr_does_not_reuse_another_authors_branch(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); f = fixture(root)
            dest = root / '.local/community/prepared/demo-test'; dest.parent.mkdir(parents=True)
            f.rename(dest)
            foreign = json.dumps([{'html_url': 'https://github.com/zeegin/1c-agent-exam-benchmark/pull/123',
                'head': {'ref': 'result/demo-test', 'user': {'login': 'other-author'}}}])
            with patch('tools.community_results.executable', side_effect=lambda x: x), \
                 patch('tools.community_results.command', side_effect=['tester', foreign]) as cmd:
                with self.assertRaisesRegex(ValueError, 'unexpected pull requests'):
                    make_pr('demo-test', root)
                self.assertEqual(cmd.call_count, 2)

    def test_pr_pushes_only_bundle_in_separate_checkout(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); f = fixture(root)
            dest = root / '.local/community/prepared/demo-test'; dest.parent.mkdir(parents=True)
            f.rename(dest)
            url = 'https://github.com/zeegin/1c-agent-exam-benchmark/pull/123'
            outputs = ['tester', '[]', '', 'https', '', 'main', '', '', '', '', '', '', url]
            with patch('tools.community_results.executable', side_effect=lambda x:x), patch('tools.community_results.command', side_effect=outputs) as cmd:
                self.assertEqual(make_pr('demo-test', root), url)
                calls = [c.args for c in cmd.call_args_list]
                fork = next(c[0] for c in calls if c[0][1:3] == ['repo', 'fork'])
                self.assertIn('--clone=false', fork)
                self.assertFalse(any(arg.startswith('--remote') for arg in fork))
                clone = next(c[0] for c in calls if 'clone' in c[0])
                self.assertEqual(clone[0], 'git')
                self.assertLess(clone.index('-c'), clone.index('clone'))
                self.assertNotIn('-c', clone[clone.index('clone') + 1:])
                add = next(c for c in calls if 'add' in c[0])
                self.assertEqual(add[0][-4:], ['add', '-f', '--', 'community/results/demo-test'])
                self.assertEqual(add[1], root / '.local/community/checkouts/demo-test')
                self.assertTrue((add[1] / 'community/results/demo-test/solution.dt').is_file())

    def test_pr_copies_long_read_only_sources_and_replaces_an_earlier_copy(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); f = fixture(root)
            # About 250 characters in the prepared bundle, beyond the usual Win32 limit once nested in the checkout
            room, names = 250 - len(str(root / '.local/community/prepared/demo-test/src/Ext/Form.bin')), []
            while room > 1:
                names.append('Ф' * min(40, room - 1)); room -= len(names[-1]) + 1
            deep = f.joinpath('src', *names, 'Ext/Form.bin')
            deep.parent.mkdir(parents=True); deep.write_bytes(b'form')
            m = json.loads((f / 'manifest.json').read_text()); m['files'] = tree_manifest(f); m['files'].pop('manifest.json')
            write(f / 'manifest.json', m)
            dest = root / '.local/community/prepared/demo-test'; dest.parent.mkdir(parents=True)
            f.rename(dest)
            sources = [p for p in dest.rglob('*') if p.is_file() and 'src' in p.parts]
            for p in sources:
                p.chmod(0o444)
            checkout = root / '.local/community/checkouts/demo-test'
            copied = checkout / 'community/results/demo-test'
            self.assertGreater(len(str(copied / deep.relative_to(f))), 260)
            url = 'https://github.com/zeegin/1c-agent-exam-benchmark/pull/123'
            def run(args, cwd=root):
                return {('api', 'user'): 'tester', ('api', '--method'): '[]', ('repo', 'view'): 'main', ('pr', 'create'): url}.get(tuple(args[1:3]), '')
            try:
                with patch('tools.community_results.executable', side_effect=lambda x: x), \
                     patch('tools.community_results.command', side_effect=run):
                    for attempt in range(2):  # the second one finds the first copy, read-only files included
                        if attempt:
                            (copied / 'src/Configuration.xml').chmod(0o444)
                        self.assertEqual(make_pr('demo-test', root), url)
                        with open(long_path(copied / deep.relative_to(f)), 'rb') as actual:
                            self.assertEqual(actual.read(), b'form')
                validate_bundle(dest)  # the prepared bundle is unchanged, and still read-only
                self.assertTrue(all(not p.stat().st_mode & stat.S_IWUSR for p in sources))
            finally:
                # TemporaryDirectory uses ordinary Win32 paths and cannot remove this deliberately long tree.
                if checkout.exists():
                    remove_copy(checkout, root / '.local/community')
                for p in sources:
                    p.chmod(0o644)

    def test_a_copy_outside_the_checkout_is_never_removed(self):
        from tools.community_results import remove_copy
        with tempfile.TemporaryDirectory() as td:
            outside = Path(td) / 'outside'; outside.mkdir(); (outside / 'keep.txt').write_text('x')
            with self.assertRaises(ValueError):
                remove_copy(outside, Path(td) / 'checkout')
            self.assertTrue((outside / 'keep.txt').is_file())

    def test_command_failure_names_stage_and_cause_without_stderr(self):
        failed = subprocess.CompletedProcess([], 128, '', 'fatal: unable to access: Could not resolve host; token=secret')
        with patch('tools.community_results.subprocess.run', return_value=failed):
            with self.assertRaises(ValueError) as error:
                command(['/usr/bin/git', '-c', 'core.longpaths=true', 'fetch', 'origin', 'result/x'])
        self.assertIn('git fetch origin', str(error.exception))
        self.assertIn('нет доступа к сети', str(error.exception))
        self.assertNotIn('secret', str(error.exception))

    def test_pr_clone_preserves_github_cli_transport(self):
        for protocol, expected in (('ssh', 'git@github.com:tester/1c-agent-exam-benchmark.git'),
                                   ('https', 'https://github.com/tester/1c-agent-exam-benchmark.git')):
            with self.subTest(protocol=protocol), tempfile.TemporaryDirectory() as td:
                root = Path(td); f = fixture(root)
                dest = root / '.local/community/prepared/demo-test'; dest.parent.mkdir(parents=True)
                f.rename(dest)
                url = 'https://github.com/zeegin/1c-agent-exam-benchmark/pull/123'
                def run(args, cwd=root):
                    if args[1:3] == ['api', 'user']: return 'tester'
                    if args[1:3] == ['api', '--method']: return '[]'
                    if args[1:3] == ['config', 'get']: return protocol
                    if args[1:3] == ['repo', 'view']: return 'main'
                    if args[1:3] == ['pr', 'create']: return url
                    return ''
                with patch('tools.community_results.executable', side_effect=lambda x:x), patch('tools.community_results.command', side_effect=run) as cmd:
                    self.assertEqual(make_pr('demo-test', root), url)
                    clone = next(c.args[0] for c in cmd.call_args_list if 'clone' in c.args[0])
                    self.assertIn(expected, clone)

    def test_operator_is_explicit_and_login_is_not_a_command(self):
        for data in ({'name': ''}, {'name': 'A', 'github': 'https://github.com/x'}, {'name': 'A', 'github': '--help'}, {'name': 'a\nb'}):
            with self.assertRaises(ValueError): operator(data)


class CommunityHTTP(unittest.TestCase):
    def test_csrf_and_origin_checked_before_any_worker_starts(self):
        handler = type('CommunityTestHandler', (StaticHandler,), {'controller': None, 'community_token': 'test-csrf', 'log_message': lambda *a: None})
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            url = f'http://127.0.0.1:{server.server_port}/api/community/prepare'
            for headers in ({}, {'X-Demo-Token': 'test-csrf', 'Origin': 'https://unrelated.example'}):
                req = urllib.request.Request(url, data=b'{"id":"demo-test"}', headers={'Content-Type':'application/json', **headers})
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(req)
                self.assertEqual(error.exception.code, 403)
            with patch('tools.community_service.start', return_value={'started': True}) as start:
                req = urllib.request.Request(url, data=b'{"id":"demo-test"}', headers={'Content-Type':'application/json', 'X-Demo-Token': 'test-csrf'})
                with urllib.request.urlopen(req) as response: self.assertEqual(response.status, 202)
                start.assert_called_once()
        finally:
            server.shutdown(); server.server_close(); thread.join()


if __name__ == '__main__':
    unittest.main()
