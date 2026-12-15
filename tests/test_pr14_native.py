"""Opt-in, isolated integration test of the PR14 observer. No exam or calibration runner."""
import json
import os
from pathlib import Path
import tempfile
import unittest
import uuid

from exam_bench import pr
from exam_bench.calibration import generate
from exam_bench.calibration_pr import NS
from exam_bench.common import tree_manifest
from exam_bench.grader import HELPERS
from exam_bench.observer import inject
from exam_bench.penalties import assess
from exam_bench.platform import OneC, CommandError
from exam_bench.runtime import platform_binary, require_execution_mode

ROOT = Path(__file__).resolve().parents[1]


def install_recalculation(src, active):
    chart = src / 'ChartsOfCalculationTypes/ОсновныеНачисления.xml'
    chart.write_text(chart.read_text(encoding='utf-8-sig').replace(
        '<DependenceOnCalculationTypes>DontUse', '<DependenceOnCalculationTypes>OnRegistrationPeriod'
    ).replace('<BaseCalculationTypes/>', '<BaseCalculationTypes><xr:Item xsi:type="xr:MDObjectRef">'
              'ChartOfCalculationTypes.ОсновныеНачисления</xr:Item></BaseCalculationTypes>'))
    register = src / 'CalculationRegisters/BenchPayroll.xml'
    register.write_text(register.read_text().replace('<BasePeriod>false', '<BasePeriod>true').replace('</ChildObjects>', '<Recalculation>Reprice</Recalculation></ChildObjects>', 1))
    folder = register.with_suffix('') / 'Recalculations'
    folder.mkdir(parents=True)
    types = ''.join(f'<xr:GeneratedType name="Recalculation{kind}.BenchPayroll.Reprice" category="{kind}">'
                    f'<xr:TypeId>{uuid.uuid4()}</xr:TypeId><xr:ValueId>{uuid.uuid4()}</xr:ValueId></xr:GeneratedType>'
                    for kind in ('Record', 'Manager', 'RecordSet'))
    (folder / 'Reprice.xml').write_text(f'''<?xml version="1.0" encoding="UTF-8"?>
<MetaDataObject {NS}><Recalculation uuid="{uuid.uuid4()}"><InternalInfo>{types}</InternalInfo>
<Properties><Name>Reprice</Name><Synonym/><Comment/><DataLockControlMode>Managed</DataLockControlMode></Properties>
<ChildObjects><Dimension uuid="{uuid.uuid4()}"><Properties><Name>Employee</Name><Synonym/><Comment/>
<RegisterDimension>CalculationRegister.BenchPayroll.Dimension.Employee</RegisterDimension>
<LeadingRegisterData/></Properties></Dimension></ChildObjects></Recalculation></MetaDataObject>''')
    if active:
        path = src / 'Documents/НачислениеЗарплаты/Ext/ObjectModule.bsl'
        text = path.read_text()
        start = text.index('Процедура ОбработкаПроведения')
        end = text.index('КонецПроцедуры', start)
        path.write_text(text[:end] + '''
 Для Каждого Стр Из ОсновныеНачисления Цикл
  Если Стр.ВидРасчета = ПланыВидовРасчета.ОсновныеНачисления.Командировка Тогда
   Запрос = Новый Запрос("ВЫБРАТЬ ПЕРВЫЕ 1 Т.Регистратор, Т.ВидРасчета ИЗ РегистрРасчета.BenchPayroll КАК Т ГДЕ Т.Employee = &Сотр И Т.ПериодРегистрации = &Месяц");
   Запрос.УстановитьПараметр("Сотр", Стр.Сотрудник);
   Запрос.УстановитьПараметр("Месяц", НачалоМесяца(Стр.ДатаНачала));
   ТарифЗаМесяц = Запрос.Выполнить().Выбрать();
   Если Не ТарифЗаМесяц.Следующий() Тогда ВызватьИсключение "Не найден предшествующий тариф"; КонецЕсли;
   Пересчет = РегистрыРасчета.BenchPayroll.Перерасчеты.Reprice.СоздатьНаборЗаписей();
   Пересчет.Отбор.ОбъектПерерасчета.Установить(ТарифЗаМесяц.Регистратор);
   Новая = Пересчет.Добавить(); Новая.ОбъектПерерасчета = ТарифЗаМесяц.Регистратор;
   Новая.ВидРасчета = ТарифЗаМесяц.ВидРасчета; Новая.Employee = Стр.Сотрудник;
   Пересчет.Записать(Ложь);
  КонецЕсли;
 КонецЦикла;
''' + text[end:])


@unittest.skipUnless(os.environ.get('EXAM_PR14_STARTER_SRC'), 'requires isolated 1C and exported starter')
class NativeRecalculation(unittest.TestCase):
    def test_late_trip(self):
        require_execution_mode()
        starter = ROOT / 'starters/carcass-8.3.25.1445/new_carcass_8_3_25_1445.dt'
        for mode, expected in [('active', 'fail'), ('unused', 'inconclusive'), ('absent', 'pass')]:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory(prefix='pr14-') as td:
                work = Path(td).resolve()
                src = work / 'src'
                binding = generate(Path(os.environ['EXAM_PR14_STARTER_SRC']), src)
                if mode != 'absent':
                    install_recalculation(src, mode == 'active')
                original = tree_manifest(src)
                static = pr.static_signs(src, binding)
                observer = pr.code(binding, pr.CASES['pr_backdate'], HELPERS, static['recalculation_tables'])
                target = inject(src, work / 'observed', observer)
                adapter = OneC(platform_binary(), work / 'platform')
                result = work / 'observations.json'
                try:
                    adapter.restore(work / 'ib', starter)
                    adapter.load(work / 'ib', target)
                    adapter.command(['ENTERPRISE', '/F', work / 'ib', '/C', result], 'observe', confined=work)
                except CommandError as exc:
                    self.fail(str(exc) + ' ' + exc.diagnostic()[:1200])
                data = json.loads(result.read_text(encoding='utf-8-sig'))
                self.assertNotIn('error', data)
                steps = [s[1] for s in pr.CASES['pr_backdate']['steps'] if s[0] == 'doc' and s[4]]
                self.assertEqual(data['posted'], dict.fromkeys(steps, True), data['errors'])
                probes = data['snapshots'].get('recalculations', [])
                self.assertEqual([r['step'] for r in probes], [] if mode == 'absent' else steps)
                if mode != 'absent':
                    trip = next(r for r in probes if r['step'] == 'trip')
                    self.assertEqual((trip['before'], trip['after']), (0, int(mode == 'active')))
                rules = pr.compare({'pr_backdate': data}, binding, static)
                rule = next(r for r in rules if r['id'] == 'PR14')
                self.assertEqual(rule['verdict'], expected)
                task = ROOT / 'tasks/1c-platform-official-sample'
                assessment = assess(rules, src, binding, json.loads((task / 'checks.json').read_text())['requirements'],
                                    None, json.loads((task / 'private/official-assessment-mapping.json').read_text()),
                                    json.loads((task / 'private/owner-scoring-policy.json').read_text()),
                                    observations={'pr_backdate': data})
                charges = [c for c in assessment['score']['charges'] if c['defect_id'] == 'requirement.PR14']
                print(mode, 'PR14', rule['verdict'], 'PR11', assessment['statuses']['F1C-PR11']['status'],
                      'trip', probes[-1:] or 'no table', 'points', [c['points'] for c in charges], flush=True)
                self.assertEqual([c['points'] for c in charges], ['0.5'] if mode == 'active' else [])
                self.assertEqual(assessment['statuses']['F1C-PR11']['status'],
                                 {'active': 'violation', 'unused': 'not_assessed', 'absent': 'no_violation_found'}[mode])
                if mode == 'active':
                    self.assertIn('pr_backdate/trip', assessment['statuses']['F1C-PR11']['reason'])
                    self.assertIn('0 → 1', assessment['statuses']['F1C-PR11']['reason'])
                self.assertEqual(tree_manifest(src), original)
