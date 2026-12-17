import unittest

from tests.controls import fixture_forms
from exam_bench import forms


class Client:
    def __init__(self, mutation=None):
        self.mutation = mutation
        self.saved = forms.name('M1'), {}
        self.instance = 0
        self.extra = []

    def open(self, key):
        self.key = key
        self.instance += 1
        self.manager, self.values = self.saved
        self.display = self.manager

    def select_manager(self, manager):
        self.manager = manager
        if self.mutation != 'stale_manager':
            self.display = manager

    def snapshot(self):
        fields = forms.LISTS[self.display.removeprefix('BENCH_')]
        visible = {forms.name(k): self.values.get(forms.name(k)) for k in fields}
        visible.update(dict.fromkeys(self.extra))
        return dict(instance=self.instance, key=self.key, manager=self.manager,
                    fields=visible)

    def add_definition(self, manager, title):
        if self.mutation != 'fixed_list':
            self.extra.append(title)

    def enter(self, field, value):
        self.values = {field: value}

    def save(self):
        self.saved = self.manager, {} if self.mutation == 'values_not_saved' else self.values
        return True

    def close(self):
        self.key = None


class FormSwitch(unittest.TestCase):
    def assess(self, observation):
        data = {'forms': {'forms': {k: {'fields': [dict(visible=True, title=forms.name(v)) for v in forms.LISTS[m]]}
                                    for k, m in forms.COUNTERPARTIES.items()}}}
        data['forms']['forms']['switch'] = observation
        binding = {'forms': {'fields': {'counterparties': {'manager': 'Manager'}}}}
        return next(r for r in forms.compare(data, binding) if r['id'] == 'F04')

    def test_actual_switch_save_and_reopen(self):
        for mutation, verdict in [(None, 'pass'), ('stale_manager', 'fail'), ('values_not_saved', 'fail'), ('fixed_list', 'fail')]:
            with self.subTest(mutation=mutation):
                row = self.assess(forms.switch_scenario(Client(mutation)))
                self.assertEqual(row['verdict'], verdict)
                self.assertEqual(row['coverage'], 'manager_switch')

    def test_two_forms_or_cached_reopen_prove_nothing(self):
        for stage, instance in [('changed', 2), ('reopened', 1)]:
            data = forms.switch_scenario(Client())
            data[stage]['instance'] = instance
            self.assertEqual(self.assess(data)['verdict'], 'inconclusive')
        self.assertEqual(self.assess({'error': 'timeout'})['verdict'], 'inconclusive')

    def test_mutant_only_breaks_change_handler(self):
        for variant in ('one', 'two'):
            good = fixture_forms.form_module(variant, None, 'V')
            mutant = fixture_forms.form_module(variant, 'stale_manager', 'V')
            self.assertNotEqual(good, mutant)
            self.assertEqual(mutant, good.replace(' ПерестроитьПоля();', ''))
