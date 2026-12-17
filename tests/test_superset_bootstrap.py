"""Contract test for idempotent Superset admin detection."""

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SupersetBootstrapTests(unittest.TestCase):
    def test_admin_detection_parses_username_field_not_first_column(self):
        script = (ROOT / "superset" / "bootstrap.sh").read_text(encoding="utf-8")
        self.assertIn("/^username:/", script)
        self.assertIn("sub(/^username:[[:space:]]*/, \"\")", script)
        self.assertIn("if ($0 == target) found = 1", script)
        self.assertNotIn("awk '{print $1}'", script)


if __name__ == "__main__":
    unittest.main()
