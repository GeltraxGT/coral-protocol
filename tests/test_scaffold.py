import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class ScaffoldTest(unittest.TestCase):
    def test_contract_exists(self):
        self.assertTrue((ROOT / "CONTRACT.md").exists())

    def test_licence_is_mit(self):
        self.assertIn("MIT License", (ROOT / "LICENSE").read_text())


if __name__ == "__main__":
    unittest.main()
