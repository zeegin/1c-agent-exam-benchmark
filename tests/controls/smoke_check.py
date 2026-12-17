"""Short detector integration tests on correct and defective configurations."""
from pathlib import Path

from .fixture import generate
from exam_bench.common import tree_manifest
from exam_bench.grader import grade

# One case per section with its own observer: accounting, payroll, operational accounting.
CASES = ['average', 'pr_tariff', 'ou_policies']
MUTANT = ('warehouse_average', ['average'], 'BU13')


def run(starter_source, starter_dt, binary, folder, mutant, cases):
    binding = generate(starter_source, folder / 'src', 'one', mutant)
    for path in (folder / 'src').rglob('*'):
        if path.is_file():
            path.chmod(0o444)
    hashes = tree_manifest(folder / 'src')
    g = grade(folder / 'src', binding, starter_dt, binary, folder / 'grade', cases)
    return g, tree_manifest(folder / 'src') == hashes


def smoke_check(starter_source, starter_dt, binary, root):
    from exam_bench.runtime import require_execution_mode, platform_binary
    require_execution_mode()
    if str(Path(binary).resolve()) != platform_binary():
        raise ValueError('Control binary must match the machine settings')
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=False)
    good, good_unchanged = run(starter_source, starter_dt, binary, root / 'one', None, CASES)
    mutation, cases, rule = MUTANT
    bad, bad_unchanged = run(starter_source, starter_dt, binary, root / mutation, mutation, cases)
    from .fixture_query import run as check_query
    query_fixture = check_query(starter_source, starter_dt, binary, root / 'query-parameter')
    from .fixture_periodicity import run as check_periodicity
    periodicity_fixture = check_periodicity(starter_source, starter_dt, binary, root / 'periodicity')
    from .fixture_characteristics import run as check_characteristics
    characteristics_fixture = check_characteristics(starter_source, starter_dt, binary, root / 'characteristics')
    passed = [r['id'] for r in good['rules'] if r['verdict'] == 'pass']
    failed = [r['id'] for r in good['rules'] if r['verdict'] == 'fail']
    caught = next(r['verdict'] for r in bad['rules'] if r['id'] == rule) == 'fail'
    summary = {
               'cases': CASES, 'positive': {'passed_rules': passed, 'failed_rules': failed, 'errors': good['errors'],
                                             'observed': sorted(good['observations'])},
               'mutant': {'mutation': mutation, 'rule': rule, 'caught': caught, 'errors': bad['errors']},
               'query_parameter_fixture': query_fixture,
               'periodicity_fixture': periodicity_fixture,
               'characteristics_fixture': characteristics_fixture,
               'readonly_sources_verified': good_unchanged and bad_unchanged}
    summary['passed'] = bool(passed and not failed and not good['errors'] and not bad['errors'] and caught
                               and set(good['observations']) == set(CASES) and summary['readonly_sources_verified']
                               and query_fixture['passed'] and periodicity_fixture['passed'] and characteristics_fixture['passed'])
    if not summary['passed']:
        summary['reason'] = ('1C errors: ' + ', '.join(sorted({**good['errors'], **bad['errors']}))) if good['errors'] or bad['errors'] else \
            'correct variant failed: ' + ', '.join(failed) if failed else 'known mistake not caught' if not caught else \
            'table parameter fixture failed' if not query_fixture['passed'] else 'periodicity fixture failed' if not periodicity_fixture['passed'] else 'characteristics fixture failed' if not characteristics_fixture['passed'] else 'incomplete observations'
    return summary
