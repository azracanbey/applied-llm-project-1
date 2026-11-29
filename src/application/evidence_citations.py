"""Deterministic citation formatting and number provenance for a finished answer.

No model call, retry or answer rewrite beyond citation formatting: prose citations are put in
bracket form, and an uncited answer receives the citations of the evidence lines that share its
specific tokens (numbers and codes). Unsupported numbers are reported as diagnostics only.
"""
import json
import re

from src.domain.answer_validation import CITATION_PATTERN, cited_sources
from src.domain.tool_context import source_body

MAX_ATTACHED_CITATIONS = 3
# A hyphenated identifier such as a student id is not a fact a rule can support.
SPECIFIC_TOKEN = re.compile(r'(?<![\w.:-])[A-Za-z]*\d+(?:[.:]\d+)*[A-Za-z]*(?!\w)')
NUMBER = re.compile(r'(?<![\w.])\d+(?:\.\d+)?(?![\w]|\.\d)')
LIST_MARKER = re.compile(r'^\s*\d+[.)]\s', re.MULTILINE)
NOT_FOUND = re.compile(r"\b(?:not (?:specified|stated|listed|provided|available|establish\w*)|"
                       r"(?:does|do) not (?:contain|provide|specify|state|include|establish)|unknown)\b", re.IGNORECASE)
YEAR = re.compile(r'(?:19|20)\d\d')
CLOCK = re.compile(r'\d{1,2}:\d\d')
PAGE_REFERENCE = re.compile(r'\b(?:page|p\.)\s*\d+\b', re.IGNORECASE)
FORWARD_PROSE = re.compile(r'(?<!\[)\b([A-Za-z0-9_.-]+\.pdf)(?:,\s*|\s+)(?:page|p\.)\s*(\d+)\b', re.IGNORECASE)
PARENTHESISED_PROSE = re.compile(r'(?<!\[)\b([A-Za-z0-9_.-]+\.pdf)\s*\(\s*(?:page|p\.)\s*(\d+)\s*\)', re.IGNORECASE)
REVERSE_PROSE = re.compile(r'\b(?:page|p\.)\s*(\d+)\s+(?:of|in)\s+(?:the\s+)?([A-Za-z0-9_.-]+\.pdf)\b', re.IGNORECASE)
HEADING_NOISE = re.compile(r'§[\d.]+|^Section: .*$|"headings": \[[^\]]*\]', re.MULTILINE)


def _blocks(content):
    blocks = [content] if isinstance(content, str) else content or []
    return [block if isinstance(block, str) else block.get('text', '') for block in blocks if isinstance(block, (str, dict))]


def _json(text):
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def evidence_units(messages, passages):
    """(citation, body, computed) triples: cited lines of the final model input, then returned passages.

    A cited line is a computed finding or record check (computed=True) and is preferred, because it
    names the rule the client actually applied; a passage body is the fallback.
    """
    units = []
    for message in messages:
        if message.get('role') not in ('tool', 'user'):
            continue
        for text in _blocks(message.get('content')):
            if _json(text) is not None:
                continue  # Raw passages are added below; raw records carry no citation.
            for line in text.splitlines():
                units.extend((f'[{name}, p. {page}]', _body(line), True) for name, page in CITATION_PATTERN.findall(line))
    units.extend((f"[{p['document']}, p. {p['page']}]", _body(source_body(p.get('text', ''))), False)
                 for p in passages if 'document' in p and 'page' in p)
    return list(dict.fromkeys(units))


def _body(text):
    """Evidence text without citations or § section labels, which are not facts."""
    return HEADING_NOISE.sub(' ', CITATION_PATTERN.sub(' ', text))


def specific_tokens(text):
    text = PAGE_REFERENCE.sub(' ', CITATION_PATTERN.sub(' ', text))
    # Years and clock times describe calendars and schedules, not which rule supports a claim.
    return {t.upper() for t in SPECIFIC_TOKEN.findall(text)
            if len(t) > 1 and not YEAR.fullmatch(t) and not CLOCK.fullmatch(t)}


def _contains(body, token):
    return re.search(rf'(?<![\w.]){re.escape(token)}(?!\w|\.\d)', body, re.IGNORECASE) is not None


def normalize_prose_citations(answer, available):
    """Bracket 'x.pdf, p. N' style references, only for pages actually returned."""
    def bracket(name, page, original):
        return f'[{name}, p. {page}]' if (name, int(page)) in available else original
    answer = PARENTHESISED_PROSE.sub(lambda m: bracket(m[1], m[2], m[0]), answer)
    answer = REVERSE_PROSE.sub(lambda m: bracket(m[2], m[1], m[0]), answer)
    return FORWARD_PROSE.sub(lambda m: bracket(m[1], m[2], m[0]), answer)


def _words(text):
    return re.findall(r'[a-z0-9]+(?:[.:][0-9]+)*', text.casefold())


def _context_pairs(answer, tokens):
    """Word pairs around each specific token, used to prefer the passage stating the same fact."""
    words = _words(answer)
    keys = {t.casefold() for t in tokens}
    return {f'{a} {b}' for a, b in zip(words, words[1:]) if a in keys or b in keys}


def attach_evidence_citations(answer, units):
    """Append the fewest citations whose evidence covers the answer's specific tokens."""
    # A not-found answer gets no appended source, which would suggest the missing fact was supported.
    if cited_sources(answer) or NOT_FOUND.search(answer):
        return answer, []
    tokens = specific_tokens(answer)
    pairs = _context_pairs(answer, tokens)
    answer_words = set(_words(answer))
    candidates = []
    for index, (citation, body, computed) in enumerate(units):
        found = {t for t in tokens if _contains(body, t)}
        if found:
            words = _words(body)
            text = ' '.join(words)
            candidates.append((citation, found, computed, sum(pair in text for pair in pairs),
                               len(answer_words & set(words)), -index))
    chosen, covered = {}, set()
    while len(chosen) < MAX_ATTACHED_CITATIONS:
        # Greedy cover of new tokens: computed findings first, then the passage stating the
        # same word pairs, then the larger word overlap, then evidence order.
        best = max((c for c in candidates if c[0] not in chosen and c[1] - covered),
                   key=lambda c: (c[2], len(c[1] - covered), c[3], c[4], c[5]), default=None)
        if best is None:
            break
        chosen[best[0]] = sorted(best[1])
        covered |= best[1]
    if not chosen:
        return answer, []
    attached = [{'citation': c, 'matched_tokens': found, 'method': 'shared_specific_tokens'} for c, found in chosen.items()]
    return f"{answer.rstrip()}\n\nSources: {'; '.join(chosen)}", attached


CONTENT_STOPWORDS = {
    'about', 'after', 'also', 'and', 'any', 'are', 'because', 'been', 'before', 'but', 'can', 'could', 'does',
    'for', 'from', 'has', 'have', 'into', 'its', 'may', 'must', 'not', 'only', 'other', 'per', 'should', 'such',
    'than', 'that', 'the', 'their', 'then', 'there', 'these', 'they', 'this', 'those', 'through', 'under', 'was',
    'were', 'what', 'when', 'which', 'while', 'who', 'will', 'with', 'would', 'you', 'your', 'according',
    'based', 'regulations', 'section', 'student', 'students', 'university', 'harbor',
}
MIN_SHARED_CONTENT_WORDS = 3
MIN_SENTENCE_COVERAGE = 0.3
HEADING_WEIGHT = 2


def content_stems(text):
    """Five-letter stems of content words, so 'repeating' and 'repeat' match."""
    return {w[:5] for w in re.findall(r'[a-z]+', text.lower()) if len(w) > 2 and w not in CONTENT_STOPWORDS}


def attach_by_content(answer, passages):
    """Fallback when no number or code links the answer to evidence: cite, per answer sentence,
    the returned passage sharing the most content words, preferring a matching heading."""
    if cited_sources(answer) or NOT_FOUND.search(answer):
        return answer, []
    units = []
    for p in passages:
        if 'document' in p and 'page' in p:
            units.append((f"[{p['document']}, p. {p['page']}]", content_stems(source_body(p.get('text', ''))),
                          content_stems(' '.join(p.get('headings', [])[-1:]))))
    chosen = {}
    for sentence in re.split(r'(?<=[.!?])\s+|\n+', answer):
        words = content_stems(CITATION_PATTERN.sub(' ', sentence))
        if len(words) < MIN_SHARED_CONTENT_WORDS:
            continue
        scored = []
        for order, (citation, body, heading) in enumerate(units):
            shared = words & body
            if len(shared) >= MIN_SHARED_CONTENT_WORDS and len(shared) / len(words) >= MIN_SENTENCE_COVERAGE:
                scored.append((len(shared) + HEADING_WEIGHT * len(words & heading), -order, citation, shared))
        if scored:
            _, _, citation, shared = max(scored)
            chosen.setdefault(citation, sorted(shared))
        if len(chosen) >= MAX_ATTACHED_CITATIONS:
            break
    if not chosen:
        return answer, []
    attached = [{'citation': c, 'matched_words': words, 'method': 'shared_content_words'} for c, words in chosen.items()]
    return f"{answer.rstrip()}\n\nSources: {'; '.join(chosen)}", attached


def _evidence_corpus(messages):
    """Evidence bodies, records, computed lines and the question, without headings or citations."""
    parts = []
    for message in messages:
        if message.get('role') not in ('tool', 'user'):
            continue
        for text in _blocks(message.get('content')):
            data = _json(text)
            if data is not None and 'passages' in data:
                parts.extend(source_body(p.get('text', '')) for p in data['passages'])
                continue
            parts.append(text)
    return _body('\n'.join(parts))


def unsupported_numbers(answer, messages):
    """Numbers in the answer that no evidence body, record value, computed line or question contains."""
    corpus = _evidence_corpus(messages)
    text = LIST_MARKER.sub(' ', PAGE_REFERENCE.sub(' ', CITATION_PATTERN.sub(' ', answer)))
    # A number may sit inside a code in the evidence ('BUS210' supports 'BUS 210').
    return sorted({n for n in NUMBER.findall(text)
                   if not re.search(rf'(?<![\d.]){re.escape(n)}(?!\d|\.\d)', corpus)})


def finalize_citations(answer, messages, passages):
    """Return the formatted answer, its citation changes and provenance diagnostics."""
    available = {(p['document'], p['page']) for p in passages if 'document' in p and 'page' in p}
    formatted = normalize_prose_citations(answer, available)
    changes = [{'method': 'normalized_prose_citation'}] if formatted != answer else []
    formatted, attached = attach_evidence_citations(formatted, evidence_units(messages, passages))
    if not attached:
        formatted, attached = attach_by_content(formatted, passages)
    diagnostics = []
    missing = unsupported_numbers(answer, messages)
    if missing:
        diagnostics.append('Answer numbers absent from evidence bodies: ' + ', '.join(missing))
    return formatted, changes + attached, diagnostics
