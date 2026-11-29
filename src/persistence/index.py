"""Prepare regulation chunks and build the required local vector index."""
import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import json
import sys
import os
from pathlib import Path
import tempfile
import config
from src.persistence.chunking import Chunk, StructureChunker
from src.infrastructure.pdf_reader import StructuredPdfReader


def prepare_documents(directory: Path, reader: StructuredPdfReader,
                      chunker: StructureChunker) -> tuple[list[Chunk], int]:
    paths = sorted(directory.glob('*.pdf'))
    if not paths:
        raise ValueError(f'No regulation PDFs found in {directory}')
    pages = [page for path in paths for page in reader.read(path)]
    chunks = chunker.chunk(pages)
    if not chunks:
        raise ValueError('No chunks extracted; refusing to create an empty index')
    return chunks, len(pages)


def save_vector_index(chunks: list[Chunk], destination: Path) -> None:
    # Lazy imports let --prepare-only run with just pypdf installed.
    from langchain_core.documents import Document
    from langchain_core.vectorstores import InMemoryVectorStore
    from langchain_ollama import OllamaEmbeddings

    embeddings = OllamaEmbeddings(model=config.EMBED_MODEL, base_url=config.OLLAMA_URL)
    store = InMemoryVectorStore(embeddings)
    for start in range(0, len(chunks), config.EMBED_BATCH_SIZE):
        batch = chunks[start:start + config.EMBED_BATCH_SIZE]
        documents = [Document(
            id=c.id, page_content=c.embedding_text,
            metadata={'document': c.document, 'page': c.page,
                      'headings': list(c.headings), 'chunk_id': c.id,
                      'has_table': c.has_table},
        ) for c in batch]
        store.add_documents(documents, ids=[c.id for c in batch])
        print(f'Embedded {min(start + config.EMBED_BATCH_SIZE, len(chunks))}/{len(chunks)}', flush=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=destination.parent, suffix='.json')
    os.close(fd)
    try:
        store.dump(temporary)
        restored = InMemoryVectorStore.load(temporary, embeddings)
        if len(restored.store) != len(chunks):
            raise ValueError('Vector store round-trip lost chunks')
        os.replace(temporary, destination)
    finally:
        Path(temporary).unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare-only', action='store_true',
                        help='Write chunks and audit report without generating embeddings')
    args = parser.parse_args()
    try:
        splitter = None
        try:
            from langchain_text_splitters import RecursiveCharacterTextSplitter
            splitter = RecursiveCharacterTextSplitter(
                chunk_size=config.CHUNK_MAX_CHARS,
                chunk_overlap=config.CHUNK_OVERLAP_CHARS,
                separators=['\n\n', '\n', '. ', '; ', ' ', ''],
            )
        except ImportError:
            if not args.prepare_only:
                raise RuntimeError('Missing pinned dependencies. Run `uv sync` first.')
        chunks, page_count = prepare_documents(
            config.REGULATIONS_DIR, StructuredPdfReader(),
            StructureChunker(config.CHUNK_MAX_CHARS, splitter),
        )
        config.INDEX_ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        config.CHUNKS_FILE.write_text(
            ''.join(json.dumps(asdict(c), ensure_ascii=False) + '\n' for c in chunks),
            encoding='utf-8',
        )
        report = {
            'status': 'prepared_only', 'pages': page_count, 'chunks': len(chunks),
            'chunks_per_document': dict(Counter(c.document for c in chunks)),
            'table_chunks': sum(c.has_table for c in chunks),
            'min_chars': min(len(c.text) for c in chunks),
            'max_chars': max(len(c.text) for c in chunks),
            'oversized_chunks': [c.id for c in chunks if len(c.text) > config.CHUNK_MAX_CHARS],
            'embedding_model': config.EMBED_MODEL,
            'chunk_max_chars': config.CHUNK_MAX_CHARS,
            'chunk_overlap_chars': config.CHUNK_OVERLAP_CHARS,
            'pdf_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in sorted(config.REGULATIONS_DIR.glob('*.pdf'))},
        }
        config.INDEX_REPORT_FILE.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        print(f"Prepared {len(chunks)} chunks from {page_count} pages; "
              f"{report['table_chunks']} chunks contain tables.", flush=True)
        if args.prepare_only:
            print('Preparation only; no embeddings or vector store generated.')
            return 0
        save_vector_index(chunks, config.VECTOR_STORE_FILE)
        report['status'] = 'indexed'
        config.INDEX_REPORT_FILE.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        print(f'Index saved: {config.VECTOR_STORE_FILE}')
        return 0
    except (ImportError, OSError, ValueError, RuntimeError) as exc:
        print(f'Indexing failed: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
