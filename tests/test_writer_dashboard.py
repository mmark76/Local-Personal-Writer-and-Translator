"""Structural regression checks for the compact dashboard."""
from html.parser import HTMLParser
from pathlib import Path
import unittest

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"


class DashboardParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_menu = False
        self.header_buttons = set()
        self.menu_buttons = set()
        self.in_header = False
        self.titles = {}
        self.current_heading = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "header":
            self.in_header = True
        if tag == "details" and attrs.get("id") == "app-menu":
            self.in_menu = True
        if self.in_header and tag == "button":
            (self.menu_buttons if self.in_menu else self.header_buttons).add(attrs["id"])
        if tag == "h2" and attrs.get("id") in {"notes-heading", "draft-heading", "translation-heading"}:
            self.current_heading = attrs["id"]
            self.titles[self.current_heading] = ""

    def handle_data(self, data):
        if self.current_heading:
            self.titles[self.current_heading] += data

    def handle_endtag(self, tag):
        if tag == "details":
            self.in_menu = False
        if tag == "header":
            self.in_header = False
        if tag == "h2":
            self.current_heading = None


class DashboardTests(unittest.TestCase):
    def test_primary_header_actions_and_secondary_menu_are_separate(self):
        parser = DashboardParser()
        parser.feed((STATIC / "index.html").read_text(encoding="utf-8"))
        self.assertEqual(parser.header_buttons, {"refresh", "manage-models", "update-writer"})
        self.assertEqual(parser.menu_buttons, {"lang-el", "lang-en", "theme-toggle", "settings-open",
                                               "help-open", "info-open", "restart-local", "stop-local"})
        self.assertEqual(set(parser.titles), {"notes-heading", "draft-heading", "translation-heading"})
        self.assertIn("Writer", parser.titles["draft-heading"])
        self.assertIn("Translator", parser.titles["translation-heading"])

    def test_menu_language_label_and_stop_confirmation_preserved(self):
        translations = (STATIC / "i18n.js").read_text(encoding="utf-8")
        script = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn('"Μενού εφαρμογής":"Application menu"', translations)
        self.assertIn('window.confirm(window.translateUi("Να τερματιστεί η εφαρμογή;', script)
        self.assertIn('window.confirm(window.translateUi("Να γίνει επανεκκίνηση;', script)
        self.assertIn('event.key === "Escape"', script)


if __name__ == "__main__":
    unittest.main()
