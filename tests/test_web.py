from __future__ import annotations

import unittest
import json
from pathlib import Path


class WebEntryTests(unittest.TestCase):
    def test_visible_name_is_consistent(self) -> None:
        root = Path(__file__).resolve().parent.parent
        html = (root / "app/web/index.html").read_text(encoding="utf-8")
        ui = json.loads((root / "app/ui/config").read_text(encoding="utf-8"))
        manifest = (root / "manifest").read_text(encoding="utf-8")
        self.assertIn("<title>硬件树查看器</title>", html)
        self.assertEqual(ui[".url"]["fndevviewer.main"]["title"], "硬件树查看器")
        self.assertIn("display_name=硬件树查看器", manifest)

    def test_assets_use_gateway_absolute_paths(self) -> None:
        html = (Path(__file__).resolve().parent.parent / "app/web/index.html").read_text(encoding="utf-8")
        self.assertIn('href="/app/fndevviewer/styles.css?v=1.0.4"', html)
        self.assertIn('src="/app/fndevviewer/app.js?v=1.0.4"', html)
        self.assertNotIn('href="styles.css"', html)
        self.assertNotIn('src="app.js"', html)

    def test_tree_and_detail_panels_are_scrollable(self) -> None:
        root = Path(__file__).resolve().parent.parent
        css = (root / "app/web/styles.css").read_text(encoding="utf-8")
        script = (root / "app/web/app.js").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.tree-panel\s*\{[^}]*min-height:\s*0")
        self.assertRegex(css, r"\.tree-scroll\s*\{[^}]*min-height:\s*0;[^}]*overflow-y:\s*auto")
        self.assertRegex(css, r"\.detail-panel\s*\{[^}]*min-height:\s*0;[^}]*overflow-y:\s*auto")
        self.assertIn('addEventListener("wheel"', script)
        self.assertIn("scroller.scrollTop += event.deltaY", script)


if __name__ == "__main__":
    unittest.main()
