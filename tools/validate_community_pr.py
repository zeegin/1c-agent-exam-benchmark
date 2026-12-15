"""Community result directories are append-only; revised assessments need a new ID."""
import os
import re
import subprocess
from tools.community_results import ROOT, executable, check_id


def check(base):
    if not re.fullmatch(r'[0-9a-fA-F]{40,64}', base):
        raise ValueError('A full base commit SHA is required')
    data = subprocess.check_output([executable('git'), 'diff', '--name-status', '-z', '--no-renames', base,
                                    'HEAD', '--', 'community/results'], cwd=ROOT)
    tokens = data.split(b'\0')
    added = set()
    for i in range(0, len(tokens) - 1, 2):
        if tokens[i] != b'A':
            raise ValueError('Existing community results cannot be modified or deleted; submit a new result ID')
        path = tokens[i + 1].decode()
        parts = path.split('/')
        if len(parts) < 4:
            raise ValueError('Files must belong to a submission directory')
        added.add(check_id(parts[2]))
    if not added:
        return
    if len(added) != 1:
        raise ValueError('Exactly one new submission per PR')
    folder = 'community/results/' + added.pop()
    if (folder + '/manifest.json').encode() not in tokens:
        raise ValueError('A new submission manifest is required')
    if subprocess.check_output([executable('git'), 'ls-tree', '-z', base, '--', folder], cwd=ROOT):
        raise ValueError('Cannot extend a published submission')


if __name__ == '__main__':
    check(os.environ['BASE_SHA'])
