import json
import os
import unittest

import helpers  # noqa: F401 - makes prw_lib importable

from prw_lib import versions

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFESTS = (".claude-plugin/plugin.json", "plugin.json")


def load(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as file:
        return json.load(file)


class Plugin(unittest.TestCase):
    def test_versions_agree(self):
        """Claude Code updates an installed plugin only when the version in its manifest changes."""
        with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as file:
            version = file.read().strip()
        for path in MANIFESTS:
            self.assertEqual(load(path)["version"], version, path)

        for skill in ("prep-pr", "document-pr", "merge-pr", "prep-and-merge-pr"):
            with open(os.path.join(ROOT, "skills", skill, "scripts/prw_lib/data/VERSION"), encoding="ascii") as file:
                self.assertEqual(file.read().strip(), version, skill)

    def test_merge_pr_finds_the_manifests(self):
        for path in MANIFESTS:
            self.assertIn(os.path.basename(path), versions.MANIFESTS)

    def test_manifests_describe_the_same_plugin(self):
        entry, = load(".claude-plugin/marketplace.json")["plugins"]
        # Claude Code follows this map for people who installed the plugin under its old name. Never remove an entry.
        self.assertEqual(load(".claude-plugin/marketplace.json")["renames"]["pr-workflow"], entry["name"])
        # A version here would be ignored, because the one in plugin.json wins.
        self.assertNotIn("version", entry)
        for path in MANIFESTS:
            manifest = load(path)
            self.assertEqual((manifest["name"], manifest["description"]), (entry["name"], entry["description"]), path)


if __name__ == "__main__":
    unittest.main()
