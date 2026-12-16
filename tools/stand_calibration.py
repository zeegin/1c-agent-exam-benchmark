"""Read the owner's one-off calibration without starting a worker or editing a receipt."""

from exam_bench.common import digest
from exam_bench.preflight import verify_calibration
from tools.demo_runner import alive, local_path, read

# In the full calibration the first four solutions each run twice. After the
# mutations, five separate controls emit their own summaries.
VARIANTS = ('one', 'two', 'sub', 'tab')
CONTROLS = (
    ('query-parameter', 'Параметры запросов'),
    ('periodicity', 'Периодичность регистров'),
    ('characteristics', 'Характеристики'),
    ('report-query', 'Запросы отчётов'),
    ('report-observer', 'Результаты отчётов'),
)


def runs(root):
    """Only local full runs with a supervisor receipt. Never infer activity from an old directory."""
    base = root / '.local/calibration'
    found = []
    for path in base.glob('*/status.json'):
        try:
            if not path.resolve().is_relative_to(base.resolve()):
                continue
            data = read(path)
            if isinstance(data, dict) and isinstance(data.get('started_at'), str):
                found.append((path.parent / 'evidence', data))
        except (OSError, ValueError):
            continue
    return sorted(found, key=lambda pair: pair[1]['started_at'], reverse=True)


def active(root):
    for folder, data in runs(root):
        if data.get('state') != 'running':
            continue
        pid = data.get('calibration_pid')
        if type(pid) is int and 0 < pid < 2**31 and alive(pid):
            return folder
    return None


def resolve(root, cfg, machine):
    """Use a verified matching full receipt in preference to the participant smoke test."""
    for folder, data in runs(root):
        if (data.get('state') != 'verified' or data.get('accepted') is not True
                or data.get('machine') != machine or not cfg.get('starter_dt_sha256')
                or data.get('starter_sha256') != cfg['starter_dt_sha256']):
            continue
        path = folder / 'summary.json'
        try:
            if not path.resolve().is_relative_to(folder.parent.resolve()) or digest(path) != data.get('summary_sha256'):
                continue
            report = read(path)
            if not isinstance(report, dict) or report.get('machine') != machine or report.get('mode', 'full') != 'full':
                continue
            verify_calibration(report)
            return dict(cfg, calibration=path.relative_to(root).as_posix()), report
        except (OSError, ValueError, KeyError):
            continue
    report = read(local_path(root, cfg['calibration']))
    verify_calibration(report)
    return cfg, report


def progress(folder):
    """A count of observed cases is useful even before the first grade.json exists."""
    from exam_bench import grader
    try:
        report = read(folder / 'progress.json')
    except (OSError, ValueError):
        report = {}
    if not isinstance(report, dict):
        report = {}
    positives = report.get('positives') or []
    negatives = report.get('negatives') or []
    complete = len(positives)
    total = 2 * len(VARIANTS)
    if complete < total:
        variant = VARIANTS[complete // 2]
        grade = folder / variant / f'grade-{complete % 2 + 1}'
        cases = {*grader.CASES, *grader.ou.CASES, *grader.pr.CASES, *grader.forms.CASES,
                 *grader.interface.CASES, grader.queries.CASE}
        observed = sum((grade / name / 'observations.json').is_file() for name in cases)
        return {'title': f'Правильные решения · прогон {complete + 1} из {total}',
                'label': 'Получено наблюдений', 'value': observed, 'total': len(cases)}
    for index, (name, title) in reversed(list(enumerate(CONTROLS))):
        if (folder / name).is_dir():
            done = index + int((folder / name / 'summary.json').is_file())
            return {'title': title if done < len(CONTROLS) else 'Проверяем итоговый протокол',
                    'label': 'Завершено дополнительных проверок', 'value': done, 'total': len(CONTROLS)}
    caught = sum(n.get('target_verdict') == 'fail' and n.get('runtime_observations_available') is True
                 and not n.get('syntax_or_adapter_errors') for n in negatives)
    return {'title': f'Решения с известными ошибками · обнаружено ошибок — {caught}',
            'label': 'Проверено решений', 'value': len(negatives), 'total': 65}
