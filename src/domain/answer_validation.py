"""Non-blocking citation diagnostics; no model calls or retry loop."""
import re
from src.domain.schemas import Source


CITATION_PATTERN = re.compile(r'\[([^\[\]\s,]+\.pdf),\s*p\.\s*(\d+)\]', re.IGNORECASE)


def cited_sources(answer: str) -> set[tuple[str, int]]:
    """Accept explicit filename/page pairs in brackets or natural prose."""
    pairs = {(name, int(page)) for name, page in CITATION_PATTERN.findall(answer)}
    forward = r'\b([A-Za-z0-9_.-]+\.pdf)[,\s(]*(?:page|p\.)\s*(\d+)\b'
    reverse = r'\b(?:page|p\.)\s*(\d+)\s+(?:of|in)\s+(?:the\s+)?([A-Za-z0-9_.-]+\.pdf)\b'
    pairs.update((name, int(page)) for name, page in re.findall(forward, answer, re.IGNORECASE))
    pairs.update((name, int(page)) for page, name in re.findall(reverse, answer, re.IGNORECASE))
    return pairs


def user_supplied_identifier(identifier: str, messages: list[dict]) -> bool:
    """Only original user messages may authorize a personal-record identifier."""
    if not isinstance(identifier, str):
        return False
    identifier = identifier.strip()
    if not identifier:
        return False
    pattern = re.compile(r'(?<![A-Za-z0-9-])' + re.escape(identifier) + r'(?![A-Za-z0-9-])', re.IGNORECASE)
    return any(m['role'] == 'user' and isinstance(m.get('content'), str)
               and pattern.search(m['content']) for m in messages)


def citation_issues(answer: str, sources: list[Source], uses_regulations: bool) -> list[str]:
    """Check exact provenance, without claiming semantic support."""
    citations = cited_sources(answer)
    available = {(source.document, source.page) for source in sources}
    issues = []
    if uses_regulations and not citations:
        issues.append('Regulatory claims need citations in [filename.pdf, p. N] format using returned evidence.')
    unsupported = citations - available
    if unsupported:
        issues.append('Citations not present in tool evidence: ' + ', '.join(
            f'{name}, p. {page}' for name, page in sorted(unsupported)))
    return issues


def resolve_section_citations(answer: str, passages: list[dict]) -> tuple[str, list[dict]]:
    """Attach a page only to an exact, uniquely located section-title reference.

    This is citation formatting, not answer verification. Ambiguous, invented
    and number-only references are left alone; no retrieval rank or fuzzy
    similarity is used to guess a source.
    """
    def normalize(text):
        return ' '.join(re.findall(r'[a-z0-9]+', text.casefold()))

    locations: dict[str, set[tuple[str, int]]] = {}
    for passage in passages:
        headings = passage.get('headings', [])
        for heading in [*headings, ' > '.join(headings)]:
            key = normalize(heading)
            if key:
                locations.setdefault(key, set()).add((passage['document'], passage['page']))
    resolutions = []

    def replace(match):
        title = match.group(1).strip()
        # Bare section numbers do not provide an exact title match.
        if not re.search(r'[A-Za-z]', title):
            return match.group(0)
        candidates = locations.get(normalize(title), set())
        if len(candidates) != 1:
            return match.group(0)
        # Preserve any citation already supplied by the model for diagnostics.
        if re.match(r'\s*\[', answer[match.end():]):
            return match.group(0)
        document, page = next(iter(candidates))
        resolutions.append({'reference': title, 'document': document, 'page': page})
        return f'{match.group(0)} [{document}, p. {page}]'

    resolved = re.sub(r'\(Section\s+([^()]+)\)', replace, answer, flags=re.IGNORECASE)
    return resolved, resolutions
