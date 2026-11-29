"""Corpus regressions: preserve evidence, page numbers, rows and course entries."""
from collections import Counter
import re
import unittest
from pypdf import PdfReader
import config
from src.persistence.chunking import Block, Page, StructureChunker
from src.persistence.index import prepare_documents
from src.infrastructure.pdf_reader import StructuredPdfReader


def words(text):
    return Counter(re.findall(r'[A-Za-z0-9]+', text.lower()))


class CorpusIndexingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chunks, cls.pages = prepare_documents(
            config.REGULATIONS_DIR, StructuredPdfReader(),
            StructureChunker(config.CHUNK_MAX_CHARS),
        )

    def find(self, document, page, heading):
        return next(c for c in self.chunks if c.document == document
                    and c.page == page and heading in c.headings[-1])

    def test_all_pages_have_evidence_and_valid_provenance(self):
        self.assertEqual(self.pages, 40)
        self.assertEqual(len({c.id for c in self.chunks}), len(self.chunks))
        for path in config.REGULATIONS_DIR.glob('*.pdf'):
            actual = {c.page for c in self.chunks if c.document == path.name}
            self.assertEqual(actual, set(range(1, len(PdfReader(path).pages) + 1)))

    def test_no_body_words_lost_in_extraction_or_chunking(self):
        for path in config.REGULATIONS_DIR.glob('*.pdf'):
            for number, page in enumerate(PdfReader(path).pages, 1):
                source = []
                def collect(text, cm, tm, font, size):
                    if size > 8.5 and not re.fullmatch(r'Page \d+ of \d+', text.strip()):
                        source.append(text)
                page.extract_text(visitor_text=collect)
                chunks = [c for c in self.chunks if c.document == path.name and c.page == number]
                content = '\n'.join(c.text + '\n' + '\n'.join(c.headings) for c in chunks)
                missing = words(''.join(source)) - words(content)
                self.assertFalse(missing, (path.name, number, missing))

    def test_calendar_preserves_wrapped_rows_and_deadline_qualifier(self):
        chunk = self.find('registration-handbook.pdf', 3, 'Academic calendar')
        self.assertIn('| Last day to withdraw from a course with a W | Friday, 26 March 2027 |', chunk.text)
        self.assertIn('| Last day to drop a course without a W | Friday, 29 January 2027 |', chunk.text)
        self.assertIn('23:59 Harbor time', chunk.text)
        self.assertTrue(chunk.has_table)

    def test_grades_remain_paired_with_points_and_wrapped_meaning(self):
        chunk = self.find('academic-regulations.pdf', 4, 'Letter grades')
        self.assertIn('| C | 2.0 | Satisfactory |', chunk.text)
        self.assertIn('| D | 1.0 | Passing, but below the standard required for progression |', chunk.text)
        self.assertIn('does not award the grades D+, D- or C-', chunk.text)

    def test_course_entries_remain_atomic(self):
        chunk = self.find('course-catalogue.pdf', 4, 'CS301 Algorithms')
        self.assertIn('Prerequisite: CS201, with a grade of C or better.', chunk.text)
        self.assertIn('3 credits.', chunk.text)
        self.assertNotIn('Relational model', chunk.text)
        self.assertNotIn('CS340', chunk.embedding_text)

    def test_rebuild_is_deterministic(self):
        rebuilt, _ = prepare_documents(config.REGULATIONS_DIR, StructuredPdfReader(),
                                       StructureChunker(config.CHUNK_MAX_CHARS))
        self.assertEqual(self.chunks, rebuilt)

    def test_heading_context_does_not_leak_between_documents(self):
        for chunk in self.chunks:
            if chunk.document == 'course-catalogue.pdf':
                self.assertFalse(any('Academic integrity' in h for h in chunk.headings))

    def test_oversized_table_is_not_cut_from_qualifying_text(self):
        page = Page('sample.pdf', 1, (Block('heading', 'Policy', 1),
                    Block('table', '| A | B |\n| --- | --- |\n| x | y |'),
                    Block('text', 'Exceptions apply only with approval.')))
        chunks = StructureChunker(20).chunk([page])
        self.assertEqual(len(chunks), 1)
        self.assertIn('Exceptions apply', chunks[0].text)
        self.assertTrue(chunks[0].has_table)


if __name__ == '__main__':
    unittest.main()
