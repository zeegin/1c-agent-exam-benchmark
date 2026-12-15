import json
import shutil
import tempfile
import unittest
from pathlib import Path
from exam_bench.gates import starter_origin

ROOT = Path(__file__).parents[1]
STARTER_SRC = ROOT / '.local/environment-verified-v1/src-2'


@unittest.skipUnless(STARTER_SRC.is_dir(), 'starter export required')
class StarterOriginTest(unittest.TestCase):
    def setUp(self):
        self.starter = json.loads((ROOT / 'starters/carcass-8.3.25.1445/starter.json').read_text())

    def test_starter_itself_passes(self):
        self.assertTrue(starter_origin(STARTER_SRC, self.starter)['passed'])

    def test_foreign_configuration_fails_but_removed_objects_are_allowed(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / 'src'; shutil.copytree(STARTER_SRC, src)
            removed = next((src / 'Catalogs').glob('*.xml')); removed.unlink()
            result = starter_origin(src, self.starter)
            self.assertTrue(result['passed'])  # М1.5 allows changing the starter structure
            self.assertEqual(len(result['starter_objects_missing']), 1)
            xml = src / 'Configuration.xml'
            xml.write_text(xml.read_text(encoding='utf-8-sig').replace(self.starter['configuration_uuid'], '00000000-0000-0000-0000-000000000000'), encoding='utf-8')
            self.assertFalse(starter_origin(src, self.starter)['passed'])



class ClientsGate(unittest.TestCase):
    def test_compile_errors_in_client_contexts_fail_the_gate(self):
        from unittest import mock
        from exam_bench import gates
        from exam_bench.platform import CommandError
        with tempfile.TemporaryDirectory() as tmp:
            def failing(self, argv, label, confined=None):
                (Path(tmp) / 'clients/platform/001-check-clients.platform.log').write_text(
                    '﻿{ОбщийМодуль.НаКлиенте.Модуль(2,17)}: Тип не определен (Запрос)\n\tЗапрос = Новый <<?>>Запрос; (Проверка: Тонкий клиент)\n', encoding='utf-8')
                raise CommandError(dict(label=label, status='client_error', exit_code=1, stop_confirmed=True),
                                   Path(tmp) / 'clients/platform/001-check-clients.platform.log')
            with mock.patch.object(gates.OneC, 'command', failing):
                result = gates.clients_gate(Path(tmp) / 'ib', '/bin/true', Path(tmp) / 'clients')
            self.assertEqual(result['status'], 'not_compiled')
            self.assertEqual(result['errors'], ['{ОбщийМодуль.НаКлиенте.Модуль(2,17)}: Тип не определен (Запрос)'])
            with mock.patch.object(gates.OneC, 'command', lambda *a, **k: {'exit_code': 0}):
                self.assertEqual(gates.clients_gate(Path(tmp) / 'ib', '/bin/true', Path(tmp) / 'ok')['status'], 'compiles')

class GateDiagnostics(unittest.TestCase):
    def test_client_timeout_with_an_old_error_cannot_reject_submission(self):
        from unittest.mock import patch
        from exam_bench import gates
        def timeout(args,*rest):
            Path(args[-1]).write_text('{ОбщийМодуль.М.Модуль(2,17)}: Ошибка')
            return dict(status='timeout',exit_code=1,stop_confirmed=True)
        with tempfile.TemporaryDirectory() as td, patch('exam_bench.process.supervise',timeout), \
                patch.object(gates,'starter_for'), patch.object(gates,'starter_origin',return_value={'passed':True}), \
                patch.object(gates,'load_gate',return_value={'status':'loaded'}):
            info,ticket,allowed=gates.check_all(td,{},td,'1cv8',td)
            self.assertFalse(allowed)
            self.assertIsNone(ticket)
            self.assertEqual(info['clients']['status'],'infrastructure_error')
            self.assertEqual(info['demo_data']['status'],'skipped')

    def test_load_requires_completed_command_with_positive_proof(self):
        from unittest.mock import patch
        from exam_bench import gates
        for state, log, expected in [
            ('timeout','Ошибка формата XML','infrastructure_error'),
            ('unconfirmed','Ошибка формата XML','infrastructure_error'),
            ('client_error','Лицензия не обнаружена','infrastructure_error'),
            ('client_error','Неизвестный отказ','infrastructure_error'),
            ('client_error','Ошибка формата XML: Configuration.xml','not_loadable'),
            ('unavailable','','infrastructure_error')]:
            def run(args,*rest):
                if state=='unavailable': raise OSError('cannot start')
                Path(args[-1]).write_text(log)
                return dict(status=state,exit_code=1,stop_confirmed=state!='unconfirmed')
            with self.subTest(state=state,log=log), tempfile.TemporaryDirectory() as td, patch.object(gates.OneC,'restore'), patch('exam_bench.process.supervise',run):
                self.assertEqual(gates.load_gate(td,td,'1cv8',td)['status'],expected)

    def test_demo_shared_document_is_not_proof_of_section_coverage(self):
        from exam_bench.gates import demo_sections
        binding={'objects':{'receipt':'Document.In','manual':'Document.Manual'},
                 'ou':{'objects':{'receipt':'Document.In','assembly':'Document.Make'}},
                 'pr':{'objects':{'accrual':'Document.Pay'}}}
        self.assertEqual(demo_sections(binding,{'In':1,'Pay':2}), {'BU':'shared_only','OU':'shared_only','PR':'present'})
        self.assertEqual(demo_sections(binding,{'Make':1}), {'BU':'missing','OU':'present','PR':'missing'})
        self.assertEqual(demo_sections({},{}),dict.fromkeys(('BU','OU','PR'),'not_assessed'))


if __name__ == '__main__':
    unittest.main()
