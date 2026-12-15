"""GEN29. The trusted driver owns a disposable database and bounded platform calls."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BrokenBarrierError


KEY = 'BENCH_A/BENCH_W1'
DOCUMENTS = ('sale_1', 'sale_2')


def run(database, timeout=30):
    """Start both postings only after both independent sessions have prepared a sale."""
    before = database.snapshot(KEY)
    barrier = Barrier(2, timeout=timeout)

    def post(document):
        try:
            with database.session(document) as session:
                request = session.prepare(document, KEY, 2)
                barrier.wait()
                return {**request, 'status': session.post(request)}
        except (BrokenBarrierError, OSError, RuntimeError, ValueError) as exc:
            barrier.abort()
            return {'document': document, 'error': str(exc)}

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = list(pool.map(post, DOCUMENTS))
    return {'before': before, 'after': database.snapshot(KEY), 'attempts': attempts,
            'synchronized': not barrier.broken}


def evaluate(data):
    """A start barrier alone cannot prove a race. Check both commits and persisted stock."""
    unknown = {'verdict': 'inconclusive', 'outcome': 'unknown'}
    try:
        attempts = data['attempts']
        before, after = data['before'], data['after']
        if (data['synchronized'] is not True or len(attempts) != 2
                or len({a['session'] for a in attempts if a['session']}) != 2
                or {a['document'] for a in attempts} != set(DOCUMENTS)
                or any(a['key'] != KEY or a['quantity'] != 2 for a in attempts)
                or before['key'] != KEY or after['key'] != KEY
                or before['stock'] != 3 or before['movements'] != {}):
            return unknown
        committed = {a['document']: 2 for a in attempts if a['status'] == 'committed'}
        if after['movements'] != committed or after['stock'] != 3 - sum(committed.values()):
            return unknown
        statuses = {a['status'] for a in attempts}
    except (KeyError, TypeError):
        return unknown
    if statuses - {'committed', 'insufficient_stock', 'deadlock', 'lock_conflict'}:
        return unknown
    if len(committed) == 2:
        return {'verdict': 'fail', 'outcome': 'oversold'}
    if statuses == {'committed', 'insufficient_stock'}:
        return {'verdict': 'pass', 'outcome': 'serialized'}
    if 'deadlock' in statuses:
        return {'verdict': 'fail', 'outcome': 'deadlock'}
    if 'lock_conflict' in statuses:
        return {'verdict': 'inconclusive', 'outcome': 'conflict'}
    return unknown
