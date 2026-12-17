"""Small, platform-independent regressions for the mutation catalogue."""
import unittest

from exam_bench import ou, pr
from exam_bench.grader import PROFILE
from tests.controls.mutations import MUTATIONS


class DetectorCases(unittest.TestCase):
    def test_all_rules_have_a_targeted_defect(self):
        self.assertEqual({rule for _, _, rule in MUTATIONS}, set(PROFILE['rules']))
        self.assertEqual(len({name for name, _, _ in MUTATIONS}), len(MUTATIONS))
        for name, cases, _ in MUTATIONS:
            self.assertTrue(cases and set(cases) <= set(PROFILE['cases']), name)

    def test_wrong_property_assignment_does_not_incriminate_the_report(self):
        binding = {'ou': {'objects': {'characteristics': 'ChartOfCharacteristicTypes.Kinds',
                                      'property_values': 'InformationRegister.Values'},
                          'fields': {'sale': {'department': 'Rows.Department'}}}}
        props = [{'property': 'BENCH_P1', 'characteristic': 'BENCH_Производитель', 'value': 'Beta'},
                 {'property': 'BENCH_P2', 'characteristic': 'BENCH_Производитель', 'value': 'Alpha'}]
        for rows, errors, expected in ((props[::-1], {}, 'fail'), (props[:1], {}, 'inconclusive'),
                                       (props, {'value_P2': 'write failed'}, 'inconclusive')):
            report = {'snapshots': {'props': rows}, 'errors': errors}
            rules = {r['id']: r['verdict'] for r in ou.compare({'ou_report': report}, binding)}
            self.assertEqual(rules['OU04'], expected)
            self.assertEqual(rules['OU20'], 'inconclusive')

    def test_assembly_defects_are_distinct(self):
        def stock(qty, second_cost):
            return [{'department': 'BENCH_S', 'item': 'BENCH_A', 'property': 'BENCH_' + prop,
                     'qty': n, 'cost': cost} for prop, n, cost in [('P1', qty, qty * 10), ('P2', 10, second_cost)]]
        for defect in (None, 'OU05', 'OU07', 'OU09'):
            with self.subTest(defect=defect):
                fields = {'sale': {'department': 'Rows.Department'},
                          'assembly': {'block': 'Blocks.Item',
                                       'extra_item': 'Blocks.Item' if defect == 'OU09' else 'Extras.Item'}}
                spec = [{'item': 'BENCH_A', 'property': 'BENCH_P1', 'qty': 1 if defect == 'OU07' else 2},
                        {'item': 'BENCH_B', 'property': 'BENCH_Q1', 'qty': 1}]
                snapshots = {'spec': spec, 'before': stock(10, 700), 'after': stock(5, 600 if defect == 'OU05' else 700)}
                data = {'ou_assembly': {'posted': {'asm': True}, 'snapshots': snapshots}}
                rules = ou.compare(data, {'ou': {'fields': fields}})
                for row in rules:
                    if row['id'] in ('OU05', 'OU07', 'OU09'):
                        self.assertEqual(row['verdict'], 'fail' if defect == row['id'] else 'pass', row)

    def test_late_trip_requires_observed_use(self):
        table = 'BenchPayroll.Reprice'
        for after, expected in [(0, 'inconclusive'), (1, 'fail')]:
            sample = dict(table=table, step='trip', before=0, after=after)
            data = {'pr_backdate': {'posted': {'trip': True}, 'snapshots': {'recalculations': [sample]}}}
            results = pr.compare(data, {}, {'recalculation_tables': [table]})
            self.assertEqual(next(r['verdict'] for r in results if r['id'] == 'PR14'), expected)
