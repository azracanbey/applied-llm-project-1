"""Three read-only tools served over stdio, started by assistant.py."""
import json
import logging
import re
import config
from src.persistence.retrieval import HybridRetriever
from src.domain.advising_context import augment_hits_with_sources
from src.domain.evidence import extract_course_requirements, extract_grade_policy

students: dict = {}
courses: dict = {}
vector_store = None
hybrid_retriever = None
# Transition mode: add the topic and dependency passages and accept 'CS301A'-style section codes.
advising = config.ADVISING_MODE == 'transition'


def retrieve_documents(query: str):
    return retrieve_with_cross_references(query)[0]


def retrieve_with_cross_references(query: str):
    """Select top-k within the required store; no alternative index/database."""
    global hybrid_retriever
    if config.RETRIEVAL_K < 1:
        raise ValueError('RETRIEVAL_K must be positive.')
    if config.RETRIEVAL_ALGORITHM == 'similarity':
        return vector_store.similarity_search(query, k=config.RETRIEVAL_K), set()
    if config.RETRIEVAL_ALGORITHM == 'mmr':
        if config.RETRIEVAL_FETCH_K < config.RETRIEVAL_K:
            raise ValueError('RETRIEVAL_FETCH_K must be at least RETRIEVAL_K.')
        if not 0 <= config.RETRIEVAL_LAMBDA_MULT <= 1:
            raise ValueError('RETRIEVAL_LAMBDA_MULT must be between 0 and 1.')
        return (vector_store.max_marginal_relevance_search(
            query, k=config.RETRIEVAL_K, fetch_k=config.RETRIEVAL_FETCH_K,
            lambda_mult=config.RETRIEVAL_LAMBDA_MULT,
        ), set())
    if config.RETRIEVAL_ALGORITHM == 'hybrid':
        if hybrid_retriever is None or hybrid_retriever.store is not vector_store:
            hybrid_retriever = HybridRetriever(vector_store, config.BM25_K1, config.BM25_B)
        hits = hybrid_retriever.search(
            query, config.RETRIEVAL_K, config.RETRIEVAL_FETCH_K,
            config.RRF_CONSTANT, config.RRF_DENSE_WEIGHT, config.RRF_LEXICAL_WEIGHT,
            preserve_course_codes=config.RETRIEVAL_PRESERVE_COURSE_CODES,
        )
        if advising:
            return augment_hits_with_sources(query, hits, hybrid_retriever.bm25.documents)
        return hits, set()
    raise ValueError('RETRIEVAL_ALGORITHM must be similarity, mmr, or hybrid.')


def get_student_record(student_id: str) -> str:
    """Read the whole student record: program, completed attempts/grades, current
    enrollment with meeting times, credits, GPA and holds. Requires an explicit
    student id from the user; never guess an id. Cannot change registration.
    """
    key = student_id.strip().upper()
    if not key:
        return json.dumps({'error': 'student_id is required. Ask the user for their student id.'})
    record = next((s for s in students.get('students', []) if s['student_id'] == key), None)
    if record is None:
        return json.dumps({'error': f'No student record found for {key}.'})
    return json.dumps({'as_of': students['as_of'], 'student': record}, ensure_ascii=False)


def get_course_sections(course_code: str) -> str:
    """Read all sections this term: credits, meeting days/times, capacity,
    enrolled, free seats and waitlist counts/capacity. Prerequisites and program
    restrictions are in search_regulations, not the live course schedule.
    """
    key = re.sub(r'\s+', '', course_code).upper()
    if not key:
        return json.dumps({'error': 'course_code is required. Ask the user which course they mean.'})
    record = next((c for c in courses.get('courses', []) if c['code'] == key), None)
    if record is None:
        # This tool returns every section. Accept an explicit section qualifier
        # only when both identifiers match a real row in the schedule.
        match = re.fullmatch(r'([A-Z]{2,8}\s*\d{3,4})(?:\s*-\s*|\s+)(?:SECTION\s+)?([A-Z0-9]+)', course_code.strip().upper())
        if not match and advising:
            match = re.fullmatch(r'([A-Z]{2,8}\d{3,4})([A-Z])', course_code.strip().upper())
        if match:
            base = ''.join(match[1].split())
            record = next((c for c in courses.get('courses', []) if c['code'] == base
                           and any(str(row['section']).upper() == match[2] for row in c['sections'])), None)
    if record is None:
        record, candidates = course_by_title(course_code)
        if record is None:
            hint = f" Courses with these title words: {', '.join(candidates)}." if candidates else ''
            return json.dumps({'error': f'No course schedule found for {key}.{hint}'})
    return json.dumps({'as_of': courses['as_of'], 'term': courses['term'], 'course': record},
                      ensure_ascii=False)


def course_by_title(text):
    """V22: an exact, case-insensitive course title (optionally followed by a section letter)
    resolves to its unique course; otherwise return candidate codes whose titles contain every word."""
    wanted = re.sub(r'\s+(?:section\s+)?[A-Za-z]$', '', ' '.join(text.split())).casefold()
    offered = courses.get('courses', [])
    exact = [c for c in offered if c.get('title', '').casefold() == wanted]
    if len(exact) == 1:
        return exact[0], []
    words = set(re.findall(r'[a-z]+', wanted))
    candidates = [c['code'] for c in offered if words and words <= set(re.findall(r'[a-z]+', c.get('title', '').casefold()))]
    return None, candidates


def search_regulations(query: str) -> str:
    """Search academic rules, deadlines, course prerequisites and restrictions.
    Returns relevant passages with PDF filename, printed 1-based page and heading
    path. Search results are evidence candidates, not confirmation of a rule.
    Use separate focused searches when a question needs several distinct rules.
    """
    if not query.strip():
        return json.dumps({'error': 'A nonempty search query is required.', 'passages': []})
    if vector_store is None:
        return json.dumps({'error': 'Regulation index is unavailable.', 'passages': []})
    documents, cross = retrieve_with_cross_references(query.strip())
    passages = []
    for doc in documents:
        passage = {'document': doc.metadata['document'], 'page': doc.metadata['page'],
                   'citation': f"[{doc.metadata['document']}, p. {doc.metadata['page']}]",
                   'headings': doc.metadata.get('headings', []), 'text': doc.page_content}
        if (doc.metadata['document'], doc.metadata['page'], doc.page_content) in cross:
            passage['via'] = 'cross_reference'  # a section the returned passages refer to
        passages.append(passage)
    return json.dumps({'course_requirements': extract_course_requirements(passages),
                       'grade_policy': extract_grade_policy(passages),
                       'retrieval': {'algorithm': config.RETRIEVAL_ALGORITHM,
                                    'k': config.RETRIEVAL_K},
                       'passages': passages}, ensure_ascii=False)


def main() -> None:
    global students, courses, vector_store, hybrid_retriever
    from langchain_core.vectorstores import InMemoryVectorStore
    from langchain_ollama import OllamaEmbeddings
    from mcp.server.fastmcp import FastMCP

    # Keep protocol/HTTP debug noise out of the chat; warnings/errors remain.
    for logger in ('httpx', 'httpcore', 'mcp.server.lowlevel.server'):
        logging.getLogger(logger).setLevel(logging.WARNING)

    if not config.VECTOR_STORE_FILE.is_file():
        raise RuntimeError('Missing vectorstore.json. Run `uv run python index.py` first.')
    students = json.loads(config.STUDENTS_FILE.read_text(encoding='utf-8'))
    courses = json.loads(config.COURSES_FILE.read_text(encoding='utf-8'))
    embeddings = OllamaEmbeddings(model=config.EMBED_MODEL, base_url=config.OLLAMA_URL)
    vector_store = InMemoryVectorStore.load(str(config.VECTOR_STORE_FILE), embeddings)
    if config.RETRIEVAL_ALGORITHM == 'hybrid':
        hybrid_retriever = HybridRetriever(vector_store, config.BM25_K1, config.BM25_B)
    server = FastMCP('harbor')
    for function in (search_regulations, get_student_record, get_course_sections):
        server.tool()(function)
    # Never print progress to stdout: stdout is the MCP protocol channel.
    server.run(transport='stdio')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--advising', action=argparse.BooleanOptionalAction, default=advising)
    advising = parser.parse_args().advising
    main()
