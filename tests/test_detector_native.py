"""Opt-in detector regressions on disposable 1C databases. No model or exam."""
import copy
import os
from pathlib import Path
import tempfile
import unittest

from exam_bench import grader
from exam_bench.common import tree_manifest
from exam_bench.runtime import platform_binary, require_execution_mode
from tests.controls.fixture import generate
from tests.controls.mutations import MUTATIONS

ROOT = Path(__file__).resolve().parents[1]
STARTER = ROOT / 'starters/carcass-8.3.25.1445/new_carcass_8_3_25_1445.dt'


@unittest.skipUnless(os.environ.get('EXAM_TEST_STARTER'), 'requires an exported starter and isolated 1C')
class NativeDetectors(unittest.TestCase):
    def setUp(self):
        require_execution_mode()
        tmp = tempfile.TemporaryDirectory(prefix='det-')
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.src = self.work / 'src'

    def evaluate(self, binding, cases=None, name='grade'):
        before = tree_manifest(self.src)
        result = grader.grade(self.src, binding, STARTER, platform_binary(), self.work / name, cases)
        self.assertEqual(tree_manifest(self.src), before)
        self.assertFalse(result['errors'], result['errors'])
        if cases:
            self.assertEqual(set(result['observations']), set(cases))
        return result

    def test_correct_property_assembly_and_payroll(self):
        binding = generate(os.environ['EXAM_TEST_STARTER'], self.src)
        result = self.evaluate(binding, ['ou_report', 'ou_assembly', 'pr_backdate'])
        rules = {r['id']: r['verdict'] for r in result['rules']}
        for key in ('OU04', 'OU05', 'OU07', 'OU09', 'PR14'):
            self.assertEqual(rules[key], 'pass', key)

    def correct(self, variant):
        binding = generate(os.environ['EXAM_TEST_STARTER'], self.src, variant)
        first = self.evaluate(binding)
        self.assertEqual(first['status'], 'partial_pass')
        second = self.evaluate(binding, name='repeat')
        self.assertEqual(second['status'], 'partial_pass')
        self.assertEqual(first['observations'], second['observations'])
        if variant == 'one':
            leaked = copy.deepcopy(first['observations'])
            leaked['oversell']['after'].append(leaked['average']['after'][-1])
            leaked['oversell']['all_after']['injected_leak'] = ['changed']
            self.assertEqual(next(r['verdict'] for r in grader.compare(leaked, binding) if r['id'] == 'BU10'), 'fail')

    def defect(self, mutation, cases, rule):
        binding = generate(os.environ['EXAM_TEST_STARTER'], self.src, mutant=mutation)
        result = self.evaluate(binding, cases)
        rules = {r['id']: r for r in result['rules']}
        data = result['observations'][cases[0]]
        if rule in ('OU04', 'OU05', 'OU07', 'OU09', 'PR14'):
            self.assertFalse(data['errors'], data['errors'])
        if rule in ('OU05', 'OU07', 'OU09'):
            self.assertTrue(data['posted']['asm'])
        if rule == 'OU09':
            self.assertEqual(rules['OU13']['verdict'], 'pass')
        if rule == 'OU04':
            self.assertEqual(rules['OU20']['verdict'], 'inconclusive')
        if rule == 'PR14':
            trip = next(r for r in data['snapshots']['recalculations'] if r['step'] == 'trip')
            self.assertEqual((trip['before'], trip['after']), (0, 1))
        self.assertEqual(rules[rule]['verdict'], 'fail', rules[rule])


for variant in ('one', 'two', 'sub', 'tab'):
    setattr(NativeDetectors, 'test_correct_' + variant, lambda self, v=variant: self.correct(v))

for case in MUTATIONS:
    setattr(NativeDetectors, f'test_{case[2]}_{case[0]}', lambda self, c=case: self.defect(*c))


@unittest.skipUnless(os.environ.get('EXAM_TEST_STARTER'), 'requires an exported starter and isolated 1C')
class NativeScenarios(unittest.TestCase):
    def run_scenario(self, check):
        require_execution_mode()
        with tempfile.TemporaryDirectory(prefix='case-') as td:
            result = check(Path(os.environ['EXAM_TEST_STARTER']), STARTER, platform_binary(), Path(td) / 'cases')
            self.assertTrue(result['passed'], result)

    def test_table_parameter(self):
        from tests.controls.fixture_query import run
        self.run_scenario(run)

    def test_periodicity(self):
        from tests.controls.fixture_periodicity import run
        self.run_scenario(run)

    def test_characteristic_types(self):
        from tests.controls.fixture_characteristics import run
        self.run_scenario(run)

    def test_report_queries(self):
        from tests.controls.fixture_report_query_checks import check
        self.run_scenario(check)

    def test_report_observer(self):
        from tests.controls.fixture_report_observer import check
        self.run_scenario(check)
