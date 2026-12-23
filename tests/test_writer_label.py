"""Regression coverage for language-neutral Writer and Translator actions."""
from html.parser import HTMLParser
from pathlib import Path
import unittest


STATIC = Path(__file__).resolve().parents[1] / "app" / "static"


class ActionButtonParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active_id = None
        self.labels = {"write": [], "translate": [], "refresh": []}

    def handle_starttag(self, tag, attrs):
        button_id = dict(attrs).get("id")
        if tag == "button" and button_id in self.labels:
            self.active_id = button_id

    def handle_endtag(self, tag):
        if tag == "button":
            self.active_id = None

    def handle_data(self, data):
        if self.active_id:
            self.labels[self.active_id].append(data)


class WriterLabelTests(unittest.TestCase):
    def test_action_buttons_and_english_translations_are_language_neutral(self):
        parser = ActionButtonParser()
        parser.feed((STATIC / "index.html").read_text(encoding="utf-8"))
        self.assertEqual("".join(parser.labels["write"]).strip(), "Δημιουργία κειμένου →")
        self.assertEqual("".join(parser.labels["translate"]).strip(), "Μετάφραση →")
        translations = (STATIC / "i18n.js").read_text(encoding="utf-8")
        self.assertIn('"Δημιουργία κειμένου":"Generate text"', translations)
        self.assertIn('"Μετάφραση":"Translate"', translations)
        self.assertEqual("".join(parser.labels["refresh"]).strip(), "Ανανέωση μοντέλων")
        self.assertIn('"Ανανέωση μοντέλων":"Refresh models"', translations)
        self.assertNotIn('"Generate Greek text"', translations)

    def test_direction_change_does_not_replace_translation_button_label(self):
        script = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertNotIn('el("translate").textContent', script)

    def test_writer_approval_preserves_translation_eligibility_distinction(self):
        script = (STATIC / "app.js").read_text(encoding="utf-8")
        translations = (STATIC / "i18n.js").read_text(encoding="utf-8")
        self.assertIn('draftLanguage === "en" ? "Το προσχέδιο εγκρίθηκε." : "Εγκρίθηκε για μετάφραση."', script)
        self.assertIn('"Το προσχέδιο εγκρίθηκε.":"Draft approved."', translations)
        self.assertIn('"Εγκρίθηκε για μετάφραση.":"Approved for translation."', translations)


if __name__ == "__main__":
    unittest.main()
