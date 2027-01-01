import asyncio
import io

import pypdfium2 as pdfium

from app.document.domain.entities.box import Box
from app.document.domain.entities.page_text import PageText, Word
from app.document.domain.exceptions.indexing_errors import (
    PermanentIndexingError,
    UnsupportedFileType,
)
from app.document.domain.ports.ocr_engine import OcrEngine
from app.document.domain.ports.text_extractor import TextExtractor

PDF_MIME_TYPE = "application/pdf"
# JPEG, PNG et HEIC (photos d'iPhone) sont lus tels quels par l'OCR Gemini, sans
# conversion ; WebP et HEIF aussi (cahier des charges §4.1).
IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp", "image/heic", "image/heif"}
MIME_ALIASES = {"image/jpg": "image/jpeg", "image/pjpeg": "image/jpeg"}
MAX_PAGES = 200  # garde-fou : un énorme scan ne doit pas bloquer le worker
MIN_NATIVE_CHARS = 10  # en dessous, la page est considérée comme scannée
MAX_OCR_PAGES = 50  # garde-fou : chaque page scannée est un appel à l'API d'OCR


class DocumentTextExtractor(TextExtractor):
    """Extrait le texte des PDF (natif, avec coordonnées des mots) et, si un moteur
    d'OCR est fourni, des pages scannées et des images (texte seul)."""

    def __init__(self, ocr: OcrEngine | None = None) -> None:
        self._ocr = ocr

    async def extract(self, content: bytes, mime_type: str) -> list[PageText]:
        mime_type = MIME_ALIASES.get(mime_type.lower(), mime_type.lower())
        if mime_type == PDF_MIME_TYPE:
            pages = await asyncio.to_thread(self._from_pdf, content)
            return await self._ocr_scanned_pages(content, pages)
        if mime_type in IMAGE_MIME_TYPES and self._ocr is not None:
            return [await self._ocr_page(1, content, mime_type)]
        raise UnsupportedFileType(f"Unsupported file type: {mime_type}")

    async def _ocr_scanned_pages(
        self, content: bytes, pages: list[PageText]
    ) -> list[PageText]:
        scanned = [
            index
            for index, page in enumerate(pages)
            if len(page.text.strip()) < MIN_NATIVE_CHARS
        ]
        if self._ocr is None or not scanned:
            return pages
        if len(scanned) > MAX_OCR_PAGES:
            raise PermanentIndexingError(
                f"{len(scanned)} pages need OCR, the maximum is {MAX_OCR_PAGES}"
            )
        result = list(pages)
        for index in scanned:  # une page à la fois : respecte les limites de l'API
            page_pdf = await asyncio.to_thread(self._page_as_pdf, content, index)
            result[index] = await self._ocr_page(index + 1, page_pdf, PDF_MIME_TYPE)
        return result

    async def _ocr_page(self, page: int, content: bytes, mime_type: str) -> PageText:
        """Lit une page par OCR ; garde la zone de chaque ligne quand le moteur la donne."""
        read_lines = getattr(self._ocr, "read_lines", None)
        if read_lines is None:
            return PageText(page=page, text=await self._ocr.read_text(content, mime_type))
        lines = [line for line in await read_lines(content, mime_type) if line.text.strip()]
        text = "\n".join(line.text for line in lines)
        if not lines or any(line.box is None for line in lines):
            return PageText(page=page, text=text)
        # Un mot par mot du texte, chacun avec la zone de sa ligne : le découpage
        # en passages retrouve ainsi les lignes de chaque passage.
        words = tuple(Word(token, line.box) for line in lines for token in line.text.split())
        return PageText(page=page, text=text, words=words)

    @staticmethod
    def _page_as_pdf(content: bytes, index: int) -> bytes:
        """Un PDF d'une seule page, pour ne l'envoyer qu'à l'OCR."""
        try:
            source = pdfium.PdfDocument(content)
            try:
                target = pdfium.PdfDocument.new()
                try:
                    target.import_pages(source, [index])
                    buffer = io.BytesIO()
                    target.save(buffer)
                    return buffer.getvalue()
                finally:
                    target.close()
            finally:
                source.close()
        except pdfium.PdfiumError as error:
            raise PermanentIndexingError(f"Invalid PDF: {error}") from error

    def _from_pdf(self, content: bytes) -> list[PageText]:
        try:
            pdf = pdfium.PdfDocument(content)
        except pdfium.PdfiumError as error:
            raise PermanentIndexingError(_pdf_error_message(error)) from error
        try:
            if len(pdf) > MAX_PAGES:
                raise PermanentIndexingError(
                    f"PDF has {len(pdf)} pages, the maximum is {MAX_PAGES}"
                )
            return [self._read_page(pdf, index) for index in range(len(pdf))]
        except pdfium.PdfiumError as error:
            raise PermanentIndexingError(f"Invalid PDF: {error}") from error
        finally:
            pdf.close()

    def _read_page(self, pdf: pdfium.PdfDocument, index: int) -> PageText:
        page = pdf[index]
        try:
            return _native_page_text(page, index + 1)
        finally:
            page.close()


def _pdf_error_message(error: pdfium.PdfiumError) -> str:
    if "password" in str(error).lower():
        return "Encrypted PDF resources are not supported"
    return f"Invalid PDF: {error}"


def _native_page_text(page: pdfium.PdfPage, number: int) -> PageText:
    textpage = page.get_textpage()
    try:
        count = textpage.count_chars()
        raw = textpage.get_text_range(0, count) if count else ""
        # Pages tournées ou texte à encodage inhabituel : texte sans coordonnées.
        usable = page.get_rotation() == 0 and len(raw) == count
        words = _native_words(page, textpage, raw) if usable else ()
        return PageText(page=number, text=raw.replace("\r\n", "\n"), words=words)
    finally:
        textpage.close()


def _native_words(
    page: pdfium.PdfPage, textpage: pdfium.PdfTextPage, raw: str
) -> tuple[Word, ...]:
    left, bottom, right, top = page.get_bbox()  # en points, origine en bas à gauche
    width, height = right - left, top - bottom
    if width <= 0 or height <= 0:
        return ()

    words: list[Word] = []
    letters: list[str] = []
    word_box: Box | None = None
    for index, char in enumerate(raw):
        if not char.isspace():
            c_left, c_bottom, c_right, c_top = textpage.get_charbox(index)
            char_box = Box(  # en proportion de la page, origine en haut à gauche
                _unit((c_left - left) / width),
                _unit((top - c_top) / height),
                _unit((c_right - left) / width),
                _unit((top - c_bottom) / height),
            )
            letters.append(char)
            word_box = char_box if word_box is None else word_box.union(char_box)
        elif letters:
            words.append(Word("".join(letters), word_box))
            letters, word_box = [], None
    if letters:
        words.append(Word("".join(letters), word_box))
    return tuple(words)


def _unit(value: float) -> float:
    return round(min(1.0, max(0.0, value)), 4)
