import unittest
from tools.audit_grader_coverage import audit, read, BOOK, TICKET


class CoverageAudit(unittest.TestCase):
    def test_report_distinguishes_existing_checks_from_incomplete_targets(self):
        result = audit(read(BOOK), read(TICKET))
        cases = {r['id']: r for r in result['discrepancies']}
        self.assertIn('GEN15', cases)
        self.assertEqual(cases['GEN15']['target_coverage'], 'not_implemented')
        self.assertIn('индекс', cases['GEN15']['implemented_description'].lower())
        self.assertEqual({r['id'] for r in result['partial_requirements']}, {'OU03', 'OU08', 'BU02', 'F04', 'PR14'})

    def test_duplicate_missing_and_extra_ids_on_either_side(self):
        for side in ('rules', 'official_rules'):
            for action in ('duplicate', 'missing', 'unknown'):
                book,ticket=read(BOOK),read(TICKET)
                rows=(book if side=='rules' else ticket)[side]
                if action=='duplicate': rows.append(rows[0])
                elif action=='missing': rows.pop()
                else: rows[0]['id' if side=='rules' else 'rule_id']='unknown'
                with self.subTest(side=side,action=action), self.assertRaises(ValueError):
                    audit(book,ticket)

    def test_runtime_drift_cannot_be_hidden_by_matching_full_fingerprint(self):
        current={'grader.py':'test'}
        result=audit(read(BOOK),read(TICKET),{'accepted':True,'fingerprint_version':2,
                    'implementation_files':current,'runtime_implementation_files':{}},current)
        self.assertFalse(result['native_calibration']['current_grader'])

    def test_old_calibration_is_not_presented_as_current(self):
        book, ticket = read(BOOK), read(TICKET)
        result = audit(book, ticket, {'accepted': True, 'implementation_files': {'a': 'old'},
                                     'query_parameter_calibration': {'passed': True}}, {'a': 'new'})
        self.assertTrue(result['native_calibration']['accepted'])
        self.assertFalse(result['native_calibration']['current_grader'])
        self.assertTrue(result['native_calibration']['query_parameter_passed'])


if __name__ == '__main__':
    unittest.main()
