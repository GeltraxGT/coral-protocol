import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / "web" / "index.html"
INDEX = ROOT / "index.html"


class DemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.web = WEB.read_text(encoding="utf-8") if WEB.exists() else ""
        cls.index = INDEX.read_text(encoding="utf-8") if INDEX.exists() else ""

    def test_files_exist(self):
        self.assertTrue(WEB.is_file(), "web/index.html missing")
        self.assertTrue(INDEX.is_file(), "root index.html missing")

    def test_no_external_resources(self):
        # The SVG favicon's xmlns namespace identifier is never fetched;
        # strip it before checking for real external references.
        for name, text in (("web/index.html", self.web), ("index.html", self.index)):
            stripped = text.replace("http://www.w3.org/2000/svg", "")
            self.assertNotIn("http://", stripped, name)
            self.assertNotIn("https://", stripped, name)
            self.assertNotRegex(stripped, r'(?:src|href)\s*=\s*["\']//', name)
            self.assertNotRegex(
                stripped, r'<(?:script|link|img)[^>]+(?:src|href)\s*=\s*["\'](?!data:|web/)',
                name,
            )

    def test_simulation_label_present(self):
        self.assertIn("In-browser simulation", self.web)

    def test_redirect_present(self):
        self.assertIn('url=web/', self.index)
        self.assertIn('href="web/"', self.index)

    def test_favicon_inline_no_404(self):
        self.assertIn('rel="icon"', self.web)
        self.assertIn("data:image/svg+xml", self.web)
        self.assertIn('rel="icon"', self.index)

    def test_policies_and_scenarios(self):
        for policy in ("coral", "monolith", "microservices"):
            self.assertIn(f'data-policy="{policy}"', self.web)
        for scenario in ("calm_growth", "heatwave", "storm"):
            self.assertIn(f'data-scenario="{scenario}"', self.web)

    def test_same_seeded_trace(self):
        # One trace generated up front; every policy replays it.
        self.assertIn("makeTrace", self.web)
        self.assertIn("SEED = 42", self.web)
        self.assertIn("same seeded", self.web)

    def test_mechanics_named_in_words(self):
        lowered = self.web.lower()
        for word in ("accret", "symbiont", "bleach", "storm", "regrow"):
            self.assertIn(word, lowered)
        # Status/counters are words, not colour alone.
        self.assertIn('id="status"', self.web)
        self.assertIn("aria-live", self.web)
        for counter in ("Availability", "Capacity", "Health", "Symbionts"):
            self.assertIn(counter, self.web)

    def test_loading_keyboard_reduced_motion(self):
        self.assertIn('id="loading"', self.web)
        self.assertIn("prefers-reduced-motion", self.web)
        self.assertIn("keydown", self.web)
        self.assertIn("<canvas", self.web)
        # Buttons are native (Tab-reachable) with pressed state.
        self.assertIn("aria-pressed", self.web)


if __name__ == "__main__":
    unittest.main()
