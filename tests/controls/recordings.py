"""Use stored observations in detector tests without starting 1C."""
import contextlib
import json
from pathlib import Path
from exam_bench import grader


@contextlib.contextmanager
def stored_platform(observations):
    """1C replaced by the stored observations of one run; everything after observation is the current grader."""
    current = {}

    @contextlib.contextmanager
    def workspace(root):
        current['case'] = Path(root).name
        yield Path(root)

    class Replayed:
        def __init__(self, binary, path, timeout): pass
        def restore(self, ib, starter): pass
        def load(self, ib, source): pass
        def command(self, args, label, confined=None):
            Path(args[-1]).write_text(json.dumps(observations[current['case']], ensure_ascii=False), encoding='utf-8')

    saved = grader.case_workspace, grader.OneC, grader.inject
    grader.case_workspace, grader.OneC, grader.inject = workspace, Replayed, lambda source, target, *a, **k: target
    try:
        yield
    finally:
        grader.case_workspace, grader.OneC, grader.inject = saved


def replay_run(source_dir, grade_ref, folder, evidence):
    stored = json.loads((source_dir / grade_ref).read_text(encoding='utf-8'))
    observations = {**stored['observations'], **{k: {'error': v.get('message', 'stored error')} for k, v in stored['errors'].items()}}
    binding = json.loads((source_dir / folder / 'binding.json').read_text(encoding='utf-8-sig'))
    with stored_platform(observations):
        return grader.grade(source_dir / folder / 'src', binding, None, None, evidence, list(observations)), stored
