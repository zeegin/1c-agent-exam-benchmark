import tempfile,unittest
from pathlib import Path
from exam_bench.observer import inject
from exam_bench.common import tree_manifest
class ObserverTest(unittest.TestCase):
    def test_input_error_origin_requires_solution_evidence(self):
        from exam_bench.grader import observation_error
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)
            module=src/'Documents/Оплата/Ext/ObjectModule.bsl'
            module.parent.mkdir(parents=True)
            module.write_text('ВызватьИсключение "Ошибка";')
            for message,kind in [('{ОбщийМодуль.BenchmarkObserver.Модуль(4)}: ошибка', 'observation_error'),
                                 ('{ОбщийМодуль.BenchmarkObserver.Модуль(4)}: Запись не соответствует отбору по периоду', 'fixture_error'),
                                 ('{ОбщийМодуль.BenchmarkObserver.Модуль(4)}: Значение поля не соответствует установленному отбору (Регистр сведений: Спецификации; Поле: Период)', 'fixture_error'),
                                 ('{Документ.Оплата.МодульОбъекта(1)}: Ошибка', 'solution_input_error'),
                                 ('{Документ.Оплата.МодульНабораЗаписей(1)}', 'observation_error'),
                                 ('{Документ.Оплата.МодульОбъекта(2)}', 'observation_error'),
                                 ('{Документ.Чужой.МодульОбъекта(1)}: Ошибка', 'observation_error')]:
                error=observation_error(src,message)
                self.assertEqual((error['kind'], error['message']), (kind,message))

    def test_nested_solution_frame_is_reported_without_raw_platform_text(self):
        from exam_bench.grader import observation_error
        from exam_bench.report import public_observation_errors
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            name = 'InformationRegisters/Спецификации/Ext/RecordSetModule.bsl'
            module = src / name
            module.parent.mkdir(parents=True)
            module.write_text('Процедура ПередЗаписью()\n ВызватьИсключение "Ошибка";\nКонецПроцедуры')
            message = ('{ОбщийМодуль.BenchmarkObserver.Модуль(42)}: Запись не соответствует отбору по периоду\n'
                       '{РегистрСведений.Спецификации.МодульНабораЗаписей(2, 4)}: /private/test')
            error = observation_error(src, message)
            self.assertEqual((error['kind'], error['file'], error['line']), ('solution_input_error', name, 2))
            public = public_observation_errors({'ou_assembly': error})[0]
            self.assertIn('в модуле решения', public['reason'])
            self.assertNotIn('/private', str(public))
            self.assertNotIn('BenchmarkObserver', str(public))

    def test_readonly_submission_is_never_modified(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);s=p/'frozen';s.mkdir();c=s/'Configuration.xml'
            c.write_text('<MetaDataObject xmlns="http://v8.1c.ru/8.3/MDClasses" xmlns:cfg="http://v8.1c.ru/8.1/data/enterprise/current-config"><Configuration><ChildObjects/></Configuration></MetaDataObject>'.replace('<ChildObjects/>','<ChildObjects></ChildObjects>'))
            c.chmod(0o444);before=tree_manifest(s)
            target=inject(s,p/'copy','Функция Run() Экспорт Возврат Истина; КонецФункции')
            self.assertEqual(tree_manifest(s),before);self.assertEqual(c.stat().st_mode & 0o222,0)
            self.assertIn('BenchmarkObserver',(target/'Configuration.xml').read_text())
            self.assertIn('xmlns:cfg=',(target/'Configuration.xml').read_text())
