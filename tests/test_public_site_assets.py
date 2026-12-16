import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.build_public_site import PUBLIC, ROOT, build_public
from tools.build_result_site import SITE_FILES


class PublicSiteAssetsTest(unittest.TestCase):
    def test_static_module_dependencies_are_published(self):
        # A missing ES module prevents the entire leaderboard from starting in a browser.
        html = ''.join((ROOT / 'site' / name).read_text(encoding='utf-8')
                       for name in ('leaderboard.html', 'report.html'))
        pending = re.findall(r'<script\b[^>]*\bsrc=["\']([^"\']+)["\']', html)
        visited = set()
        while pending:
            name = pending.pop()
            if name in visited:
                continue
            visited.add(name)
            self.assertIn(name, PUBLIC, f'{name} is required by the public site')
            self.assertIn(name, SITE_FILES)
            source = (ROOT / 'site' / name).read_text(encoding='utf-8')
            pending.extend(re.findall(r'^\s*import\s+(?:[^\n]*?\s+from\s+)?["\']\./([^"\']+)["\']', source, re.MULTILINE))

    def test_model_icons_are_local_in_both_builds(self):
        css = (ROOT / 'site/style.css').read_text(encoding='utf-8')
        images = set(re.findall(r'url\("([^"]+)"\)', css))
        images = {name for name in images if not name.startswith('data:')}
        self.assertTrue({'openai-black.svg', 'openai-white.svg', 'claude.png', 'grok.png'} <= images)
        for name in images:
            with self.subTest(asset=name):
                self.assertIn(name, PUBLIC)
                self.assertIn(name, SITE_FILES)
                self.assertTrue((ROOT / 'site' / name).is_file())

    def test_public_export_is_separate_from_local_stand(self):
        def fake_build(root, catalogue_only):
            self.assertTrue(catalogue_only)
            self.assertFalse((root / '.local').exists())
            dist = root / 'site/dist'
            dist.mkdir()
            for name in (*PUBLIC, 'measure.js', 'results.html'):
                src = ROOT / 'site' / name
                (dist / name).write_bytes(src.read_bytes() if src.exists() else b'{}')

        with tempfile.TemporaryDirectory() as temp, patch('tools.build_result_site.build', fake_build):
            root = Path(temp)
            for name in ('site', 'rules', 'starters', 'tasks', 'community', 'docs', 'profiles', 'harnesses', '.local'):
                (root / name).mkdir()
            target = build_public(root)
            html = (target / 'index.html').read_text(encoding='utf-8')
            self.assertEqual(html, (target / 'leaderboard.html').read_text(encoding='utf-8'))
            report = (target / 'report.html').read_text(encoding='utf-8')
            self.assertIn('data-site="public"', report)
            self.assertNotIn('data-site="public"', (ROOT / 'site/report.html').read_text(encoding='utf-8'))
            self.assertIn('data-site="public"', html)
            self.assertNotIn('data-site="public"', (ROOT / 'site/leaderboard.html').read_text(encoding='utf-8'))
            for name in ('measure.js', 'submit.js', 'results.html', 'inputs.html', 'checks.html'):
                self.assertFalse((target / name).exists())
            for name in re.findall(r'<(?:img|link)\b[^>]*?(?:href|src)="([^"?]+)', html + report):
                self.assertIn(name, SITE_FILES)
                self.assertEqual((target / name).read_bytes(), (ROOT / 'site' / name).read_bytes())
