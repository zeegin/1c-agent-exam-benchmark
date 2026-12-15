import threading
import unittest
from contextlib import contextmanager

from exam_bench import stock_race


class Inventory:
    def __init__(self, mode):
        self.mode = mode
        self.lock = threading.Lock()
        self.readers = threading.Barrier(2)
        self.stock = 3
        self.movements = {}

    @contextmanager
    def session(self, document):
        yield self

    def prepare(self, document, key, quantity):
        return {'session': str(threading.get_ident()), 'document': document, 'key': key, 'quantity': quantity}

    def post(self, request):
        doc, qty = request['document'], request['quantity']
        observed = self.stock
        if self.mode == 'race':
            self.readers.wait(timeout=2)
        with self.lock:
            if (observed if self.mode == 'race' else self.stock) < qty:
                return self.mode
            self.stock -= qty
            self.movements[doc] = qty
            return 'committed'

    def snapshot(self, key):
        return dict(key=key, stock=self.stock, movements=self.movements.copy())


class StockRace(unittest.TestCase):
    def test_two_sessions(self):
        for mode, expected, verdict in [('insufficient_stock', 'serialized', 'pass'), ('race', 'oversold', 'fail'),
                                        ('lock_conflict', 'conflict', 'inconclusive'), ('deadlock', 'deadlock', 'fail'),
                                        ('timeout', 'unknown', 'inconclusive')]:
            with self.subTest(mode=mode):
                evidence = stock_race.run(Inventory(mode))
                result = stock_race.evaluate(evidence)
                self.assertEqual((result['outcome'], result['verdict']), (expected, verdict))

    def test_unconfirmed_or_inconsistent_writes(self):
        for mutation in ('session', 'document', 'key', 'quantity', 'barrier', 'opening', 'leak', 'missing'):
            data = stock_race.run(Inventory('insufficient_stock'))
            a, b = data['attempts']
            if mutation in ('session', 'document'):
                b[mutation] = a[mutation]
            elif mutation in ('key', 'quantity'):
                b[mutation] = 'other'
            elif mutation == 'barrier':
                data['synchronized'] = False
            elif mutation == 'opening':
                data['before']['stock'] = 5
            elif mutation == 'missing':
                del data['after']
            else:
                data['after']['movements']['other'] = 2
            with self.subTest(mutation=mutation):
                self.assertEqual(stock_race.evaluate(data)['verdict'], 'inconclusive')
