"""Reduced BSL examples from community PRs, runnable without Git, 1C or the submitted databases."""
import json
import tempfile
import unittest
from pathlib import Path

from exam_bench import codescan, examiner, penalties, queries

TASK = Path(__file__).resolve().parents[1] / 'tasks/1c-platform-official-sample'
BINDING = {'pr': {'objects': {'schedules': 'InformationRegister.ГрафикиРаботы'}}}
SCHEDULE = 'РегистрСведений.ГрафикиРаботы'


class GraderSubmissions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name)
        self.write('Configuration.xml', '<Configuration><DataLockControlMode>Managed</DataLockControlMode></Configuration>')

    def write(self, name, text):
        path = self.src / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8-sig')

    def assess(self, observations=None):
        def read(name):
            return json.loads((TASK / name).read_text(encoding='utf-8'))
        return penalties.assess([], self.src, BINDING, read('checks.json')['requirements'], None,
                                read('private/official-assessment-mapping.json'),
                                read('private/owner-scoring-policy.json'), observations=observations)

    def test_pr73_lock_helper_and_virtual_schedule_do_not_read_schedule_table(self):
        # ef877e8, Учет:186,199–204.
        self.write('CommonModules/Учет/Ext/Module.bsl', '''Процедура ПересчитатьНачисления() Экспорт
    Заблокировать("РегистрСведений.ГрафикиРаботы", РежимБлокировкиДанных.Разделяемый);
    Факт = ЗапросТаблица("ВЫБРАТЬ Регистратор, НомерСтроки,
    |ЕСТЬNULL(ДниФактическийПериодДействия, 0) КАК Дни
    |ИЗ РегистрРасчета.Начисления.ДанныеГрафика(Регистратор В (&Регистраторы))",
    Новый Структура("Регистраторы", Ссылки));
КонецПроцедуры''')
        self.assertEqual(self.assess()['statuses']['F1C-PR06']['status'], 'no_violation_found')

    def test_pr74_lock_name_is_not_a_query_and_modes_belong_to_individual_elements(self):
        # 8b1ebfc, НачислениеЗарплаты:7 and УчетЗапасов:2–11.
        self.write('Documents/НачислениеЗарплаты/Ext/ObjectModule.bsl',
                   'Элемент = Блокировка.Добавить("РегистрСведений.ГрафикиРаботы"); '
                   'Элемент.Режим = РежимБлокировкиДанных.Разделяемый;')
        self.write('Documents/Расход.xml', '<Document><RegisterRecords>'
                   '<xr:Item xsi:type="xr:MDObjectRef">AccumulationRegister.ОстаткиНоменклатуры</xr:Item>'
                   '<xr:Item xsi:type="xr:MDObjectRef">AccumulationRegister.ПартииНоменклатуры</xr:Item>'
                   '</RegisterRecords></Document>')
        path = 'CommonModules/УчетЗапасов/Ext/Module.bsl'
        text = '''Процедура Заблокировать() Экспорт
 Блокировка = Новый БлокировкаДанных;
 Элемент = Блокировка.Добавить("РегистрНакопления.ОстаткиНоменклатуры");
 Элемент.Режим = РежимБлокировкиДанных.Исключительный;
 Элемент = Блокировка.Добавить("РегистрНакопления.ПартииНоменклатуры");
 Элемент.Режим = РежимБлокировкиДанных.Исключительный;
 Элемент = Блокировка.Добавить("РегистрСведений.УчетныеПолитикиПодразделений"); Элемент.Режим = РежимБлокировкиДанных.Разделяемый;
 Элемент = Блокировка.Добавить("РегистрСведений.Спецификации"); Элемент.Режим = РежимБлокировкиДанных.Разделяемый;
 Блокировка.Заблокировать();
КонецПроцедуры'''
        self.write(path, text)
        result = self.assess()
        self.assertEqual(result['gates']['locks'], 'passed')
        self.assertEqual(result['statuses']['F1C-PR06']['status'], 'no_violation_found')
        self.write(path, text.replace('Исключительный', 'Разделяемый', 1))
        lock = next(c for c in self.assess()['score']['charges'] if c['defect_id'] == 'locks.shared_on_written')
        self.assertIn('ОстаткиНоменклатуры', lock['reason'])
        self.assertNotIn('ПартииНоменклатуры', lock['reason'])

    def test_lock_mode_stops_at_reassignment_and_ignores_comments(self):
        prefix = 'Э = Б.Добавить("РегистрНакопления.Т");\n'
        shared = 'Э.Режим = РежимБлокировкиДанных.Разделяемый;'
        exclusive = 'Э.Режим = РежимБлокировкиДанных.Исключительный;'
        for body in ('// ' + shared + '\n' + exclusive, 'Э = ДругойЭлемент; ' + shared,
                     'Б.Заблокировать(); ' + shared, shared + exclusive,
                     'КонецПроцедуры\nПроцедура Следующая()\n' + shared):
            with self.subTest(body=body):
                self.assertEqual(list(penalties.shared_written_registers(prefix + body, {'Т'})), [])
        self.assertEqual(list(penalties.shared_written_registers(prefix + ' ' * 700 + shared, {'Т'})), ['Т'])

    def test_schedule_sources_and_manager_calls_still_count(self):
        path = 'Documents/Начисление/Ext/ObjectModule.bsl'
        for statement in ('З = Новый Запрос("ВЫБРАТЬ * ИЗ РегистрСведений.ГрафикиРаботы");',
                          'З.Текст = "ВЫБРАТЬ * ИЗ Т КАК Т ЛЕВОЕ СОЕДИНЕНИЕ РегистрСведений.ГрафикиРаботы КАК Г ПО Т.Д = Г.Д";',
                          'З.Текст = "ВЫБРАТЬ * ИЗ Т КАК Т, РегистрСведений.ГрафикиРаботы КАК Г";',
                          'З.Текст = "ВЫБРАТЬ * " + "ИЗ РегистрСведений.ГрафикиРаботы";',
                          'РегистрыСведений.ГрафикиРаботы.Выбрать();'):
            with self.subTest(statement=statement):
                self.write(path, 'Сообщить("РегистрСведений.ГрафикиРаботы");\n' + statement)
                self.assertEqual([line for _, line, _ in codescan.scan(self.src, BINDING)['schedule_table']], [2])

    def test_query_comments_and_string_constants_are_not_sources(self):
        self.write('CommonModules/Учет/Ext/Module.bsl',
                   'З.Текст = "ВЫБРАТЬ ""ИЗ РегистрСведений.ГрафикиРаботы"" КАК Текст";\n'
                   'З.Текст = "ВЫБРАТЬ 1 // ИЗ РегистрСведений.ГрафикиРаботы";')
        self.assertFalse(codescan.scan(self.src, BINDING)['schedule_table'])

    def pr80(self, server='false'):
        # 08eaf52, ПроверкиРешения:33,238 and ЗарплатаСервер:176–179.
        self.write('CalculationRegisters/Начисления.xml', '<CalculationRegister/>')
        self.write('CommonModules/ПроверкиРешения.xml', f'''<MetaDataObject xmlns="http://v8.1c.ru/8.3/MDClasses">
<CommonModule><Properties><ClientManagedApplication>false</ClientManagedApplication>
<Server>{server}</Server><ExternalConnection>true</ExternalConnection>
<ClientOrdinaryApplication>false</ClientOrdinaryApplication></Properties></CommonModule></MetaDataObject>''')
        self.write('CommonModules/ПроверкиРешения/Ext/Module.bsl', '''Запрос = Новый Запрос("ВЫБРАТЬ Подразделение, СУММА(Значение) КАК Часы ИЗ РегистрСведений.ГрафикиРаботы ГДЕ Подразделение В (&Подразделения) СГРУППИРОВАТЬ ПО Подразделение");
ПрочитатьДляПроверки("ВЫБРАТЬ ВидРасчета, Регистратор, ПериодРегистрации, ДниФактическийПериодДействия, Результат ИЗ РегистрРасчета.Начисления.ДанныеГрафика(Сотрудник.Наименование = ""Демо: руководитель"")");''')
        self.write('CommonModules/ЗарплатаСервер/Ext/Module.bsl', '''Запрос.Текст =
    "ВЫБРАТЬ Регистратор, НомерСтроки, ЕСТЬNULL(ЗначениеФактическийПериодДействия, 0) КАК Часы,
    | ЕСТЬNULL(ДниФактическийПериодДействия, 0) КАК Дни,
    | ЕСТЬNULL(ДниПериодРегистрации, 0) КАК НормаДней
    |ИЗ РегистрРасчета.Начисления.ДанныеГрафика(Регистратор В (&Регистраторы))";''')

    def test_pr80_external_checks_do_not_change_payroll_assessment(self):
        self.pr80()
        self.assertFalse(codescan.scan(self.src, BINDING)['schedule_table'])
        practices = examiner.signs(self.src)
        for key in ('EXM02', 'EXM03'):
            self.assertEqual(practices[key][0], 'no_violation_found')
        self.pr80(server='true')
        charges = {c['penalty_id'] for c in self.assess()['score']['charges']}
        self.assertTrue({'F1C-PR06', 'F1C-GEN21', 'F1C-GEN22'} <= charges)

    def test_pr80_query_indexes_and_syntax_checks_are_preserved(self):
        self.pr80()
        # Synthetic observer response for the schedule query and a second copy in a report.
        report = 'Reports/Часы/Ext/ObjectModule.bsl'
        self.write(report, 'З.Текст = "ВЫБРАТЬ * ИЗ РегистрСведений.ГрафикиРаботы КАК Г ГДЕ Г.Подразделение В (&Подразделения)";')
        found, _ = queries.extract(self.src)
        self.assertEqual(len(found), 4)
        storage = [{'metadata': SCHEDULE, 'purpose': 'Основная', 'indexes': [[{'name': 'Дата'}]]}]
        schema = [{'operators': [{'sources': [{'kind': 'table', 'alias': 'Г', 'table': SCHEDULE}],
                                  'where': ['Г.Подразделение В (&Подразделения)']}]}]
        checked = [{'index': i, 'error': '', 'schema': schema if SCHEDULE in q['text'] else []}
                   for i, q in enumerate(found)]
        observations = {queries.CASE: {'checked': checked, 'storage': storage}}
        result = self.assess(observations)
        self.assertEqual([c['evidence'][0]['file'] for c in result['findings'] if c['penalty_id'] == 'F1C-GEN15'], [report])
        i = next(i for i, q in enumerate(found) if 'ПроверкиРешения' in q['file'])
        checked[i] = {'index': i, 'error': 'Ошибка синтаксиса'}
        self.assertEqual(self.assess(observations)['statuses']['F1C-GEN12']['status'], 'violation')

    def test_external_module_exemption_requires_explicit_metadata_and_is_rule_specific(self):
        self.pr80()
        module = 'CommonModules/ПроверкиРешения'
        self.write(module + '/Ext/Module.bsl',
                   'З.Текст = "ВЫБРАТЬ * ИЗ РегистрНакопления.Т.Остатки()";')
        schema = json.loads((Path(__file__).parent / 'query_schema_repro.json').read_text(encoding='utf-8'))
        found, _ = queries.extract(self.src)
        i = next(i for i, q in enumerate(found) if q['file'].startswith(module))
        observations = {queries.CASE: {'storage': schema['storage'], 'checked': [
            {'index': i, 'error': '', 'schema': schema['schemas']['ПолеБезЕстьNull']}]}}
        def defects():
            return {f['penalty_id'] for f in self.assess(observations)['findings']}
        self.assertFalse({'F1C-GEN21', 'F1C-GEN22'} & defects())
        for metadata in ('<CommonModule>', '<CommonModule><Properties><ExternalConnection>true</ExternalConnection>'
                         '</Properties></CommonModule>'):
            with self.subTest(metadata=metadata):
                self.write(module + '.xml', metadata)
                self.assertTrue({'F1C-GEN21', 'F1C-GEN22'} <= defects())
