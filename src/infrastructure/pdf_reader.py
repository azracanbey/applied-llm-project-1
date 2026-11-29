"""Reader for supplied born-digital PDFs, using typography and table columns.

These PDFs use 10pt body text, 9.5pt tables, 11.5pt/15pt headings and 8.5pt
running headers/footers. This adapter rejects image-bearing and empty pages;
future OCR/figure-heavy corpora require another reader (e.g. Docling).
Vector graphics are not interpreted by this reader.
"""
from dataclasses import dataclass
from pathlib import Path
import re
from pypdf import PdfReader
from src.persistence.chunking import Block, Page


@dataclass
class Span:
    text: str
    size: float
    bold: bool
    x: float


def clean(text: str) -> str:
    return text.replace('\x7f', '•').replace('\x00', '').strip()


def table_markdown(spans: list[Span]) -> str:
    # The content stream lists cells in row order. Wrapped cell lines keep x.
    columns = sorted({round(s.x, 1) for s in spans})
    if len(columns) < 2:
        raise ValueError('Unrecognized table layout: fewer than two columns')
    rows: list[list[str]] = []
    row = [''] * len(columns)
    previous_column = 0
    for span in spans:
        col = columns.index(round(span.x, 1))
        if col < previous_column:
            rows.append(row)
            row = [''] * len(columns)
        text = ' '.join(span.text.split()).replace('|', '\\|')
        row[col] = f'{row[col]} {text}'.strip()
        previous_column = col
    rows.append(row)
    lines = ['| ' + ' | '.join(row) + ' |' for row in rows]
    lines.insert(1, '| ' + ' | '.join(['---'] * len(columns)) + ' |')
    return '\n'.join(lines)


class StructuredPdfReader:
    def read(self, path: Path) -> list[Page]:
        reader = PdfReader(path)
        pages: list[Page] = []
        for number, page in enumerate(reader.pages, 1):
            if len(page.images):
                raise ValueError(f'{path.name}:{number}: images need a layout/OCR reader')
            spans: list[Span] = []

            def visit(text, cm, tm, font, size):
                if clean(text):
                    x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
                    spans.append(Span(text, float(size),
                                      'Bold' in str((font or {}).get('/BaseFont', '')), x))

            raw = page.extract_text(visitor_text=visit)
            footer = re.search(r'Page\s+(\d+)\s+of\s+(\d+)', raw)
            if not footer or (int(footer[1]), int(footer[2])) != (number, len(reader.pages)):
                raise ValueError(f'{path.name}:{number}: inconsistent printed page number')
            blocks: list[Block] = []
            prose: list[str] = []
            table: list[Span] = []

            def flush_prose():
                text = clean(''.join(prose))
                if text:
                    blocks.append(Block('text', text))
                prose.clear()

            def flush_table():
                if table:
                    blocks.append(Block('table', table_markdown(table)))
                    table.clear()

            for span in spans:
                text = clean(span.text)
                if span.size <= 8.5 or re.fullmatch(r'Page \d+ of \d+', text):
                    continue
                if span.bold and span.size >= 11:
                    flush_prose()
                    flush_table()
                    blocks.append(Block('heading', ' '.join(text.split()),
                                        1 if span.size >= 14 else 2))
                elif abs(span.size - 9.5) < 0.1:
                    flush_prose()
                    table.append(span)
                else:
                    flush_table()
                    prose.append(span.text.replace('\x7f', '•'))
            flush_prose()
            flush_table()
            if not any(b.kind != 'heading' for b in blocks):
                raise ValueError(f'{path.name}:{number}: no usable text; OCR/layout review required')
            pages.append(Page(path.name, number, tuple(blocks)))
        return pages
