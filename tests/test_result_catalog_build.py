import json
import tempfile
import unittest
from pathlib import Path

from tools.build_result_site import result_catalog
from tools.serve_result_site import watch_signature


class ResultCatalogBuildTest(unittest.TestCase):
    def test_catalog_uses_shipped_agent_models_and_harness_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(result_catalog(root))
            (root / 'profiles').mkdir()
            (root / 'harnesses').mkdir()
            (root / 'profiles/agents.json').write_text(json.dumps({'agents': {
                'codex': {'models': [{'id': 'model-a'}]}, 'claude': {'models': [{'id': 'model-b'}]}
            }}))
            (root / 'harnesses/profile.json').write_text(json.dumps({'id': 'harness-a'}))
            self.assertEqual(result_catalog(root), {
                'agents': {'codex': {'models': ['model-a']}, 'claude': {'models': ['model-b']}},
                'harnesses': ['none', 'harness-a'],
            })

    def test_watch_detects_catalog_changes_and_harness_addition_removal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'site').mkdir()
            (root / 'profiles').mkdir()
            (root / 'harnesses').mkdir()
            (root / 'site/catalogue.json').write_text(json.dumps({'assessments': [], 'exclusions': [], 'tasks': []}))
            agents = root / 'profiles/agents.json'
            agents.write_text('{"agents":{}}')
            before = watch_signature(root, True)
            agents.write_text('{"agents":{"codex":{}}}')
            after_agent = watch_signature(root, True)
            self.assertNotEqual(before, after_agent)
            harness = root / 'harnesses/custom.json'
            harness.write_text('{"id":"custom"}')
            self.assertNotEqual(after_agent, watch_signature(root, True))
            harness.unlink()
            self.assertEqual(after_agent, watch_signature(root, True))


if __name__ == '__main__':
    unittest.main()
