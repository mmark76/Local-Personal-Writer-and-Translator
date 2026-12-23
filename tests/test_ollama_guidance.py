"""Contract checks for the optional, contextual Ollama setup guidance."""
from html.parser import HTMLParser
from pathlib import Path
import unittest


STATIC = Path(__file__).resolve().parents[1] / "app" / "static"


class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.by_id = {}

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if "id" in attributes:
            self.by_id[attributes["id"]] = (tag, attributes)


class OllamaGuidanceTests(unittest.TestCase):
    def test_setup_actions_are_hidden_until_needed_and_use_official_link(self):
        parser = Controls()
        parser.feed((STATIC / "index.html").read_text(encoding="utf-8"))
        for prefix in ("writer", "translator"):
            _, block = parser.by_id[f"{prefix}-ollama-guidance"]
            self.assertIn("hidden", block)
            tag, link = parser.by_id[f"{prefix}-ollama-install"]
            self.assertEqual(tag, "a")
            self.assertEqual(link["href"], "https://ollama.com/download")
            self.assertEqual(link["target"], "_blank")
            self.assertIn("noopener", link["rel"].split())
            for action in ("refresh", "model", "alternative"):
                tag, attrs = parser.by_id[f"{prefix}-ollama-{action}"]
                self.assertEqual(tag, "button")
                self.assertEqual(attrs["type"], "button")

    def test_guidance_states_and_alternatives_are_translated(self):
        translations = (STATIC / "i18n.js").read_text(encoding="utf-8")
        for text in (
            "Ollama is unavailable or could not be verified.",
            "Ollama responded, but no verified local model was found.",
            "Install Ollama (if needed)",
            "Install a model",
            "Use Offline NLG",
            "Use Argos (installed)",
        ):
            self.assertIn(text, translations)


if __name__ == "__main__":
    unittest.main()
