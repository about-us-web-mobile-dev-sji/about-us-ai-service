import unittest
from uuid import uuid4

from app.document.domain.entities.box import Box
from app.document.domain.entities.page_text import PageText, Word
from app.document.domain.services.chunker import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    to_passages,
)
from app.document.domain.services.line_boxes import merge_into_lines

RESOURCE, ESPACE = uuid4(), uuid4()


def page_with_words(text: str) -> PageText:
    """Une page où chaque mot occupe une boîte, 10 mots par ligne."""
    words = []
    for index, token in enumerate(text.split()):
        row, column = divmod(index, 10)
        words.append(
            Word(token, Box(column / 10, row * 0.05, column / 10 + 0.08, row * 0.05 + 0.04))
        )
    return PageText(page=1, text=text, words=tuple(words))


def split_text(text: str) -> list[str]:
    passages = to_passages(RESOURCE, ESPACE, 1, [PageText(page=1, text=text)])
    return [passage.text for passage in passages]


class ChunkerTests(unittest.TestCase):
    def test_short_text_gives_one_chunk(self) -> None:
        self.assertEqual(split_text("bonjour   le\n\n\n\nmonde"), ["bonjour le\n\nmonde"])

    def test_blank_text_gives_no_chunk(self) -> None:
        self.assertEqual(split_text("  \n "), [])

    def test_long_text_is_split_with_overlap(self) -> None:
        text = " ".join(f"mot{i}" for i in range(500))
        chunks = split_text(text)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= CHUNK_SIZE for chunk in chunks))
        self.assertIn(chunks[0][-CHUNK_OVERLAP:].split()[-1], chunks[1])


class PassageBoxesTests(unittest.TestCase):
    def test_short_passage_gets_one_box_per_line(self) -> None:
        text = " ".join(f"mot{i}" for i in range(25))  # 3 lignes de mots
        passages = to_passages(RESOURCE, ESPACE, 2, [page_with_words(text)])

        self.assertEqual(len(passages), 1)
        self.assertEqual(passages[0].version, 2)
        self.assertEqual(len(passages[0].boxes), 3)
        self.assertEqual(passages[0].boxes[0], Box(0.0, 0.0, 0.98, 0.04))

    def test_every_passage_boxes_cover_exactly_its_own_words(self) -> None:
        text = " ".join(f"mot{i}" for i in range(500))
        page = page_with_words(text)
        passages = to_passages(RESOURCE, ESPACE, 1, [page])

        self.assertGreater(len(passages), 2)
        for passage in passages:
            tokens = passage.text.split()
            first = next(
                i for i in range(len(page.words))
                if [w.text for w in page.words[i : i + len(tokens)]] == tokens
                or page.words[i].text.endswith(tokens[0])
            )
            lines = [w.box for w in page.words[first : first + len(tokens)]]
            self.assertEqual(passage.boxes, merge_into_lines(lines), passage.text[:30])

    def test_passage_starting_inside_a_word_includes_that_word(self) -> None:
        # Un seul « mot » très long force une coupe au milieu du mot.
        text = "a " + "x" * (CHUNK_SIZE + 400) + " fin"
        page = page_with_words(text)
        passages = to_passages(RESOURCE, ESPACE, 1, [page])

        self.assertGreater(len(passages), 1)
        long_word_box = page.words[1].box
        self.assertIn(long_word_box.left, [b.left for b in passages[1].boxes])

    def test_no_boxes_when_words_do_not_match_text(self) -> None:
        page = PageText(page=1, text="un deux trois", words=(Word("un", Box(0, 0, 1, 1)),))
        passages = to_passages(RESOURCE, ESPACE, 1, [page])

        self.assertEqual(passages[0].boxes, ())

    def test_page_without_words_gives_passages_without_boxes(self) -> None:
        passages = to_passages(RESOURCE, ESPACE, 1, [PageText(page=3, text="du texte")])

        self.assertEqual(passages[0].page, 3)
        self.assertEqual(passages[0].boxes, ())


class LineBoxesTests(unittest.TestCase):
    def test_words_on_same_line_are_merged(self) -> None:
        lines = merge_into_lines(
            [Box(0.1, 0.10, 0.2, 0.14), Box(0.25, 0.10, 0.4, 0.14), Box(0.1, 0.20, 0.3, 0.24)]
        )
        self.assertEqual(lines, (Box(0.1, 0.10, 0.4, 0.14), Box(0.1, 0.20, 0.3, 0.24)))

    def test_no_boxes_gives_no_lines(self) -> None:
        self.assertEqual(merge_into_lines([]), ())


if __name__ == "__main__":
    unittest.main()
