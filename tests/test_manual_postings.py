import unittest

from exam_bench import grader


class ManualPostings(unittest.TestCase):
    binding = {'account_codes': dict(goods='41', suppliers='60', profit='90', customers='62'),
               'reports': {'bu_sales': {'fields': {k: k for k in ('item', 'sold', 'quantity', 'cost', 'profit', 'revenue')}}}}

    def setUp(self):
        receipt = dict(debit='41', credit='60', item_debit='BENCH_A', warehouse_debit='BENCH_W1', qty_debit=2, amount=60)
        before = [receipt, dict(receipt, amount=20),
                  dict(receipt, item_debit='BENCH_B', warehouse_debit='BENCH_W2', qty_debit=3, amount=99)]
        after = before + [dict(debit='90', credit='41', item_credit='BENCH_A', warehouse_credit='BENCH_W1',
                               qty_credit=1, amount=20), dict(debit='62', credit='90', amount=40)]
        self.data = dict(articles=dict(BENCH_A='000017', BENCH_B='A-010', BENCH_C='900003'),
                         before_manual=[receipt], before=before, after=after, posted=True, free_written=True,
                         after_free=after + [dict(debit='62', credit='90', amount=5)],
                         report_rows=[dict(item='BENCH_A', sold='BENCH_A', quantity=1, cost=20, revenue=40,
                                           profit=20, __leaf=True, __inherited=[])])
        self.articles = dict(BENCH_A='900001', BENCH_B='BENCH10', BENCH_C='BENCH2')

    def results(self):
        return {r['id']: r['verdict'] for r in grader.compare({'manual': self.data, 'order': {'articles': self.articles}}, self.binding)}

    def test_control_and_article_mutation(self):
        for key in ('BU01', 'BU02', 'BU04'):
            self.assertEqual(self.results()[key], 'pass')
        self.articles['BENCH_B'] = '10'
        self.assertEqual(self.results()['BU04'], 'fail')
        self.assertEqual(self.results()['BU02'], 'pass')

    def test_wrong_correspondence_dimensions_and_amount(self):
        for stage, index, field, wrong in [('before', 1, 'credit', '62'), ('before', 2, 'warehouse_debit', 'BENCH_W1'),
                                          ('before', 2, 'item_debit', 'BENCH_A'), ('before', 1, 'amount', 21),
                                          ('after', 3, 'item_credit', 'BENCH_B'), ('after', 3, 'debit', '62'),
                                          ('after', 4, 'credit', '60'), ('after', 4, 'amount', 39),
                                          ('report_rows', 0, 'profit', 19), ('report_rows', 0, 'quantity', 2)]:
            with self.subTest(stage=stage, field=field):
                self.setUp()
                self.data[stage][index][field] = wrong
                self.assertEqual(self.results()['BU02'], 'fail')

    def test_existing_correspondence_cannot_substitute_for_new_row(self):
        self.data['after'] = self.data['after_free'][:]
        self.assertEqual(self.results()['BU01'], 'fail')

    def test_unobserved_report_cannot_mask_a_posting_error(self):
        del self.data['report_rows']
        self.assertEqual(self.results()['BU02'], 'inconclusive')
        self.data['after'][3]['amount'] = 30
        self.assertEqual(self.results()['BU02'], 'fail')
        rows = grader.compare({'manual': self.data}, self.binding)
        self.assertEqual(next(r for r in rows if r['id'] == 'BU02')['reason'], 'manual.receipt_only_cost')

    def test_article_is_a_string_and_control_failure_is_not_a_second_charge(self):
        self.data['articles']['BENCH_A'] = '17'
        self.assertEqual(self.results()['BU04'], 'fail')
        self.data['after'][4]['amount'] = 0
        average = dict(posted=True, before=[], after=[])
        rows = grader.compare({'manual': self.data, 'average': average}, self.binding)
        by_id = {r['id']: r['verdict'] for r in rows}
        self.assertEqual(by_id['BU15'], 'fail')
        self.assertEqual(by_id['BU02'], 'inconclusive')

    def test_generated_observer_reads_report_before_unrelated_entry(self):
        from fixtures import BINDING
        report = {**self.binding['reports']['bu_sales'], 'kind': 'function', 'object': 'Report.Sales',
                  'module': 'object', 'function': 'SalesRows'}
        code = grader.code({**BINDING, 'reports': {'bu_sales': report}}, grader.CASES['manual'])
        self.assertIn('Дв.Item = Товары["B"]; Дв.Warehouse = Склады["W2"]; Дв.QtyДт = 3; Дв.Amount = 99;', code)
        steps = ['ДоРучной = Snapshot()', 'Набор.Записать()', 'До = Snapshot()', 'После = Snapshot()',
                 'Результат.Вставить("report_rows"', 'Дв.Amount = 5;', 'Результат.Вставить("after_free"']
        positions = [code.index(step) for step in steps]
        self.assertEqual(positions, sorted(positions))
