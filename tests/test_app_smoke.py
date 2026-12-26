"""Syntax, AST hygiene, and conditional Streamlit AppTest smoke tests for app.py."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

APP_PATH = Path("app.py")
REQUIREMENTS_PATH = Path("requirements.txt")

_FORBIDDEN_IMPORTS = {
    "requests",
    "bs4",
    "playwright",
    "urllib",
    "pipeline.geocoder",
    "pipeline.sources",
}


class AppStaticHygieneTest(unittest.TestCase):
    def test_app_parses_and_uses_maplibre_without_runtime_scraping(self) -> None:
        source = APP_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(APP_PATH))

        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)

        for mod in _FORBIDDEN_IMPORTS:
            self.assertFalse(
                any(i == mod or i.startswith(mod + ".") for i in imported),
                f"app.py must not import runtime scraping/geocoding module '{mod}'",
            )

        self.assertIn("src", imported)
        self.assertIn("scatter_map", source)
        self.assertNotIn("scatter_geo", source)
        self.assertNotIn("zintellect", source.lower())
        self.assertNotIn("nominatim", source.lower())
        self.assertNotIn("sci-intern-db", source.lower())
        self.assertIn("STEMCompass", source)

    def test_requirements_slim_and_maplibre_capable(self) -> None:
        reqs = REQUIREMENTS_PATH.read_text(encoding="utf-8").lower()
        self.assertIn("streamlit", reqs)
        self.assertIn("pandas", reqs)
        self.assertIn("plotly>=5.24", reqs)
        self.assertNotIn("requests", reqs)
        self.assertNotIn("beautifulsoup4", reqs)


def _streamlit_available() -> bool:
    try:
        import streamlit.testing.v1  # noqa: F401
        return True
    except ImportError:
        return False


class AppRuntimeSmokeTest(unittest.TestCase):
    @unittest.skipUnless(_streamlit_available(), "streamlit not installed in this environment (runs in CI)")
    def test_streamlit_apptest_loads_without_exception(self) -> None:
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file(str(APP_PATH), default_timeout=20)
        at.run()
        self.assertFalse(at.exception, f"Streamlit AppTest raised: {at.exception}")
        self.assertTrue(any("STEMCompass" in t.value for t in at.title))


if __name__ == "__main__":
    unittest.main()
