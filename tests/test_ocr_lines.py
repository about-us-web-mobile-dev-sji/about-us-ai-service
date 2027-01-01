import unittest

from app.document.domain.entities.box import Box
from app.document.domain.ports.ocr_engine import OcrLine
from app.document.infrastructure.extraction.document_text_extractor import DocumentTextExtractor
from app.document.infrastructure.ocr.gemini_ocr_engine import parse_lines


class FakeLineOcr:
    def __init__(self, lines):
        self.lines = lines

    async def read_text(self, content, mime_type):
        return "\n".join(line.text for line in self.lines)

    async def read_lines(self, content, mime_type):
        return self.lines


class ParseLinesTests(unittest.TestCase):
    def test_converts_thousandths_into_page_proportions(self):
        lines = parse_lines('[{"text": "Article 4", "box_2d": [100, 50, 150, 500]}]')

        self.assertEqual(lines, [OcrLine("Article 4", Box(left=0.05, top=0.1, right=0.5, bottom=0.15))])

    def test_keeps_a_line_without_a_usable_box(self):
        lines = parse_lines('[{"text": "Sans zone"}, {"text": "Inversée", "box_2d": [500, 500, 100, 100]}]')

        self.assertEqual([line.box for line in lines], [None, None])

    def test_rejects_an_unusable_answer(self):
        self.assertIsNone(parse_lines("Voici le texte : Article 4"))
        self.assertIsNone(parse_lines('{"text": "pas une liste"}'))
        self.assertEqual(parse_lines("```json\n[]\n```"), [])


class ExtractorWithLinesTests(unittest.IsolatedAsyncioTestCase):
    async def test_scanned_image_words_carry_their_line_zone(self):
        first = Box(0.1, 0.1, 0.9, 0.15)
        second = Box(0.1, 0.2, 0.6, 0.25)
        ocr = FakeLineOcr([OcrLine("Les cours commencent", first), OcrLine("à 8 h", second)])

        [page] = await DocumentTextExtractor(ocr).extract(b"scan", "image/jpeg")

        self.assertEqual(page.text, "Les cours commencent\nà 8 h")
        self.assertEqual(len(page.words), len(page.text.split()))
        self.assertEqual([word.box for word in page.words], [first, first, first, second, second, second])

    async def test_no_zones_when_a_line_has_none(self):
        ocr = FakeLineOcr([OcrLine("Ligne", Box(0.1, 0.1, 0.5, 0.2)), OcrLine("Sans zone")])

        [page] = await DocumentTextExtractor(ocr).extract(b"scan", "image/png")

        self.assertEqual(page.words, ())
        self.assertEqual(page.text, "Ligne\nSans zone")


if __name__ == "__main__":
    unittest.main()
