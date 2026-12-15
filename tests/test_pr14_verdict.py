import unittest
from exam_bench.pr import compare


class RecalculationVerdict(unittest.TestCase):
    def test_code_or_metadata_alone_does_not_prove_prohibited_use(self):
        result=next(r for r in compare({}, {}, {'recalculation_signs':['Documents/Payroll/Ext/ObjectModule.bsl']}) if r['id']=='PR14')
        self.assertEqual(result['verdict'],'inconclusive')
        self.assertIn('runtime use is not established',result['reason'])

    def test_static_signs_ignore_comments_and_quoted_text(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from exam_bench.pr import static_signs
        with TemporaryDirectory() as td:
            path = Path(td) / 'Module.bsl'
            path.write_text('Сообщить("Р.Перерасчеты"); // Р.Recalculations')
            self.assertFalse(static_signs(td, {})['recalculation_signs'])
            path.write_text('Х = Р.перерасчеты.Тариф;')
            self.assertEqual(static_signs(td, {})['recalculation_signs'], ['Module.bsl'])

    def test_absence_is_still_a_scoped_pass(self):
        result=next(r for r in compare({}, {}, {'recalculation_signs':[]}) if r['id']=='PR14')
        self.assertEqual(result['verdict'],'pass')
        self.assertEqual(result['coverage'],'no_violation_found')

    def test_only_growth_in_the_scoped_table_on_a_posted_document_is_proof(self):
        table = 'Payroll.Recalc'
        static = {'recalculation_signs': ['Recalc'], 'recalculation_tables': [table]}
        for before, after, posted, expected in [(0, 1, True, 'fail'), (2, 3, True, 'fail'),
                (1, 1, True, 'inconclusive'), (0, 1, False, 'inconclusive'),
                (None, 1, True, 'inconclusive'), (0, True, True, 'inconclusive')]:
            with self.subTest(before=before, after=after, posted=posted):
                sample = dict(table=table, step='trip', before=before, after=after)
                data = {'pr_backdate': {'posted': {'trip': posted}, 'snapshots': {'recalculations': [sample]}}}
                row = next(r for r in compare(data, {}, static) if r['id'] == 'PR14')
                self.assertEqual(row['verdict'], expected)
                if expected == 'fail':
                    self.assertIn(table, row['reason'])
                sample['table'] = 'Other.Unknown'
                self.assertEqual(next(r for r in compare(data, {}, static) if r['id'] == 'PR14')['verdict'], 'inconclusive')
