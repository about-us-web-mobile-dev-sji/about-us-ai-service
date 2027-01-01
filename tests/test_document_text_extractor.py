import unittest

import pypdfium2 as pdfium

from app.document.domain.exceptions.indexing_errors import (
    PermanentIndexingError,
    UnsupportedFileType,
)
from app.document.infrastructure.extraction.document_text_extractor import (
    MAX_OCR_PAGES,
    DocumentTextExtractor,
)
from tests.pdf_factory import make_pdf

LONG_TEXT = "Le reglement interieur de l'ecole est affiche a l'entree du batiment"


class DocumentTextExtractorTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_pdf_text_has_word_coordinates(self) -> None:
        pdf = make_pdf(
            [[(72, 720, LONG_TEXT), (72, 700, "Deuxieme ligne de la page un")]]
        )

        pages = await DocumentTextExtractor().extract(pdf, "application/pdf")

        page = pages[0]
        self.assertEqual([word.text for word in page.words], page.text.split())
        first = page.words[0]
        self.assertEqual(first.text, "Le")
        self.assertAlmostEqual(first.box.left, 72 / 612, delta=0.005)
        self.assertAlmostEqual(first.box.top, (792 - 729) / 792, delta=0.01)
        for word in page.words:
            box = word.box
            self.assertTrue(
                0 <= box.left < box.right <= 1
                and 0 <= box.top < box.bottom <= 1
            )
        self.assertGreater(page.words[-1].box.top, first.box.bottom)

    async def test_each_pdf_page_keeps_its_page_number(self) -> None:
        pdf = make_pdf(
            [
                [(72, 720, LONG_TEXT)],
                [(72, 720, "Page deux : " + LONG_TEXT)],
            ]
        )

        pages = await DocumentTextExtractor().extract(pdf, "application/pdf")

        self.assertEqual([page.page for page in pages], [1, 2])
        self.assertTrue(pages[1].text.startswith("Page deux"))

    async def test_scanned_page_has_no_extracted_text(self) -> None:
        pdf = make_pdf([[(72, 720, LONG_TEXT)], []])

        pages = await DocumentTextExtractor().extract(pdf, "application/pdf")

        self.assertEqual([page.text.replace("\u2019", "'") for page in pages], [LONG_TEXT, ""])

    async def test_images_are_unsupported(self) -> None:
        with self.assertRaises(UnsupportedFileType):
            await DocumentTextExtractor().extract(b"image bytes", "image/png")

    async def test_invalid_pdf_is_a_permanent_error(self) -> None:
        with self.assertRaises(PermanentIndexingError):
            await DocumentTextExtractor().extract(b"not a pdf", "application/pdf")

    async def test_unsupported_type_is_rejected(self) -> None:
        with self.assertRaises(UnsupportedFileType):
            await DocumentTextExtractor().extract(b"hello", "text/plain")



class FakeOcr:
    def __init__(self, text: str = "Texte lu par OCR") -> None:
        self.text = text
        self.calls: list[tuple[bytes, str]] = []

    async def read_text(self, content: bytes, mime_type: str) -> str:
        self.calls.append((content, mime_type))
        return self.text


class DocumentTextExtractorOcrTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_scanned_pages_go_to_ocr(self) -> None:
        pdf = make_pdf([[(72, 720, LONG_TEXT)], []])  # page 1 native, page 2 blanche
        ocr = FakeOcr()

        pages = await DocumentTextExtractor(ocr).extract(pdf, "application/pdf")

        self.assertEqual(len(ocr.calls), 1)
        sent, mime_type = ocr.calls[0]
        self.assertEqual(mime_type, "application/pdf")
        self.assertEqual(len(pdfium.PdfDocument(sent)), 1)  # une seule page envoyée
        self.assertEqual([page.page for page in pages], [1, 2])
        self.assertTrue(pages[0].words)  # le texte natif garde ses coordonnées
        self.assertEqual(pages[1].text, "Texte lu par OCR")
        self.assertEqual(pages[1].words, ())  # l'OCR ne donne pas de coordonnées

    async def test_native_pdf_never_calls_ocr(self) -> None:
        ocr = FakeOcr()
        await DocumentTextExtractor(ocr).extract(
            make_pdf([[(72, 720, LONG_TEXT)]]), "application/pdf"
        )
        self.assertEqual(ocr.calls, [])

    async def test_image_is_read_by_ocr(self) -> None:
        ocr = FakeOcr()

        pages = await DocumentTextExtractor(ocr).extract(b"image bytes", "image/png")

        self.assertEqual(ocr.calls, [(b"image bytes", "image/png")])
        self.assertEqual([(page.page, page.text) for page in pages], [(1, "Texte lu par OCR")])

    async def test_heic_and_jpg_photos_are_read_by_ocr_as_they_are(self) -> None:
        for mime_type, sent in (("image/heic", "image/heic"), ("image/jpg", "image/jpeg")):
            with self.subTest(mime_type=mime_type):
                ocr = FakeOcr()
                pages = await DocumentTextExtractor(ocr).extract(b"photo", mime_type)

                self.assertEqual(pages[0].page, 1)
                self.assertEqual(ocr.calls[-1][1], sent)

    async def test_too_many_scanned_pages_is_a_permanent_error(self) -> None:
        ocr = FakeOcr()
        pdf = make_pdf([[] for _ in range(MAX_OCR_PAGES + 1)])

        with self.assertRaises(PermanentIndexingError):
            await DocumentTextExtractor(ocr).extract(pdf, "application/pdf")
        self.assertEqual(ocr.calls, [])


if __name__ == "__main__":
    unittest.main()
