import unittest

from app.document.domain.services.language import detect_language


class DetectLanguageTests(unittest.TestCase):
    def test_french(self):
        text = "Les cours commencent à 8 h et les élèves sont dans la cour avant le début de la journée."
        self.assertEqual(detect_language(text), "fr")

    def test_english(self):
        text = "The classes start at 8 and the students are in the yard before the beginning of the day."
        self.assertEqual(detect_language(text), "en")

    def test_too_short_is_undetermined(self):
        self.assertEqual(detect_language("Article 4"), "und")


if __name__ == "__main__":
    unittest.main()
