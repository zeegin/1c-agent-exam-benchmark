from contextlib import contextmanager
from pathlib import Path
import unittest
from unittest.mock import patch

from exam_bench import gates


BINDING = {'objects': {'sale': 'Document.Sale', 'ledger': 'AccountingRegister.Ledger'},
           'ou': {'objects': {'receipt': 'Document.Receipt'}},
           'pr': {'objects': {'payment': 'Document.Payment'}},
           'interface': {'sections': {'bu': 'Subsystem.B', 'ou': 'Subsystem.O', 'pr': 'Subsystem.P'}}}


class Stand:
    def __init__(self, mutation=None):
        self.mutation = mutation
        self.opened = []
        self.commands = []

    @contextmanager
    def open_client(self, kind, infobase, binding):
        self.kind = kind
        self.opened.append(kind)
        if self.mutation == 'timeout' and kind == 'thin':
            raise TimeoutError('client unavailable')
        yield self

    def open_command(self, subsystem, obj):
        self.commands.append((self.kind, subsystem, obj))
        return not (self.kind == 'web' and obj == 'AccountingRegister.Ledger' and self.mutation == 'hidden')

    def open_demo(self, subsystem, documents):
        if self.kind == 'thin' and self.mutation == 'no_demo' and subsystem == 'Subsystem.O':
            return {'opened': False}
        return {'opened': True, 'posted': True, 'object': documents[0], 'ref': 'demo'}


class FullClients(unittest.TestCase):
    def test_compile_only_is_not_a_full_run(self):
        with patch.object(gates, 'starter_for'), patch.object(gates, 'starter_origin', return_value={'passed': True}), \
                patch.object(gates, 'load_gate', return_value={'status': 'loaded'}), \
                patch.object(gates, 'clients_gate', return_value={'status': 'compiles'}), \
                patch.object(gates, 'demo_data', return_value={'status': 'present'}):
            for stand, expected in [(None, 'not_run'), (Stand(), 'pass'), (Stand('hidden'), 'fail')]:
                result, ticket, allowed = gates.check_all('.', BINDING, None, None, '.', stand=stand)
                self.assertEqual(result['clients']['status'], 'compiles')
                self.assertEqual(result['client_scenarios']['status'], expected)
                self.assertTrue(allowed)  # A17 still prices compilation only
                self.assertIsNone(ticket)

    def test_both_clients_and_all_commands(self):
        stand = Stand()
        result = gates.client_scenarios(stand, Path('ib'), BINDING)
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(stand.opened, ['thin', 'web'])
        self.assertEqual(len(set(stand.commands)), 8)
        for kind in stand.opened:
            self.assertEqual(set(result[kind]['demo']), {'bu', 'ou', 'pr'})

    def test_mutations_and_infrastructure_are_distinct(self):
        for mutation, thin, web in [('timeout', 'inconclusive', 'pass'), ('hidden', 'pass', 'fail'),
                                    ('no_demo', 'fail', 'pass')]:
            result = gates.client_scenarios(Stand(mutation), Path('ib'), BINDING)
            self.assertEqual((result['thin']['status'], result['web']['status']), (thin, web))
        result = gates.client_scenarios(Stand(), Path('ib'), {})
        self.assertEqual(result['status'], 'inconclusive')

    def test_unconfirmed_client_or_demo_cannot_pass(self):
        class WrongClient(Stand):
            @contextmanager
            def open_client(self, kind, infobase, binding):
                self.kind = 'thin'
                yield self

        result = gates.client_scenarios(WrongClient(), Path('ib'), BINDING)
        self.assertEqual(result['web']['status'], 'inconclusive')
        shared = {**BINDING, 'ou': {'objects': {'receipt': 'Document.Sale'}}}
        result = gates.client_scenarios(Stand(), Path('ib'), shared)
        self.assertEqual(result['status'], 'inconclusive')
