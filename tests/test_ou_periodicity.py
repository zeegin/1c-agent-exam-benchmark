import json
import tempfile
import unittest
from pathlib import Path

from exam_bench import ou


def binding():
    return {'ou': {'objects': {'policies': 'InformationRegister.Policy', 'specification': 'InformationRegister.Spec'},
                   'fields': {'sale': {'department': 'Rows.Department'}}}}


def observations():
    def balance(qty, cost):
        return [{'department': 'BENCH_H', 'item': 'BENCH_X', 'property': '', 'qty': qty, 'cost': cost}]
    return {'ou_history': {'snapshots': {
        's23a': balance(2, 20), 's23b': balance(1, 10),
        's25a': balance(2, 40), 's25b': balance(1, 10),
        'spec_jan': [{'item': 'BENCH_A', 'property': 'BENCH_P1', 'qty': 1}],
        'spec_feb': [{'item': 'BENCH_A', 'property': 'BENCH_P1', 'qty': 2}],
    }}}


class OperationalPeriodicity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = Path(self.tmp.name)
        (self.src / 'InformationRegisters').mkdir()
        self.xml('Policy', 'Year')
        self.xml('Spec', 'Day')

    def tearDown(self):
        self.tmp.cleanup()

    def xml(self, name, period):
        (self.src / 'InformationRegisters' / (name + '.xml')).write_text(
            '<MetaDataObject xmlns="http://v8.1c.ru/8.3/MDClasses"><InformationRegister>'
            '<Properties><Name>' + name + '</Name><InformationRegisterPeriodicity>' + period +
            '</InformationRegisterPeriodicity></Properties></InformationRegister></MetaDataObject>', encoding='utf-8')

    def assess(self, data=None):
        static = ou.static_signs(self.src, binding())
        return {r['id']: r for r in ou.compare(observations() if data is None else data, binding(), static)}

    def test_matching_periodicity_and_history(self):
        results = self.assess()
        self.assertEqual(results['OU03']['verdict'], 'pass')
        self.assertIn('годовая периодичность', results['OU03']['reason'])
        self.assertEqual(results['OU08']['verdict'], 'pass')
        self.assertIn('недел', results['OU08']['reason'])
        self.assertEqual(results['OU08']['coverage'], 'history_and_periodicity')

    def test_other_periodicity_is_not_an_unproved_penalty(self):
        self.xml('Policy', 'Day'); self.xml('Spec', 'Second')
        results = self.assess()
        for rule, actual in [('OU03', 'Day'), ('OU08', 'Second')]:
            self.assertEqual(results[rule]['verdict'], 'inconclusive')
            self.assertIn(actual, results[rule]['reason'])

    def test_missing_metadata_and_observations_are_inconclusive(self):
        (self.src / 'InformationRegisters/Policy.xml').unlink()
        results = self.assess({})
        self.assertEqual(results['OU03']['verdict'], 'inconclusive')
        self.assertIn('Недостаточно данных', results['OU03']['reason'])
        self.assertEqual(results['OU08']['verdict'], 'inconclusive')

    def test_proved_history_failure_is_not_hidden_by_unknown_period(self):
        self.xml('Spec', 'Second')
        data = observations(); data['ou_history']['snapshots']['spec_feb'][0]['qty'] = 9
        self.assertEqual(self.assess(data)['OU08']['verdict'], 'fail')

    def test_nonperiodic_metadata_alone_is_not_proof_of_lost_history(self):
        self.xml('Spec', 'Nonperiodical')
        self.assertEqual(self.assess({})['OU08']['verdict'], 'inconclusive')
        data = observations()
        self.assertEqual(self.assess(data)['OU08']['verdict'], 'inconclusive')
        snapshots = data['ou_history']['snapshots']
        snapshots['spec_jan'] = snapshots['spec_feb']
        verdicts = self.assess(data)
        self.assertEqual(verdicts['OU08']['verdict'], 'fail')
        self.assertEqual(verdicts['OU03']['verdict'], 'pass')

    def test_periodicity_calibration_is_part_of_runtime_fingerprint(self):
        from exam_bench.common import runtime_fingerprint
        self.assertIn('calibration_periodicity.py', runtime_fingerprint())

    def test_frequency_scenario_reads_back_corrections_and_batch(self):
        from datetime import date
        from unittest.mock import Mock

        for guarded in (True, False):
            session = Mock()
            policies, specs = {}, {}
            def policy(day, method):
                if guarded and day not in policies and any(k[:4] == day[:4] for k in policies):
                    return 'period_conflict'
                policies[day] = method
                return 'ok'

            def spec(block, rows):
                versions = specs.setdefault(block, {})
                days = set(versions) | {day for day, _, _ in rows}
                if guarded and len({date.fromisoformat(day).isocalendar()[:2] for day in days}) != len(days):
                    return 'period_conflict'
                for day, item, qty in rows:
                    versions.setdefault(day, {})[item] = qty
                return 'ok'

            session.write_policy.side_effect = policy
            session.write_spec.side_effect = spec
            session.policy_records.side_effect = lambda: [dict(date=k, method=v) for k, v in policies.items()]
            session.spec_records.side_effect = lambda block: [
                dict(date=day, item=k, qty=v) for day, items in specs[block].items() for k, v in items.items()]
            data = ou.frequency_scenario(session)
            for rule in ('OU03', 'OU08'):
                self.assertEqual(ou.register_probe(rule, data)['verdict'], 'pass' if guarded else 'fail')
            if guarded:
                data.update(s_mixed_batch='ok', batch_records=[dict(date='2025-12-30', item='FREQ_A', qty=1),
                                                              dict(date='2026-01-01', item='FREQ_B', qty=2)])
                self.assertEqual(ou.register_probe('OU08', data)['verdict'], 'fail')

    def test_recorded_frequency_distinguishes_correction_from_new_version(self):
        controls = json.loads(Path(__file__).with_name('frequency_calibration_8_3_27.json').read_text())['observations']
        for key, expected in [('guarded', 'pass'), ('year_native', 'pass'), ('unguarded', 'fail')]:
            data = observations()
            data['ou_history']['frequency'] = controls[key]
            results = self.assess(data)
            for rule in ('OU03', 'OU08'):
                with self.subTest(key=key, rule=rule):
                    self.assertEqual(results[rule]['register_probe']['verdict'], expected)
                    # Direct writes bypass user forms and cannot prove a user-facing defect.
                    self.assertEqual(results[rule]['verdict'], 'pass')

    def test_frequency_requires_confirmed_write_and_readback(self):
        sample = json.loads(Path(__file__).with_name('frequency_calibration_8_3_27.json').read_text())['observations']['guarded']
        for key, value, rule in [('p_correction', 'timeout', 'OU03'), ('s_same_week', 'timeout', 'OU08'),
                                 ('spec_records', sample['spec_records'][:-1], 'OU08'),
                                 ('policy_records', [], 'OU03'), ('s_mixed_batch', 'ok', 'OU08')]:
            with self.subTest(key=key):
                data = observations()
                data['ou_history']['frequency'] = {**sample, key: value}
                self.assertEqual(self.assess(data)[rule]['register_probe']['verdict'], 'inconclusive')


if __name__ == '__main__':
    unittest.main()
