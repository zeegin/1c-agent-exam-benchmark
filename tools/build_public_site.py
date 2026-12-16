"""Build Pages from community packages only, even when invoked in a populated local checkout.

Pages includes comparison and scoring help. Task materials and local controls stay on the stand.
"""
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ('report.html', 'report.css', 'report.js', 'report-data.js', 'leaderboard.html', 'leaderboard.js', 'comparison.js', 'nav.js', 'style.css', 'community.json',
          'penalty-cards.js', 'penalty-info.json', 'source-viewer.js', 'api-cost.js',
          'result-catalog.json', 'result-catalog.js', 'mark.svg', 'stack.webp',
          'openai-black.svg', 'openai-white.svg', 'claude.png', 'grok.png')
sys.path.insert(0, str(ROOT))


def build_public(root=ROOT):
    from tools.build_result_site import build
    # The public builder cannot see .local, credentials, logs or in-flight attempts.
    with tempfile.TemporaryDirectory(prefix='public-site-') as td:
        clean = Path(td)
        for name in ('site', 'rules', 'starters', 'tasks', 'community', 'docs', 'profiles', 'harnesses'):
            shutil.copytree(root / name, clean / name, ignore=shutil.ignore_patterns('dist', 'dist-public', '.dist-staging', '__pycache__', '*.zip'))
        build(clean, catalogue_only=True)
        dist = clean / 'site/dist'
        target = root / 'site/dist-public'
        if target.exists(): shutil.rmtree(target)
        target.mkdir(parents=True)
        for name in PUBLIC:
            shutil.copyfile(dist / name, target / name)
        for name in ('leaderboard.html', 'report.html'):
            page = (dist / name).read_text(encoding='utf-8').replace(
                '<html ', '<html data-site="public" ', 1)
            if 'data-site="public"' not in page:
                raise ValueError(f'Missing public site marker in {name}')
            (target / name).write_text(page, encoding='utf-8')
        shutil.copyfile(target / 'leaderboard.html', target / 'index.html')
        if (dist / 'community-downloads').is_dir():
            shutil.copytree(dist / 'community-downloads', target / 'community-downloads')
        (target / '.nojekyll').touch()
    return target


if __name__ == '__main__':
    print(build_public())
