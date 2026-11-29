"""BM25 and rank fusion over documents from the required InMemoryVectorStore.

No second vector store, external index, new model or answer key is used.
"""
from collections import Counter
from hashlib import sha256
import math
import re


def tokens(text: str) -> list[str]:
    # Normalize spacing in identifiers, never fuzzy-correct an id or a number.
    text = re.sub(r'\b([A-Za-z]{2,8})\s+(\d{3,4})\b', r'\1\2', text)
    return re.findall(r'[a-z0-9]+', text.casefold())


def document_key(document) -> str:
    if document.id:
        return document.id
    identity = f"{document.metadata.get('document')}:{document.metadata.get('page')}:{document.page_content}"
    return sha256(identity.encode()).hexdigest()


def preserve_exact_course_entries(query, ranked, documents, k):
    """Reserve one catalogue-entry slot per explicit, exact query course code.

    Course codes and entries are discovered from source headings, not from a
    hardcoded vocabulary or a particular question. A body mention or index row
    cannot substitute for the actual entry. Other slots keep their fused order.
    """
    query_codes = list(dict.fromkeys(re.sub(r'\s+', '', code).casefold()
                       for code in re.findall(r'\b[A-Za-z]{2,8}\s*\d{3,4}\b', query)))
    entries = {}
    for document in documents:
        headings = document.metadata.get('headings', [])
        match = re.match(r'^([A-Za-z]{2,8}\d{3,4})\b', headings[-1]) if headings else None
        if match:
            entries.setdefault(match[1].casefold(), []).append(document)
    anchored = []
    ranking_positions = {document_key(doc): i for i, doc in enumerate(ranked)}
    for code in query_codes:
        candidates = entries.get(code, [])
        if candidates:
            anchored.append(min(candidates, key=lambda doc: ranking_positions.get(document_key(doc), len(ranked))))
    output, seen = [], set()
    for document in [*anchored, *ranked]:
        key = document_key(document)
        if key not in seen:
            output.append(document)
            seen.add(key)
        if len(output) >= k:
            break
    return output


class BM25:
    def __init__(self, documents, k1=1.2, b=0.75):
        if k1 <= 0 or not 0 <= b <= 1:
            raise ValueError('BM25 needs k1 > 0 and 0 <= b <= 1.')
        self.documents = list(documents)
        self.k1, self.b = k1, b
        self.frequencies = []
        self.lengths = []
        self.document_frequency = Counter()
        for document in self.documents:
            text = document.page_content
            if text.startswith('Document: ') and '\n\n' in text:
                text = text.split('\n\n', 1)[1]
            text = ' '.join(document.metadata.get('headings', [])) + '\n' + text
            counts = Counter(tokens(text))
            self.frequencies.append(counts)
            self.lengths.append(sum(counts.values()))
            self.document_frequency.update(counts.keys())
        self.average_length = sum(self.lengths) / len(self.lengths) if self.lengths else 1.0
        self.average_length = self.average_length or 1.0

    def search(self, query: str, k: int):
        scores = []
        query_terms = sorted(set(tokens(query)))
        for i, counts in enumerate(self.frequencies):
            score = 0.0
            for token in query_terms:
                tf = counts[token]
                if not tf:
                    continue
                df = self.document_frequency[token]
                idf = math.log(1 + (len(self.documents) - df + 0.5) / (df + 0.5))
                norm = tf + self.k1 * (1 - self.b + self.b * self.lengths[i] / self.average_length)
                score += idf * tf * (self.k1 + 1) / norm
            if score > 0:
                scores.append((i, score))
        scores.sort(key=lambda row: (-row[1], row[0]))
        return [(self.documents[i], score) for i, score in scores[:k]]


def reciprocal_rank_fusion(rankings, weights, k: int, constant: float = 60):
    if constant <= 0 or k < 1 or len(rankings) != len(weights):
        raise ValueError('Invalid rank-fusion configuration.')
    if any(weight < 0 for weight in weights) or not any(weights):
        raise ValueError('RRF weights must be nonnegative, with at least one positive.')
    documents, scores = {}, {}
    for ranking, weight in zip(rankings, weights):
        if weight == 0:
            continue
        seen = set()
        for rank, document in enumerate(ranking, 1):
            key = document_key(document)
            if key in seen:
                continue
            seen.add(key)
            documents.setdefault(key, document)
            scores[key] = scores.get(key, 0.0) + weight / (constant + rank)
    ordered = sorted(scores, key=lambda key: -scores[key])
    return [documents[key] for key in ordered[:k]]


class HybridRetriever:
    def __init__(self, store, k1=1.2, b=0.75):
        self.store = store
        # Public stored ids and get_by_ids; no PDFs are read at question time.
        self.bm25 = BM25(store.get_by_ids(list(store.store)), k1=k1, b=b)

    def search(self, query, k, fetch_k, constant=60, dense_weight=1.0, lexical_weight=1.0,
               preserve_course_codes=True):
        if fetch_k < k:
            raise ValueError('Candidate count must be at least final k.')
        dense = self.store.similarity_search(query, k=fetch_k)
        lexical = [document for document, score in self.bm25.search(query, fetch_k)]
        ranked = reciprocal_rank_fusion([dense, lexical], [dense_weight, lexical_weight], k, constant)
        if preserve_course_codes:
            ranked = preserve_exact_course_entries(query, ranked, self.bm25.documents, k)
        return ranked
