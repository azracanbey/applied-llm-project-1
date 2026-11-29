"""Document types and structure-aware chunking with page-local provenance."""
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Block:
    kind: Literal['heading', 'text', 'table']
    text: str
    level: int = 0


@dataclass(frozen=True)
class Page:
    document: str
    number: int
    blocks: tuple[Block, ...]


@dataclass(frozen=True)
class Chunk:
    id: str
    document: str
    page: int
    headings: tuple[str, ...]
    text: str
    has_table: bool = False

    @property
    def embedding_text(self) -> str:
        context = ' > '.join(self.headings)
        return f'Document: {self.document}\nSection: {context}\n\n{self.text}'


from hashlib import sha256
from itertools import groupby
from typing import Sequence


class StructureChunker:
    def __init__(self, max_chars: int, splitter=None):
        if max_chars < 1:
            raise ValueError('max_chars must be positive')
        self.max_chars = max_chars
        self.splitter = splitter

    def chunk(self, pages: Sequence[Page]) -> list[Chunk]:
        chunks: list[Chunk] = []
        for document, document_pages in groupby(pages, key=lambda p: p.document):
            headings: dict[int, str] = {}
            for page in document_pages:
                pending: list[Block] = []

                def flush() -> None:
                    if not pending:
                        return
                    path = tuple(headings[level] for level in sorted(headings))
                    text = '\n\n'.join(b.text for b in pending).strip()
                    has_table = any(b.kind == 'table' for b in pending)
                    # Keep tables and surrounding qualifications together.
                    if len(text) <= self.max_chars or has_table:
                        pieces = [text]
                    elif self.splitter is not None:
                        pieces = self.splitter.split_text(text)
                    else:
                        raise ValueError('Oversized prose needs the LangChain text splitter')
                    for piece in pieces:
                        identity = f'{document}:{page.number}:{path}:{len(chunks)}:{piece}'
                        chunks.append(Chunk(
                            id=sha256(identity.encode()).hexdigest()[:24],
                            document=document, page=page.number, headings=path,
                            text=piece, has_table=has_table,
                        ))
                    pending.clear()

                for block in page.blocks:
                    if block.kind == 'heading':
                        flush()
                        headings = {k: v for k, v in headings.items() if k < block.level}
                        headings[block.level] = block.text
                    else:
                        pending.append(block)
                flush()
        return chunks
